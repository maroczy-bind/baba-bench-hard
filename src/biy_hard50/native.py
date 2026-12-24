"""Controller for the pinned native Baba Is You executable.

The embedded Lua runtime cannot open ordinary files and the game's documented
INI reader caches a path after first access.  IPC therefore uses immutable,
sequence-numbered command and event files beneath the extracted game root.
The commercial executable remains the semantic authority; Python only
orchestrates requests, captures traces, and renders the X11 framebuffer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import json
import math
import os
from importlib import resources
from pathlib import Path
import warnings
import select
import shutil
import signal
import subprocess
import sys
import time
from typing import Any, Callable, Protocol
import uuid

from . import config
from .protocol import (
    Action,
    BridgeNotReadyError,
    BridgeRemoteError,
    BridgeRequest,
    BridgeResponse,
    BridgeTimeoutError,
    InvalidMessageError,
    RunTrace,
    StopReason,
    TraceStep,
    parse_actions,
)
from .observations import semantic_state_hash
from .x11_client import (
    X11ClientError,
    X11ClientWindow,
    normalize_x11_process_window,
    parse_xvfb_screen_size,
)


BRIDGE_PROTOCOL = "biy-native-bridge/1"
X11_KEY_MODULE = "biy_hard50.x11_key"
# How long to drain the event spool for an uncorrelated ``level_win`` after
# the bridge refused a step with ``not_in_level``.
LATE_WIN_GRACE_SECONDS = 0.05
DEFAULT_BRIDGE_DIRECTORY = "biy_bench_runtime"
DIRECT_LOAD_INTRO_POLICY = "first-launch-intro-neutralization/1"
DIRECT_LOAD_INTRO_CLASS = "Data_ending"


def _child_environment() -> dict[str, str]:
    """Let a child interpreter import this package, also when it runs from scripts/ without being installed."""
    package_parent = str(Path(__file__).resolve().parents[1])
    existing = os.environ.get("PYTHONPATH")
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(p for p in (package_parent, existing) if p),
    }


class NativeError(RuntimeError):
    """Base class for native harness failures."""


class NativeLaunchError(NativeError):
    """The virtual display or commercial game could not be started."""


class NativeProcessExitedError(NativeError):
    """The game exited while the bridge was expected to be available."""


# Bridge error codes a submitted plan can legitimately provoke.  Stepping
# after the plan itself ended the level (a non-win level exit such as the
# engine's ``toocomplex`` unit-limit abort) is a property of the response,
# not of the evaluator; every other refusal is a harness or engine fault.
MODEL_CAUSED_BRIDGE_ERROR_CODES = frozenset({"not_in_level"})


@dataclass(frozen=True, slots=True)
class BridgeEvent:
    """Validated event emitted by the game-side Lua bridge."""

    session: str
    event_seq: int
    frame: int
    game_version: str
    event_type: str
    request_seq: int | None
    request_id: str | None
    world: str
    level: str
    payload: Mapping[str, Any]
    raw: Mapping[str, Any] = field(repr=False)

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any], *, expected_session: str
    ) -> BridgeEvent:
        if not isinstance(value, Mapping):
            raise InvalidMessageError("bridge event must be a JSON object")
        if value.get("protocol") != BRIDGE_PROTOCOL:
            raise InvalidMessageError(
                f"unsupported native bridge protocol {value.get('protocol')!r}"
            )
        session = value.get("session")
        if session != expected_session:
            raise InvalidMessageError(
                f"bridge event session {session!r} does not match "
                f"{expected_session!r}"
            )
        event_seq = value.get("event_seq")
        frame = value.get("frame")
        if isinstance(event_seq, bool) or not isinstance(event_seq, int) or event_seq < 1:
            raise InvalidMessageError("bridge event_seq must be a positive integer")
        if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
            raise InvalidMessageError("bridge frame must be a non-negative integer")
        event_type = value.get("type")
        if not isinstance(event_type, str) or not event_type:
            raise InvalidMessageError("bridge event type must be a non-empty string")

        request = value.get("request")
        request_seq: int | None = None
        request_id: str | None = None
        if request is not None:
            if not isinstance(request, Mapping):
                raise InvalidMessageError("bridge event request must be an object or null")
            raw_seq = request.get("seq")
            if isinstance(raw_seq, bool) or not isinstance(raw_seq, int) or raw_seq < 1:
                raise InvalidMessageError(
                    "bridge event request.seq must be a positive integer"
                )
            raw_id = request.get("id")
            if raw_id is None or str(raw_id) == "":
                raise InvalidMessageError("bridge event request.id must be nonempty")
            request_seq = raw_seq
            request_id = str(raw_id)

        payload = value.get("payload", {})
        if not isinstance(payload, Mapping):
            raise InvalidMessageError("bridge event payload must be an object")
        return cls(
            session=session,
            event_seq=event_seq,
            frame=frame,
            game_version=str(value.get("game_version", "")),
            event_type=event_type,
            request_seq=request_seq,
            request_id=request_id,
            world=str(value.get("world", "")),
            level=str(value.get("level", "")),
            payload=payload,
            raw=dict(value),
        )

    def summary(self) -> dict[str, Any]:
        payload = dict(self.payload)
        state = payload.pop("state", None)
        result: dict[str, Any] = {
            "event_seq": self.event_seq,
            "frame": self.frame,
            "type": self.event_type,
            "world": self.world,
            "level": self.level,
            "payload": payload,
        }
        if isinstance(state, Mapping):
            result["state_hash"] = semantic_state_hash(state)
        return result


class BridgeTransport(Protocol):
    """Transport interface used by :class:`NativeGame` and test doubles."""

    def prepare(self) -> None: ...

    def wait_ready(self, timeout: float) -> Mapping[str, Any]: ...

    def request(
        self,
        command: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float,
    ) -> BridgeResponse: ...

    def close(self) -> None: ...


def _read_ini_fields(path: Path, section: str) -> dict[str, str] | None:
    """Read a tiny INI file without interpolation or duplicate-key surprises."""

    try:
        text = path.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeError):
        return None
    current: str | None = None
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            continue
        if current == section and "=" in raw_line:
            key, value = raw_line.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def _validate_ini_scalar(name: str, value: Any) -> str:
    rendered = str(value)
    if any(character in rendered for character in "\r\n\x00"):
        raise ValueError(f"{name} cannot contain newline or NUL characters")
    return rendered


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class IniEventTransport:
    """Immutable command/event spool compatible with ``biy_bench.lua``."""

    _TERMINAL_EVENTS: Mapping[str, frozenset[str]] = {
        "ping": frozenset({"pong"}),
        "observe": frozenset({"observation"}),
        "load": frozenset({"level_ready"}),
        "reset": frozenset({"level_ready"}),
        "step": frozenset({"turn"}),
        "U": frozenset({"turn"}),
        "D": frozenset({"turn"}),
        "L": frozenset({"turn"}),
        "R": frozenset({"turn"}),
        "WAIT": frozenset({"turn"}),
        "select": frozenset({"level_ready"}),
        "SELECT": frozenset({"level_ready"}),
        "prepare_visual_capture": frozenset({"visual_capture_ready"}),
        "PREPARE_VISUAL_CAPTURE": frozenset({"visual_capture_ready"}),
        "finish_visual_capture": frozenset({"visual_capture_finished"}),
        "FINISH_VISUAL_CAPTURE": frozenset({"visual_capture_finished"}),
    }

    def __init__(
        self,
        root: str | Path,
        *,
        session_id: str | None = None,
        poll_interval: float = 0.005,
        terminal_grace: float = 0.04,
        liveness_check: Callable[[], None] | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.commands_dir = self.root / "commands"
        self.events_dir = self.root / "events"
        self.heartbeat_path = self.root / "heartbeat.ini"
        self.session_id = session_id or f"session-{uuid.uuid4().hex}"
        self.poll_interval = poll_interval
        self.terminal_grace = terminal_grace
        self._liveness_check = liveness_check
        self._request_sequence = 0
        self._event_sequence = 0
        self._ready_event: BridgeEvent | None = None
        self._unclaimed_events: list[BridgeEvent] = []
        self._closed = False

    def prepare(self) -> None:
        if self.poll_interval <= 0:
            raise ValueError("poll_interval must be positive")
        if self.terminal_grace < 0:
            raise ValueError("terminal_grace must be non-negative")
        self.commands_dir.mkdir(parents=True, exist_ok=True)
        self.events_dir.mkdir(parents=True, exist_ok=True)
        for path in self.commands_dir.glob("command-*.ini"):
            path.unlink()
        for path in self.events_dir.glob("event-*.ini"):
            path.unlink()
        self.heartbeat_path.unlink(missing_ok=True)
        self._request_sequence = 0
        self._event_sequence = 0
        self._ready_event = None
        self._unclaimed_events.clear()
        self._closed = False

    @property
    def command_file_prefix(self) -> Path:
        return self.commands_dir / "command-"

    @property
    def event_file_prefix(self) -> Path:
        return self.events_dir / "event-"

    def _event_path(self, sequence: int) -> Path:
        return self.events_dir / f"event-{sequence:09d}.ini"

    def _command_path(self, sequence: int) -> Path:
        return self.commands_dir / f"command-{sequence:09d}.ini"

    def _read_event(self, sequence: int) -> BridgeEvent | None:
        path = self._event_path(sequence)
        fields = _read_ini_fields(path, "event")
        if not fields:
            return None
        raw_json = fields.get("json")
        raw_complete = fields.get("complete")
        if raw_json is None or raw_complete is None:
            return None
        try:
            complete = int(raw_complete)
        except ValueError:
            return None
        if complete != sequence:
            return None
        try:
            decoded = json.loads(raw_json)
        except json.JSONDecodeError:
            # ``complete`` is written last, but a conservative retry is safer
            # than declaring a protocol failure while native storage flushes.
            return None
        event = BridgeEvent.from_dict(decoded, expected_session=self.session_id)
        if event.event_seq != sequence:
            raise InvalidMessageError(
                f"event filename sequence {sequence} does not match "
                f"payload sequence {event.event_seq}"
            )
        return event

    def _next_event(self, deadline: float) -> BridgeEvent:
        expected = self._event_sequence + 1
        while True:
            if self._closed:
                raise BridgeTimeoutError("bridge transport is closed")
            event = self._read_event(expected)
            if event is not None:
                self._event_sequence = expected
                return event
            if self._liveness_check is not None:
                self._liveness_check()
            now = time.monotonic()
            if now >= deadline:
                heartbeat = _read_ini_fields(self.heartbeat_path, "heartbeat") or {}
                diagnostic = heartbeat.get("json", "unavailable")
                raise BridgeTimeoutError(
                    f"timed out waiting for native event {expected}; "
                    f"heartbeat={diagnostic}"
                )
            time.sleep(min(self.poll_interval, deadline - now))

    def wait_ready(self, timeout: float) -> Mapping[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            try:
                event = self._next_event(deadline)
            except BridgeTimeoutError as exc:
                raise BridgeNotReadyError(str(exc)) from exc
            if event.event_type == "ready":
                self._ready_event = event
                return event.raw
            if event.event_type == "error":
                raise BridgeNotReadyError(
                    f"native bridge failed before ready: {event.payload}"
                )
            self._unclaimed_events.append(event)

    def wait_event(
        self,
        event_type: str,
        *,
        timeout: float,
        uncorrelated_only: bool = False,
    ) -> BridgeEvent:
        """Wait for an asynchronous event, including one seen during a request."""

        for index, event in enumerate(self._unclaimed_events):
            if event.event_type == event_type and (
                not uncorrelated_only or event.request_seq is None
            ):
                return self._unclaimed_events.pop(index)
        deadline = time.monotonic() + timeout
        while True:
            event = self._next_event(deadline)
            if event.event_type == event_type and (
                not uncorrelated_only or event.request_seq is None
            ):
                return event
            self._unclaimed_events.append(event)

    def _write_request(
        self,
        request: BridgeRequest,
    ) -> None:
        allowed_keys = (
            "action",
            "world",
            "level",
            "number",
            "level_type",
            "visual_capture",
        )
        lines = [
            "[request]",
            f"session={_validate_ini_scalar('session', self.session_id)}",
            f"seq={request.request_id}",
            f"id={request.request_id}",
            f"command={_validate_ini_scalar('command', request.command)}",
        ]
        for key in allowed_keys:
            if key in request.args and request.args[key] is not None:
                lines.append(f"{key}={_validate_ini_scalar(key, request.args[key])}")
        _atomic_write(self._command_path(request.request_id), "\n".join(lines) + "\n")

    @staticmethod
    def _correlates(event: BridgeEvent, request: BridgeRequest) -> bool:
        return (
            event.request_seq == request.request_id
            and event.request_id == str(request.request_id)
        )

    @staticmethod
    def _result(
        terminal: BridgeEvent,
        events: Sequence[BridgeEvent],
        *,
        won: bool,
    ) -> dict[str, Any]:
        result = dict(terminal.payload)
        # If level_win was emitted after turn, its state is the actual terminal
        # state.  Preserve it once at the top level; compact event summaries
        # retain hashes rather than duplicating every full unit list.
        if won:
            for event in reversed(events):
                state = event.payload.get("state")
                if event.event_type == "level_win" and isinstance(state, Mapping):
                    result["state"] = state
                    break
        result.update(
            {
                "event_type": terminal.event_type,
                "event_seq": terminal.event_seq,
                "frame": terminal.frame,
                "game_version": terminal.game_version,
                "world": terminal.world,
                "level": terminal.level,
                "won": won,
                "bridge_events": [event.summary() for event in events],
            }
        )
        return result

    def request(
        self,
        command: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float,
    ) -> BridgeResponse:
        if self._ready_event is None:
            raise BridgeNotReadyError("wait_ready() must complete before requests")
        normalized_command = command.strip()
        terminal_types = self._TERMINAL_EVENTS.get(normalized_command)
        if terminal_types is None:
            terminal_types = self._TERMINAL_EVENTS.get(normalized_command.upper())
        if terminal_types is None:
            raise ValueError(f"unsupported bridge command: {command!r}")

        self._request_sequence += 1
        request = BridgeRequest(
            self._request_sequence,
            normalized_command,
            dict(args or {}),
        )
        self._write_request(request)

        deadline = time.monotonic() + timeout
        correlated: list[BridgeEvent] = []
        terminal: BridgeEvent | None = None
        won = False
        while terminal is None:
            event = self._next_event(deadline)
            if not self._correlates(event, request):
                self._unclaimed_events.append(event)
                continue
            correlated.append(event)
            if event.event_type == "level_win":
                won = True
            if event.event_type == "error":
                return BridgeResponse(
                    request_id=request.request_id,
                    ok=False,
                    error_code=str(event.payload.get("code", "native_error")),
                    error_message=str(
                        event.payload.get("message", "native bridge reported an error")
                    ),
                    error_details=event.payload.get("details"),
                )
            if event.event_type in terminal_types:
                terminal = event

        # A native level_win hook may run immediately before or after the turn
        # hook.  Event files preserve both, but seeing a completed turn file
        # does not prove that Lua has finished emitting this frame's events.
        if normalized_command.upper() in {"STEP", "U", "D", "L", "R", "WAIT"}:
            grace_deadline = min(deadline, time.monotonic() + self.terminal_grace)
            while time.monotonic() < grace_deadline:
                try:
                    event = self._next_event(grace_deadline)
                except BridgeTimeoutError:
                    break
                if self._correlates(event, request):
                    correlated.append(event)
                    if event.event_type == "level_win":
                        won = True
                    if event.event_type == "error":
                        return BridgeResponse(
                            request_id=request.request_id,
                            ok=False,
                            error_code=str(
                                event.payload.get("code", "native_error")
                            ),
                            error_message=str(
                                event.payload.get(
                                    "message", "native bridge reported an error"
                                )
                            ),
                            error_details=event.payload.get("details"),
                        )
                else:
                    self._unclaimed_events.append(event)

        return BridgeResponse(
            request_id=request.request_id,
            ok=True,
            result=self._result(terminal, correlated, won=won),
        )

    def close(self) -> None:
        self._closed = True

    def set_liveness_check(
        self,
        check: Callable[[], None] | None,
    ) -> None:
        """Install a controller callback checked while waiting for native I/O."""

        self._liveness_check = check


def default_bridge_text() -> str:
    return resources.files("biy_hard50.game_mod").joinpath("biy_bench.lua").read_text(encoding="utf-8")


def clone_game_root(
    source_root: str | Path,
    destination_root: str | Path,
) -> Path:
    """Create an isolated per-run game tree without mutating the import cache.

    Files are hard-linked when source and destination share a filesystem and
    copied otherwise.  The controller installs the mod using atomic
    replacement, so the source inode is never modified through a hard link.
    Generated bridge state from an accidental prior cache launch is excluded.
    """

    source = Path(source_root).resolve()
    destination = Path(destination_root).resolve()
    if not (source / "Data" / "Worlds").is_dir():
        raise NativeLaunchError(f"source is not a native game root: {source}")
    if destination.exists():
        raise NativeLaunchError(f"isolated game destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    def link_or_copy(source_name: str, destination_name: str) -> str:
        try:
            os.link(source_name, destination_name)
            return destination_name
        except OSError:
            return shutil.copy2(source_name, destination_name)

    def ignore_generated(directory: str, names: list[str]) -> set[str]:
        if Path(directory).resolve() != source:
            return set()
        return {
            name
            for name in names
            if name in {DEFAULT_BRIDGE_DIRECTORY, "biy_bench_config.lua"}
        }

    try:
        shutil.copytree(
            source,
            destination,
            copy_function=link_or_copy,
            ignore=ignore_generated,
        )
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return destination


@dataclass(frozen=True, slots=True)
class NativeGameConfig:
    """Launch and timeout settings for one isolated native process."""

    game_root: Path
    runtime_dir: Path | None = None
    bridge_directory: str = DEFAULT_BRIDGE_DIRECTORY
    bridge_source: Path | None = None
    use_xvfb: bool = True
    startup_timeout: float = 30.0
    command_timeout: float = 15.0
    action_limit: int = 1000
    expected_game_version: str | None = "481d"
    strict_game_version: bool = False
    screen: str = "1280x720x24"
    bootstrap_spaces: int = 4
    bootstrap_interval: float = 3.0
    settle_frames_after_step: int = config.SETTLE_FRAMES_AFTER_STEP
    poll_every_frames: int = config.POLL_EVERY_FRAMES
    render_settle_seconds: float = 0.05
    # Resizing the game window through libX11 is only needed before a
    # framebuffer capture; ``render`` re-asserts it anyway.  Symbolic replays
    # skip it (no ctypes/libX11 failure surface, ~150 ms per process).
    normalize_x11_client_on_start: bool = False
    extra_game_args: tuple[str, ...] = ()
    extra_environment: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "game_root", Path(self.game_root).resolve())
        if self.runtime_dir is not None:
            object.__setattr__(self, "runtime_dir", Path(self.runtime_dir).resolve())
        if self.bridge_source is not None:
            object.__setattr__(
                self, "bridge_source", Path(self.bridge_source).resolve()
            )
        if (
            isinstance(self.settle_frames_after_step, bool)
            or not isinstance(self.settle_frames_after_step, int)
            or self.settle_frames_after_step < 0
        ):
            raise ValueError(
                "settle_frames_after_step must be a non-negative integer"
            )
        if (
            isinstance(self.poll_every_frames, bool)
            or not isinstance(self.poll_every_frames, int)
            or self.poll_every_frames < 1
        ):
            raise ValueError("poll_every_frames must be a positive integer")
        if (
            self.startup_timeout <= 0
            or self.command_timeout <= 0
            or self.action_limit < 1
            or self.bootstrap_spaces < 0
            or self.bootstrap_interval < 0
            or self.render_settle_seconds < 0
        ):
            raise ValueError("native timeouts and action limits are invalid")
        if (
            not isinstance(self.expected_game_version, str)
            or not self.expected_game_version
        ):
            raise ValueError("expected_game_version must be nonempty")
        parse_xvfb_screen_size(self.screen)
        bridge_path = Path(self.bridge_directory)
        if (
            bridge_path.is_absolute()
            or ".." in bridge_path.parts
            or self.bridge_directory in {"", "."}
        ):
            raise ValueError("bridge_directory must be a safe game-root-relative path")


def _lua_quote(value: str) -> str:
    return (
        '"'
        + value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        + '"'
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _find_mapping(value: Any, key: str) -> Any:
    if not isinstance(value, Mapping):
        return None
    if key in value:
        return value[key]
    for nested_key in ("state", "payload", "observation", "result"):
        nested = value.get(nested_key)
        if isinstance(nested, Mapping):
            found = _find_mapping(nested, key)
            if found is not None:
                return found
    return None


def _validate_ready_intro_policy(ready: Mapping[str, Any]) -> None:
    payload = ready.get("payload")
    actual = (
        payload.get("direct_load_intro_neutralization")
        if isinstance(payload, Mapping)
        else None
    )
    if actual != DIRECT_LOAD_INTRO_POLICY:
        raise NativeLaunchError(
            "native bridge intro-neutralization policy mismatch: expected "
            f"{DIRECT_LOAD_INTRO_POLICY!r}, got {actual!r}"
        )


def _intro_integer(value: Any, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidMessageError(f"{context} must be an integer")
    return value


def _validated_intro_attestation(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise InvalidMessageError(
            "load_accepted intro_neutralization must be an object"
        )
    required = {
        "policy",
        "object_class",
        "object_fixed",
        "callback_observed",
        "previous_intro_phase",
        "previous_intro_timer",
        "previous_very_first_time",
        "intro_phase",
        "intro_timer",
        "very_first_time",
    }
    optional = {"system_list_match_count"}
    keys = set(value)
    missing = required - keys
    extra = keys - required - optional
    if missing or extra:
        raise InvalidMessageError(
            "load_accepted intro_neutralization fields differ: "
            f"missing={sorted(missing)!r}, extra={sorted(extra)!r}"
        )
    if value.get("policy") != DIRECT_LOAD_INTRO_POLICY:
        raise InvalidMessageError(
            "load_accepted intro-neutralization policy mismatch"
        )
    if value.get("object_class") != DIRECT_LOAD_INTRO_CLASS:
        raise InvalidMessageError(
            "load_accepted intro-neutralization object class mismatch"
        )
    object_fixed = value.get("object_fixed")
    if not isinstance(object_fixed, str) or not object_fixed:
        raise InvalidMessageError(
            "load_accepted intro-neutralization object_fixed must be nonempty"
        )
    if value.get("callback_observed") is not True:
        raise InvalidMessageError(
            "load_accepted intro-neutralization callback was not observed"
        )

    normalized: dict[str, Any] = {
        "policy": DIRECT_LOAD_INTRO_POLICY,
        "object_class": DIRECT_LOAD_INTRO_CLASS,
        "object_fixed": object_fixed,
        "callback_observed": True,
    }
    for key in (
        "previous_intro_phase",
        "previous_intro_timer",
        "previous_very_first_time",
        "intro_phase",
        "intro_timer",
        "very_first_time",
    ):
        normalized[key] = _intro_integer(
            value.get(key),
            f"load_accepted intro_neutralization.{key}",
        )
    if any(
        normalized[key] != 0
        for key in ("intro_phase", "intro_timer", "very_first_time")
    ):
        raise InvalidMessageError(
            "load_accepted intro-neutralization read-back is not zero"
        )
    if "system_list_match_count" in value:
        system_count = _intro_integer(
            value.get("system_list_match_count"),
            "load_accepted intro_neutralization.system_list_match_count",
        )
        if system_count not in {0, 1}:
            raise InvalidMessageError(
                "load_accepted intro-neutralization system-list count is invalid"
            )
        normalized["system_list_match_count"] = system_count
    return normalized


def _load_intro_attestation(result: Mapping[str, Any]) -> dict[str, Any]:
    events = result.get("bridge_events")
    if not isinstance(events, Sequence) or isinstance(events, (str, bytes)):
        raise InvalidMessageError(
            "native load result is missing correlated bridge events"
        )
    accepted = [
        event
        for event in events
        if isinstance(event, Mapping) and event.get("type") == "load_accepted"
    ]
    if len(accepted) != 1:
        raise InvalidMessageError(
            "native load result must contain exactly one correlated "
            f"load_accepted event, found {len(accepted)}"
        )
    payload = accepted[0].get("payload")
    if not isinstance(payload, Mapping):
        raise InvalidMessageError("load_accepted payload must be an object")
    return _validated_intro_attestation(payload.get("intro_neutralization"))


def _state_won(value: Mapping[str, Any]) -> bool:
    """True when the bridge's own state snapshot reports the level as won."""

    state = value.get("state")
    return isinstance(state, Mapping) and state.get("won") is True


def _level_transformation(
    previous: Mapping[str, Any], turn: Mapping[str, Any]
) -> tuple[str, tuple[str, ...]] | None:
    """Identify a level-to-object exit directly from Lua's ``level_to_convert``."""
    if turn.get("level") != "" or turn.get("event_type") != "turn":
        return None
    before, after = previous.get("state"), turn.get("state")
    status = turn.get("exit_status")
    conv = turn.get("level_conversion")
    if not (
        isinstance(before, Mapping)
        and isinstance(after, Mapping)
        and before.get("level")
        and after.get("level") == ""
        and turn.get("world")
        and before.get("world") == after.get("world") == turn.get("world")
        and before.get("in_level") is True
        and after.get("in_level") is True
        and after.get("won") is False
        and isinstance(status, Mapping)
        and status.get("transition_going") == 1
        and status.get("ignore") == 1
        and status.get("restart_going") == 0
        and isinstance(conv, Mapping)
        and conv.get("level") == before.get("level")
    ):
        return None
    raw_objects = conv.get("objects")
    if not isinstance(raw_objects, Sequence) or isinstance(raw_objects, (str, bytes)):
        return None
    objects = tuple(
        obj for obj in raw_objects if isinstance(obj, str) and obj
    )
    if not objects:
        return None
    return min(objects), objects


def _is_late_win(value: Any) -> bool:
    """True when only the Lua ``state.won`` flag reports a win.

    The transport sets the top-level ``won`` from a *correlated* ``level_win``
    event.  A win that lands in a later frame than ``turn_end`` is not
    correlated, but the bridge's ``won`` flag stays set until the next level
    starts, so the following observation still exposes it.
    """

    return (
        isinstance(value, Mapping)
        and value.get("won") is not True
        and _state_won(value)
    )


def _extract_win(value: Any) -> bool | None:
    if isinstance(value, Mapping):
        # The Lua snapshot's ``won`` flag is authoritative when set: a
        # correlated level_win and the flag agree in the common case, and the
        # flag alone is what remains of a win that missed correlation.
        if _state_won(value):
            return True
        for key in ("won", "is_win", "win"):
            candidate = value.get(key)
            if isinstance(candidate, bool):
                return candidate
        if value.get("type") == "level_win" or value.get("event_type") == "level_win":
            return True
        events = value.get("bridge_events")
        if isinstance(events, Sequence) and not isinstance(events, (str, bytes)):
            if any(
                isinstance(event, Mapping) and event.get("type") == "level_win"
                for event in events
            ):
                return True
        for key in ("state", "payload", "observation", "result"):
            nested = value.get(key)
            found = _extract_win(nested)
            if found is not None:
                return found
    return None


def _state_hash(value: Any) -> str | None:
    explicit = _find_mapping(value, "state_hash")
    if isinstance(explicit, str) and explicit:
        return explicit
    state = value.get("state") if isinstance(value, Mapping) else None
    if not isinstance(state, Mapping):
        return None
    return semantic_state_hash(state)


X11_SOCKET_DIR = Path("/tmp/.X11-unix")


def _read_displayfd(read_fd: int, deadline: float) -> tuple[str, bool]:
    """Read Xvfb's ``-displayfd`` report up to (and including) its newline.

    Returns ``(display_number_text, ready)``; ``ready`` is false on timeout.
    EOF before the newline (Xvfb died) returns whatever arrived, so the
    caller's liveness/socket checks decide.
    """

    raw = b""
    while b"\n" not in raw:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return raw.decode("ascii", errors="replace").strip(), False
        readable, _, _ = select.select(
            [read_fd], [], [], None if math.isinf(remaining) else remaining
        )
        if not readable:
            return raw.decode("ascii", errors="replace").strip(), False
        chunk = os.read(read_fd, 64)
        if not chunk:
            break
        raw += chunk
    return raw.decode("ascii", errors="replace").strip(), True

class NativeGame:
    """High-level reset/observe/step/execute/render API."""

    def __init__(
        self,
        config: NativeGameConfig | None,
        *,
        transport: BridgeTransport | None = None,
    ) -> None:
        if config is None and transport is None:
            raise ValueError("config or an injected transport is required")
        self.config = config
        if transport is None:
            assert config is not None
            bridge_root = config.game_root / config.bridge_directory
            transport = IniEventTransport(bridge_root)
        self.transport = transport
        self._game_process: subprocess.Popen[bytes] | None = None
        self._xvfb_process: subprocess.Popen[bytes] | None = None
        self._xvfb_displayfd: int | None = None
        self._display: str | None = None
        self._log_streams: list[Any] = []
        self._ready = config is None
        self._won = False
        self._intro_neutralization: dict[str, Any] | None = None
        self._render_index = 0
        self._x11_client_window: X11ClientWindow | None = None
        self._loaded_level: tuple[str, str] | None = None
        self._last_turn_frame: int | None = None
        self.last_player_found: int | None = None


    @property
    def runtime_dir(self) -> Path:
        if self.config is None:
            raise NativeError("an injected transport has no process runtime directory")
        return self.config.runtime_dir or (
            self.config.game_root / self.config.bridge_directory / "process"
        )

    def _install_bridge(self) -> None:
        assert self.config is not None
        target = self.config.game_root / "Data" / "Lua" / "biy_bench.lua"
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.tmp-{os.getpid()}")
        if self.config.bridge_source is not None:
            source = self.config.bridge_source
            if not source.is_file():
                raise NativeLaunchError(f"Lua bridge source is missing: {source}")
            shutil.copyfile(source, temporary)
        else:
            temporary.write_text(default_bridge_text(), encoding="utf-8")
        os.replace(temporary, target)

    def _write_bridge_config(self) -> None:
        assert self.config is not None
        if not isinstance(self.transport, IniEventTransport):
            return
        relative_root = Path(self.config.bridge_directory).as_posix()
        content = "\n".join(
            [
                "return {",
                f"  session_id = {_lua_quote(self.transport.session_id)},",
                "  command_file_prefix = "
                + _lua_quote(f"{relative_root}/commands/command-")
                + ",",
                "  event_file_prefix = "
                + _lua_quote(f"{relative_root}/events/event-")
                + ",",
                "  heartbeat_file = "
                + _lua_quote(f"{relative_root}/heartbeat.ini")
                + ",",
                "  poll_every_frames = "
                + str(self.config.poll_every_frames)
                + ",",
                "  heartbeat_every_frames = 60,",
                "  settle_frames_after_step = "
                + str(self.config.settle_frames_after_step)
                + ",",
                "}",
                "",
            ]
        )
        _atomic_write(self.config.game_root / "biy_bench_config.lua", content)

    def _open_log(self, name: str):
        path = self.runtime_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = path.open("wb")
        self._log_streams.append(stream)
        return stream

    def _launch_xvfb(self) -> str:
        assert self.config is not None
        executable = shutil.which("Xvfb")
        if executable is None:
            raise NativeLaunchError("Xvfb is required but was not found in PATH")
        stderr = self._open_log("xvfb.stderr.log")
        deadline = time.monotonic() + self.config.startup_timeout
        diagnostics: list[str] = []

        # Xvfb's ``-displayfd`` normally allocates atomically, but two Xvfb
        # processes starting in the same few milliseconds can both report the
        # same candidate before one loses the Unix-socket race.  The losing
        # process writes its display number and exits just afterwards.  Do not
        # hand that briefly reported, already-dead display to the game.
        #
        # The X server's NotifyParentProcess() writes the display number and
        # the trailing newline as two separate write() calls.  Reading once
        # and closing the pipe made a preempted Xvfb get EPIPE on the newline
        # write and die with "Cannot write display number to fd" (3.8 % of
        # launches under load).  Read until the newline arrives and keep the
        # read end open for Xvfb's lifetime.
        for attempt in range(1, 9):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            read_fd, write_fd = os.pipe()
            process: subprocess.Popen[bytes] | None = None
            try:
                process = subprocess.Popen(
                    [
                        executable,
                        "-displayfd",
                        str(write_fd),
                        "-screen",
                        "0",
                        self.config.screen,
                        "-nolisten",
                        "tcp",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr,
                    pass_fds=(write_fd,),
                    start_new_session=True,
                )
            finally:
                os.close(write_fd)

            raw_display, ready = _read_displayfd(read_fd, deadline)
            if not ready:
                os.close(read_fd)
                diagnostics.append(f"attempt {attempt}: displayfd timed out")
                self._kill_process(process)
                break

            # Give Xvfb enough time to lose a concurrent socket-allocation
            # race, if there is one, and require its Unix socket to exist.
            settle_deadline = min(deadline, time.monotonic() + 0.25)
            socket_path = (
                X11_SOCKET_DIR / f"X{raw_display}"
                if raw_display.isdigit()
                else None
            )
            while (
                process is not None
                and process.poll() is None
                and socket_path is not None
                and not socket_path.exists()
                and time.monotonic() < settle_deadline
            ):
                time.sleep(min(0.01, settle_deadline - time.monotonic()))
            if process is not None and process.poll() is None:
                time.sleep(max(0.0, min(0.05, deadline - time.monotonic())))

            if (
                process is not None
                and process.poll() is None
                and socket_path is not None
                and socket_path.exists()
            ):
                self._xvfb_process = process
                self._xvfb_displayfd = read_fd
                return f":{raw_display}"

            os.close(read_fd)
            return_code = None if process is None else process.poll()
            diagnostics.append(
                f"attempt {attempt}: reported {raw_display!r}, "
                f"exit={return_code!r}, socket_ready="
                f"{bool(socket_path and socket_path.exists())}"
            )
            self._kill_process(process)
            time.sleep(max(0.0, min(0.02, deadline - time.monotonic())))

        detail = "; ".join(diagnostics) if diagnostics else "startup timeout"
        raise NativeLaunchError(f"Xvfb failed to allocate a live display: {detail}")

    def _game_environment(self) -> dict[str, str]:
        assert self.config is not None
        runtime = self.runtime_dir
        home = runtime / "home"
        xdg_data = runtime / "xdg-data"
        xdg_config = runtime / "xdg-config"
        xdg_cache = runtime / "xdg-cache"
        xdg_runtime = runtime / "xdg-runtime"
        for directory in (home, xdg_data, xdg_config, xdg_cache, xdg_runtime):
            directory.mkdir(parents=True, exist_ok=True)
        xdg_runtime.chmod(0o700)
        environment = os.environ.copy()
        environment.update(
            {
                "HOME": str(home),
                "XDG_DATA_HOME": str(xdg_data),
                "XDG_CONFIG_HOME": str(xdg_config),
                "XDG_CACHE_HOME": str(xdg_cache),
                "XDG_RUNTIME_DIR": str(xdg_runtime),
                "SDL_AUDIODRIVER": "dummy",
                "LIBGL_ALWAYS_SOFTWARE": "1",
            }
        )
        if self._display:
            environment["DISPLAY"] = self._display
        environment.update(self.config.extra_environment)
        return environment

    def _bootstrap(self) -> None:
        assert self.config is not None
        if self.config.bootstrap_spaces == 0:
            return
        if self._display is None:
            raise NativeLaunchError(
                "title-screen bootstrap requires an Xvfb display"
            )
        # Give the newly created game window time to map and receive focus.
        time.sleep(min(1.0, self.config.bootstrap_interval))
        for _ in range(self.config.bootstrap_spaces):
            # The key tap runs in a child interpreter so a wedged X server
            # cannot hang the controller past the 5 s timeout; the helper is
            # addressed as a package module, so an installed wheel can boot.
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    X11_KEY_MODULE,
                    "--display",
                    self._display,
                    "--interval",
                    "0",
                    "space",
                ],
                env=_child_environment(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=5,
            )
            if completed.returncode != 0:
                raise NativeLaunchError(
                    "could not send title-screen Space key: "
                    + completed.stderr.decode("utf-8", errors="replace").strip()
                )
            # One Space is sufficient on a fresh Version-481d install in the
            # common case. Never send the configured maximum blindly: once
            # the game reaches 0level, another Space is a real WAIT action.
            settle_deadline = time.monotonic() + self.config.bootstrap_interval
            while time.monotonic() < settle_deadline:
                time.sleep(min(0.25, settle_deadline - time.monotonic()))
                status = self.ping()
                if status.get("in_level") is True:
                    # The fresh 0level tutorial can deliberately retain
                    # IGNORE=1 for its help overlay and may never emit the
                    # deferred natural level_ready.  Reaching an active level
                    # is sufficient bootstrap: every public task API first
                    # issues LOAD and waits for that request's correlated,
                    # authoritative level_ready snapshot.
                    return
        status = self.ping()
        if status.get("in_level") is not True:
            raise NativeLaunchError(
                "title-screen bootstrap did not reach an active level"
            )

    def start(self) -> Mapping[str, Any]:
        if self._ready:
            return {}
        assert self.config is not None
        root = self.config.game_root
        # The packaged run.sh only changes into this same directory and then
        # spawns Chowdren without ``exec``. Launching the binary directly
        # keeps Popen's PID identical to the X11 client's _NET_WM_PID, which
        # is required for fail-closed window ownership checks.
        executable = root / "bin64" / "Chowdren"
        if not executable.is_file():
            executable = root / "run.sh"
        if not executable.is_file():
            raise NativeLaunchError(f"commercial game executable is missing in {root}")

        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.transport.prepare()
        self._install_bridge()
        self._write_bridge_config()
        if self.config.use_xvfb:
            self._display = self._launch_xvfb()
        elif not os.environ.get("DISPLAY"):
            raise NativeLaunchError("DISPLAY is unset and Xvfb was disabled")
        else:
            self._display = os.environ["DISPLAY"]

        stdout = self._open_log("game.stdout.log")
        stderr = self._open_log("game.stderr.log")
        command = [str(executable), *self.config.extra_game_args]
        try:
            self._game_process = subprocess.Popen(
                command,
                cwd=root,
                env=self._game_environment(),
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                start_new_session=True,
            )
            if isinstance(self.transport, IniEventTransport):
                self.transport.set_liveness_check(self._check_game_process)
            ready = self.transport.wait_ready(self.config.startup_timeout)
            actual_version = _find_mapping(ready, "game_version")
            self.detected_game_version = (
                str(actual_version) if actual_version is not None else None
            )
            if (
                self.config.expected_game_version is not None
                and actual_version != self.config.expected_game_version
            ):
                msg = (
                    f"native game version mismatch: reference is "
                    f"{self.config.expected_game_version!r}, detected "
                    f"{actual_version!r} (other game versions are best-effort)"
                )
                if self.config.strict_game_version:
                    raise NativeLaunchError(msg)
                warnings.warn(msg, RuntimeWarning, stacklevel=2)
            _validate_ready_intro_policy(ready)
            self._ready = True
            self._bootstrap()
            if self.config.use_xvfb and self.config.normalize_x11_client_on_start:
                try:
                    self._normalize_owned_xvfb_client()
                except X11ClientError as error:
                    raise NativeLaunchError(
                        f"could not normalize native X11 client: {error}"
                    ) from error
            return ready
        except BaseException:
            # Also on Ctrl+C: the game runs in a session of its own and would stay behind.
            self.close()
            raise

    def _ensure_ready(self) -> None:
        if not self._ready:
            raise BridgeNotReadyError("native game has not been started")
        self._check_game_process()

    def _check_game_process(self) -> None:
        if self._game_process is not None:
            return_code = self._game_process.poll()
            if return_code is not None:
                raise NativeProcessExitedError(
                    f"native game exited unexpectedly with status {return_code}"
                )

    def _normalize_owned_xvfb_client(self) -> X11ClientWindow:
        """Expose the full framebuffer through the harness-owned X11 client."""

        assert self.config is not None
        if not self.config.use_xvfb:
            raise X11ClientError(
                "refusing to resize an X11 client on an externally owned display"
            )
        if self._display is None or self._game_process is None:
            raise X11ClientError("native X11 process identity is unavailable")
        width, height = parse_xvfb_screen_size(self.config.screen)
        expected_window_id = (
            None
            if self._x11_client_window is None
            else self._x11_client_window.window_id
        )
        client = normalize_x11_process_window(
            self._display,
            pid=self._game_process.pid,
            width=width,
            height=height,
            expected_window_id=expected_window_id,
        )
        self._x11_client_window = client
        return client

    def _request(
        self,
        command: str,
        args: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._ensure_ready()
        timeout = self.config.command_timeout if self.config else 5.0
        response = self.transport.request(command, args, timeout=timeout)
        result = response.unwrap()
        if not isinstance(result, Mapping):
            raise InvalidMessageError(
                f"bridge command {command!r} returned a non-object result"
            )
        return dict(result)

    def ping(self) -> dict[str, Any]:
        return self._request("ping")

    def load_level(
        self,
        world: str,
        level_id: str,
        *,
        number: int = 0,
        level_type: int = 0,
        visual_capture: bool = False,
    ) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "world": world,
            "level": level_id,
            "number": number,
            "level_type": level_type,
        }
        if visual_capture:
            arguments["visual_capture"] = 1
        self._intro_neutralization = None
        self._loaded_level = None
        self._last_turn_frame = None
        self.last_player_found = None
        if isinstance(self.transport, IniEventTransport):
            self.transport._unclaimed_events.clear()
        result = self._request("load", arguments)
        attestation = _load_intro_attestation(result)
        result["intro_neutralization"] = dict(attestation)
        self._intro_neutralization = dict(attestation)
        self._loaded_level = (str(world), str(level_id))
        self._won = bool(_extract_win(result))
        return result

    def reset(self) -> dict[str, Any]:
        result = self._request("reset")
        self._won = bool(_extract_win(result))
        return result

    def observe(self) -> dict[str, Any]:
        result = self._request("observe")
        observed_win = _extract_win(result)
        if observed_win is not None:
            self._won = observed_win
        return result

    def step(self, action: Action | str) -> dict[str, Any]:
        parsed = Action.parse(action)
        result = self._request("step", {"action": parsed.value})
        observed_win = _extract_win(result)
        if observed_win is not None:
            self._won = observed_win
        frame = result.get("frame")
        if isinstance(frame, int) and not isinstance(frame, bool):
            self._last_turn_frame = frame
        player_found = result.get("player_found")
        self.last_player_found = (
            player_found
            if isinstance(player_found, int) and not isinstance(player_found, bool)
            else None
        )
        return result

    def _uncorrelated_level_win(
        self,
        *,
        exiting: bool = False,
        timeout: float | None = None,
    ) -> BridgeEvent | None:
        """Return a spooled ``level_win`` that no request claimed, if any.

        Only the file-spool transport keeps unclaimed events; injected test
        transports without ``wait_event`` simply report no evidence.
        """

        wait_event = getattr(self.transport, "wait_event", None)
        if wait_event is None:
            return None
        try:
            event = wait_event(
                "level_win",
                timeout=(
                    LATE_WIN_GRACE_SECONDS
                    if timeout is None
                    else float(timeout)
                ),
                uncorrelated_only=True,
            )
        except BridgeTimeoutError:
            return None
        if not isinstance(event, BridgeEvent):
            return None
        if self._loaded_level is not None:
            world, level = self._loaded_level
            if event.world != world or (
                event.level != level and not (exiting and event.level == "")
            ):
                return None
        if (
            self._last_turn_frame is not None
            and event.frame < self._last_turn_frame
        ):
            return None
        return event

    def select(self) -> dict[str, Any]:
        """Confirm the currently selected native map episode.

        ``SELECT`` is intentionally separate from :meth:`step`: ordinary
        submitted plans retain the five-action ``U/D/L/R/WAIT`` schema.
        Successful selection completes only after the child level emits a
        correlated ``level_ready`` event.
        """

        result = self._request("select")
        observed_win = _extract_win(result)
        if observed_win is not None:
            self._won = observed_win
        return result

    def prepare_visual_capture(self) -> dict[str, Any]:
        """Remove non-puzzle native control hints before a pinned screenshot.

        The bridge clears the retail ``controls,...`` special glyphs and their
        dedicated ``InGame`` text group, then requires two stable native
        frames before acknowledging the request. Puzzle state is returned so
        the capture adapter can fail closed if cleanup changed semantics.
        """

        result = self._request("prepare_visual_capture")
        observed_win = _extract_win(result)
        if observed_win is not None:
            self._won = observed_win
        return result

    def finish_visual_capture(self) -> dict[str, Any]:
        """Restore capture-only native visual settings after rendering.

        Clean capture loads suppress the retail active-rule particle burst
        before rule parsing.  The bridge keeps puzzle actions fail-closed
        while that suppression is armed, and this command restores the
        level's authored rule-effect flag after the screenshot is complete.
        """

        result = self._request("finish_visual_capture")
        observed_win = _extract_win(result)
        if observed_win is not None:
            self._won = observed_win
        return result

    def is_win(self) -> bool:
        observation = self.observe()
        observed = _extract_win(observation)
        if observed is None:
            raise InvalidMessageError("native observation does not contain win state")
        self._won = observed
        return observed

    def execute(
        self,
        actions: str | Sequence[str | Action] | Mapping[str, Any],
        *,
        action_limit: int | None = None,
        trace_path: str | Path | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> RunTrace:
        limit = action_limit
        if limit is None:
            limit = self.config.action_limit if self.config else 1000
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("action_limit must be a positive integer")
        # The task contract is strict rejection, not prefix evaluation. A
        # response longer than the declared maximum must not receive credit
        # merely because its first ``limit`` actions happen to win.
        parsed = parse_actions(
            actions,
            max_actions=limit,
            allow_empty=True,
        )
        trace_metadata = dict(metadata or {})
        if self._intro_neutralization is not None:
            retained = dict(self._intro_neutralization)
            existing = trace_metadata.get("native_intro_neutralization")
            if existing is not None and existing != retained:
                raise InvalidMessageError(
                    "trace metadata conflicts with validated intro attestation"
                )
            trace_metadata["native_intro_neutralization"] = retained

        started_at = _utc_now()
        initial = self.observe()
        won = bool(_extract_win(initial))
        steps: list[TraceStep] = []
        executed: list[Action] = []
        bridge_error: dict[str, Any] | None = None
        if won:
            stop_reason = StopReason.INITIAL_WIN
        else:
            stop_reason = StopReason.SEQUENCE_EXHAUSTED
            for index, action in enumerate(parsed):
                try:
                    response = self.step(action)
                except BridgeRemoteError as error:
                    if error.code not in MODEL_CAUSED_BRIDGE_ERROR_CODES:
                        raise
                    # The level ended before this action.  If the engine won
                    # it after the previous turn's frame, that win simply
                    # missed correlation: credit the previous step.
                    late_win = self._uncorrelated_level_win()
                    if late_win is not None and steps:
                        steps[-1] = replace(steps[-1], won=True)
                        won = True
                        self._won = True
                        stop_reason = StopReason.WIN
                        break
                    # Otherwise the plan itself left the level: a property of
                    # the response, recorded in the trace, never an
                    # evaluator fault.
                    bridge_error = {
                        "code": error.code,
                        "message": error.remote_message,
                        "details": error.details,
                        "request_id": error.request_id,
                        "action_index": index,
                        "action": action.value,
                    }
                    stop_reason = StopReason.BRIDGE_ERROR
                    break
                if _is_late_win(response) and steps:
                    # The win landed after the previous turn's frame; the
                    # level was already won when this action was issued.
                    steps[-1] = replace(steps[-1], won=True)
                    won = True
                    self._won = True
                    stop_reason = StopReason.WIN
                    break
                previous = steps[-1].response if steps else initial
                step_won = bool(_extract_win(response))
                transformed = _level_transformation(previous, response)
                if transformed and not step_won:
                    step_won = self._uncorrelated_level_win(exiting=True) is not None
                executed.append(action)
                steps.append(
                    TraceStep(
                        index=index,
                        action=action,
                        response=response,
                        won=step_won,
                        state_hash=_state_hash(response),
                    )
                )
                if step_won:
                    won = True
                    self._won = True
                    stop_reason = StopReason.WIN
                    break
                if transformed:
                    transformed_obj, transformed_objects = transformed
                    stop_reason = StopReason.LEVEL_TRANSFORMED
                    trace_metadata["level_transformation"] = {
                        "action_index": index,
                        "level": previous["state"]["level"],
                        "object": transformed_obj,
                        "objects": list(transformed_objects),
                    }
                    break
            if not won and stop_reason is StopReason.SEQUENCE_EXHAUSTED and steps:
                # Zero-wait check for any uncorrelated level_win spooled during
                # the final step's terminal grace window.
                if self._uncorrelated_level_win(timeout=0.0) is not None:
                    steps[-1] = replace(steps[-1], won=True)
                    won = True
                    self._won = True
                    stop_reason = StopReason.WIN
        if bridge_error is not None:
            trace_metadata["bridge_error"] = bridge_error

        final = steps[-1].response if steps else initial
        trace = RunTrace(
            requested_actions=parsed,
            executed_actions=tuple(executed),
            stop_reason=stop_reason,
            won=won,
            action_limit=limit,
            initial_observation=initial,
            final_observation=final,
            steps=tuple(steps),
            started_at=started_at,
            finished_at=_utc_now(),
            metadata=trace_metadata,
        )
        if trace_path is not None:
            trace.write_json(trace_path)
        return trace


    @staticmethod
    def _kill_process(process: subprocess.Popen[bytes] | None) -> None:
        """Stop a process group immediately.

        Every trace is written before ``close`` runs and the game keeps no
        state worth flushing, so there is nothing a graceful SIGTERM could
        preserve; it was honoured only 34/48 times in the replay experiment
        and otherwise burned a 3 s wait per process.
        """

        if process is None or process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass

    def close(self) -> None:
        self.transport.close()
        self._kill_process(self._game_process)
        self._kill_process(self._xvfb_process)
        if self._xvfb_displayfd is not None:
            try:
                os.close(self._xvfb_displayfd)
            except OSError:
                pass
            self._xvfb_displayfd = None
        self._game_process = None
        self._xvfb_process = None
        self._display = None
        self._x11_client_window = None
        self._intro_neutralization = None
        self._loaded_level = None
        self._last_turn_frame = None
        self.last_player_found = None
        for stream in self._log_streams:
            stream.close()
        self._log_streams.clear()
        self._ready = False
        self.detected_game_version: str | None = None

    def __enter__(self) -> NativeGame:
        if not self._ready:
            self.start()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()


__all__ = [
    "BRIDGE_PROTOCOL",
    "DIRECT_LOAD_INTRO_CLASS",
    "DIRECT_LOAD_INTRO_POLICY",
    "MODEL_CAUSED_BRIDGE_ERROR_CODES",
    "X11_KEY_MODULE",
    "BridgeEvent",
    "BridgeTransport",
    "IniEventTransport",
    "NativeError",
    "NativeGame",
    "NativeGameConfig",
    "NativeLaunchError",
    "NativeProcessExitedError",
    "clone_game_root",
]
