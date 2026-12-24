"""Corrected solver observations with explicit native playable bounds.

``biy-solver-observation/2`` faithfully projected captured units, but described
the native room dimensions as if every coordinate in that rectangle were an
empty-or-listed playable cell.  Version 481d creates an implicit impassable
edge on the outer coordinate ring.  The v2 wording therefore made valid-looking
plans diverge at ``x=0``, ``y=0``, ``x=width-1``, and ``y=height-1``.

This module is deliberately separate from :mod:`solver_observations`.  It
converts and validates the frozen v2 representation without changing any v2
bytes or renderer behavior.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from typing import Any

from .solver_observations import (
    SOLVER_OBSERVATION_SCHEMA as SOLVER_OBSERVATION_SCHEMA_V2,
    normalize_solver_observation,
)


SOLVER_OBSERVATION_SCHEMA_V3 = "biy-solver-observation/3"
SOLVER_TEXT_RENDERER_VERSION_V4 = "biy-rows/4"

_GRID_ORIGIN = "top_left"
_GRID_X_AXIS = "right"
_GRID_Y_AXIS = "down"
_COORDINATE_BASE = 0
_OUTSIDE_PLAYABLE = "impassable_edge"
_UNLISTED_PLAYABLE_CELLS = "empty"

_TOP_LEVEL_KEYS = {
    "schema",
    "source_schema",
    "source_state_hash",
    "world",
    "level",
    "grid",
    "defaults",
    "rows",
    "outside_frame_units",
    "initial_level_rules",
    "won",
}
_GRID_KEYS = {
    "frame_width",
    "frame_height",
    "coordinate_base",
    "origin",
    "x_axis",
    "y_axis",
    "playable",
    "outside_playable",
    "unlisted_playable_cells",
}
_PLAYABLE_KEYS = {"x_min", "x_max", "y_min", "y_max"}

_DEFAULT_FACING = "down"
_DEFAULT_PLANE = "ground"
_DEFAULT_VISIBILITY = "visible"
_DEFAULT_COUNT = 1
_DIRECTION_ABBREVIATION = {
    "right": "R",
    "up": "U",
    "left": "L",
    "down": "D",
}


class SolverObservationV3Error(ValueError):
    """A corrected solver observation violates its frozen contract."""


def _require_mapping(value: object, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SolverObservationV3Error(f"{context} must be an object")
    if any(not isinstance(key, str) for key in value):
        raise SolverObservationV3Error(f"{context} keys must be strings")
    return value


def _require_exact_keys(
    value: Mapping[str, Any],
    expected: set[str],
    context: str,
) -> None:
    actual = set(value)
    if actual != expected:
        raise SolverObservationV3Error(
            f"{context} fields differ; missing={sorted(expected - actual)}, "
            f"unexpected={sorted(actual - expected)}"
        )


def _require_integer(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SolverObservationV3Error(f"{context} must be an integer")
    return value


def _v2_from_v3(value: Mapping[str, Any]) -> dict[str, Any]:
    grid = _require_mapping(value["grid"], "solver observation v3.grid")
    return {
        "schema": SOLVER_OBSERVATION_SCHEMA_V2,
        "source_schema": value["source_schema"],
        "source_state_hash": value["source_state_hash"],
        "world": value["world"],
        "level": value["level"],
        "board": {
            "width": grid["frame_width"],
            "height": grid["frame_height"],
            "coordinate_base": grid["coordinate_base"],
            "origin": grid["origin"],
            "x_axis": grid["x_axis"],
            "y_axis": grid["y_axis"],
            "unlisted_cells": grid["unlisted_playable_cells"],
        },
        "defaults": value["defaults"],
        "rows": value["rows"],
        "off_board": value["outside_frame_units"],
        "active_rules": value["initial_level_rules"],
        "won": value["won"],
    }


def normalize_solver_observation_v3(value: object) -> dict[str, Any]:
    """Strictly validate and canonicalize ``biy-solver-observation/3``."""

    observation = _require_mapping(value, "solver observation v3")
    _require_exact_keys(observation, _TOP_LEVEL_KEYS, "solver observation v3")
    if observation["schema"] != SOLVER_OBSERVATION_SCHEMA_V3:
        raise SolverObservationV3Error(
            "unsupported corrected solver-observation schema "
            f"{observation['schema']!r}"
        )

    grid = _require_mapping(observation["grid"], "solver observation v3.grid")
    _require_exact_keys(grid, _GRID_KEYS, "solver observation v3.grid")
    playable = _require_mapping(
        grid["playable"],
        "solver observation v3.grid.playable",
    )
    _require_exact_keys(
        playable,
        _PLAYABLE_KEYS,
        "solver observation v3.grid.playable",
    )
    width = _require_integer(
        grid["frame_width"],
        "solver observation v3.grid.frame_width",
    )
    height = _require_integer(
        grid["frame_height"],
        "solver observation v3.grid.frame_height",
    )
    if width < 3 or height < 3:
        raise SolverObservationV3Error(
            "native frame dimensions must leave a nonempty inner rectangle"
        )
    expected_grid_constants = {
        "coordinate_base": _COORDINATE_BASE,
        "origin": _GRID_ORIGIN,
        "x_axis": _GRID_X_AXIS,
        "y_axis": _GRID_Y_AXIS,
        "outside_playable": _OUTSIDE_PLAYABLE,
        "unlisted_playable_cells": _UNLISTED_PLAYABLE_CELLS,
    }
    for key, expected in expected_grid_constants.items():
        if grid[key] != expected:
            raise SolverObservationV3Error(
                f"solver observation v3.grid.{key} must be {expected!r}"
            )
    expected_playable = {
        "x_min": 1,
        "x_max": width - 2,
        "y_min": 1,
        "y_max": height - 2,
    }
    normalized_playable = {
        key: _require_integer(
            playable[key],
            f"solver observation v3.grid.playable.{key}",
        )
        for key in sorted(_PLAYABLE_KEYS)
    }
    if normalized_playable != expected_playable:
        raise SolverObservationV3Error(
            "solver observation v3 playable bounds must be the native inner "
            f"rectangle {expected_playable!r}"
        )

    # The mature v2 validator remains the single source of truth for item,
    # overlap, run, facing, float, visibility, rule, and provenance syntax.
    try:
        normalized_v2 = normalize_solver_observation(_v2_from_v3(observation))
    except (TypeError, ValueError, KeyError) as error:
        raise SolverObservationV3Error(str(error)) from error

    for row in normalized_v2["rows"]:
        y = row["y"]
        if not expected_playable["y_min"] <= y <= expected_playable["y_max"]:
            raise SolverObservationV3Error(
                f"row y={y} lies on the implicit impassable edge"
            )
        for run in row["runs"]:
            start = run["x_start"]
            end = run.get("x_end", start)
            if (
                start < expected_playable["x_min"]
                or end > expected_playable["x_max"]
            ):
                raise SolverObservationV3Error(
                    f"row y={y} run x={start}..{end} lies on the implicit "
                    "impassable edge"
                )

    return {
        "schema": SOLVER_OBSERVATION_SCHEMA_V3,
        "source_schema": normalized_v2["source_schema"],
        "source_state_hash": normalized_v2["source_state_hash"],
        "world": normalized_v2["world"],
        "level": normalized_v2["level"],
        "grid": {
            "frame_width": width,
            "frame_height": height,
            **expected_grid_constants,
            "playable": expected_playable,
        },
        "defaults": normalized_v2["defaults"],
        "rows": normalized_v2["rows"],
        "outside_frame_units": normalized_v2["off_board"],
        "initial_level_rules": normalized_v2["active_rules"],
        "won": normalized_v2["won"],
    }


def solver_observation_v3_from_v2(value: object) -> dict[str, Any]:
    """Convert one canonical or normalizable v2 solver observation."""

    try:
        old = normalize_solver_observation(value)
    except (TypeError, ValueError, KeyError) as error:
        raise SolverObservationV3Error(str(error)) from error
    width = old["board"]["width"]
    height = old["board"]["height"]
    candidate = {
        "schema": SOLVER_OBSERVATION_SCHEMA_V3,
        "source_schema": old["source_schema"],
        "source_state_hash": old["source_state_hash"],
        "world": old["world"],
        "level": old["level"],
        "grid": {
            "frame_width": width,
            "frame_height": height,
            "coordinate_base": _COORDINATE_BASE,
            "origin": _GRID_ORIGIN,
            "x_axis": _GRID_X_AXIS,
            "y_axis": _GRID_Y_AXIS,
            "playable": {
                "x_min": 1,
                "x_max": width - 2,
                "y_min": 1,
                "y_max": height - 2,
            },
            "outside_playable": _OUTSIDE_PLAYABLE,
            "unlisted_playable_cells": _UNLISTED_PLAYABLE_CELLS,
        },
        "defaults": old["defaults"],
        "rows": old["rows"],
        "outside_frame_units": old["off_board"],
        "initial_level_rules": old["active_rules"],
        "won": old["won"],
    }
    return normalize_solver_observation_v3(candidate)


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


# ---------------------------------------------------------------------------
# BIY-ROWS/4
#
# The level as prompt template /5 shows it: every ROWS byte of /3, and on top
# of that a dense occupancy MAP, a TEXT_TILES index in (x,y) order, and rule
# conditions in game syntax.  It must stay byte-identical, because all
# published results used it.
# ---------------------------------------------------------------------------

_MAP_EMPTY = "."
_MAP_OBJECT = "o"
_MAP_TEXT = "T"
_MAP_BOTH = "+"
_MAP_FRAME = "#"
_MAP_LABEL_WIDTH = len("x tens")


def _cell_occupancy(
    observation: Mapping[str, Any],
) -> dict[tuple[int, int], tuple[bool, bool]]:
    """Return ``(has_object, has_text)`` for every listed in-frame cell."""

    occupancy: dict[tuple[int, int], tuple[bool, bool]] = {}
    for row in observation["rows"]:
        y = row["y"]
        for run in row["runs"]:
            start = run["x_start"]
            end = run.get("x_end", start)
            has_object = any(item["kind"] == "object" for item in run["cell"])
            has_text = any(item["kind"] == "text" for item in run["cell"])
            for x in range(start, end + 1):
                previous = occupancy.get((x, y), (False, False))
                occupancy[(x, y)] = (
                    previous[0] or has_object,
                    previous[1] or has_text,
                )
    return occupancy


def _map_glyph(has_object: bool, has_text: bool) -> str:
    if has_object and has_text:
        return _MAP_BOTH
    if has_object:
        return _MAP_OBJECT
    if has_text:
        return _MAP_TEXT
    return _MAP_EMPTY


def render_map_v4(value: object) -> list[str]:
    """Render the dense occupancy MAP block of ``BIY-ROWS/4``.

    One character per frame cell, derived from the same normalized rows that
    ROWS renders, so the two blocks cannot disagree.  Hidden and ~float units
    still occupy their cell.
    """

    observation = normalize_solver_observation_v3(value)
    grid = observation["grid"]
    width = grid["frame_width"]
    height = grid["frame_height"]
    playable = grid["playable"]
    occupancy = _cell_occupancy(observation)

    def label(text: str) -> str:
        return text.rjust(_MAP_LABEL_WIDTH) + " "

    lines = [
        "MAP (one character per cell: . empty, o object(s) only, T text "
        "only, + object and text, # frame; the two ruler lines give the tens "
        "and ones digit of x for each column; every row is labelled with "
        "its y)",
        label("x tens") + "".join(str((x // 10) % 10) for x in range(width)),
        label("x ones") + "".join(str(x % 10) for x in range(width)),
    ]
    for y in range(height):
        glyphs = []
        for x in range(width):
            if (
                playable["x_min"] <= x <= playable["x_max"]
                and playable["y_min"] <= y <= playable["y_max"]
            ):
                glyphs.append(_map_glyph(*occupancy.get((x, y), (False, False))))
            else:
                glyphs.append(_MAP_FRAME)
        lines.append(label(f"y={y}") + "".join(glyphs))
    return lines


def render_text_tiles_v4(value: object) -> list[str]:
    """Render the ``TEXT_TILES`` index of ``BIY-ROWS/4``.

    One line per in-frame text tile as ``(x,y) grammar:word`` plus the same
    override suffixes ROWS uses, sorted by y then x, in cell order within a
    cell.  Units outside the frame are listed only under
    ``OUTSIDE_FRAME_UNITS``: they are not on any map cell and cannot take
    part in a sentence.
    """

    observation = normalize_solver_observation_v3(value)
    lines = [
        "TEXT_TILES ((x,y) grammar:word, one line per text tile inside the "
        "frame, sorted by y then x; overrides as in ITEM)",
    ]
    entries: list[tuple[int, int, int, str]] = []
    for row in observation["rows"]:
        y = row["y"]
        for run in row["runs"]:
            start = run["x_start"]
            end = run.get("x_end", start)
            for x in range(start, end + 1):
                for order, item in enumerate(run["cell"]):
                    if item["kind"] != "text":
                        continue
                    token = _render_item(item)
                    assert token.startswith("t:")
                    entries.append((y, x, order, f"({x},{y}) {token[2:]}"))
    entries.sort()
    if not entries:
        lines.append("none")
    else:
        lines.extend(entry[3] for entry in entries)
    return lines


def render_rule_v4(rule: Mapping[str, Any]) -> str:
    """Render one parsed rule in game word order.

    Conditions without arguments are prefix words and precede the subject
    (``lonely baba is you``); conditions with arguments are infix words and
    follow the subject (``baba on ice is you``, ``baba near wall and rock is
    you``).  A negated condition keeps its stored name (``fire not on skull
    is defeat``); several conditions of one kind are joined by ``and`` as the
    engine grammar reads them.  Tags and ``*N`` render as in /3.
    """

    prefixes: list[str] = []
    infixes: list[str] = []
    for condition in rule["conditions"]:
        name = condition["name"]
        arguments = condition["arguments"]
        if arguments:
            infixes.append(f"{name} {' and '.join(arguments)}")
        else:
            prefixes.append(name)
    words: list[str] = []
    if prefixes:
        words.append(" and ".join(prefixes))
    words.append(rule["subject"])
    if infixes:
        words.append(" and ".join(infixes))
    words.append(rule["verb"])
    words.append(rule["object"])
    rendered = " ".join(words)
    if rule["tags"]:
        rendered += " TAGS " + json.dumps(
            rule["tags"],
            ensure_ascii=False,
            separators=(",", ":"),
        )
    if rule["count"] != 1:
        rendered += f" *{rule['count']}"
    return rendered


def render_solver_observation_v4(value: object) -> str:
    """Render deterministic ``BIY-ROWS/4`` text for the model."""

    observation = normalize_solver_observation_v3(value)
    grid = observation["grid"]
    playable = grid["playable"]
    width = grid["frame_width"]
    height = grid["frame_height"]
    lines = [
        SOLVER_TEXT_RENDERER_VERSION_V4.upper(),
        f"GRID frame={width}x{height}; (x,y) are zero-based from top-left; "
        "x goes right, y goes down. A row entry `y=9: x=8 ...` is the cell "
        "(x=8, y=9); write and reason about cells as (x,y).",
        f"PLAYABLE x={playable['x_min']}..{playable['x_max']}, "
        f"y={playable['y_min']}..{playable['y_max']} inclusive; the outer "
        "frame coordinates are an impassable edge and cannot be entered or "
        f"receive a pushed object. Rows y={playable['y_min']} and "
        f"y={playable['y_max']} and columns x={playable['x_min']} and "
        f"x={playable['x_max']} are ordinary playable cells.",
        "UNLISTED cells inside PLAYABLE are empty; the MAP below shows every "
        "cell explicitly.",
        "ITEM o:name=object; t:grammar:word=text. Defaults: facing [D], "
        "ground, visible, count 1. Overrides: [R]/[U]/[L], ~float, "
        "!hidden, *N. Facing is shown for every unit for completeness; it "
        "matters only for the direction of MOVE and SHIFT and for FACING "
        "conditions, never for sentence reading, pushing or blocking.",
        "CELL {a + b}=overlap; x=a..b repeats the whole cell at every "
        "inclusive x",
    ]
    lines.extend(render_map_v4(observation))
    lines.append("ROWS")
    if not observation["rows"]:
        lines.append("none")
    else:
        for row in observation["rows"]:
            rendered_runs = []
            for run in row["runs"]:
                start = run["x_start"]
                end = run.get("x_end", start)
                coordinate = f"x={start}" if start == end else f"x={start}..{end}"
                rendered_runs.append(f"{coordinate} {_render_cell(run['cell'])}")
            lines.append(f"y={row['y']}: " + " | ".join(rendered_runs))

    if observation["outside_frame_units"]:
        lines.append("OUTSIDE_FRAME_UNITS")
        for entry in observation["outside_frame_units"]:
            lines.append(
                f"x={entry['x']} y={entry['y']}: {_render_cell(entry['cell'])}"
            )

    lines.extend(render_text_tiles_v4(observation))

    lines.append(
        "INITIAL_LEVEL_RULES (one parsed rule per line in game word order; "
        "with X, Y, Z standing for any nouns, conditions read as `lonely X "
        "is you`, `X on Y is you`, `X near Y and Z is you`, `X not on Y is "
        "defeat`; a negated predicate reads `X is not push`)"
    )
    if not observation["initial_level_rules"]:
        lines.append("none")
    else:
        lines.extend(
            render_rule_v4(rule) for rule in observation["initial_level_rules"]
        )
    return "\n".join(lines)


__all__ = [
    "SOLVER_OBSERVATION_SCHEMA_V3",
    "SOLVER_TEXT_RENDERER_VERSION_V4",
    "SolverObservationV3Error",
    "normalize_solver_observation_v3",
    "render_map_v4",
    "render_rule_v4",
    "render_solver_observation_v4",
    "render_text_tiles_v4",
    "solver_observation_v3_from_v2",
]
