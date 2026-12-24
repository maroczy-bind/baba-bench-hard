"""Wire protocol, action parsing, and execution-trace types for Baba Bench Hard."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
import json
from pathlib import Path
import re
from typing import Any


PROTOCOL_VERSION = 1
TRACE_SCHEMA_VERSION = 1


class ProtocolError(RuntimeError):
    """Base class for local and remote bridge protocol failures."""


class InvalidMessageError(ProtocolError):
    """Raised when a bridge message is not valid protocol JSON."""


class BridgeTimeoutError(ProtocolError, TimeoutError):
    """Raised when the bridge does not answer before the deadline."""


class BridgeNotReadyError(ProtocolError):
    """Raised when the game-side bridge fails to announce readiness."""


class BridgeRemoteError(ProtocolError):
    """An error explicitly returned by the game-side bridge."""

    def __init__(
        self,
        request_id: int,
        code: str,
        message: str,
        details: Any = None,
    ) -> None:
        self.request_id = request_id
        self.code = code
        self.remote_message = message
        self.details = details
        super().__init__(f"bridge request {request_id} failed ({code}): {message}")


class InvalidActionSequence(ValueError):
    """Raised when a model response cannot be parsed as primitive actions."""


class Action(str, Enum):
    """Primitive actions accepted from a benchmark submission.

    ``W`` is an input alias for :attr:`WAIT`; canonical serialization always
    emits ``WAIT`` so it cannot be confused with WASD-style upward movement.
    """

    UP = "U"
    DOWN = "D"
    LEFT = "L"
    RIGHT = "R"
    WAIT = "WAIT"

    @classmethod
    def parse(cls, value: Action | str) -> Action:
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise InvalidActionSequence(
                f"action must be a string, got {type(value).__name__}"
            )
        token = value.strip().upper()
        aliases = {
            "U": cls.UP,
            "UP": cls.UP,
            "↑": cls.UP,
            "D": cls.DOWN,
            "DOWN": cls.DOWN,
            "↓": cls.DOWN,
            "L": cls.LEFT,
            "LEFT": cls.LEFT,
            "←": cls.LEFT,
            "R": cls.RIGHT,
            "RIGHT": cls.RIGHT,
            "→": cls.RIGHT,
            "W": cls.WAIT,
            "WAIT": cls.WAIT,
            "IDLE": cls.WAIT,
            "STAY": cls.WAIT,
            ".": cls.WAIT,
        }
        try:
            return aliases[token]
        except KeyError as exc:
            raise InvalidActionSequence(f"unknown action token {value!r}") from exc


ACTION_PARSER_VERSION_1 = "biy-action-parser/1"
ACTION_PARSER_VERSION_2 = "biy-action-parser/2"

_ACTION_KEYS = ("actions", "moves", "solution", "sequence")
_LABEL_RE = re.compile(
    r"^\s*(?:moves?|actions?|solution|sequence)\s*[:=]\s*",
    re.IGNORECASE,
)
_PACKED_ACTION_RE = re.compile(r"^[UDLRW]+$", re.IGNORECASE)
_TOKEN_SPLIT_RE = re.compile(r"[\s,;|>]+")

# Match standard multi-line fences (capturing optional info tag) or single-line
# fenced JSON objects/arrays so ```` ```r\n``` ```` cannot capture "r" as a move.
_MULTILINE_FENCE_RE = re.compile(
    r"```([a-zA-Z0-9_-]*)[ \t]*\r?\n(.*?)```",
    re.S,
)
_SINGLELINE_JSON_FENCE_RE = re.compile(
    r"```(?:(?:json|text)[ \t]+)?([{\[][^\r\n]*?[}\]])[ \t]*```",
    re.I,
)
_FULL_FENCE_RE = re.compile(
    r"```(?:(?:json|text)\b[ \t]*)?\r?\n(.*?)```|```(?:(?:json|text)[ \t]+)?([{\[].*?[}\]])[ \t]*```",
    re.S | re.I,
)


def _strip_code_fence(text: str) -> tuple[str, bool]:
    stripped = text.strip()
    match = _FULL_FENCE_RE.fullmatch(stripped)
    if match:
        inner = match.group(1) if match.group(1) is not None else match.group(2)
        return (inner or "").strip(), True
    return stripped, False


def _parse_action_text(text: str) -> list[Action]:
    raw_stripped = text.strip()
    if not raw_stripped:
        return []

    stripped, was_fenced = _strip_code_fence(raw_stripped)
    if not stripped:
        if was_fenced:
            raise InvalidActionSequence("empty code fence")
        return []

    # JSON is the preferred model-output format.
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        parsed = None
    else:
        if isinstance(parsed, str):
            if not parsed.strip():
                raise InvalidActionSequence("empty JSON action string")
            if parsed != stripped:
                return list(parse_actions(parsed, allow_empty=True))
        elif parsed != stripped:
            return list(parse_actions(parsed, allow_empty=True))

    cleaned = _LABEL_RE.sub("", stripped, count=1).strip()
    if len(cleaned) >= 2 and (cleaned[0], cleaned[-1]) in {("[", "]"), ("(", ")")}:
        cleaned = cleaned[1:-1].strip()
    if not cleaned:
        raise InvalidActionSequence(f"unknown action token {stripped!r}")

    compact = re.sub(r"\s+", "", cleaned)
    if _PACKED_ACTION_RE.fullmatch(compact):
        return [Action.parse(character) for character in compact]

    normalized = (
        cleaned.replace("↑", " UP ")
        .replace("↓", " DOWN ")
        .replace("←", " LEFT ")
        .replace("→", " RIGHT ")
    )
    tokens = [token.strip("[](){}'\"") for token in _TOKEN_SPLIT_RE.split(normalized)]
    tokens = [token for token in tokens if token]
    if not tokens:
        raise InvalidActionSequence(f"unknown action token {stripped!r}")
    return [Action.parse(token) for token in tokens]


def parse_actions(
    value: str | Action | Sequence[str | Action] | Mapping[str, Any],
    *,
    max_actions: int | None = None,
    allow_empty: bool = False,
) -> tuple[Action, ...]:
    """Parse a model response into canonical primitive actions."""

    if max_actions is not None:
        if (
            isinstance(max_actions, bool)
            or not isinstance(max_actions, int)
            or max_actions < 0
        ):
            raise ValueError("max_actions must be a non-negative integer")

    if isinstance(value, Action):
        actions = [value]
    elif isinstance(value, str):
        actions = _parse_action_text(value)
    elif isinstance(value, Mapping):
        for key in _ACTION_KEYS:
            if key in value:
                return parse_actions(
                    value[key],
                    max_actions=max_actions,
                    allow_empty=allow_empty,
                )
        raise InvalidActionSequence(
            "JSON object must contain one of: " + ", ".join(_ACTION_KEYS)
        )
    elif isinstance(value, Sequence):
        actions = []
        for index, token in enumerate(value):
            try:
                actions.append(Action.parse(token))
            except InvalidActionSequence as exc:
                raise InvalidActionSequence(
                    f"invalid action at index {index}: {exc}"
                ) from exc
    else:
        raise InvalidActionSequence(
            "action sequence must be text, a sequence, or an object containing actions"
        )

    if not actions and not allow_empty:
        raise InvalidActionSequence("action sequence is empty")
    if max_actions is not None and len(actions) > max_actions:
        raise InvalidActionSequence(
            f"action sequence has {len(actions)} moves; limit is {max_actions}"
        )
    return tuple(actions)


def _enforce_limits(
    actions: tuple[Action, ...],
    *,
    max_actions: int | None,
    allow_empty: bool,
) -> tuple[Action, ...]:
    if not actions and not allow_empty:
        raise InvalidActionSequence("action sequence is empty")
    if max_actions is not None and len(actions) > max_actions:
        raise InvalidActionSequence(
            f"action sequence has {len(actions)} moves; limit is {max_actions}"
        )
    return actions


def _iter_fenced_blocks(text: str) -> list[tuple[int, int, str]]:
    """Return ``(start, end, inner)`` for accepted non-empty fenced blocks."""

    blocks: list[tuple[int, int, str]] = []
    seen_spans: list[tuple[int, int]] = []
    for match in _MULTILINE_FENCE_RE.finditer(text):
        lang = match.group(1).strip().lower()
        if lang not in {"", "json", "text"}:
            continue
        inner = match.group(2).strip()
        if not inner:
            continue
        blocks.append((match.start(), match.end(), inner))
        seen_spans.append((match.start(), match.end()))
    for match in _SINGLELINE_JSON_FENCE_RE.finditer(text):
        start, end = match.start(), match.end()
        if any(s <= start < e for s, e in seen_spans):
            continue
        inner = match.group(1).strip()
        if inner:
            blocks.append((start, end, inner))
    blocks.sort(key=lambda item: item[0])
    return blocks


def parse_actions_v2(
    value: str | Action | Sequence[str | Action] | Mapping[str, Any],
    *,
    max_actions: int | None = None,
    allow_empty: bool = False,
) -> tuple[Action, ...]:
    """Parser ``biy-action-parser/2`` with hardened prose extraction.

    Hardened extraction rules:
    1. Tier 1 (structured JSON): fenced JSON dicts/lists and raw-decodable JSON
       objects carrying an ``"actions"`` key. Valid outer JSON candidates mask
       their interior so nested ``{"actions": ...}`` sub-objects cannot shadow
       the enclosing object.
    2. Tier 2 (plain-text fences): non-empty fenced blocks that are not JSON
       dicts/lists are considered only if no Tier-1 candidate parses.
    3. Empty fences and delimiter-only garbage never parse as abstention.
    4. Candidate selection ignores ``allow_empty`` and ``max_actions``; both
       constraints are enforced once on the winning candidate so an over-limit
       or explicit-empty final answer never resurrects an earlier draft.
    5. When neither Tier 1 nor Tier 2 parses, the whole text falls back to
       :func:`parse_actions` unchanged.
    """

    if max_actions is not None:
        if (
            isinstance(max_actions, bool)
            or not isinstance(max_actions, int)
            or max_actions < 0
        ):
            raise ValueError("max_actions must be a non-negative integer")
    if not isinstance(value, str):
        return parse_actions(value, max_actions=max_actions, allow_empty=allow_empty)

    tier1: list[tuple[int, tuple[Action, ...]]] = []
    tier2: list[tuple[int, tuple[Action, ...]]] = []
    masked_spans: list[tuple[int, int]] = []

    for start, end, inner in _iter_fenced_blocks(value):
        try:
            decoded = json.loads(inner)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, (dict, list)):
            try:
                parsed = parse_actions(decoded, max_actions=None, allow_empty=True)
            except InvalidActionSequence:
                continue
            tier1.append((start, parsed))
            masked_spans.append((start, end))
        else:
            try:
                parsed = parse_actions(inner, max_actions=None, allow_empty=True)
            except InvalidActionSequence:
                continue
            tier2.append((start, parsed))

    decoder = json.JSONDecoder()
    index = value.find("{")
    while index != -1:
        # Skip interior of already-parsed structured JSON fences.
        covering = [end for start, end in masked_spans if start <= index < end]
        if covering:
            index = value.find("{", max(covering))
            continue
        try:
            decoded, end = decoder.raw_decode(value, index)
        except ValueError:
            index = value.find("{", index + 1)
            continue
        if isinstance(decoded, dict) and "actions" in decoded:
            try:
                parsed = parse_actions(decoded, max_actions=None, allow_empty=True)
            except InvalidActionSequence:
                index = value.find("{", index + 1)
                continue
            tier1.append((index, parsed))
            index = value.find("{", end)
            continue
        index = value.find("{", index + 1)

    if tier1:
        tier1.sort(key=lambda item: item[0])
        return _enforce_limits(
            tier1[-1][1], max_actions=max_actions, allow_empty=allow_empty
        )
    if tier2:
        tier2.sort(key=lambda item: item[0])
        return _enforce_limits(
            tier2[-1][1], max_actions=max_actions, allow_empty=allow_empty
        )
    return parse_actions(value, max_actions=max_actions, allow_empty=allow_empty)


def action_parser_for(version: str):
    """Return the parse function for a versioned action-parser identity."""

    if version == ACTION_PARSER_VERSION_1:
        return parse_actions
    if version == ACTION_PARSER_VERSION_2:
        return parse_actions_v2
    raise ValueError(f"unknown action parser version {version!r}")


def canonical_actions(actions: Sequence[Action | str]) -> list[str]:
    """Return actions in the stable JSON representation."""

    return [Action.parse(action).value for action in actions]


@dataclass(frozen=True, slots=True)
class BridgeRequest:
    """One host-to-game command."""

    request_id: int
    command: str
    args: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (
            isinstance(self.request_id, bool)
            or not isinstance(self.request_id, int)
            or self.request_id < 1
        ):
            raise InvalidMessageError("request id must be a positive integer")
        if not isinstance(self.command, str) or not self.command.strip():
            raise InvalidMessageError("request command must be a non-empty string")
        if not isinstance(self.args, Mapping):
            raise InvalidMessageError("request args must be an object")

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "id": self.request_id,
            "command": self.command,
            "args": dict(self.args),
        }


@dataclass(frozen=True, slots=True)
class BridgeResponse:
    """One game-to-host response."""

    request_id: int
    ok: bool
    result: Any = None
    error_code: str | None = None
    error_message: str | None = None
    error_details: Any = None

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> BridgeResponse:
        if not isinstance(payload, Mapping):
            raise InvalidMessageError("response must be a JSON object")

        version = payload.get("protocol_version", payload.get("version"))
        if version != PROTOCOL_VERSION:
            raise InvalidMessageError(
                f"unsupported bridge protocol version {version!r}; "
                f"expected {PROTOCOL_VERSION}"
            )

        request_id = payload.get("id", payload.get("request_id"))
        if (
            isinstance(request_id, bool)
            or not isinstance(request_id, int)
            or request_id < 1
        ):
            raise InvalidMessageError("response id must be a positive integer")

        raw_ok = payload.get("ok")
        if not isinstance(raw_ok, bool):
            status = payload.get("status")
            if status in {"ok", "success"}:
                raw_ok = True
            elif status in {"error", "failed"}:
                raw_ok = False
            else:
                raise InvalidMessageError("response must contain boolean field 'ok'")

        if raw_ok:
            return cls(request_id=request_id, ok=True, result=payload.get("result"))

        error = payload.get("error")
        if isinstance(error, Mapping):
            code = str(error.get("code", "remote_error"))
            message = str(error.get("message", "game bridge reported an error"))
            details = error.get("details")
        elif isinstance(error, str):
            code = str(payload.get("error_code", "remote_error"))
            message = error
            details = payload.get("error_details")
        else:
            code = str(payload.get("error_code", "remote_error"))
            message = str(
                payload.get("error_message", "game bridge reported an error")
            )
            details = payload.get("error_details")
        return cls(
            request_id=request_id,
            ok=False,
            error_code=code,
            error_message=message,
            error_details=details,
        )

    def unwrap(self) -> Any:
        if not self.ok:
            raise BridgeRemoteError(
                self.request_id,
                self.error_code or "remote_error",
                self.error_message or "game bridge reported an error",
                self.error_details,
            )
        return self.result


class StopReason(str, Enum):
    """Why execution of a submitted plan stopped."""

    WIN = "win"
    INITIAL_WIN = "initial_win"
    SEQUENCE_EXHAUSTED = "sequence_exhausted"
    ACTION_LIMIT = "action_limit"
    ERROR = "error"
    BRIDGE_ERROR = "bridge_error"
    LEVEL_TRANSFORMED = "level_transformed"


@dataclass(frozen=True, slots=True)
class TraceStep:
    index: int
    action: Action
    response: Any
    won: bool
    state_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "index": self.index,
            "action": self.action.value,
            "won": self.won,
            "response": self.response,
        }
        if self.state_hash is not None:
            result["state_hash"] = self.state_hash
        return result


@dataclass(frozen=True, slots=True)
class RunTrace:
    """Serializable record of one open-loop plan execution."""

    requested_actions: tuple[Action, ...]
    executed_actions: tuple[Action, ...]
    stop_reason: StopReason
    won: bool
    action_limit: int
    initial_observation: Any
    final_observation: Any
    steps: tuple[TraceStep, ...]
    started_at: str
    finished_at: str
    metadata: Mapping[str, Any] = field(default_factory=dict)
    error: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "trace_schema_version": TRACE_SCHEMA_VERSION,
            "requested_actions": canonical_actions(self.requested_actions),
            "executed_actions": canonical_actions(self.executed_actions),
            "stop_reason": self.stop_reason.value,
            "won": self.won,
            "action_limit": self.action_limit,
            "initial_observation": self.initial_observation,
            "final_observation": self.final_observation,
            "steps": [step.to_dict() for step in self.steps],
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "metadata": dict(self.metadata),
        }
        if self.error is not None:
            payload["error"] = dict(self.error)
        return payload

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            indent=indent,
            sort_keys=True,
        )

    def write_json(self, path: str | Path) -> Path:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self.to_json() + "\n", encoding="utf-8")
        return output_path
