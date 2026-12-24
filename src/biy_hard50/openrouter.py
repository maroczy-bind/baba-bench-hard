"""Zero-dependency OpenRouter streaming client, SSE parser, and continuation loop.

Uses Python's standard library (``http.client`` / ``ssl`` / ``urllib``) so the
Baba Bench Hard package keeps zero third-party runtime dependencies while
supporting streaming SSE, keepalive comments, retries, safety-block detection,
and context-clamped length-cap continuations.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
import http.client
import json
import os
from pathlib import Path
import random
import re
import socket
import ssl
import time
from typing import Any
from urllib.parse import urlsplit

CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"
USER_AGENT = "biy-hard50-openrouter/1"

DISABLED_PLUGINS = (
    "web",
    "file-parser",
    "response-healing",
    "pareto-router",
    "context-compression",
)
REASONING_EFFORTS = ("max", "xhigh", "high", "medium", "low", "minimal", "none", "omit")

CONTINUE_INSTRUCTION = (
    "Continue your reasoning exactly where it stopped. Do not restart. "
    "When done, output only the JSON answer."
)
CONTEXT_TAIL_RESERVE = 512
# Some of the published answers took more than two and a half hours.
DEFAULT_DEADLINE_S = 4 * 3600.0
# Credits are there, but reserved by the requests that are still running.
IN_FLIGHT_BUDGET = "openrouter_in_flight_budget"
MIN_CONTINUATION_TOKENS = 128

RETRYABLE_HTTP_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504, 529})
_SAFETY_MARKERS = (
    "content_filter",
    "content filter",
    "moderation",
    "safety",
    "flagged",
    "prohibited_content",
    "recitation",
)
# What OpenRouter itself calls a refusal, in error.metadata.error_type.
_SAFETY_ERROR_TYPES = frozenset({"content_policy_violation", "refusal"})
# A later round that gets one of these won't get further by asking again.
_REFUSED_STATUSES = frozenset({400, 404, 413, 422})
_ERROR_BODY_LIMIT = 64 * 1024
_NON_SSE_BODY_LIMIT = 8 * 1024 * 1024


class OpenRouterError(RuntimeError):
    """Base error for OpenRouter client operations."""


class ApiKeyError(OpenRouterError, ValueError):
    """Raised when OPENROUTER_API_KEY is missing or unreadable."""


class OpenRouterFatalError(OpenRouterError):
    """Raised on non-retryable account/auth/configuration errors (401/402/404)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class DeadlineError(OpenRouterError):
    """Raised when one request takes longer than our own time limit. Asking again would only cost the same again."""


class RunStoppedError(OpenRouterError):
    """Raised in the middle of a request when the user stops the run."""


class IncompleteStreamError(OpenRouterError):
    """Raised when an SSE stream closes without a terminal finish_reason."""


class StreamError(OpenRouterError):
    """Raised when OpenRouter/upstream sends an in-stream error object."""

    def __init__(self, error: Mapping[str, Any]) -> None:
        self.error = dict(error)
        code = self.error.get("code")
        msg = self.error.get("message")
        super().__init__(f"in-stream error ({code!r}): {msg!r}")


class SseDecodeError(OpenRouterError):
    """Raised when an SSE data line is not valid JSON."""


class HttpError(OpenRouterError):
    """Non-200 HTTP response from OpenRouter."""

    def __init__(
        self,
        status: int,
        *,
        body: Mapping[str, Any] | None,
        retry_after: float | None,
        text_head: str,
    ) -> None:
        self.status = status
        self.body = dict(body) if body is not None else None
        self.retry_after = retry_after
        self.text_head = text_head
        super().__init__(f"HTTP {status}: {self.message}")

    @property
    def message(self) -> str:
        if self.body is not None:
            err = self.body.get("error")
            if isinstance(err, Mapping):
                msg = err.get("message")
                if isinstance(msg, str) and msg:
                    return msg
        return self.text_head[:300]

    @property
    def provider_error_code(self) -> str | None:
        if self.body is None:
            return None
        err = self.body.get("error")
        if isinstance(err, Mapping):
            meta = err.get("metadata")
            if isinstance(meta, Mapping):
                code = meta.get("provider_error_code") or meta.get("raw")
                if isinstance(code, str) and code:
                    return code
            code = err.get("code")
            if code is not None:
                return str(code)
        return None

    @property
    def is_wait_and_retry_402(self) -> bool:
        """True when credits are only reserved by running requests, not used up."""
        err = (self.body or {}).get("error")
        meta = err.get("metadata") if isinstance(err, Mapping) else None
        return (
            self.status == 402
            and isinstance(meta, Mapping)
            and meta.get("limit_source") == IN_FLIGHT_BUDGET
        )

    @classmethod
    def from_response(
        cls,
        status: int,
        raw: bytes,
        headers: Mapping[str, str],
    ) -> HttpError:
        text = raw.decode("utf-8", errors="replace")
        parsed: dict[str, Any] | None = None
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                parsed = obj
        except ValueError:
            pass
        return cls(
            status,
            body=parsed,
            retry_after=parse_retry_after(headers.get("retry-after")),
            text_head=text[:2000],
        )


def redact_secret(text: str, api_key: str) -> str:
    """Guarantee the API key never appears in logs, errors, or persisted files."""
    if not api_key:
        return text
    return text.replace(api_key, "[REDACTED_API_KEY]")


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if stripped.isdigit():
        return float(stripped)
    try:
        dt = parsedate_to_datetime(stripped)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    return max(0.0, dt.timestamp() - time.time())


def load_api_key(
    env_var: str = "OPENROUTER_API_KEY",
    env_file: str | Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Load OpenRouter API key from environment or an explicit mode-0600 env file."""

    def checked(key: str) -> str:
        # Python would print the whole header, with the key in it, when it refuses to send one like this.
        if not re.fullmatch(r"[!-~]+", key):
            raise ApiKeyError(f"{env_var} has a space, a line break or a special character in it. It must be just the key.")
        return key

    env = os.environ if environ is None else environ
    val = env.get(env_var)
    if val and val.strip():
        return checked(val.strip())

    if env_file is None:
        raise ApiKeyError(
            f"{env_var} is not set in the environment. Export {env_var} or pass --env-file."
        )
    path = Path(env_file).expanduser()
    if path.is_symlink() or not path.is_file():
        raise ApiKeyError(f"{env_var} is not set and env file does not exist: {path}")
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise ApiKeyError(
            f"Refusing to read {path} with permissions {oct(mode)}; "
            "run 'chmod 600' so it is not group/world-readable."
        )
    found: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if not line.startswith(f"{env_var}="):
            continue
        candidate = line[len(env_var) + 1 :].strip()
        if len(candidate) >= 2 and candidate[0] == candidate[-1] and candidate[0] in "\"'":
            candidate = candidate[1:-1]
        if candidate:
            found.append(candidate)
    if len(found) != 1:
        raise ApiKeyError(
            f"{path} must contain exactly one non-empty {env_var}=... assignment"
        )
    return checked(found[0])


def is_safety_block_error(exc: HttpError | StreamError) -> bool:
    """True when an HTTP 400/403 or in-stream error indicates provider moderation/safety."""
    error = (exc.body or {}).get("error") if isinstance(exc, HttpError) else exc.error
    meta = error.get("metadata") if isinstance(error, Mapping) else None
    if isinstance(meta, Mapping) and meta.get("error_type") in _SAFETY_ERROR_TYPES:
        return True
    if isinstance(exc, HttpError):
        if exc.status not in (400, 403, 451):
            return False
        haystack = f"{exc.message} {exc.provider_error_code or ''} {exc.text_head[:500]}".lower()
        return any(m in haystack for m in _SAFETY_MARKERS)
    code = _int_or_none(exc.error.get("code"))
    if code is not None and (code in RETRYABLE_HTTP_STATUSES or code >= 500):
        return False
    haystack = json.dumps(exc.error, ensure_ascii=False).lower()
    return any(m in haystack for m in _SAFETY_MARKERS)


def is_safety_finish_reason(
    finish_reason: str | None,
    native_finish_reason: str | None = None,
) -> bool:
    combined = f"{finish_reason or ''} {native_finish_reason or ''}".lower()
    return any(m in combined for m in _SAFETY_MARKERS)


@dataclass(frozen=True)
class ModelInfo:
    model_id: str
    name: str | None = None
    context_length: int | None = None
    max_completion_tokens: int | None = None
    prompt_price_per_token: float | None = None
    completion_price_per_token: float | None = None
    supported_efforts: tuple[str, ...] = ()
    listed: bool = False


@dataclass(frozen=True)
class SseEvent:
    data: str | None
    comment: str | None


def iter_sse_events(lines: Iterable[str]) -> Iterator[SseEvent]:
    """Parse SSE lines into events, preserving keepalive comments."""
    data_lines: list[str] = []
    comments: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r\n")
        if line == "":
            if data_lines or comments:
                yield SseEvent(
                    data="\n".join(data_lines) if data_lines else None,
                    comment="\n".join(comments) if comments else None,
                )
                data_lines = []
                comments = []
            continue
        if line.startswith(":"):
            comments.append(line[1:].lstrip(" "))
            continue
        if line.startswith("data:"):
            payload = line[5:]
            if payload.startswith(" "):
                payload = payload[1:]
            data_lines.append(payload)
    if data_lines or comments:
        yield SseEvent(
            data="\n".join(data_lines) if data_lines else None,
            comment="\n".join(comments) if comments else None,
        )


def _extract_reasoning_text(delta: Mapping[str, Any]) -> str:
    """Extract reasoning text from one chunk delta without double-counting."""
    for key in ("reasoning", "reasoning_content"):
        val = delta.get(key)
        if isinstance(val, str) and val:
            return val
    details = delta.get("reasoning_details")
    if isinstance(details, list):
        parts: list[str] = []
        for item in details:
            if not isinstance(item, Mapping):
                continue
            txt = item.get("text")
            if not (isinstance(txt, str) and txt):
                txt = item.get("summary")
            if isinstance(txt, str) and txt:
                parts.append(txt)
        return "".join(parts)
    return ""


def _int_or_none(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return None


def _float_or_none(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


@dataclass
class CompletionResult:
    content: str = ""
    reasoning: str = ""
    finish_reason: str | None = None
    native_finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost_usd: float | None = None
    generation_id: str | None = None
    provider_echo: str | None = None
    model_echo: str | None = None
    wall_seconds: float = 0.0
    chunks: int = 0
    stream_bytes: int = 0
    rounds: int = 1
    continued: bool = False
    provider_safety_block: bool = False
    anomaly_flags: list[str] = field(default_factory=list)
    per_round: list[dict[str, Any]] = field(default_factory=list)


def _open_connection(
    url: str,
    *,
    connect_timeout_s: float,
) -> tuple[http.client.HTTPConnection, str]:
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    host = parsed.hostname
    if not host:
        raise OpenRouterError(f"Invalid URL: {url!r}")
    port = parsed.port
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    if scheme == "https":
        ctx = ssl.create_default_context()
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            host, port or 443, timeout=connect_timeout_s, context=ctx
        )
    elif scheme == "http":
        conn = http.client.HTTPConnection(host, port or 80, timeout=connect_timeout_s)
    else:
        raise OpenRouterError(f"Unsupported URL scheme {scheme!r}")
    return conn, path


def fetch_model_info(
    model_id: str,
    *,
    api_key: str | None = None,
    models_url: str = MODELS_URL,
    timeout_s: float = 30.0,
) -> ModelInfo:
    """Query OpenRouter's /api/v1/models list for context length & pricing metadata."""

    conn, path = _open_connection(models_url, connect_timeout_s=timeout_s)
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        raw = resp.read(_NON_SSE_BODY_LIMIT)
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        if resp.status != 200:
            raise HttpError.from_response(resp.status, raw, resp_headers)
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    finally:
        conn.close()

    items = payload.get("data") if isinstance(payload, Mapping) else payload
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, Mapping):
                continue
            if item.get("id") == model_id:
                pricing = item.get("pricing") if isinstance(item.get("pricing"), Mapping) else {}
                top_prov = (
                    item.get("top_provider")
                    if isinstance(item.get("top_provider"), Mapping)
                    else {}
                )
                reasoning = item.get("reasoning")
                efforts = reasoning.get("supported_efforts") if isinstance(reasoning, Mapping) else None
                return ModelInfo(
                    model_id=model_id,
                    supported_efforts=tuple(str(e) for e in efforts) if isinstance(efforts, list) else (),
                    listed=True,
                    name=str(item["name"]) if item.get("name") else None,
                    context_length=_int_or_none(item.get("context_length"))
                    or _int_or_none(top_prov.get("context_length")),
                    max_completion_tokens=_int_or_none(top_prov.get("max_completion_tokens")),
                    prompt_price_per_token=_float_or_none(pricing.get("prompt")),
                    completion_price_per_token=_float_or_none(pricing.get("completion")),
                )
    return ModelInfo(model_id=model_id)


def build_chat_body(
    *,
    model: str,
    messages: Sequence[Mapping[str, str]],
    max_tokens: int | None = None,
    temperature: float | None = None,
    reasoning_effort: str = "max",
    provider: str | None = None,
    zdr: bool = False,
    data_collection_deny: bool = False,
) -> dict[str, Any]:
    """Construct an OpenRouter chat-completions payload faithful to Baba Bench Hard v1."""

    body: dict[str, Any] = {
        "model": model,
        "messages": [dict(m) for m in messages],
        "stream": True,
        "tools": [],
        "tool_choice": "none",
        "transforms": [],
        "plugins": [{"id": pid, "enabled": False} for pid in DISABLED_PLUGINS],
        "usage": {"include": True},
    }
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)
    if temperature is not None:
        body["temperature"] = float(temperature)
    if reasoning_effort and reasoning_effort != "omit":
        body["reasoning"] = {"effort": reasoning_effort}

    prov_cfg: dict[str, Any] = {}
    if provider:
        prov_cfg["only"] = [provider]
        prov_cfg["order"] = [provider]
        prov_cfg["allow_fallbacks"] = False
    if zdr:
        prov_cfg["zdr"] = True
        prov_cfg["data_collection"] = "deny"
    elif data_collection_deny:
        prov_cfg["data_collection"] = "deny"
    if prov_cfg:
        body["provider"] = prov_cfg
    return body


def _apply_chunk(acc: CompletionResult, chunk: Mapping[str, Any]) -> None:
    if isinstance(chunk.get("id"), str) and chunk["id"]:
        acc.generation_id = chunk["id"]
    if isinstance(chunk.get("provider"), str) and chunk["provider"]:
        acc.provider_echo = chunk["provider"]
    if isinstance(chunk.get("model"), str) and chunk["model"]:
        acc.model_echo = chunk["model"]

    err = chunk.get("error")
    if isinstance(err, Mapping) and err:
        raise StreamError(err)

    choices = chunk.get("choices")
    if isinstance(choices, list):
        for choice in choices:
            if not isinstance(choice, Mapping):
                continue
            cerr = choice.get("error")
            if isinstance(cerr, Mapping) and cerr:
                raise StreamError(cerr)
            delta = choice.get("delta")
            if not isinstance(delta, Mapping):
                delta = choice.get("message")
            if isinstance(delta, Mapping):
                c = delta.get("content")
                if isinstance(c, str) and c:
                    acc.content += c
                r = _extract_reasoning_text(delta)
                if r:
                    acc.reasoning += r
            fin = choice.get("finish_reason")
            if isinstance(fin, str) and fin:
                acc.finish_reason = fin
                nfin = choice.get("native_finish_reason")
                if isinstance(nfin, str) and nfin:
                    acc.native_finish_reason = nfin

    usage = chunk.get("usage")
    if isinstance(usage, Mapping) and usage:
        pt = _int_or_none(usage.get("prompt_tokens"))
        ct = _int_or_none(usage.get("completion_tokens"))
        if pt is not None:
            acc.input_tokens = pt
        if ct is not None:
            acc.output_tokens = ct
        cdet = usage.get("completion_tokens_details")
        if isinstance(cdet, Mapping):
            rt = _int_or_none(cdet.get("reasoning_tokens"))
            if rt is not None:
                acc.thinking_tokens = rt
        pdet = usage.get("prompt_tokens_details")
        if isinstance(pdet, Mapping):
            cached = _int_or_none(pdet.get("cached_tokens"))
            cwrite = _int_or_none(pdet.get("cache_write_tokens"))
            if cached is not None:
                acc.cached_tokens = cached
            if cwrite is not None:
                acc.cache_write_tokens = cwrite
        cost = _float_or_none(usage.get("cost"))
        details = usage.get("cost_details")
        if usage.get("is_byok") is True and isinstance(details, Mapping):
            # With the user's own provider key, "cost" is only OpenRouter's fee.
            upstream = _float_or_none(details.get("upstream_inference_cost"))
            cost = _sum_opt_float(cost, upstream)
        if cost is not None:
            acc.cost_usd = cost


def stream_chat_completion(
    *,
    api_key: str,
    body: Mapping[str, Any],
    chat_url: str = CHAT_URL,
    connect_timeout_s: float = 30.0,
    idle_read_timeout_s: float = 180.0,
    deadline_s: float = DEFAULT_DEADLINE_S,
    should_stop: Callable[[], bool] | None = None,
) -> CompletionResult:
    """Execute one streaming OpenRouter chat completion over HTTP/1.1.

    ``should_stop`` is asked at every line of the stream. OpenRouter sends a comment every few
    seconds while a model thinks, so a stopped run ends quickly.
    """

    started = time.monotonic()
    payload_bytes = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {
        "Accept": "text/event-stream",
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-Title": "biy-hard50",
    }

    conn, path = _open_connection(chat_url, connect_timeout_s=connect_timeout_s)
    result = CompletionResult()
    try:
        conn.request("POST", path, body=payload_bytes, headers=headers)
        if conn.sock is not None:
            conn.sock.settimeout(idle_read_timeout_s)
        resp = conn.getresponse()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        if resp_headers.get("x-generation-id"):
            result.generation_id = resp_headers["x-generation-id"]

        if resp.status != 200:
            raw = resp.read(_ERROR_BODY_LIMIT)
            raise HttpError.from_response(resp.status, raw, resp_headers)

        content_type = resp_headers.get("content-type", "")
        if not content_type.lower().startswith("text/event-stream"):
            raw = resp.read(_NON_SSE_BODY_LIMIT)
            result.stream_bytes = len(raw)
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                raise IncompleteStreamError("HTTP 200 with empty non-SSE body")
            try:
                parsed = json.loads(text)
            except ValueError as exc:
                raise SseDecodeError(f"Non-JSON HTTP 200 body: {text[:120]!r}") from exc
            if not isinstance(parsed, dict):
                raise SseDecodeError("Non-object JSON HTTP 200 body")
            result.chunks = 1
            _apply_chunk(result, parsed)
        else:
            def _line_iter() -> Iterator[str]:
                while True:
                    if should_stop is not None and should_stop():
                        raise RunStoppedError("stopped before the answer was complete")
                    if time.monotonic() - started > deadline_s:
                        raise DeadlineError(
                            f"no complete answer within {deadline_s / 60:.0f} minutes"
                        )
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    result.stream_bytes += len(raw_line)
                    yield raw_line.decode("utf-8", errors="replace")

            pending_decode_err: SseDecodeError | None = None
            for event in iter_sse_events(_line_iter()):
                if pending_decode_err is not None:
                    raise pending_decode_err
                if event.data is None:
                    # Keepalive comment such as ": OPENROUTER PROCESSING"
                    continue
                data = event.data.strip()
                if data == "[DONE]":
                    break  # The answer is complete, whatever happens to the connection now.
                try:
                    chunk = json.loads(data)
                except ValueError as exc:
                    pending_decode_err = SseDecodeError(
                        f"Malformed SSE JSON payload: {data[:120]!r}"
                    )
                    pending_decode_err.__cause__ = exc
                    continue
                if not isinstance(chunk, dict):
                    raise SseDecodeError(f"SSE data is not a JSON object: {data[:120]!r}")
                result.chunks += 1
                _apply_chunk(result, chunk)

            if pending_decode_err is not None:
                raise IncompleteStreamError(
                    "Stream truncated mid-SSE chunk"
                ) from pending_decode_err

        # An emoji can arrive in two halves, which can't be saved unless they're joined.
        result.content = result.content.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        result.reasoning = result.reasoning.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        result.wall_seconds = round(time.monotonic() - started, 3)
        if result.finish_reason is None:
            raise IncompleteStreamError("Stream ended without a finish_reason")
        if result.finish_reason == "error":
            raise IncompleteStreamError(
                f"Stream ended with finish_reason='error' (native={result.native_finish_reason!r})"
            )
        if is_safety_finish_reason(result.finish_reason, result.native_finish_reason):
            result.provider_safety_block = True
        return result
    finally:
        conn.close()


def backoff_seconds(
    attempt: int,
    *,
    retry_after: float | None = None,
    base_s: float = 2.0,
    cap_s: float = 60.0,
    rng: random.Random | None = None,
) -> float:
    r = rng or random.Random()
    ceiling = min(cap_s, base_s * (2.0 ** max(attempt, 0)))
    delay = r.uniform(0.0, ceiling) if ceiling > 0 else 0.0
    if retry_after is not None and retry_after > delay:
        delay = retry_after
    return delay


def compute_next_continuation_cap(
    *,
    configured_max_tokens: int | None,
    context_length: int | None,
    next_prompt_tokens: int | None,
    reserve: int = CONTEXT_TAIL_RESERVE,
    min_tokens: int = MIN_CONTINUATION_TOKENS,
) -> tuple[bool, int | None]:
    """Compute clamped max_tokens for the next continuation round.

    Applies the same context-clamping logic for BOTH ``--continue-on-length context``
    and integer ``--continue-on-length N`` (fixing the Issue 1 bug where integer N
    refused to shrink ``max_tokens`` on the final round).
    """
    if context_length is None or next_prompt_tokens is None:
        return True, configured_max_tokens
    available = int(context_length) - int(reserve) - int(next_prompt_tokens)
    if available < min_tokens:
        return False, None
    if configured_max_tokens is None:
        return True, available
    return True, min(int(configured_max_tokens), available)


def _sum_opt_int(a: int | None, b: int | None) -> int | None:
    if a is None and b is None:
        return None
    return (a or 0) + (b or 0)


def _sum_opt_float(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    return round((a or 0.0) + (b or 0.0), 8)


def complete_prompt_with_continuations(
    *,
    api_key: str,
    model: str,
    prompt: str,
    max_tokens: int | None = None,
    temperature: float | None = None,
    reasoning_effort: str = "max",
    provider: str | None = None,
    zdr: bool = False,
    data_collection_deny: bool = False,
    continue_on_length: str | int = "context",
    context_length: int | None = None,
    max_retries: int = 5,
    chat_url: str = CHAT_URL,
    connect_timeout_s: float = 30.0,
    idle_read_timeout_s: float = 180.0,
    deadline_s: float = DEFAULT_DEADLINE_S,
    backoff_base_s: float = 2.0,
    backoff_cap_s: float = 60.0,
    sleep_fn=time.sleep,
    should_stop: Callable[[], bool] | None = None,
    on_retry: Callable[[str], None] | None = None,
    on_cost: Callable[[float], None] | None = None,
) -> CompletionResult:
    """Run one Baba Bench Hard prompt with retries, safety classification, and length continuations.

    ``on_cost`` gets the cost of every finished round, also when a later round fails.
    """

    if continue_on_length == "context":
        max_extra_rounds: int | None = 32  # bounded safety cap
    elif isinstance(continue_on_length, int):
        max_extra_rounds = max(0, continue_on_length)
    elif isinstance(continue_on_length, str) and continue_on_length.isdigit():
        max_extra_rounds = max(0, int(continue_on_length))
    else:
        raise ValueError(
            f"Invalid continue_on_length {continue_on_length!r}; expected 'context' or non-negative int"
        )

    rng = random.Random()
    agg = CompletionResult()
    accumulated_prefill: list[str] = []
    round_max_tokens = max_tokens
    round_num = 0

    while True:
        round_num += 1
        if not accumulated_prefill:
            messages = [{"role": "user", "content": prompt}]
        else:
            messages = [
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": "".join(accumulated_prefill)},
                {"role": "user", "content": CONTINUE_INSTRUCTION},
            ]

        body = build_chat_body(
            model=model,
            messages=messages,
            max_tokens=round_max_tokens,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            provider=provider,
            zdr=zdr,
            data_collection_deny=data_collection_deny,
        )

        def ask() -> CompletionResult:
            """Send the request, and wait as long as the credits are only reserved by other running requests."""
            waited = 0.0
            while True:
                try:
                    return stream_chat_completion(
                        api_key=api_key,
                        body=body,
                        chat_url=chat_url,
                        connect_timeout_s=connect_timeout_s,
                        idle_read_timeout_s=idle_read_timeout_s,
                        deadline_s=deadline_s,
                        should_stop=should_stop,
                    )
                except HttpError as exc:
                    if not exc.is_wait_and_retry_402:
                        raise
                    pause = max(5.0, exc.retry_after or 30.0)
                    if waited + pause > deadline_s:
                        raise DeadlineError("the credits were reserved by other requests the whole time") from exc
                    if not waited and on_retry is not None:
                        on_retry("waiting, because the remaining credits are reserved by the running requests")
                    sleep_fn(pause)
                    waited += pause
                    if should_stop is not None and should_stop():
                        raise RunStoppedError("stopped before the answer was complete") from exc

        round_res: CompletionResult | None = None
        last_exc: BaseException | None = None
        refused = False
        for attempt in range(max_retries + 1):
            if should_stop is not None and should_stop():
                raise RunStoppedError("stopped before the answer was complete")
            if last_exc is not None and on_retry is not None:
                on_retry(f"attempt {attempt + 1} of {max_retries + 1} after: {redact_secret(str(last_exc), api_key)}")
            try:
                round_res = ask()
                break
            except (DeadlineError, RunStoppedError):
                raise
            except HttpError as exc:
                if is_safety_block_error(exc):
                    round_res = CompletionResult(
                        finish_reason="content_filter",
                        native_finish_reason=exc.provider_error_code or f"http_{exc.status}",
                        provider_safety_block=True,
                        anomaly_flags=["provider_safety_terminal"],
                    )
                    break
                if round_num > 1 and exc.status in _REFUSED_STATUSES:
                    # The provider won't continue this answer, for example because it got too long. That's no reason
                    # to stop the whole run, or to throw away what the model has already written.
                    last_exc = exc
                    refused = True
                    break
                if exc.status in (401, 402, 403):
                    raise OpenRouterFatalError(
                        f"http_{exc.status}",
                        redact_secret(exc.message, api_key),
                    ) from exc
                if exc.status == 404 or (400 <= exc.status < 500 and exc.status not in RETRYABLE_HTTP_STATUSES):
                    raise OpenRouterFatalError(
                        f"http_{exc.status}",
                        redact_secret(exc.message, api_key),
                    ) from exc
                last_exc = exc
                if attempt < max_retries:
                    sleep_fn(
                        backoff_seconds(
                            attempt,
                            retry_after=exc.retry_after,
                            base_s=backoff_base_s,
                            cap_s=backoff_cap_s,
                            rng=rng,
                        )
                    )
            except StreamError as exc:
                if is_safety_block_error(exc):
                    round_res = CompletionResult(
                        finish_reason="content_filter",
                        native_finish_reason=str(exc.error.get("code") or "stream_safety"),
                        provider_safety_block=True,
                        anomaly_flags=["provider_safety_terminal"],
                    )
                    break
                last_exc = exc
                if round_num > 1 and _int_or_none(exc.error.get("code")) in _REFUSED_STATUSES:
                    refused = True
                    break
                if attempt < max_retries:
                    sleep_fn(
                        backoff_seconds(
                            attempt, base_s=backoff_base_s, cap_s=backoff_cap_s, rng=rng
                        )
                    )
            except (
                IncompleteStreamError,
                SseDecodeError,
                TimeoutError,
                socket.timeout,
                OSError,
                http.client.HTTPException,
            ) as exc:
                last_exc = exc
                if attempt < max_retries:
                    sleep_fn(
                        backoff_seconds(
                            attempt, base_s=backoff_base_s, cap_s=backoff_cap_s, rng=rng
                        )
                    )

        if round_res is None:
            if refused:
                agg.anomaly_flags.append("continuation_aborted_error")
                break
            # Also in a later round: a broken connection must not count as a wrong answer of the model.
            msg = redact_secret(str(last_exc), api_key)
            raise OpenRouterError(f"Failed after {max_retries + 1} attempts: {msg}") from last_exc

        # Merge round into aggregate result.
        agg.content += round_res.content
        agg.reasoning += round_res.reasoning
        agg.finish_reason = round_res.finish_reason
        agg.native_finish_reason = round_res.native_finish_reason
        agg.input_tokens = _sum_opt_int(agg.input_tokens, round_res.input_tokens)
        agg.output_tokens = _sum_opt_int(agg.output_tokens, round_res.output_tokens)
        agg.thinking_tokens = _sum_opt_int(agg.thinking_tokens, round_res.thinking_tokens)
        agg.cached_tokens = _sum_opt_int(agg.cached_tokens, round_res.cached_tokens)
        agg.cache_write_tokens = _sum_opt_int(
            agg.cache_write_tokens, round_res.cache_write_tokens
        )
        agg.cost_usd = _sum_opt_float(agg.cost_usd, round_res.cost_usd)
        if on_cost is not None and round_res.cost_usd is not None:
            on_cost(round_res.cost_usd)
        agg.wall_seconds = round(agg.wall_seconds + round_res.wall_seconds, 3)
        agg.chunks += round_res.chunks
        agg.stream_bytes += round_res.stream_bytes
        if round_res.generation_id:
            agg.generation_id = round_res.generation_id
        if round_res.provider_echo:
            agg.provider_echo = round_res.provider_echo
        if round_res.model_echo:
            agg.model_echo = round_res.model_echo
        if round_res.provider_safety_block:
            agg.provider_safety_block = True
        for fl in round_res.anomaly_flags:
            if fl not in agg.anomaly_flags:
                agg.anomaly_flags.append(fl)

        agg.rounds = round_num
        agg.continued = round_num > 1
        agg.per_round.append(
            {
                "round": round_num,
                "max_tokens": round_max_tokens,
                "generation_id": round_res.generation_id,
                "prompt_tokens": round_res.input_tokens,
                "completion_tokens": round_res.output_tokens,
                "reasoning_tokens": round_res.thinking_tokens,
                "cost_usd": round_res.cost_usd,
                "wall_seconds": round_res.wall_seconds,
                "finish_reason": round_res.finish_reason,
                "native_finish_reason": round_res.native_finish_reason,
            }
        )

        if round_res.provider_safety_block or round_res.finish_reason != "length":
            break

        # Decide whether to continue after finish_reason == "length".
        extra_used = round_num - 1
        if max_extra_rounds is not None and extra_used >= max_extra_rounds:
            if max_extra_rounds > 0:
                agg.anomaly_flags.append("continuation_exhausted")
            else:
                agg.anomaly_flags.append("output_limit")
            break

        # Guard against zero-progress empty rounds.
        if not (round_res.reasoning or round_res.content):
            agg.anomaly_flags.append("continuation_empty_round")
            break

        accumulated_prefill.append(round_res.reasoning + round_res.content)
        if round_res.input_tokens is not None and round_res.output_tokens is not None:
            next_prompt_est: int | None = round_res.input_tokens + round_res.output_tokens
        else:
            next_prompt_est = (len(prompt) + sum(len(p) for p in accumulated_prefill)) // 3

        fits, clamped_cap = compute_next_continuation_cap(
            configured_max_tokens=max_tokens,
            context_length=context_length,
            next_prompt_tokens=next_prompt_est,
        )
        if not fits:
            agg.anomaly_flags.append("continuation_context_limit")
            break
        if max_tokens is None and (round_res.output_tokens or 0) <= (clamped_cap or 0):
            # The host's own limit still fits, so don't name one. Hosts refuse a number above their limit.
            clamped_cap = None
        round_max_tokens = clamped_cap

    if agg.continued and "continued" not in agg.anomaly_flags:
        agg.anomaly_flags.append("continued")
    return agg


__all__ = [
    "CHAT_URL",
    "CONTINUE_INSTRUCTION",
    "CONTEXT_TAIL_RESERVE",
    "DEFAULT_DEADLINE_S",
    "DISABLED_PLUGINS",
    "MODELS_URL",
    "REASONING_EFFORTS",
    "ApiKeyError",
    "CompletionResult",
    "DeadlineError",
    "HttpError",
    "IncompleteStreamError",
    "ModelInfo",
    "OpenRouterError",
    "OpenRouterFatalError",
    "RunStoppedError",
    "SseDecodeError",
    "StreamError",
    "build_chat_body",
    "complete_prompt_with_continuations",
    "compute_next_continuation_cap",
    "fetch_model_info",
    "is_safety_block_error",
    "is_safety_finish_reason",
    "iter_sse_events",
    "load_api_key",
    "redact_secret",
    "stream_chat_completion",
]
