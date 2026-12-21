"""Advisory settings for the current board. No event writes or implicit clock."""

import re
from datetime import datetime, timedelta, timezone

MODES = ("off", "observe")
DEFAULTS = {"idle_after": "24h", "stalled_after": "72h"}
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_KINDS = ("human", "ai", "bot")


def _mode(value):
    if value not in MODES:
        raise ValueError(f"Unsupported staleness mode {value!r}. Choose off or observe")
    return value


def render(mode):
    # Opting out also keeps the generated TOML readable by alpha.3.
    if _mode(mode) == "off":
        return ""
    fields = [f'{key} = "{value}"' for key, value in DEFAULTS.items()]
    return '\n[staleness]\nmode = "observe"\n' + "\n".join(fields) + "\n"


def _thresholds(table, path):
    if not isinstance(table, dict) or table.keys() - DEFAULTS.keys():
        raise ValueError(f"Expected idle_after or stalled_after in {path}")
    result = {}
    for key, value in table.items():
        if not isinstance(value, str) or not re.fullmatch(
            r"[1-9][0-9]{0,13}[smhd]", value
        ):
            raise ValueError(
                f"{path}.{key} needs a positive duration such as 30m, 24h or 3d"
            )
        seconds = int(value[:-1]) * _UNITS[value[-1]]
        if seconds >= (timedelta.max.days + 1) * 86400:
            raise ValueError(f"{path}.{key} exceeds the supported duration")
        result[key + "_seconds"] = seconds
    return result


def _resolve(settings, profile, stage, kind):
    policy = {
        **settings["defaults"],
        **settings["profiles"].get(profile, {}),
        **settings["stages"].get(stage, {}),
        **settings["actors"].get(kind, {}),
    }
    if policy["idle_after_seconds"] >= policy["stalled_after_seconds"]:
        raise ValueError(
            "idle_after must be shorter than stalled_after "
            f"(profile={profile}, stage={stage}, actor={kind})"
        )
    return policy


def normalize(raw, definitions, resolved, config):  # ruff: ignore[C901] Existing complexity tracked in #62
    """Validate every layer, even dormant overrides, before accepting the TOML."""
    if not isinstance(raw, dict) or raw.keys() - DEFAULTS.keys() - {
        "mode",
        "profiles",
        "stages",
        "actors",
    }:
        raise ValueError("Invalid [staleness] settings")
    mode = _mode(raw.get("mode"))
    names = {config["profile"], *definitions, *config.get("routing", {}).values()}
    fallback = config.get("classification", {}).get("fallback")
    if fallback:
        names.add(fallback)
    stages = {stage for name in names for stage in resolved[name]["stages"]}
    defaults = {key: raw.get(key, value) for key, value in DEFAULTS.items()}
    settings = {"mode": mode, "defaults": _thresholds(defaults, "staleness")}
    for group, allowed in (
        ("profiles", resolved),
        ("stages", stages),
        ("actors", _KINDS),
    ):
        table = raw.get(group, {})
        if not isinstance(table, dict):
            raise ValueError(f"Expected a table for staleness.{group}")
        settings[group] = {}
        for key, values in table.items():
            path = f"staleness.{group}.{key}"
            if key not in allowed:
                raise ValueError(f"Unknown {path}")
            settings[group][key] = _thresholds(values, path)

    # The profile resolver already sorted parents before children, including
    # forward references. Only thresholds inherit, never stages or gates here.
    profiles = settings["profiles"]
    for name in resolved:
        parent = definitions.get(name, {}).get("extends")
        if parent in profiles:
            profiles[name] = {**profiles[parent], **profiles.get(name, {})}

    # Saved cards can still occupy stages removed from their current profile.
    # Validate every combination, including unowned cards and retired profiles.
    for name in (None, *profiles):
        for stage in (None, *settings["stages"]):
            for kind in (None, *settings["actors"]):
                _resolve(settings, name, stage, kind)
    return settings


def for_card(config, card):
    """Use the stored profile and stage even if today's routes have changed."""
    settings = config.get("staleness")
    if not settings or settings["mode"] == "off":
        return {"mode": "off"}
    kind = card["owner"].partition(":")[0] if card["owner"] else None
    return {
        "mode": "observe",
        **_resolve(settings, card["profile"], card["stage"], kind),
    }


def threshold_reached(
    policy, signal: str, since: datetime, *, evaluated_at: datetime
) -> bool:
    """Compare exact elapsed time, independently of the clock recording events."""
    if _mode(policy["mode"]) == "off":
        return False
    if signal not in ("idle", "stalled"):
        raise ValueError(f"Unknown staleness signal {signal!r}")
    if since.utcoffset() is None or evaluated_at.utcoffset() is None:
        raise ValueError("Staleness timestamps need a UTC offset")
    elapsed = evaluated_at.astimezone(timezone.utc) - since.astimezone(timezone.utc)
    if elapsed < timedelta(0):
        raise ValueError("Event time is later than the evaluation time")
    return elapsed >= timedelta(seconds=policy[signal + "_after_seconds"])
