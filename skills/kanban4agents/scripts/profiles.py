"""Portable board configuration. Profiles supply defaults, never executable hooks."""

import json
import tomllib
import unicodedata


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
    "delivery": {"required"},
}


def alias_for(label):
    return unicodedata.normalize("NFKC", label).casefold()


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


def _normalize(data):
    if data.keys() - _KEYS.keys():
        raise ValueError("Unknown configuration section")
    for section, keys in _KEYS.items():
        table = data.get(section, {})
        if not isinstance(table, dict) or table.keys() - keys:
            raise ValueError(f"Expected a [{section}] table with keys from {sorted(keys)}")

    project = data.get("project", {})
    workflow = data.get("workflow", {})
    delivery = data.get("delivery", {})
    name = project.get("name")
    if not isinstance(name, str) or not name or not name.isprintable() or name != name.strip():
        raise ValueError("project.name must be a non-empty, single-line name")
    profile = project.get("profile", "minimal")
    if profile == "custom":
        if "stages" not in workflow or "required" not in delivery:
            raise ValueError("A custom profile needs workflow.stages and delivery.required")
        defaults = {}
    elif isinstance(profile, str) and profile in PROFILES:
        defaults = PROFILES[profile]
    else:
        raise ValueError("Unknown project.profile")

    provider = project.get("provider", "local")
    repository = project.get("repository", "")
    if provider not in ("local", "github", "gitlab") or not isinstance(repository, str):
        raise ValueError("Expected a supported provider and a string repository")
    if provider == "local":
        if repository:
            raise ValueError("Omit project.repository for local boards")
    else:
        from sources import validate_repository

        validate_repository(provider, repository)

    return {
        "name": name,
        "profile": profile,
        "provider": provider,
        "repository": repository,
        "stages": _labels("stages", workflow.get("stages", defaults.get("stages"))),
        "priorities": _labels("priorities", workflow.get("priorities", _PRIORITIES)),
        "required": _labels("required", delivery.get("required", defaults.get("required"))),
    }


def parse(text: str) -> dict:
    """Load a TOML document and resolve each omitted setting from the chosen profile."""
    if not isinstance(text, str):
        raise ValueError("Expected TOML text")
    return _normalize(tomllib.loads(text))


def render(
    name: str, profile: str = "minimal", provider: str = "local", repository: str = ""
) -> str:
    """Generate an editable configuration with explicit workflow and gate defaults."""
    config = _normalize({"project": {
        "name": name, "profile": profile, "provider": provider, "repository": repository,
    }})
    sections = []
    for section, keys in _KEYS.items():
        lines = [f"[{section}]"]
        for key, value in config.items():
            if key in keys and (key != "repository" or value):
                # Printable strings and lists of them share JSON and TOML syntax.
                lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n"
