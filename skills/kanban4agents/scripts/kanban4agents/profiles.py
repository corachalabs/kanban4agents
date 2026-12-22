"""Portable board configuration. Profiles supply defaults, never executable hooks."""

import json
import tomllib
import unicodedata
from graphlib import CycleError, TopologicalSorter

from . import staleness as staleness_policy

_BASE = ["Backlog", "Ready", "Doing"]
_DEV = _BASE + ["Review", "Testing"]
_SHIPPING = ["tests", "review", "integration", "documentation"]
PROFILES = {
    "minimal": {"stages": _BASE, "required": []},
    "software": {"stages": _DEV, "required": ["tests", "review"]},
    "open-source": {"stages": _DEV.copy(), "required": _SHIPPING},
    "production": {
        "stages": _DEV + ["Release"],
        "required": _SHIPPING + ["production", "cleanup"],
    },
}
_PRIORITIES = ["P0", "P1", "P2", "P3"]
_KEYS = {
    "project": {"name", "profile", "provider", "repository"},
    "workflow": {"stages", "priorities"},
    "delivery": {"required", "revision_checks"},
}


def alias_for(label):
    return unicodedata.normalize("NFKC", label).casefold()


def text(value, field):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"{field} must be a non-empty line of text")
    return value.strip()


def _labels(key, values):
    if not isinstance(values, list):
        raise ValueError(f"{key} must be a list of labels")
    if not values and key != "required":
        raise ValueError(f"{key} must contain at least one label")
    seen = set()
    for label in values:
        if (
            not isinstance(label, str)
            or not label
            or not label[0].isalnum()
            or label != label.strip()
            or not all(c.isalnum() or c in " ._-" for c in label)
        ):
            raise ValueError(f"Invalid label in {key}")
        # Compare aliases without changing the user-facing spellings.
        alias = alias_for(label)
        if alias in seen:
            raise ValueError(f"Duplicate label in {key}")
        if key == "stages" and alias == "delivered":
            raise ValueError("Delivered is reserved for the delivery outcome")
        seen.add(alias)
    return values.copy()


def _resolve(data, project_profile):  # ruff: ignore[C901, PLR0912] Existing complexity tracked in #62
    """Resolve single inheritance once, including definitions declared after their children."""
    definitions = data.get("profiles", {})
    routing = data.get("routing", {})
    if not isinstance(definitions, dict) or not isinstance(routing, dict):
        raise ValueError("Expected tables for profiles and routing")
    _labels("profile names", [*PROFILES, "custom", *definitions])
    _labels("card types", ["default", *(key for key in routing if key != "default")])

    workflow = data.get("workflow", {})
    delivery = data.get("delivery", {})
    nodes = {**PROFILES, **definitions}
    if project_profile == "custom":
        if "stages" not in workflow or "required" not in delivery:
            raise ValueError(
                "A custom profile needs workflow.stages and delivery.required"
            )
        nodes["custom"] = {}
    if not isinstance(project_profile, str) or project_profile not in nodes:
        raise ValueError("Unknown project.profile")
    graph = TopologicalSorter()
    for name, spec in nodes.items():
        if not isinstance(spec, dict) or spec.keys() - {
            "extends",
            "stages",
            "required",
        }:
            raise ValueError(f"Expected extends, stages or required in profiles.{name}")
        # An explicit project override must not mask a malformed definition.
        for field in ("stages", "required"):
            if field in spec:
                _labels(field, spec[field])
        if "extends" in spec:
            parent = spec["extends"]
            if not isinstance(parent, str) or parent not in nodes:
                raise ValueError(f"Unknown parent for profile {name}")
            graph.add(name, parent)
        else:
            graph.add(name)

    resolved = {}
    try:
        order = list(graph.static_order())
    except CycleError as error:
        raise ValueError("Profile cycle: " + " -> ".join(error.args[1])) from None
    for name in order:
        spec = nodes[name]
        policy = {**resolved.get(spec.get("extends"), {}), **spec}
        # A child of the project's base inherits its explicit overrides too.
        if name == project_profile:
            if "stages" in workflow:
                policy["stages"] = _labels("stages", workflow["stages"])
            if "required" in delivery:
                policy["required"] = _labels("required", delivery["required"])
        if not {"stages", "required"} <= policy.keys():
            raise ValueError(
                f"Profile {name} needs a parent or both stages and required"
            )
        resolved[name] = {key: policy[key].copy() for key in ("stages", "required")}
    for kind, target in routing.items():
        if not isinstance(target, str) or target not in resolved:
            raise ValueError(f"Unknown profile for routing.{kind}")
    return resolved


def project_policy(config):
    """The original project policy, including for cards created before routing existed."""
    return {
        "type": None,
        "profile": config["profile"],
        "stages": config["stages"].copy(),
        "required": config["required"].copy(),
    }


def card_policy(config, kind=None):
    """Select the immutable workflow for a new card. Only an omitted type uses the default."""
    routing = config.get("routing", {})
    if kind is not None and (
        not isinstance(kind, str) or kind == "default" or kind not in routing
    ):
        raise ValueError("Unknown card type. Run profiles to see configured types")
    name = routing.get(kind if kind is not None else "default", config["profile"])
    return named_policy(config, name, kind)


def named_policy(config, name, kind=None):
    policy = config
    if name != config["profile"]:
        policy = PROFILES[name] if name in PROFILES else config["profiles"][name]
    rules = {
        "type": kind,
        "profile": name,
        "stages": policy["stages"].copy(),
        "required": policy["required"].copy(),
    }
    selected = {alias_for(g) for g in config.get("revision_checks", [])}
    checks = [g for g in rules["required"] if alias_for(g) in selected]
    if checks:
        rules["revision_checks"] = checks
    return rules


def _revision_checks(data, config, resolved):
    delivery = data.get("delivery", {})
    if "revision_checks" not in delivery:
        return
    checks = _labels("revision_checks", delivery["revision_checks"])
    profiles = {config["profile"], *config.get("routing", {}).values()}
    if fallback := config.get("classification", {}).get("fallback"):
        profiles.add(fallback)
    available = {alias_for(g) for p in profiles for g in resolved[p]["required"]}
    available.discard("review")
    if any(alias_for(g) not in available for g in checks):
        raise ValueError("Choose required gates other than review for revision_checks")
    config["revision_checks"] = checks


def _classification(data, config, resolved):  # ruff: ignore[C901, PLR0912] Existing complexity tracked in #62
    """Validate opt-in classification and combine descriptive types with existing routes."""
    settings = data.get("classification")
    if not isinstance(settings, dict) or settings.keys() - {
        "mode",
        "fallback",
        "allow_override",
    }:
        raise ValueError(
            "Expected [classification] with mode, fallback and allow_override"
        )
    mode = settings.get("mode")
    if mode not in ("explicit", "assisted", "automatic"):
        raise ValueError("Choose explicit, assisted or automatic classification")
    override = settings.get("allow_override", False)
    if not isinstance(override, bool):
        raise ValueError("classification.allow_override must be a boolean")
    if mode == "explicit" and override:
        raise ValueError(
            "Explicit classification cannot override a proposal. Set allow_override to false"
        )

    definitions = data.get("types", {})
    if not isinstance(definitions, dict) or "default" in definitions:
        raise ValueError("Expected [types.NAME] tables. The name default is reserved")
    routing = config.setdefault("routing", {})
    types = {}
    for kind, spec in definitions.items():
        if not isinstance(spec, dict) or spec.keys() - {
            "profile",
            "description",
            "keywords",
        }:
            raise ValueError(f"Invalid definition for types.{kind}")
        name = spec.get("profile", routing.get(kind))
        if not isinstance(name, str) or name not in resolved:
            raise ValueError(f"Unknown profile for types.{kind}")
        if routing.setdefault(kind, name) != name:
            raise ValueError(f"Conflicting profiles for type {kind}")
        description = text(spec.get("description"), f"Description for {kind}")
        words = spec.get("keywords", [])
        if not isinstance(words, list):
            raise ValueError(f"Expected a list of keywords for {kind}")
        words = [text(word, f"Keyword for {kind}") for word in words]
        if len({alias_for(word) for word in words}) != len(words):
            raise ValueError(f"Duplicate keyword for {kind}")
        types[kind] = {"description": description, "keywords": words}
    _labels("card types", ["default", *(key for key in routing if key != "default")])
    if not routing.keys() - {"default"}:
        raise ValueError("Classification needs at least one configured card type")

    fallback = settings.get("fallback")
    if mode != "explicit" or fallback is not None:
        if not isinstance(fallback, str) or fallback not in resolved:
            raise ValueError("Choose a valid classification.fallback profile")
        # A catch-all must never waive a check that a plausible route would require.
        if mode != "explicit":
            covered = {alias_for(g) for g in resolved[fallback]["required"]}
            missing = {
                g
                for name in (config["profile"], *routing.values())
                for g in resolved[name]["required"]
                if alias_for(g) not in covered
            }
            if missing:
                raise ValueError(
                    f"Classification fallback lacks required gates {sorted(missing)}"
                )
    config["classification"] = {
        "mode": mode,
        "fallback": fallback,
        "allow_override": override,
    }
    config["types"] = types


def _normalize(data):  # ruff: ignore[C901, PLR0912] Existing complexity tracked in #62
    if (
        data.keys()
        - _KEYS.keys()
        - {"profiles", "routing", "classification", "types", "staleness"}
    ):
        raise ValueError("Unknown configuration section")
    for section, keys in _KEYS.items():
        table = data.get(section, {})
        if not isinstance(table, dict) or table.keys() - keys:
            raise ValueError(
                f"Expected a [{section}] table with keys from {sorted(keys)}"
            )

    project = data.get("project", {})
    workflow = data.get("workflow", {})
    name = project.get("name")
    if (
        not isinstance(name, str)
        or not name
        or not name.isprintable()
        or name != name.strip()
    ):
        raise ValueError("project.name must be a non-empty, single-line name")
    profile = project.get("profile", "minimal")
    resolved = _resolve(data, profile)

    provider = project.get("provider", "local")
    repository = project.get("repository", "")
    if provider not in ("local", "github", "gitlab") or not isinstance(repository, str):
        raise ValueError("Expected a supported provider and a string repository")
    if provider == "local":
        if repository:
            raise ValueError("Omit project.repository for local boards")
    else:
        from .sources import validate_repository

        validate_repository(provider, repository)

    config = {
        "name": name,
        "profile": profile,
        "provider": provider,
        "repository": repository,
        **resolved[profile],
        "priorities": _labels("priorities", workflow.get("priorities", _PRIORITIES)),
    }
    if data.get("profiles"):
        config["profiles"] = {name: resolved[name] for name in data["profiles"]}
    if data.get("routing"):
        config["routing"] = data["routing"].copy()
    if "classification" in data or "types" in data:
        _classification(data, config, resolved)
    _revision_checks(data, config, resolved)
    if "staleness" in data:
        settings = staleness_policy.normalize(
            data["staleness"], data.get("profiles", {}), resolved, config
        )
        if settings["mode"] != "off":
            config["staleness"] = settings
    return config


def parse(text: str) -> dict:
    """Load a TOML document and resolve each omitted setting from the chosen profile."""
    if not isinstance(text, str):
        raise ValueError("Expected TOML text")
    return _normalize(tomllib.loads(text))


def render(
    name: str,
    profile: str = "minimal",
    provider: str = "local",
    repository: str = "",
    *,
    staleness: str = "observe",
) -> str:
    """Generate an editable configuration with explicit workflow and gate defaults."""
    config = _normalize(
        {
            "project": {
                "name": name,
                "profile": profile,
                "provider": provider,
                "repository": repository,
            }
        }
    )
    sections = []
    for section, keys in _KEYS.items():
        lines = [f"[{section}]"]
        for key, value in config.items():
            if key in keys and (key != "repository" or value):
                # Printable strings and lists of them share JSON and TOML syntax.
                lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n" + staleness_policy.render(staleness)
