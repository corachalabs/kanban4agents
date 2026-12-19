"""Resolve a creator's proposal and deterministic rules without calling a model."""

import re

from .profiles import alias_for, card_policy, named_policy, text


def describe(config):
    result = {
        "default": card_policy(config),
        "types": {
            key: {**card_policy(config, key), **config.get("types", {}).get(key, {})}
            for key in config.get("routing", {})
            if key != "default"
        },
    }
    if "classification" in config:
        settings = config["classification"]
        result["classification"] = settings
        if settings["fallback"]:
            result["fallback"] = named_policy(config, settings["fallback"])
    return result


def _matches(config, title, acceptance):
    fields = [alias_for(field) for field in (title, *acceptance)]
    matches = {}
    for kind, spec in config["types"].items():
        hits = []
        for word in spec["keywords"]:
            pattern = re.compile(r"(?<!\w)" + re.escape(alias_for(word)) + r"(?!\w)")
            if any(pattern.search(field) for field in fields):
                hits.append(word)
        if hits:
            matches[kind] = hits
    return matches


def _proposal(config, change, matches):
    if "type" in change:
        raise ValueError("Use --suggest with --reason, or --ambiguous with --reason")
    if "ambiguous" in change and (
        change["ambiguous"] is not True or "suggest" in change
    ):
        raise ValueError("Choose either --suggest or --ambiguous")
    if "suggest" in change or "ambiguous" in change:
        reason = text(change.get("reason"), "Classification --reason")
        kind = None
        if "suggest" in change:
            kind = text(change["suggest"], "Suggested type")
            card_policy(config, kind)
        source = "proposal"
    else:
        if "reason" in change:
            raise ValueError("Pair --reason with --suggest or --ambiguous")
        kind = next(iter(matches)) if len(matches) == 1 else None
        source = "rules"
        reason = (
            "Matched configured keywords for " + ", ".join(sorted(matches))
            if matches
            else "No proposal or configured keyword matched"
        )

    conflict = None
    if change.get("ambiguous"):
        conflict = "The proposer flagged an ambiguous scope"
    elif len(matches) > 1:
        conflict = "Keywords matched more than one type"
    elif matches and kind not in matches:
        conflict = "The proposed type conflicts with a keyword rule"
    elif kind is None:
        conflict = "No type could be determined"
    return source, kind, reason, conflict


def decide(config, change, title, acceptance):
    settings = config.get("classification")
    if settings is None:
        if change.keys() & {
            "suggest",
            "ambiguous",
            "reason",
            "override_type",
            "override_reason",
        }:
            raise ValueError(
                "Configure [classification] before submitting a classification decision"
            )
        return card_policy(config, change.get("type"))

    mode = settings["mode"]
    matches = {}
    if mode == "explicit":
        if "type" not in change or change.keys() & {"suggest", "ambiguous"}:
            raise ValueError("Explicit classification requires --type and --reason")
        proposed = text(change["type"], "Card type")
        source, conflict = "explicit", None
        reason = text(change.get("reason"), "Classification --reason")
    else:
        matches = _matches(config, title, acceptance)
        source, proposed, reason, conflict = _proposal(config, change, matches)

    if conflict:
        policy = named_policy(config, settings["fallback"])
    else:
        policy = card_policy(config, proposed)

    override_reason = None
    if change.keys() & {"override_type", "override_reason"}:
        if mode == "explicit" or not settings["allow_override"] or conflict:
            raise ValueError("An override is not permitted for this classification")
        override_reason = text(
            change.get("override_reason"), "Override --override-reason"
        )
        target = text(change.get("override_type"), "Override --override-type")
        if target == proposed:
            raise ValueError("An override must select a different type")
        policy = card_policy(config, target)

    policy["classification"] = {
        "mode": mode,
        "actor": change["actor"],
        "source": source,
        "reason": reason,
        "suggested_type": proposed,
        "keyword_matches": matches,
        "fallback_used": bool(conflict),
        "fallback_reason": conflict,
        "type": policy["type"],
        "profile": policy["profile"],
        "override_reason": override_reason,
        "confirmed_by": None,
    }
    return policy


def needs_confirmation(card):
    decision = card.get("classification", {})
    return decision.get("mode") == "assisted" or bool(decision.get("override_reason"))


def confirm(card, confirmer):
    """Attach the human acknowledgement to the already checked preview at apply time."""
    if needs_confirmation(card):
        if (
            not confirmer
            or not confirmer.startswith("human:")
            or confirmer == card["classification"]["actor"]
        ):
            raise ValueError(
                "Classification requires --confirmed-by human:NAME from a different person"
            )
        card["classification"]["confirmed_by"] = confirmer
    elif confirmer is not None:
        raise ValueError("Unexpected --confirmed-by for this classification")
