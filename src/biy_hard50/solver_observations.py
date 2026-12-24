"""Compact, deterministic solver observations for Baba Is You.

The native bridge exposes useful forensic data as well as the game state a
solver needs.  This module is a pure projection layer: it retains board
semantics, rejects native fields whose non-default meaning is not represented,
and removes process-local identity.  It does not replace the archival native
state or the legacy symbolic-observation format.

``solver_observation`` constructs the canonical JSON-compatible object.
``normalize_solver_observation`` strictly validates an existing object and
returns its canonical form.  ``render_solver_observation`` produces the exact
human-readable BIY-ROWS representation intended for a model prompt.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import json
import re
from typing import Any

from .observations import semantic_state_hash


SOLVER_OBSERVATION_SCHEMA = "biy-solver-observation/2"
SOURCE_NATIVE_STATE_SCHEMA = "biy-native-state/1"

_BOARD_ORIGIN = "top_left"
_BOARD_X_AXIS = "right"
_BOARD_Y_AXIS = "down"
_COORDINATE_BASE = 0
_UNLISTED_CELLS = "empty"

_DEFAULT_FACING = "down"
_DEFAULT_PLANE = "ground"
_DEFAULT_VISIBILITY = "visible"
_DEFAULT_COUNT = 1

_DIRECTION_BY_NATIVE = {
    0: "right",
    1: "up",
    2: "left",
    3: "down",
}
_DIRECTION_ABBREVIATION = {
    "right": "R",
    "up": "U",
    "left": "L",
    "down": "D",
}
_TEXT_GRAMMAR_BY_NATIVE = {
    0: "noun",
    1: "verb",
    2: "property",
    3: "prefix_condition",
    4: "negation",
    5: "letter",
    6: "conjunction",
    7: "infix_condition",
}

_FACING_VALUES = frozenset(_DIRECTION_ABBREVIATION)
_PLANE_VALUES = frozenset({_DEFAULT_PLANE, "float"})
_VISIBILITY_VALUES = frozenset({_DEFAULT_VISIBILITY, "hidden"})
_GRAMMAR_VALUES = frozenset(_TEXT_GRAMMAR_BY_NATIVE.values())
_ITEM_NAME_RE = re.compile(r"^[a-z0-9_]+$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_NATIVE_STATE_KEYS = {
    "schema",
    "world",
    "level",
    "width",
    "height",
    "turn",
    "won",
    "in_level",
    "live_unit_count",
    "native_total_unit_count",
    "units",
    "rules",
}
_NATIVE_UNIT_KEYS = {
    "fixed",
    "id",
    "name",
    "raw_name",
    "unit_type",
    "type",
    "x",
    "y",
    "dir",
    "float",
    "z_layer",
    "level_file",
    "level_name",
    "dead",
    "converted",
    "meta",
    "visible",
    "class_name",
}
_NATIVE_RULE_KEYS = {
    "subject",
    "verb",
    "object",
    "conditions",
    "source_ids",
    "tags",
}

_SOLVER_TOP_LEVEL_KEYS = {
    "schema",
    "source_schema",
    "source_state_hash",
    "world",
    "level",
    "board",
    "defaults",
    "rows",
    "off_board",
    "active_rules",
    "won",
}
_BOARD_KEYS = {
    "width",
    "height",
    "coordinate_base",
    "origin",
    "x_axis",
    "y_axis",
    "unlisted_cells",
}
_DEFAULT_KEYS = {"facing", "plane", "visibility", "count"}


class SolverObservationError(ValueError):
    """A native state or compact solver observation violates its contract."""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _require_mapping(value: object, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SolverObservationError(f"{context} must be an object")
    if any(not isinstance(key, str) for key in value):
        raise SolverObservationError(f"{context} keys must be strings")
    return value


def _require_sequence(value: object, context: str) -> Sequence[Any]:
    if not isinstance(value, Sequence) or isinstance(
        value,
        (str, bytes, bytearray),
    ):
        raise SolverObservationError(f"{context} must be an array")
    return value


def _require_exact_keys(
    value: Mapping[str, Any],
    expected: set[str],
    context: str,
) -> None:
    actual = set(value)
    if actual == expected:
        return
    raise SolverObservationError(
        f"{context} fields differ; missing={sorted(expected - actual)}, "
        f"unexpected={sorted(actual - expected)}"
    )


def _require_allowed_keys(
    value: Mapping[str, Any],
    required: set[str],
    optional: set[str],
    context: str,
) -> None:
    actual = set(value)
    missing = required - actual
    unexpected = actual - required - optional
    if not missing and not unexpected:
        return
    raise SolverObservationError(
        f"{context} fields differ; missing={sorted(missing)}, "
        f"unexpected={sorted(unexpected)}"
    )


def _require_string(value: object, context: str) -> str:
    if not isinstance(value, str) or not value:
        raise SolverObservationError(f"{context} must be a nonempty string")
    return value


def _require_item_name(value: object, context: str) -> str:
    result = _require_string(value, context)
    if not _ITEM_NAME_RE.fullmatch(result):
        raise SolverObservationError(
            f"{context} must contain only lowercase letters, digits, or underscores"
        )
    return result


def _require_integer(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SolverObservationError(f"{context} must be an integer")
    return value


def _require_boolean(value: object, context: str) -> bool:
    if not isinstance(value, bool):
        raise SolverObservationError(f"{context} must be a boolean")
    return value


def _require_enum(
    value: object,
    allowed: frozenset[str],
    context: str,
) -> str:
    result = _require_string(value, context)
    if result not in allowed:
        raise SolverObservationError(
            f"{context} must be one of {sorted(allowed)}, got {result!r}"
        )
    return result


def _normalize_item(value: object, context: str) -> dict[str, Any]:
    item = _require_mapping(value, context)
    _require_allowed_keys(
        item,
        {"kind", "name"},
        {"grammar", "facing", "plane", "visibility", "count"},
        context,
    )
    kind = _require_enum(
        item["kind"],
        frozenset({"object", "text"}),
        f"{context}.kind",
    )
    name = _require_item_name(item["name"], f"{context}.name")
    result: dict[str, Any] = {"kind": kind, "name": name}

    if kind == "text":
        if "grammar" not in item:
            raise SolverObservationError(
                f"{context}.grammar is required for text"
            )
        result["grammar"] = _require_enum(
            item["grammar"],
            _GRAMMAR_VALUES,
            f"{context}.grammar",
        )
    elif "grammar" in item:
        raise SolverObservationError(
            f"{context}.grammar is only valid for text"
        )

    facing = _require_enum(
        item.get("facing", _DEFAULT_FACING),
        _FACING_VALUES,
        f"{context}.facing",
    )
    plane = _require_enum(
        item.get("plane", _DEFAULT_PLANE),
        _PLANE_VALUES,
        f"{context}.plane",
    )
    visibility = _require_enum(
        item.get("visibility", _DEFAULT_VISIBILITY),
        _VISIBILITY_VALUES,
        f"{context}.visibility",
    )
    count = _require_integer(item.get("count", _DEFAULT_COUNT), f"{context}.count")
    if count < 1:
        raise SolverObservationError(f"{context}.count must be positive")

    # Defaults are declared once at the top level and omitted canonically.
    if facing != _DEFAULT_FACING:
        result["facing"] = facing
    if plane != _DEFAULT_PLANE:
        result["plane"] = plane
    if visibility != _DEFAULT_VISIBILITY:
        result["visibility"] = visibility
    if count != _DEFAULT_COUNT:
        result["count"] = count
    return result


def _item_identity(item: Mapping[str, Any]) -> tuple[Any, ...]:
    return (
        item["kind"],
        item["name"],
        item.get("grammar", ""),
        item.get("facing", _DEFAULT_FACING),
        item.get("plane", _DEFAULT_PLANE),
        item.get("visibility", _DEFAULT_VISIBILITY),
    )


def _normalize_cell(value: object, context: str) -> list[dict[str, Any]]:
    source = _require_sequence(value, context)
    if not source:
        raise SolverObservationError(f"{context} must not be empty")

    counts: Counter[tuple[Any, ...]] = Counter()
    representative: dict[tuple[Any, ...], dict[str, Any]] = {}
    for index, raw_item in enumerate(source):
        item = _normalize_item(raw_item, f"{context}[{index}]")
        identity = _item_identity(item)
        counts[identity] += item.get("count", _DEFAULT_COUNT)
        representative[identity] = {
            key: nested
            for key, nested in item.items()
            if key != "count"
        }

    result: list[dict[str, Any]] = []
    for identity in sorted(counts):
        item = representative[identity]
        if counts[identity] != _DEFAULT_COUNT:
            item["count"] = counts[identity]
        result.append(item)
    return result


def _normalize_condition(value: object, context: str) -> dict[str, Any]:
    condition = _require_mapping(value, context)
    _require_exact_keys(condition, {"name", "arguments"}, context)
    name = _require_string(condition["name"], f"{context}.name")
    arguments = _require_sequence(
        condition["arguments"],
        f"{context}.arguments",
    )
    return {
        "name": name,
        "arguments": [
            _require_string(argument, f"{context}.arguments[{index}]")
            for index, argument in enumerate(arguments)
        ],
    }


def _normalize_rule(value: object, context: str) -> dict[str, Any]:
    rule = _require_mapping(value, context)
    _require_allowed_keys(
        rule,
        {"conditions", "subject", "verb", "object", "tags"},
        {"count"},
        context,
    )
    conditions = _require_sequence(rule["conditions"], f"{context}.conditions")
    tags = _require_sequence(rule["tags"], f"{context}.tags")
    count = _require_integer(rule.get("count", 1), f"{context}.count")
    if count < 1:
        raise SolverObservationError(f"{context}.count must be positive")
    return {
        "conditions": [
            _normalize_condition(condition, f"{context}.conditions[{index}]")
            for index, condition in enumerate(conditions)
        ],
        "subject": _require_string(rule["subject"], f"{context}.subject"),
        "verb": _require_string(rule["verb"], f"{context}.verb"),
        "object": _require_string(rule["object"], f"{context}.object"),
        "tags": sorted(
            _require_string(tag, f"{context}.tags[{index}]")
            for index, tag in enumerate(tags)
        ),
        "count": count,
    }


def _rule_identity(rule: Mapping[str, Any]) -> str:
    return _canonical_json(
        {key: nested for key, nested in rule.items() if key != "count"}
    )


def _normalize_rules(value: object, context: str) -> list[dict[str, Any]]:
    source = _require_sequence(value, context)
    counts: Counter[str] = Counter()
    representative: dict[str, dict[str, Any]] = {}
    for index, raw_rule in enumerate(source):
        rule = _normalize_rule(raw_rule, f"{context}[{index}]")
        identity = _rule_identity(rule)
        counts[identity] += rule["count"]
        representative[identity] = rule

    result = []
    for identity in sorted(counts):
        rule = representative[identity]
        rule["count"] = counts[identity]
        result.append(rule)
    return result


def _normalize_runs(
    value: object,
    *,
    width: int,
    context: str,
) -> list[dict[str, Any]]:
    source = _require_sequence(value, context)
    if not source:
        raise SolverObservationError(f"{context} must not be empty")
    prepared: list[dict[str, Any]] = []
    for index, raw_run in enumerate(source):
        run_context = f"{context}[{index}]"
        run = _require_mapping(raw_run, run_context)
        _require_allowed_keys(
            run,
            {"x_start", "cell"},
            {"x_end"},
            run_context,
        )
        start = _require_integer(run["x_start"], f"{run_context}.x_start")
        end = _require_integer(run.get("x_end", start), f"{run_context}.x_end")
        if start < 0 or end < start or end >= width:
            raise SolverObservationError(
                f"{run_context} range [{start}, {end}] is outside board width {width}"
            )
        prepared.append(
            {
                "x_start": start,
                "x_end": end,
                "cell": _normalize_cell(run["cell"], f"{run_context}.cell"),
            }
        )

    prepared.sort(key=lambda run: run["x_start"])
    result: list[dict[str, Any]] = []
    for run in prepared:
        if result and run["x_start"] <= result[-1].get(
            "x_end",
            result[-1]["x_start"],
        ):
            raise SolverObservationError(f"{context} contains overlapping ranges")
        previous_end = (
            result[-1].get("x_end", result[-1]["x_start"])
            if result
            else None
        )
        if (
            result
            and run["x_start"] == previous_end + 1
            and run["cell"] == result[-1]["cell"]
        ):
            result[-1]["x_end"] = run["x_end"]
            continue
        canonical = {"x_start": run["x_start"]}
        if run["x_end"] != run["x_start"]:
            canonical["x_end"] = run["x_end"]
        canonical["cell"] = run["cell"]
        result.append(canonical)
    return result


def normalize_solver_observation(value: object) -> dict[str, Any]:
    """Strictly validate and canonicalize one solver-observation object."""

    observation = _require_mapping(value, "solver observation")
    _require_exact_keys(
        observation,
        _SOLVER_TOP_LEVEL_KEYS,
        "solver observation",
    )
    if observation["schema"] != SOLVER_OBSERVATION_SCHEMA:
        raise SolverObservationError(
            f"unsupported solver-observation schema {observation['schema']!r}"
        )
    source_schema = _require_string(
        observation["source_schema"],
        "solver observation.source_schema",
    )
    if source_schema != SOURCE_NATIVE_STATE_SCHEMA:
        raise SolverObservationError(
            f"unsupported source-state schema {source_schema!r}"
        )
    source_hash = _require_string(
        observation["source_state_hash"],
        "solver observation.source_state_hash",
    )
    if not _SHA256_RE.fullmatch(source_hash):
        raise SolverObservationError(
            "solver observation.source_state_hash must be a lowercase SHA-256"
        )

    board = _require_mapping(observation["board"], "solver observation.board")
    _require_exact_keys(board, _BOARD_KEYS, "solver observation.board")
    width = _require_integer(board["width"], "solver observation.board.width")
    height = _require_integer(board["height"], "solver observation.board.height")
    if width < 1 or height < 1:
        raise SolverObservationError(
            "solver observation board dimensions must be positive"
        )
    expected_board_constants = {
        "coordinate_base": _COORDINATE_BASE,
        "origin": _BOARD_ORIGIN,
        "x_axis": _BOARD_X_AXIS,
        "y_axis": _BOARD_Y_AXIS,
        "unlisted_cells": _UNLISTED_CELLS,
    }
    for key, expected in expected_board_constants.items():
        if board[key] != expected:
            raise SolverObservationError(
                f"solver observation.board.{key} must be {expected!r}"
            )

    defaults = _require_mapping(
        observation["defaults"],
        "solver observation.defaults",
    )
    _require_exact_keys(defaults, _DEFAULT_KEYS, "solver observation.defaults")
    expected_defaults = {
        "facing": _DEFAULT_FACING,
        "plane": _DEFAULT_PLANE,
        "visibility": _DEFAULT_VISIBILITY,
        "count": _DEFAULT_COUNT,
    }
    if dict(defaults) != expected_defaults:
        raise SolverObservationError(
            f"solver observation.defaults must be {expected_defaults!r}"
        )

    raw_rows = _require_sequence(observation["rows"], "solver observation.rows")
    rows: list[dict[str, Any]] = []
    seen_y: set[int] = set()
    for index, raw_row in enumerate(raw_rows):
        context = f"solver observation.rows[{index}]"
        row = _require_mapping(raw_row, context)
        _require_exact_keys(row, {"y", "runs"}, context)
        y = _require_integer(row["y"], f"{context}.y")
        if y < 0 or y >= height:
            raise SolverObservationError(
                f"{context}.y={y} is outside board height {height}"
            )
        if y in seen_y:
            raise SolverObservationError(
                f"solver observation contains duplicate row y={y}"
            )
        seen_y.add(y)
        rows.append(
            {
                "y": y,
                "runs": _normalize_runs(
                    row["runs"],
                    width=width,
                    context=f"{context}.runs",
                ),
            }
        )
    rows.sort(key=lambda row: row["y"])

    raw_off_board = _require_sequence(
        observation["off_board"],
        "solver observation.off_board",
    )
    off_board: list[dict[str, Any]] = []
    seen_off_board: set[tuple[int, int]] = set()
    for index, raw_entry in enumerate(raw_off_board):
        context = f"solver observation.off_board[{index}]"
        entry = _require_mapping(raw_entry, context)
        _require_exact_keys(entry, {"x", "y", "cell"}, context)
        x = _require_integer(entry["x"], f"{context}.x")
        y = _require_integer(entry["y"], f"{context}.y")
        if 0 <= x < width and 0 <= y < height:
            raise SolverObservationError(
                f"{context} coordinate ({x}, {y}) is inside the board"
            )
        if (x, y) in seen_off_board:
            raise SolverObservationError(
                f"solver observation contains duplicate off-board coordinate ({x}, {y})"
            )
        seen_off_board.add((x, y))
        off_board.append(
            {
                "x": x,
                "y": y,
                "cell": _normalize_cell(entry["cell"], f"{context}.cell"),
            }
        )
    off_board.sort(key=lambda entry: (entry["y"], entry["x"]))

    return {
        "schema": SOLVER_OBSERVATION_SCHEMA,
        "source_schema": source_schema,
        "source_state_hash": source_hash,
        "world": _require_string(observation["world"], "solver observation.world"),
        "level": _require_string(observation["level"], "solver observation.level"),
        "board": {
            "width": width,
            "height": height,
            **expected_board_constants,
        },
        "defaults": expected_defaults,
        "rows": rows,
        "off_board": off_board,
        "active_rules": _normalize_rules(
            observation["active_rules"],
            "solver observation.active_rules",
        ),
        "won": _require_boolean(observation["won"], "solver observation.won"),
    }


def _native_condition(value: object, context: str) -> dict[str, Any]:
    return _normalize_condition(value, context)


def _native_rule(value: object, context: str) -> dict[str, Any]:
    rule = _require_mapping(value, context)
    _require_exact_keys(rule, _NATIVE_RULE_KEYS, context)
    source_ids = _require_sequence(rule["source_ids"], f"{context}.source_ids")
    for group_index, raw_group in enumerate(source_ids):
        group_context = f"{context}.source_ids[{group_index}]"
        group = _require_sequence(raw_group, group_context)
        for id_index, source_id in enumerate(group):
            _require_string(source_id, f"{group_context}[{id_index}]")
    return _normalize_rule(
        {
            "conditions": [
                _native_condition(condition, f"{context}.conditions[{index}]")
                for index, condition in enumerate(
                    _require_sequence(rule["conditions"], f"{context}.conditions")
                )
            ],
            "subject": rule["subject"],
            "verb": rule["verb"],
            "object": rule["object"],
            "tags": rule["tags"],
            "count": 1,
        },
        context,
    )


def _native_unit_item(
    value: object,
    context: str,
) -> tuple[int, int, dict[str, Any], tuple[Any, ...], tuple[Any, ...]]:
    unit = _require_mapping(value, context)
    _require_exact_keys(unit, _NATIVE_UNIT_KEYS, context)
    fixed = _require_string(unit["fixed"], f"{context}.fixed")
    identifier = _require_integer(unit["id"], f"{context}.id")
    if identifier < 1:
        raise SolverObservationError(f"{context}.id must be positive")
    kind = _require_enum(
        unit["unit_type"],
        frozenset({"object", "text"}),
        f"{context}.unit_type",
    )
    raw_name = _require_item_name(unit["raw_name"], f"{context}.raw_name")
    native_name = _require_item_name(unit["name"], f"{context}.name")
    expected_name = raw_name if kind == "object" else f"text_{raw_name}"
    if native_name != expected_name:
        raise SolverObservationError(
            f"{context}.name={native_name!r} does not match canonical "
            f"{kind} name {expected_name!r}"
        )
    native_type = _require_integer(unit["type"], f"{context}.type")
    if kind == "object" and native_type != 0:
        raise SolverObservationError(
            f"{context}.type must be 0 for an object"
        )
    if kind == "text" and native_type not in _TEXT_GRAMMAR_BY_NATIVE:
        raise SolverObservationError(
            f"{context}.type={native_type} has no represented text grammar"
        )
    x = _require_integer(unit["x"], f"{context}.x")
    y = _require_integer(unit["y"], f"{context}.y")
    native_direction = _require_integer(unit["dir"], f"{context}.dir")
    if native_direction not in _DIRECTION_BY_NATIVE:
        raise SolverObservationError(
            f"{context}.dir={native_direction} has no represented facing"
        )
    native_float = _require_integer(unit["float"], f"{context}.float")
    if native_float not in {0, 1}:
        raise SolverObservationError(
            f"{context}.float={native_float} has no represented plane"
        )
    z_layer = _require_integer(unit["z_layer"], f"{context}.z_layer")
    class_name = _require_string(unit["class_name"], f"{context}.class_name")
    visible = _require_boolean(unit["visible"], f"{context}.visible")

    unsupported_defaults = {
        "converted": False,
        "dead": False,
        "meta": False,
        "level_file": "",
        "level_name": "",
    }
    for key, expected in unsupported_defaults.items():
        actual = unit[key]
        if isinstance(expected, bool):
            _require_boolean(actual, f"{context}.{key}")
        elif not isinstance(actual, str):
            raise SolverObservationError(f"{context}.{key} must be a string")
        if actual != expected:
            raise SolverObservationError(
                f"{context}.{key}={actual!r} is not represented by "
                f"{SOLVER_OBSERVATION_SCHEMA}"
            )

    item: dict[str, Any] = {"kind": kind, "name": raw_name}
    if kind == "text":
        item["grammar"] = _TEXT_GRAMMAR_BY_NATIVE[native_type]
    facing = _DIRECTION_BY_NATIVE[native_direction]
    if facing != _DEFAULT_FACING:
        item["facing"] = facing
    if native_float == 1:
        item["plane"] = "float"
    if not visible:
        item["visibility"] = "hidden"

    # The two palette signatures are checked across the whole state.  This
    # lets the solver view omit rendering-only palette data without silently
    # combining a name or class whose native layer/type differs in one level.
    semantic_palette_key = (kind, raw_name)
    semantic_palette_value = (class_name, native_type, z_layer)
    class_palette_key = (class_name,)
    class_palette_value = (kind, raw_name, native_type, z_layer)
    return (
        x,
        y,
        _normalize_item(item, context),
        (semantic_palette_key, semantic_palette_value),
        (class_palette_key, class_palette_value, fixed, identifier),
    )


def solver_observation(native_state: Mapping[str, Any]) -> dict[str, Any]:
    """Project one exact native state into the canonical compact schema.

    Native identities and rule source handles are deliberately absent.  Any
    non-default source flag or palette inconsistency whose semantics are not
    represented fails closed instead of being silently discarded.
    """

    state = _require_mapping(native_state, "native state")
    _require_exact_keys(state, _NATIVE_STATE_KEYS, "native state")
    source_schema = _require_string(state["schema"], "native state.schema")
    if source_schema != SOURCE_NATIVE_STATE_SCHEMA:
        raise SolverObservationError(
            f"unsupported native-state schema {source_schema!r}"
        )
    world = _require_string(state["world"], "native state.world")
    level = _require_string(state["level"], "native state.level")
    width = _require_integer(state["width"], "native state.width")
    height = _require_integer(state["height"], "native state.height")
    if width < 1 or height < 1:
        raise SolverObservationError("native state dimensions must be positive")
    turn = _require_integer(state["turn"], "native state.turn")
    if turn < 0:
        raise SolverObservationError("native state.turn must be non-negative")
    won = _require_boolean(state["won"], "native state.won")
    if _require_boolean(state["in_level"], "native state.in_level") is not True:
        raise SolverObservationError("native state must describe an active level")

    raw_units = _require_sequence(state["units"], "native state.units")
    live_count = _require_integer(
        state["live_unit_count"],
        "native state.live_unit_count",
    )
    if live_count != len(raw_units):
        raise SolverObservationError(
            "native state.live_unit_count does not match units"
        )
    total_count = _require_integer(
        state["native_total_unit_count"],
        "native state.native_total_unit_count",
    )
    if total_count < live_count:
        raise SolverObservationError(
            "native state.native_total_unit_count is smaller than live count"
        )

    by_coordinate: dict[tuple[int, int], list[dict[str, Any]]] = {}
    semantic_palette: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    class_palette: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    fixed_values: set[str] = set()
    identifiers: set[int] = set()
    for index, raw_unit in enumerate(raw_units):
        context = f"native state.units[{index}]"
        x, y, item, semantic_record, class_record = _native_unit_item(
            raw_unit,
            context,
        )
        semantic_key, semantic_value = semantic_record
        previous_semantic = semantic_palette.setdefault(
            semantic_key,
            semantic_value,
        )
        if previous_semantic != semantic_value:
            raise SolverObservationError(
                f"{context} has a class/type/z_layer mismatch for "
                f"canonical kind/name {semantic_key!r}"
            )
        class_key, class_value, fixed, identifier = class_record
        previous_class = class_palette.setdefault(class_key, class_value)
        if previous_class != class_value:
            raise SolverObservationError(
                f"{context} has a semantic/type/z_layer mismatch for "
                f"native class {class_key[0]!r}"
            )
        if fixed in fixed_values:
            raise SolverObservationError(f"{context}.fixed is duplicated")
        if identifier in identifiers:
            raise SolverObservationError(f"{context}.id is duplicated")
        fixed_values.add(fixed)
        identifiers.add(identifier)
        by_coordinate.setdefault((x, y), []).append(item)

    rows_by_y: dict[int, list[dict[str, Any]]] = {}
    off_board = []
    for (x, y), raw_items in sorted(
        by_coordinate.items(),
        key=lambda entry: (entry[0][1], entry[0][0]),
    ):
        cell = _normalize_cell(raw_items, f"native cell ({x}, {y})")
        if 0 <= x < width and 0 <= y < height:
            rows_by_y.setdefault(y, []).append(
                {"x_start": x, "cell": cell}
            )
        else:
            off_board.append({"x": x, "y": y, "cell": cell})

    rows = [
        {
            "y": y,
            "runs": _normalize_runs(
                runs,
                width=width,
                context=f"native row y={y}",
            ),
        }
        for y, runs in sorted(rows_by_y.items())
    ]

    raw_rules = _require_sequence(state["rules"], "native state.rules")
    rules = [
        _native_rule(rule, f"native state.rules[{index}]")
        for index, rule in enumerate(raw_rules)
    ]
    projected = {
        "schema": SOLVER_OBSERVATION_SCHEMA,
        "source_schema": source_schema,
        "source_state_hash": semantic_state_hash(state),
        "world": world,
        "level": level,
        "board": {
            "width": width,
            "height": height,
            "coordinate_base": _COORDINATE_BASE,
            "origin": _BOARD_ORIGIN,
            "x_axis": _BOARD_X_AXIS,
            "y_axis": _BOARD_Y_AXIS,
            "unlisted_cells": _UNLISTED_CELLS,
        },
        "defaults": {
            "facing": _DEFAULT_FACING,
            "plane": _DEFAULT_PLANE,
            "visibility": _DEFAULT_VISIBILITY,
            "count": _DEFAULT_COUNT,
        },
        "rows": rows,
        "off_board": off_board,
        "active_rules": rules,
        "won": won,
    }
    return normalize_solver_observation(projected)


def _render_item(item: Mapping[str, Any]) -> str:
    if item["kind"] == "object":
        token = f"o:{item['name']}"
    else:
        token = f"t:{item['grammar']}:{item['name']}"
    facing = item.get("facing", _DEFAULT_FACING)
    if facing != _DEFAULT_FACING:
        token += f"[{_DIRECTION_ABBREVIATION[facing]}]"
    if item.get("plane", _DEFAULT_PLANE) == "float":
        token += "~float"
    if item.get("visibility", _DEFAULT_VISIBILITY) == "hidden":
        token += "!hidden"
    count = item.get("count", _DEFAULT_COUNT)
    if count != _DEFAULT_COUNT:
        token += f"*{count}"
    return token


def _render_cell(cell: Sequence[Mapping[str, Any]]) -> str:
    tokens = [_render_item(item) for item in cell]
    return tokens[0] if len(tokens) == 1 else "{" + " + ".join(tokens) + "}"


__all__ = [
    "SOLVER_OBSERVATION_SCHEMA",
    "SOURCE_NATIVE_STATE_SCHEMA",
    "SolverObservationError",
    "normalize_solver_observation",
    "solver_observation",
]
