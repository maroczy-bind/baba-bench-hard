"""Unit and mock-server integration tests for the zero-dependency OpenRouter client."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from typing import Any

import pytest

from biy_hard50 import cli, evaluate, run_openrouter
from biy_hard50.evaluate import ReplaySubmission, ReplayVerdict, replay_submissions
from biy_hard50.game_source import GameSourceError, hard50_levels
from biy_hard50.openrouter import (
    ApiKeyError,
    DeadlineError,
    OpenRouterError,
    OpenRouterFatalError,
    build_chat_body,
    complete_prompt_with_continuations,
    compute_next_continuation_cap,
    fetch_model_info,
    load_api_key,
)
from biy_hard50.run_openrouter import OpenRouterRunConfig, run_openrouter_benchmark


class _MockOpenRouterServer:
    """In-process HTTP/1.1 mock OpenRouter server supporting SSE & custom handlers."""

    def __init__(self, chat_handler, models_payload: dict[str, Any] | None = None) -> None:
        self.chat_handler = chat_handler
        self.models_payload = models_payload or {
            "data": [
                {
                    "id": "mock/reasoner-1",
                    "name": "Mock Reasoner 1",
                    "context_length": 10000,
                    "top_provider": {"context_length": 10000, "max_completion_tokens": 4096},
                    "pricing": {"prompt": "0.000001", "completion": "0.000002"},
                }
            ]
        }
        self.received_requests: list[dict[str, Any]] = []
        self.received_headers: list[dict[str, str]] = []
        self._lock = threading.Lock()
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                body = json.dumps(parent.models_payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                req_json = json.loads(raw.decode("utf-8"))
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                with parent._lock:
                    call_idx = len(parent.received_requests)
                    parent.received_requests.append(req_json)
                    parent.received_headers.append(hdrs)
                parent.chat_handler(self, call_idx, req_json, hdrs)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def chat_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/v1/chat/completions"

    @property
    def models_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/v1/models"

    def __enter__(self) -> _MockOpenRouterServer:
        self._thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self._server.shutdown()
        self._server.server_close()


def _send_sse(handler: BaseHTTPRequestHandler, lines: list[str], *, gen_id: str = "gen-1") -> None:
    payload = ("\n".join(lines) + "\n\n").encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("X-Generation-Id", gen_id)
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


def test_load_api_key_env_and_permissions(tmp_path: Path) -> None:
    assert load_api_key(environ={"OPENROUTER_API_KEY": "sk-or-v1-testkey123"}) == "sk-or-v1-testkey123"

    env_file = tmp_path / ".env"
    env_file.write_text('export OPENROUTER_API_KEY="sk-or-v1-fromfile999"\n', encoding="utf-8")
    os.chmod(env_file, 0o644)
    with pytest.raises(ApiKeyError, match="chmod 600"):
        load_api_key(env_file=env_file, environ={})

    os.chmod(env_file, 0o600)
    assert load_api_key(env_file=env_file, environ={}) == "sk-or-v1-fromfile999"


def test_build_chat_body_defaults_and_opt_in_routing() -> None:
    body = build_chat_body(
        model="deepseek/deepseek-v4.1-flash-1214",
        messages=[{"role": "user", "content": "hi"}],
        reasoning_effort="max",
    )
    assert body["stream"] is True
    assert body["usage"] == {"include": True}
    assert body["tools"] == []
    assert body["tool_choice"] == "none"
    assert body["reasoning"] == {"effort": "max"}
    assert "provider" not in body
    assert "temperature" not in body

    pinned = build_chat_body(
        model="deepseek/deepseek-v4.1-flash-1214",
        messages=[{"role": "user", "content": "hi"}],
        reasoning_effort="omit",
        temperature=0.7,
        provider="modal",
        zdr=True,
    )
    assert "reasoning" not in pinned
    assert pinned["temperature"] == 0.7
    assert pinned["provider"] == {
        "only": ["modal"],
        "order": ["modal"],
        "allow_fallbacks": False,
        "zdr": True,
        "data_collection": "deny",
    }


def test_continuation_cap_clamps_for_both_context_and_integer_modes() -> None:
    # Verifies Issue 1 fix: even when configured_max_tokens exceeds remaining context,
    # compute_next_continuation_cap shrinks max_tokens to fit instead of aborting early.
    fits, cap = compute_next_continuation_cap(
        configured_max_tokens=384_000,
        context_length=1_040_000,
        next_prompt_tokens=773_000,
    )
    assert fits is True
    assert cap == 1_040_000 - 512 - 773_000

    fits_no, cap_no = compute_next_continuation_cap(
        configured_max_tokens=384_000,
        context_length=10_000,
        next_prompt_tokens=9_450,
    )
    assert fits_no is False
    assert cap_no is None


def test_sse_streaming_keepalives_reasoning_dedupe_and_retries() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if idx == 0:
            # First call: 429 with Retry-After
            body = json.dumps({"error": {"message": "rate limited"}}).encode("utf-8")
            h.send_response(429)
            h.send_header("Retry-After", "0")
            h.send_header("Content-Type", "application/json")
            h.send_header("Content-Length", str(len(body)))
            h.end_headers()
            h.wfile.write(body)
            return
        if idx == 1:
            # Second call: truncated SSE mid-JSON -> IncompleteStreamError -> retry
            _send_sse(h, [": OPENROUTER PROCESSING", 'data: {"id":"g","choices":[{"delta":{"content":"trun'])
            return
        # Third call: clean SSE with keepalives + duplicated reasoning/reasoning_details + usage
        _send_sse(
            h,
            [
                ": OPENROUTER PROCESSING",
                "",
                'data: {"id":"gen-ok","provider":"Modal","model":"mock/reasoner-1","choices":[{"delta":{"reasoning":"step 1. ","reasoning_details":[{"text":"step 1. "}]}}]}',
                "",
                'data: {"id":"gen-ok","choices":[{"delta":{"reasoning_details":[{"text":"step 2."}]}}]}',
                "",
                'data: {"id":"gen-ok","choices":[{"delta":{"content":"{\\"actions\\": [\\"U\\", \\"R\\"]}"},"finish_reason":"stop","native_finish_reason":"stop"}]}',
                "",
                'data: {"id":"gen-ok","choices":[],"usage":{"prompt_tokens":1000,"completion_tokens":250,"cost":0.0125,"completion_tokens_details":{"reasoning_tokens":230},"prompt_tokens_details":{"cached_tokens":400}}}',
                "",
                "data: [DONE]",
            ],
            gen_id="gen-ok",
        )

    with _MockOpenRouterServer(chat_handler) as srv:
        info = fetch_model_info("mock/reasoner-1", api_key="sk-or-v1-secret", models_url=srv.models_url)
        assert info.context_length == 10000
        assert info.completion_price_per_token == pytest.approx(2e-6)

        res = complete_prompt_with_continuations(
            api_key="sk-or-v1-secret",
            model="mock/reasoner-1",
            prompt="solve puzzle",
            chat_url=srv.chat_url,
            max_retries=3,
            sleep_fn=lambda _: None,
        )
        assert res.content == '{"actions": ["U", "R"]}'
        # Reasoning was NOT double-counted when both delta.reasoning & reasoning_details appeared
        assert res.reasoning == "step 1. step 2."
        assert res.input_tokens == 1000
        assert res.output_tokens == 250
        assert res.thinking_tokens == 230
        assert res.cached_tokens == 400
        assert res.cost_usd == pytest.approx(0.0125)
        assert res.provider_echo == "Modal"
        assert res.rounds == 1
        assert res.continued is False
        assert len(srv.received_requests) == 3


def test_continuation_on_length_clamps_final_round_for_integer_limit() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if idx == 0:
            # Round 1 uses 4000 prompt + 4000 completion = 8000 tokens in a 10000-context model.
            # Remaining context = 10000 - 512 - 8000 = 1488 < configured max_tokens (4000).
            _send_sse(
                h,
                [
                    'data: {"id":"g1","choices":[{"delta":{"reasoning":"thinking hard..."},"finish_reason":"length"}]}',
                    "",
                    'data: {"id":"g1","choices":[],"usage":{"prompt_tokens":4000,"completion_tokens":4000,"cost":0.02,"completion_tokens_details":{"reasoning_tokens":4000}}}',
                    "",
                    "data: [DONE]",
                ],
            )
            return
        # Round 2 must have clamped max_tokens to 1488 (not aborted!).
        _send_sse(
            h,
            [
                'data: {"id":"g2","choices":[{"delta":{"content":"{\\"actions\\": [\\"D\\"]}"},"finish_reason":"stop"}]}',
                "",
                'data: {"id":"g2","choices":[],"usage":{"prompt_tokens":8000,"completion_tokens":500,"cost":0.01,"completion_tokens_details":{"reasoning_tokens":480}}}',
                "",
                "data: [DONE]",
            ],
        )

    with _MockOpenRouterServer(chat_handler) as srv:
        res = complete_prompt_with_continuations(
            api_key="sk-or-v1-secret",
            model="mock/reasoner-1",
            prompt="puzzle",
            max_tokens=4000,
            continue_on_length=2,  # integer mode!
            context_length=10000,
            chat_url=srv.chat_url,
            sleep_fn=lambda _: None,
        )
        assert len(srv.received_requests) == 2
        assert srv.received_requests[0]["max_tokens"] == 4000
        # Clamped to 10000 - 512 - 8000 = 1488!
        assert srv.received_requests[1]["max_tokens"] == 1488
        assert res.rounds == 2
        assert res.continued is True
        assert res.finish_reason == "stop"
        assert res.content == '{"actions": ["D"]}'
        assert res.output_tokens == 4500
        assert res.thinking_tokens == 4480
        assert res.cost_usd == pytest.approx(0.03)


def test_safety_block_and_auth_error_redaction() -> None:
    def safety_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if idx == 0:
            body = json.dumps({"error": {"message": "Blocked by provider moderation / content_filter"}}).encode()
            h.send_response(403)
            h.send_header("Content-Type", "application/json")
            h.send_header("Content-Length", str(len(body)))
            h.end_headers()
            h.wfile.write(body)
            return
        # Echo key back in a 401 error to verify secret redaction
        secret = hdrs["authorization"].split(" ", 1)[1]
        body = json.dumps({"error": {"message": f"Invalid key {secret}"}}).encode()
        h.send_response(401)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    secret_key = "sk-or-v1-supersecretkey123456"
    with _MockOpenRouterServer(safety_handler) as srv:
        res = complete_prompt_with_continuations(
            api_key=secret_key,
            model="mock/reasoner-1",
            prompt="puzzle",
            chat_url=srv.chat_url,
        )
        assert res.provider_safety_block is True
        assert res.finish_reason == "content_filter"

        with pytest.raises(OpenRouterFatalError) as exc_info:
            complete_prompt_with_continuations(
                api_key=secret_key,
                model="mock/reasoner-1",
                prompt="puzzle",
                chat_url=srv.chat_url,
            )
        assert secret_key not in str(exc_info.value)
        assert "[REDACTED_API_KEY]" in str(exc_info.value)


def test_runner_resume_budget_cap_and_no_secret_on_disk(tmp_path: Path) -> None:
    prompts_dir = tmp_path / "prompts" / "prompts"
    prompts_dir.mkdir(parents=True)
    for lid in ("315level", "288level"):
        (prompts_dir / f"{lid}.txt").write_text(f"synthetic prompt for {lid}", encoding="utf-8")

    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        _send_sse(
            h,
            [
                'data: {"id":"g-run","provider":"MockProv","choices":[{"delta":{"reasoning":"plan","content":"{\\"actions\\": [\\"U\\"]}"},"finish_reason":"stop"}]}',
                "",
                'data: {"id":"g-run","choices":[],"usage":{"prompt_tokens":500,"completion_tokens":100,"cost":0.60,"completion_tokens_details":{"reasoning_tokens":80}}}',
                "",
                "data: [DONE]",
            ],
        )

    secret_key = "sk-or-v1-neverwriteon-disk-999"
    out_dir = tmp_path / "run-out"
    with _MockOpenRouterServer(chat_handler) as srv:
        # 1. Dry-run makes zero completion calls
        dry = run_openrouter_benchmark(
            OpenRouterRunConfig(
                model="mock/reasoner-1",
                output_dir=out_dir,
                prompts_dir=tmp_path / "prompts",
                level_ids=("315level", "288level"),
                samples=1,
                workers=1,
                chat_url=srv.chat_url,
                models_url=srv.models_url,
                dry_run=True,
            ),
            api_key=secret_key,
        )
        assert dry.dry_run is True
        assert dry.scheduled_draws == 2
        assert len(srv.received_requests) == 0

        # 2. Budget cap of $0.50 with 1 worker stops after draw 1 ($0.60 >= $0.50)
        s1 = run_openrouter_benchmark(
            OpenRouterRunConfig(
                model="mock/reasoner-1",
                output_dir=out_dir,
                prompts_dir=tmp_path / "prompts",
                level_ids=("315level", "288level"),
                samples=1,
                workers=1,
                budget_usd=0.50,
                chat_url=srv.chat_url,
                models_url=srv.models_url,
            ),
            api_key=secret_key,
        )
        assert s1.completed_draws == 1
        assert s1.budget_stopped is True
        assert len(srv.received_requests) == 1

        # 3. Re-running with higher budget resumes and only executes the 1 remaining draw!
        s2 = run_openrouter_benchmark(
            OpenRouterRunConfig(
                model="mock/reasoner-1",
                output_dir=out_dir,
                prompts_dir=tmp_path / "prompts",
                level_ids=("315level", "288level"),
                samples=1,
                workers=1,
                budget_usd=5.00,
                chat_url=srv.chat_url,
                models_url=srv.models_url,
            ),
            api_key=secret_key,
        )
        assert s2.reused_draws == 1
        assert s2.completed_draws == 2
        assert len(srv.received_requests) == 2
        assert s2.submissions_path is not None and s2.submissions_path.is_file()

    # Confirm API key never touched any output file
    for fp in out_dir.rglob("*"):
        if fp.is_file():
            assert secret_key not in fp.read_text(encoding="utf-8", errors="replace")


_KEY = "sk-or-v1-neverwriteon-disk-999"


def _send_error(handler: BaseHTTPRequestHandler, status: int, error: dict[str, Any], **headers: str) -> None:
    body = json.dumps({"error": error}).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    for name, value in headers.items():
        handler.send_header(name.replace("_", "-"), value)
    handler.end_headers()
    handler.wfile.write(body)


def _send_answer(handler: BaseHTTPRequestHandler, content: str = '{"actions": ["U"]}', finish: str = "stop") -> None:
    _send_sse(
        handler,
        [
            "data: " + json.dumps({"choices": [{"delta": {"content": content}, "finish_reason": finish}]}),
            "",
            "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 4000, "completion_tokens": 100, "cost": 0.5}}),
            "",
            "data: [DONE]",
        ],
    )


def _prompts(tmp_path: Path, *level_ids: str) -> Path:
    root = tmp_path / "prompts"
    (root / "prompts").mkdir(parents=True)
    for lid in level_ids:
        (root / "prompts" / f"{lid}.txt").write_text(f"synthetic prompt for {lid}", encoding="utf-8")
    return root


def test_waits_when_credits_are_only_reserved_by_running_requests() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if idx == 0:
            _send_error(h, 402, {"message": "in flight", "metadata": {"limit_source": "openrouter_in_flight_budget"}}, Retry_After="7")
        elif idx == 1:
            _send_answer(h)
        else:
            _send_error(h, 402, {"message": "Insufficient credits"})

    waited: list[float] = []
    with _MockOpenRouterServer(chat_handler) as srv:
        ask = lambda: complete_prompt_with_continuations(  # noqa: E731
            api_key=_KEY, model="m", prompt="p", chat_url=srv.chat_url, sleep_fn=waited.append
        )
        assert ask().finish_reason == "stop"
        assert waited == [7.0]
        with pytest.raises(OpenRouterFatalError, match="Insufficient credits"):
            ask()


def test_a_refused_continuation_keeps_the_answer_but_a_broken_one_does_not_count() -> None:
    refusal = {"status": 400}

    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if len(req["messages"]) == 1:
            _send_answer(h, "half an answer", finish="length")
        else:
            _send_error(h, refusal["status"], {"message": "maximum context length exceeded"})

    with _MockOpenRouterServer(chat_handler) as srv:
        ask = lambda: complete_prompt_with_continuations(  # noqa: E731
            api_key=_KEY, model="m", prompt="p", context_length=20_000, chat_url=srv.chat_url, max_retries=2, sleep_fn=lambda _: None
        )
        res = ask()
        assert (res.content, res.finish_reason, res.cost_usd) == ("half an answer", "length", 0.5)
        assert "continuation_aborted_error" in res.anomaly_flags
        assert len(srv.received_requests) == 2

        # A server that is down is not the model's fault, so this must not be saved as a wrong answer.
        refusal["status"] = 503
        with pytest.raises(OpenRouterError, match="Failed after 3 attempts"):
            ask()


def test_an_answer_that_takes_too_long_is_not_asked_for_again() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.end_headers()
        try:
            for _ in range(100):
                h.wfile.write(b": OPENROUTER PROCESSING\n\n")
                h.wfile.flush()
                time.sleep(0.02)
        except OSError:
            pass
        h.close_connection = True

    with _MockOpenRouterServer(chat_handler) as srv:
        with pytest.raises(DeadlineError):
            complete_prompt_with_continuations(
                api_key=_KEY, model="m", prompt="p", chat_url=srv.chat_url, deadline_s=0.1, sleep_fn=lambda _: None
            )
        assert len(srv.received_requests) == 1


def test_answers_made_with_other_settings_are_never_mixed(tmp_path: Path) -> None:
    prompts = _prompts(tmp_path, "315level", "288level")
    with _MockOpenRouterServer(lambda h, *_: _send_answer(h)) as srv:

        def run(**changes: Any):
            settings: dict[str, Any] = {"model": "mock/reasoner-1", "level_ids": ("315level",), "samples": 1, **changes}
            return run_openrouter_benchmark(
                OpenRouterRunConfig(
                    output_dir=tmp_path / "out", prompts_dir=prompts, chat_url=srv.chat_url, models_url=srv.models_url, **settings
                ),
                api_key=_KEY,
            )

        run()
        for other in ({"reasoning_effort": "low"}, {"temperature": 1.0}, {"provider": "modal"}, {"model": "mock/other"}):
            with pytest.raises(ValueError, match="other settings"):
                run(**other)
        with pytest.raises(ValueError, match="other settings"):
            run(level_ids=("288level",), reasoning_effort="low")
        # More levels, more tries and more workers do go on from what is there.
        more = run(level_ids=("315level", "288level"), workers=2)
        assert (more.reused_draws, more.completed_draws) == (1, 2)


def test_dry_run_needs_no_key_and_points_out_what_will_not_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    models = {"data": [{"id": "mock/reasoner-1", "context_length": 1000, "pricing": {}, "reasoning": {"supported_efforts": ["high", "low"]}}]}
    with _MockOpenRouterServer(lambda h, *_: _send_answer(h), models) as srv:
        for model, effort, warning in (
            ("mock/reasoner-1", "high", ""),
            ("mock/reasoner-1", "max", "only high, low"),
            ("mock/typo", "high", "doesn't list a model called 'mock/typo'"),
        ):
            summary = run_openrouter_benchmark(
                OpenRouterRunConfig(model=model, reasoning_effort=effort, output_dir=tmp_path / "out", models_url=srv.models_url, dry_run=True)
            )
            assert summary.scheduled_draws == 150
            said = capsys.readouterr().err
            assert warning in said if warning else said == ""
        assert srv.received_requests == []

    # A real run does need the key, and says so in one line.
    assert cli.main(["run-openrouter", "--model", "mock/reasoner-1", "--out", str(tmp_path / "out")]) == 2
    assert capsys.readouterr().err.startswith("Error: OPENROUTER_API_KEY is not set")


def test_ctrl_c_sends_no_more_questions(tmp_path: Path) -> None:
    levels = ("315level", "288level", "260level", "262level", "266level", "268level")
    prompts = _prompts(tmp_path, *levels)
    asked = threading.Event()

    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.end_headers()
        asked.set()
        try:
            for _ in range(500):
                h.wfile.write(b": OPENROUTER PROCESSING\n\n")
                h.wfile.flush()
                time.sleep(0.02)
        except OSError:
            pass
        h.close_connection = True

    with _MockOpenRouterServer(chat_handler) as srv:
        code = (
            "import signal, sys\n"
            # Jobs that a shell starts in the background ignore Ctrl+C, and so would this one.
            "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
            "from biy_hard50 import cli, run_openrouter as r\n"
            "Config = r.OpenRouterRunConfig\n"
            f"cli.OpenRouterRunConfig = lambda **k: Config(**k, chat_url={srv.chat_url!r}, models_url={srv.models_url!r})\n"
            "sys.exit(cli.main(sys.argv[1:]))\n"
        )
        args = ["run-openrouter", "--model", "mock/reasoner-1", "--prompts", str(prompts), "--out", str(tmp_path / "out"), "--samples", "1", "--workers", "2"]
        for level in levels:
            args += ["--level", level]
        src = str(Path(cli.__file__).resolve().parents[1])
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", code, *args],
            env={**os.environ, "OPENROUTER_API_KEY": _KEY, "PYTHONPATH": src},
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert asked.wait(20)
            time.sleep(0.2)
            process.send_signal(signal.SIGINT)
            _, said = process.communicate(timeout=8)
        finally:
            process.kill()
        assert process.returncode == 130
        assert "Run the same command again to go on" in said
        assert "Traceback" not in said
        assert len(srv.received_requests) <= 2


def test_every_command_exists_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Python 3.11 refuses to start with a command that is there twice, but older versions say nothing."""
    names: list[str] = []
    add = argparse._SubParsersAction.add_parser
    monkeypatch.setattr(argparse._SubParsersAction, "add_parser", lambda self, name, **k: (names.append(name), add(self, name, **k))[1])
    cli.build_parser()
    assert "run-openrouter" in names
    assert len(names) == len(set(names)), names


def test_a_wrong_game_path_is_noticed_before_anything_is_paid_for(tmp_path: Path) -> None:
    with _MockOpenRouterServer(lambda h, *_: _send_answer(h)) as srv:
        with pytest.raises(FileNotFoundError, match="no game at"):
            run_openrouter_benchmark(
                OpenRouterRunConfig(
                    model="mock/reasoner-1", output_dir=tmp_path / "out", prompts_dir=_prompts(tmp_path, "315level"), level_ids=("315level",),
                    game_path=tmp_path / "typo", chat_url=srv.chat_url, models_url=srv.models_url,
                ),
                api_key=_KEY,
            )
        assert srv.received_requests == []


def test_a_later_round_never_asks_for_more_than_the_host_allows() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if req.get("max_tokens", 0) > 4096:
            _send_error(h, 404, {"message": "No endpoints found that support this response length"})
        elif idx < 2:
            _send_answer(h, "thinking ", finish="length")
        else:
            _send_answer(h)

    with _MockOpenRouterServer(chat_handler) as srv:
        res = complete_prompt_with_continuations(
            api_key=_KEY, model="m", prompt="p", context_length=1_000_000, chat_url=srv.chat_url, sleep_fn=lambda _: None
        )
        assert (res.rounds, res.finish_reason) == (3, "stop")
        assert all("max_tokens" not in r for r in srv.received_requests)


@pytest.mark.parametrize("in_stream", [False, True])
def test_errors_with_a_meaning_of_their_own(in_stream: bool) -> None:
    error: dict[str, Any] = {}

    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if error["only_later_rounds"] and len(req["messages"]) == 1:
            _send_answer(h, "half an answer", finish="length")
        elif in_stream:
            _send_sse(h, ["data: " + json.dumps({"error": error["body"], "choices": []})])
        else:
            _send_error(h, error["body"]["code"], error["body"])

    with _MockOpenRouterServer(chat_handler) as srv:
        ask = lambda: complete_prompt_with_continuations(  # noqa: E731
            api_key=_KEY, model="m", prompt="p", context_length=1_000_000, chat_url=srv.chat_url, sleep_fn=lambda _: None
        )
        # A content filter is a result, not a reason to stop the run or to ask again.
        for kind in ("content_policy_violation", "refusal"):
            error.update(only_later_rounds=False, body={"code": 403, "message": "Blocked", "metadata": {"error_type": kind}})
            srv.received_requests.clear()
            assert ask().provider_safety_block
            assert len(srv.received_requests) == 1
        # An answer that can't go on keeps what it has.
        error.update(only_later_rounds=True, body={"code": 400, "message": "Too long"})
        srv.received_requests.clear()
        assert ask().content == "half an answer"
        assert len(srv.received_requests) == 2


def test_a_complete_answer_survives_a_connection_that_breaks_after_it() -> None:
    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Content-Length", "100000")
        h.end_headers()
        for half in ("\\ud83d", "\\ude00"):
            h.wfile.write(f'data: {{"choices":[{{"delta":{{"content":"{half}"}},"finish_reason":"stop"}}]}}\n\n'.encode())
        h.wfile.write(b"data: [DONE]\n\n")
        h.wfile.flush()
        time.sleep(0.5)
        h.close_connection = True

    with _MockOpenRouterServer(chat_handler) as srv:
        res = complete_prompt_with_continuations(
            api_key=_KEY, model="m", prompt="p", chat_url=srv.chat_url, idle_read_timeout_s=0.3, sleep_fn=lambda _: None
        )
        assert res.content == "\U0001f600"
        assert len(srv.received_requests) == 1


def test_a_key_that_cannot_be_sent_is_not_shown() -> None:
    with pytest.raises(ApiKeyError) as refused:
        load_api_key(environ={"OPENROUTER_API_KEY": f"{_KEY}\nsecond line"})
    assert _KEY not in str(refused.value)


def test_budget_counts_rounds_of_answers_that_fail_later(tmp_path: Path) -> None:
    levels = ("315level", "288level", "260level", "262level")

    def chat_handler(h: BaseHTTPRequestHandler, idx: int, req: dict[str, Any], hdrs: dict[str, str]) -> None:
        if len(req["messages"]) == 1:
            _send_answer(h, "half", finish="length")
        else:
            _send_error(h, 503, {"message": "down"})

    with _MockOpenRouterServer(chat_handler) as srv:
        summary = run_openrouter_benchmark(
            OpenRouterRunConfig(
                model="mock/reasoner-1", output_dir=tmp_path / "out", prompts_dir=_prompts(tmp_path, *levels), level_ids=levels,
                samples=1, workers=1, max_retries=0, budget_usd=0.9, chat_url=srv.chat_url, models_url=srv.models_url,
            ),
            api_key=_KEY,
        )
    assert (summary.failed_draws, summary.budget_stopped, summary.total_cost_usd) == (2, True, 1.0)


def _verdict(sub: ReplaySubmission, outcome: str) -> ReplayVerdict:
    fields: dict[str, Any] = dict.fromkeys(ReplayVerdict.__dataclass_fields__)
    fields.update(
        level_id=sub.level_id, sample_index=sub.sample_index, outcome=outcome, won=False, evaluator_id12="x", evaluated_at="now",
        replay_seconds=0.0, replay_error="Xvfb is required" if outcome == "infrastructure_error" else None,
    )
    return ReplayVerdict(**fields)


def test_runner_checks_before_it_pays_and_reports_a_replay_that_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts = _prompts(tmp_path, *(spec.level_id for spec in hard50_levels()))
    game = tmp_path / "game"
    game.mkdir()
    outcome = {"now": "infrastructure_error"}
    monkeypatch.setattr(run_openrouter, "replay_submissions", lambda _, subs, **__: [_verdict(s, outcome["now"]) for s in subs])

    with _MockOpenRouterServer(lambda h, *_: _send_answer(h)) as srv:

        def run(**changes: Any):
            settings: dict[str, Any] = {"output_dir": tmp_path / "out", "level_ids": ("315level",), "samples": 1, "game_path": game, **changes}
            return run_openrouter_benchmark(
                OpenRouterRunConfig(model="mock/reasoner-1", prompts_dir=prompts, chat_url=srv.chat_url, models_url=srv.models_url, **settings),
                api_key=_KEY,
            )

        with pytest.raises(GameSourceError):
            run()
        with pytest.raises(ValueError, match="slug"):
            run(slug="Mock Reasoner 1")
        assert srv.received_requests == []

        monkeypatch.setattr(run_openrouter, "resolve_game_source", lambda *_, **__: None)
        assert run().replay_errors == 1
        assert "couldn't replay 1 of 1 answers" in capsys.readouterr().err
        outcome["now"] = "not_solved"
        assert run().replay_errors == 0

        # Another prompt for the same level is another question.
        (prompts / "prompts" / "315level.txt").write_text("a newer prompt", encoding="utf-8")
        with pytest.raises(ValueError, match="another prompt"):
            run()

        # A complete run is ready for add-model.
        capsys.readouterr()
        full = run(output_dir=tmp_path / "full", level_ids=None, samples=3)
        assert full.completed_draws == 150
        assert "add-model won't accept" not in capsys.readouterr().err


def test_ctrl_c_ends_the_replay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    replayed: list[str] = []

    class Worker:
        def __init__(self, *_: Any, **__: Any) -> None: ...

        def drop_game(self) -> None: ...

        def run_one(self, sub: ReplaySubmission, actions: tuple[str, ...]) -> ReplayVerdict:
            replayed.append(sub.level_id)
            time.sleep(0.05)
            return _verdict(sub, "not_solved")

    def interrupted(futures: Any):
        yield next(iter(futures))
        raise KeyboardInterrupt

    monkeypatch.setattr(evaluate, "_WorkerState", Worker)
    monkeypatch.setattr(evaluate, "resolve_game_source", lambda *_, **__: type("Game", (), {"game_root": tmp_path}))
    monkeypatch.setattr(evaluate, "as_completed", interrupted)
    subs = [ReplaySubmission(level_id=spec.level_id, sample_index=0, answer='{"actions": ["U"]}') for spec in hard50_levels()]
    with pytest.raises(KeyboardInterrupt):
        replay_submissions(tmp_path, subs, workers=1)
    assert len(replayed) < 10
