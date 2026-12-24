"""Stable observations and prompts for the open-loop benchmark.

The native bridge deliberately reports more information than should influence
cross-process identity (for example, MMF object handles).  This module turns a
native state event into a deterministic semantic hash, and builds the versioned
prompt around the text of a level.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any


# Baba Bench Hard v1 uses /5.  The code still knows the older templates, because
# /5 is built from parts of them.
LEGACY_PROMPT_TEMPLATE_VERSION = "biy-mode1-open-loop/1"
CAPTURE_PROMPT_TEMPLATE_VERSION = "biy-mode1-open-loop/2"
SOLVER_PROMPT_TEMPLATE_VERSION = "biy-mode1-open-loop/3"
CORRECTED_SOLVER_PROMPT_TEMPLATE_VERSION = "biy-mode1-open-loop/4"
PUBLISHED_PROMPT_TEMPLATE_VERSION = "biy-mode1-open-loop/5"
SUPPORTED_PROMPT_TEMPLATE_VERSIONS = (
    LEGACY_PROMPT_TEMPLATE_VERSION,
    CAPTURE_PROMPT_TEMPLATE_VERSION,
    SOLVER_PROMPT_TEMPLATE_VERSION,
    CORRECTED_SOLVER_PROMPT_TEMPLATE_VERSION,
)
_RENDERABLE_PROMPT_TEMPLATE_VERSIONS = (
    *SUPPORTED_PROMPT_TEMPLATE_VERSIONS,
    PUBLISHED_PROMPT_TEMPLATE_VERSION,
)

_UNSTABLE_UNIT_FIELDS = {"fixed", "id", "visible", "layer"}
_UNSTABLE_STATE_FIELDS = {
    "turn",
    "live_unit_count",
    "native_total_unit_count",
}


class ObservationError(ValueError):
    """A native state cannot be represented as a benchmark observation."""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _require_mapping(value: object, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ObservationError(f"{context} must be an object")
    if any(not isinstance(key, str) for key in value):
        raise ObservationError(f"{context} must have only string keys")
    return value


def _require_integer(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ObservationError(f"{context} must be an integer")
    return value


def _normalized_condition(value: object) -> dict[str, Any]:
    condition = _require_mapping(value, "rule condition")
    arguments = condition.get("arguments", [])
    if not isinstance(arguments, Sequence) or isinstance(
        arguments, (str, bytes, bytearray)
    ):
        raise ObservationError("rule condition arguments must be an array")
    return {
        "name": str(condition.get("name", "")),
        "arguments": [str(argument) for argument in arguments],
    }


def _semantic_rule(value: object) -> dict[str, Any]:
    rule = _require_mapping(value, "rule")
    conditions = rule.get("conditions", [])
    tags = rule.get("tags", [])
    if not isinstance(conditions, Sequence) or isinstance(
        conditions, (str, bytes, bytearray)
    ):
        raise ObservationError("rule conditions must be an array")
    if not isinstance(tags, Sequence) or isinstance(
        tags, (str, bytes, bytearray)
    ):
        raise ObservationError("rule tags must be an array")
    return {
        "subject": str(rule.get("subject", "")),
        "verb": str(rule.get("verb", "")),
        "object": str(rule.get("object", "")),
        "conditions": [_normalized_condition(item) for item in conditions],
        # Rule source unit IDs are intentionally absent: IDs can change across
        # process starts while the rule's game semantics remain identical.
        "tags": sorted(str(tag) for tag in tags),
    }


def _semantic_unit(value: object) -> dict[str, Any]:
    unit = _require_mapping(value, "unit")
    normalized = {
        key: item
        for key, item in unit.items()
        if key not in _UNSTABLE_UNIT_FIELDS
    }
    # A bridge implementation may add diagnostic fields in a compatible
    # revision. Sorting by canonical JSON keeps duplicate/overlap handling
    # deterministic without assuming a particular object vocabulary.
    return normalized


def semantic_state(native_state: Mapping[str, Any]) -> dict[str, Any]:
    """Return the process-independent portion of a native state.

    Native MMF handles, logical instance IDs, draw visibility/layer, turn
    counters, and diagnostic object counts are excluded.  Position, facing,
    float layer, object/text identity, level references, rules, and win status
    remain part of the semantic identity.
    """

    state = _require_mapping(native_state, "native state")
    units = state.get("units", [])
    rules = state.get("rules", [])
    if not isinstance(units, Sequence) or isinstance(
        units, (str, bytes, bytearray)
    ):
        raise ObservationError("native state units must be an array")
    if not isinstance(rules, Sequence) or isinstance(
        rules, (str, bytes, bytearray)
    ):
        raise ObservationError("native state rules must be an array")

    normalized_units = [_semantic_unit(unit) for unit in units]
    normalized_units.sort(key=_canonical_json)
    normalized_rules = [_semantic_rule(rule) for rule in rules]
    normalized_rules.sort(key=_canonical_json)

    core = {
        key: item
        for key, item in state.items()
        if key
        not in {
            *_UNSTABLE_STATE_FIELDS,
            "units",
            "rules",
        }
    }
    core["units"] = normalized_units
    core["rules"] = normalized_rules
    return core


def semantic_state_hash(native_state: Mapping[str, Any]) -> str:
    """Return a SHA-256 over stable native semantics."""

    return hashlib.sha256(
        _canonical_json(semantic_state(native_state)).encode("utf-8")
    ).hexdigest()


def mode1_prompt(
    *,
    observation_kind: str,
    max_actions: int,
    symbolic: Mapping[str, Any] | None = None,
    solver_text: str | None = None,
    mechanics_text: str | None = None,
    prompt_template_version: str = CAPTURE_PROMPT_TEMPLATE_VERSION,
) -> str:
    """Create the exact open-loop prompt for a symbolic or visual episode."""

    if observation_kind not in {"symbolic", "visual"}:
        raise ValueError("observation_kind must be 'symbolic' or 'visual'")
    if isinstance(max_actions, bool) or not isinstance(max_actions, int):
        raise ValueError("max_actions must be an integer")
    if max_actions < 1:
        raise ValueError("max_actions must be positive")
    if prompt_template_version not in _RENDERABLE_PROMPT_TEMPLATE_VERSIONS:
        raise ValueError(
            f"unsupported prompt template version {prompt_template_version!r}"
        )
    if prompt_template_version == PUBLISHED_PROMPT_TEMPLATE_VERSION:
        if observation_kind != "symbolic":
            raise ValueError("prompt /5 is defined for the symbolic track only")
        if symbolic is not None:
            raise ValueError("prompt /5 accepts rendered solver text, not JSON")
        if not isinstance(mechanics_text, str) or not mechanics_text:
            raise ValueError("a nonempty mechanics_text is required for prompt /5")
        if not isinstance(solver_text, str) or not solver_text:
            raise ValueError("a nonempty solver_text is required for prompt /5")
        return (
            "Find a winning plan for this Baba Is You level. Submit one "
            "complete open-loop sequence; you receive no intermediate "
            "observations. The sequence is replayed in the native game engine "
            "and scored only by the native win event. Replay stops at the "
            "first win, so actions after the win are harmless. The list must "
            f"contain between 1 and {max_actions} actions: an empty list, or "
            f"more than {max_actions} actions, is rejected as an invalid "
            "submission before replay. If you cannot verify a winning "
            "sequence, still submit the most promising complete non-empty "
            "sequence you have; never submit an empty list.\n\n"
            f"{mechanics_text}\n\n"
            "INITIAL STATE\n"
            f"{solver_text}\n\n"
            'Return JSON only: {"actions":["R","U","WAIT"]}'
        )
    if prompt_template_version == SOLVER_PROMPT_TEMPLATE_VERSION:
        if mechanics_text is not None:
            raise ValueError("prompt /3 does not accept mechanics text")
        if symbolic is not None:
            raise ValueError("prompt /3 accepts solver_text, not symbolic JSON")
        if observation_kind == "symbolic":
            if not isinstance(solver_text, str) or not solver_text:
                raise ValueError(
                    "a nonempty solver_text is required for symbolic prompt /3"
                )
        elif solver_text is not None:
            raise ValueError("visual prompt /3 must not embed solver text")
        observation_text = (
            "Initial state: attached native game image."
            if observation_kind == "visual"
            else solver_text
        )
        return (
            "Find a winning plan for this Baba Is You level. You receive no "
            "intermediate observations.\n"
            "Actions: U=up, D=down, L=left, R=right, WAIT. WAIT advances "
            "exactly one native "
            "gameplay turn without directional movement, resolving all "
            "autonomous per-turn effects. Use N WAIT actions for N turns; "
            "WAIT never means wait until something changes. "
            f"Maximum plan length: {max_actions} actions.\n\n"
            f"{observation_text}\n\n"
            'Return JSON only: {"actions":["R","U","WAIT"]}'
        )

    if prompt_template_version == CORRECTED_SOLVER_PROMPT_TEMPLATE_VERSION:
        if symbolic is not None:
            raise ValueError("prompt /4 accepts rendered solver text, not JSON")
        if not isinstance(mechanics_text, str) or not mechanics_text:
            raise ValueError("a nonempty mechanics_text is required for prompt /4")
        if observation_kind == "symbolic":
            if not isinstance(solver_text, str) or not solver_text:
                raise ValueError(
                    "a nonempty solver_text is required for symbolic prompt /4"
                )
            observation_text = solver_text
        else:
            if solver_text is not None:
                raise ValueError("visual prompt /4 must not embed solver text")
            observation_text = "Attached native game image."
        return (
            "Find a winning plan for this Baba Is You level. Submit one "
            "complete open-loop sequence; you receive no intermediate "
            "observations. "
            f"Maximum plan length: {max_actions} actions.\n\n"
            f"{mechanics_text}\n\n"
            "INITIAL STATE\n"
            f"{observation_text}\n\n"
            'Return JSON only: {"actions":["R","U","WAIT"]}'
        )

    if solver_text is not None or mechanics_text is not None:
        raise ValueError("historical prompt templates do not accept solver_text")
    if observation_kind == "symbolic" and symbolic is None:
        raise ValueError("a symbolic observation is required for symbolic mode")
    if observation_kind == "visual" and symbolic is not None:
        raise ValueError("visual mode must not embed a symbolic observation")

    observation_text = (
        "The level is provided in the attached native game image."
        if observation_kind == "visual"
        else (
            "The level is provided as the following exact symbolic JSON. "
            "Coordinates start at the top-left.\n\n"
            + json.dumps(symbolic, ensure_ascii=False, indent=2, sort_keys=True)
        )
    )
    wait_semantics = (
        ""
        if prompt_template_version == LEGACY_PROMPT_TEMPLATE_VERSION
        else (
            "One WAIT advances exactly one native gameplay turn without "
            "directional player movement; all autonomous per-turn effects "
            "resolve. To wait N turns, include WAIT N times. WAIT never means "
            "wait until the state or screen changes. "
        )
    )
    return (
        f"Prompt template: {prompt_template_version}\n\n"
        "Solve this Baba Is You level from the supplied initial state. Return "
        "one complete open-loop action sequence; you will receive no "
        "intermediate observations. The only allowed actions are U, D, L, R, "
        "and WAIT. "
        + wait_semantics
        + "Evaluation replays your actions in order in the pinned "
        "native game and succeeds on its native win event. Alternate valid "
        "solutions are accepted. Do not use undo, restart, or menu inputs. "
        f"The maximum is {max_actions} actions.\n\n"
        f"{observation_text}\n\n"
        'Return JSON only, with this exact shape: {"actions":["R","U","WAIT"]}'
    )
