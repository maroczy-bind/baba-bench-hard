"""Tests for action parsing (biy-action-parser/1 and hardened biy-action-parser/2)."""

from __future__ import annotations

import pytest

from biy_hard50.protocol import (
    ACTION_PARSER_VERSION_1,
    ACTION_PARSER_VERSION_2,
    Action,
    InvalidActionSequence,
    action_parser_for,
    canonical_actions,
    parse_actions,
    parse_actions_v2,
)


def test_primitive_action_aliases_and_wait() -> None:
    # W is explicitly preserved as an alias for WAIT and canonicalizes to "WAIT".
    parsed = parse_actions(["U", " D", "l", "right", "W", "WAIT", ".", "stay", "↑", "↓", "←", "→"])
    assert canonical_actions(parsed) == [
        "U", "D", "L", "R", "WAIT", "WAIT", "WAIT", "WAIT", "U", "D", "L", "R"
    ]
    assert parse_actions_v2('{"actions": ["U", " D", "W"]}') == (
        Action.UP,
        Action.DOWN,
        Action.WAIT,
    )


def test_v2_rejects_empty_fences_and_delimiter_garbage() -> None:
    """Fix 1a: empty fences and bare punctuation must raise InvalidActionSequence, never abstain."""
    for garbage in (
        "```json\n```",
        "```\n   \n```",
        "()",
        "(",
        ")",
        '""',
        "moves: ()",
    ):
        with pytest.raises(InvalidActionSequence):
            parse_actions_v2(garbage, allow_empty=True)


def test_v2_explicit_empty_json_abstention_allowed_when_requested() -> None:
    assert parse_actions_v2('{"actions": []}', allow_empty=True) == ()
    assert parse_actions_v2('{"actions": ""}', allow_empty=True) == ()
    assert parse_actions_v2("[]", allow_empty=True) == ()
    for empty_json in ('{"actions": []}', '{"actions": ""}', "[]"):
        with pytest.raises(InvalidActionSequence):
            parse_actions_v2(empty_json, allow_empty=False)


def test_v2_nested_json_masking() -> None:
    """Fix 1b: nested {'actions': ...} inside an outer structured JSON block cannot shadow the outer dict."""
    text = (
        "Final answer:\n"
        "```json\n"
        '{"actions": ["U", "R"], "debug": {"actions": ["D", "L"]}}\n'
        "```\n"
    )
    assert parse_actions_v2(text) == (Action.UP, Action.RIGHT)


def test_v2_tier1_json_beats_trailing_prose_fence() -> None:
    """Fix 2a: structured JSON (Tier 1) takes precedence over a later plain-text code fence (Tier 2)."""
    text = (
        "Here is the verified solution:\n"
        "```json\n"
        '{"actions": ["U", "U", "R"]}\n'
        "```\n"
        "Summary of the key detour:\n"
        "```\n"
        "L\n"
        "```\n"
    )
    assert parse_actions_v2(text) == (Action.UP, Action.UP, Action.RIGHT)


def test_v2_tolerates_trailing_invalid_placeholder_json_in_prose() -> None:
    """Preserved behavior 2b: valid JSON answer followed by a schema placeholder in prose."""
    text = (
        '{"actions": ["R", "D", "L"]}\n\n'
        'Note: formatted according to {"actions": ["<move>"]}.'
    )
    assert parse_actions_v2(text) == (Action.RIGHT, Action.DOWN, Action.LEFT)


def test_v2_language_info_tag_not_parsed_as_action() -> None:
    """Fix 3: an empty fence with language tag 'r' must never parse 'r' as RIGHT."""
    with pytest.raises(InvalidActionSequence):
        parse_actions_v2("```r\n```", allow_empty=True)
    # Single-line fenced JSON still works.
    assert parse_actions_v2('```json {"actions": ["L", "U"]}```') == (
        Action.LEFT,
        Action.UP,
    )
    assert parse_actions_v2('```["U", "D"]```') == (Action.UP, Action.DOWN)


def test_v2_final_over_limit_or_empty_does_not_resurrect_earlier_draft() -> None:
    """Fix 4: candidate selection ignores max_actions/allow_empty; limits apply once to the final answer."""
    over_limit = (
        'Draft 1: {"actions": ["U", "R"]}\n'
        'Final: {"actions": ["U", "D", "L", "R", "U"]}'
    )
    with pytest.raises(InvalidActionSequence):
        parse_actions_v2(over_limit, max_actions=3)

    abstain_after_draft = (
        'Draft 1: {"actions": ["U", "R"]}\n'
        'I cannot verify a win, so I abstain: {"actions": []}'
    )
    assert parse_actions_v2(abstain_after_draft, allow_empty=True) == ()
    with pytest.raises(InvalidActionSequence):
        parse_actions_v2(abstain_after_draft, allow_empty=False)


def test_v2_plain_text_fence_fallback_and_version_dispatch() -> None:
    text = "Reasoning...\n```\nU, R, WAIT, D\n```\n"
    assert parse_actions_v2(text) == (Action.UP, Action.RIGHT, Action.WAIT, Action.DOWN)
    assert action_parser_for(ACTION_PARSER_VERSION_1) is parse_actions
    assert action_parser_for(ACTION_PARSER_VERSION_2) is parse_actions_v2
    with pytest.raises(ValueError):
        action_parser_for("biy-action-parser/99")
