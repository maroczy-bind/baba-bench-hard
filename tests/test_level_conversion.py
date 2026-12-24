"""Unit tests for direct level_to_convert detection and late-win handling."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from biy_hard50.native import BridgeEvent, NativeGame, _level_transformation
from biy_hard50.protocol import BridgeResponse, StopReason


def _make_state(level: str, *, world: str = "baba", won: bool = False) -> dict[str, Any]:
    return {
        "world": world,
        "level": level,
        "in_level": True,
        "won": won,
        "hash": f"h-{level}-{int(won)}",
    }


def _make_exit_turn(
    *,
    prev_level: str = "291level",
    objects: list[str] | None = None,
    conv_level: str | None = None,
    won: bool = False,
    exit_level: str = "",
) -> dict[str, Any]:
    turn: dict[str, Any] = {
        "event_type": "turn",
        "world": "baba",
        "level": exit_level,
        "won": won,
        "state": _make_state(exit_level, won=won),
        "exit_status": {
            "transition_going": 1,
            "ignore": 1,
            "restart_going": 0,
        },
    }
    if objects is not None:
        turn["level_conversion"] = {
            "level": conv_level if conv_level is not None else prev_level,
            "objects": objects,
        }
    return turn


def test_level_transformation_direct_lua_signal_single_and_multi() -> None:
    prev = {"state": _make_state("291level")}

    # Single conversion target (LEVEL IS BABA / LEVEL WRITE BABA / LEVEL BECOME BABA)
    turn = _make_exit_turn(prev_level="291level", objects=["baba"])
    assert _level_transformation(prev, turn) == ("baba", ("baba",))

    # Multiple conversion targets return lexicographically smallest primary + full tuple
    turn_multi = _make_exit_turn(prev_level="291level", objects=["rock", "flag"])
    assert _level_transformation(prev, turn_multi) == ("flag", ("rock", "flag"))


def test_level_transformation_rejects_stale_missing_or_won() -> None:
    prev = {"state": _make_state("291level")}

    # Missing level_conversion (non-conversion exit) -> None
    assert _level_transformation(prev, _make_exit_turn(objects=None)) is None

    # Stale level_conversion from an earlier level -> None
    assert (
        _level_transformation(
            prev, _make_exit_turn(prev_level="291level", conv_level="292level", objects=["flag"])
        )
        is None
    )

    # Empty objects list -> None
    assert _level_transformation(prev, _make_exit_turn(objects=[])) is None

    # Already won -> None (win takes precedence over conversion)
    assert _level_transformation(prev, _make_exit_turn(objects=["baba"], won=True)) is None

    # Normal turn still inside the level -> None
    assert _level_transformation(prev, _make_exit_turn(objects=["baba"], exit_level="291level")) is None


class _FakeTransport:
    """Minimal in-memory BridgeTransport for testing NativeGame.run_plan."""

    def __init__(
        self,
        *,
        step_responses: list[dict[str, Any]],
        uncorrelated_wins: list[BridgeEvent] | None = None,
    ) -> None:
        self._step_responses = list(step_responses)
        self._uncorrelated_wins = list(uncorrelated_wins or [])
        self._unclaimed_events: list[BridgeEvent] = []
        self._req = 0

    def wait_ready(self, timeout: float) -> Mapping[str, Any]:
        return {"game_version": "481d"}

    def request(self, command: str, args: Mapping[str, Any] | None = None, *, timeout: float) -> BridgeResponse:
        self._req += 1
        cmd = command.upper()
        if cmd == "OBSERVE":
            return BridgeResponse(
                request_id=self._req,
                ok=True,
                result={
                    "event_type": "state",
                    "world": "baba",
                    "level": "291level",
                    "won": False,
                    "state": _make_state("291level"),
                },
            )
        if cmd in {"STEP", "U", "D", "L", "R", "WAIT"}:
            payload = self._step_responses.pop(0)
            return BridgeResponse(request_id=self._req, ok=True, result=payload)
        raise AssertionError(f"Unexpected command {command!r}")

    def wait_event(
        self,
        event_type: str,
        *,
        timeout: float,
        uncorrelated_only: bool = False,
    ) -> BridgeEvent:
        if event_type == "level_win" and self._uncorrelated_wins:
            return self._uncorrelated_wins.pop(0)
        from biy_hard50.protocol import BridgeTimeoutError

        raise BridgeTimeoutError("no event")

    def close(self) -> None:
        pass


def test_run_plan_records_level_transformed_from_lua(tmp_path: Path) -> None:
    transport = _FakeTransport(
        step_responses=[
            _make_exit_turn(prev_level="291level", objects=["baba"]),
        ]
    )
    game = NativeGame(None, transport=transport)
    trace = game.execute(["U", "R"])
    assert trace.won is False
    assert trace.stop_reason is StopReason.LEVEL_TRANSFORMED
    assert len(trace.executed_actions) == 1
    assert trace.metadata["level_transformation"] == {
        "action_index": 0,
        "level": "291level",
        "object": "baba",
        "objects": ["baba"],
    }


def test_run_plan_final_action_uncorrelated_win_and_win_precedence(tmp_path: Path) -> None:
    win_event = BridgeEvent(
        session="s1",
        event_seq=99,
        frame=100,
        game_version="481d",
        event_type="level_win",
        request_seq=None,
        request_id=None,
        world="baba",
        level="291level",
        payload={"state": _make_state("291level", won=True)},
        raw={},
    )
    # Final action produces non-win turn, but uncorrelated level_win was spooled.
    normal_turn = {
        "event_type": "turn",
        "world": "baba",
        "level": "291level",
        "won": False,
        "state": _make_state("291level", won=False),
    }
    transport = _FakeTransport(
        step_responses=[normal_turn],
        uncorrelated_wins=[win_event],
    )
    game = NativeGame(None, transport=transport)
    trace = game.execute(["R"])
    assert trace.won is True
    assert trace.stop_reason is StopReason.WIN
    assert trace.steps[-1].won is True
