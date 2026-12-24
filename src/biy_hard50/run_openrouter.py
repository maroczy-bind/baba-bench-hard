"""Concurrent, resumable OpenRouter evaluation runner for Baba Bench Hard v1."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from typing import Any

from .config import (
    BENCHMARK_ID,
    PROMPT_TEMPLATE_V5,
    REFERENCE_GAME_VERSION,
    SAMPLES_PER_LEVEL,
)
from .evaluate import (
    EvaluatorIdentity,
    ReplaySubmission,
    ReplayVerdict,
    replay_submissions,
)
from .extract import extract_hard50_prompts
from .game_source import Hard50LevelSpec, hard50_levels, resolve_game_source
from .openrouter import (
    CHAT_URL,
    DEFAULT_DEADLINE_S,
    MODELS_URL,
    ApiKeyError,
    CompletionResult,
    ModelInfo,
    OpenRouterError,
    OpenRouterFatalError,
    complete_prompt_with_continuations,
    fetch_model_info,
    load_api_key,
    redact_secret,
)
from .results_schema import (
    MODEL_DRAWS_SCHEMA,
    MODEL_METADATA_SCHEMA,
    SLUG_RE,
    compute_model_metrics,
    validate_model_payload,
)


def _slugify(model_id: str, effort: str) -> str:
    base = model_id.split("/")[-1].lower()
    base = re.sub(r"[^a-z0-9._-]+", "-", base).strip("-")
    if effort and effort != "omit":
        slug = f"{base}-{effort.lower()}"
    else:
        slug = base
    return re.sub(r"-{2,}", "-", slug)


def _default_family(model_id: str) -> str:
    if "/" in model_id:
        prefix = model_id.split("/", 1)[0]
        return prefix.replace("-", " ").title()
    return "OpenRouter"


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.write("\n")
        Path(tmp_name).replace(path)
    except BaseException:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


@dataclass(frozen=True)
class OpenRouterRunConfig:
    model: str
    output_dir: Path
    prompts_dir: Path | None = None
    game_path: Path | None = None
    samples: int = SAMPLES_PER_LEVEL
    level_ids: tuple[str, ...] | None = None
    workers: int = 8
    replay_workers: int = 2
    reasoning_effort: str = "max"
    max_tokens: int | None = None
    temperature: float | None = None
    provider: str | None = None
    zdr: bool = False
    data_collection_deny: bool = False
    continue_on_length: str | int = "context"
    context_length: int | None = None
    budget_usd: float | None = None
    max_retries: int = 5
    connect_timeout_s: float = 30.0
    idle_read_timeout_s: float = 180.0
    deadline_s: float = DEFAULT_DEADLINE_S
    env_file: Path | None = None
    chat_url: str = CHAT_URL
    models_url: str = MODELS_URL
    dry_run: bool = False
    skip_replay: bool = False
    strict_481d: bool = False
    use_xvfb: bool = True
    slug: str | None = None
    display_name: str | None = None
    family: str | None = None


@dataclass(frozen=True)
class OpenRouterRunSummary:
    model: str
    slug: str
    output_dir: Path
    dry_run: bool
    scheduled_draws: int
    completed_draws: int
    reused_draws: int
    failed_draws: int
    budget_stopped: bool
    total_cost_usd: float
    model_info: ModelInfo
    submissions_path: Path | None = None
    verdicts_path: Path | None = None
    model_bundle_dir: Path | None = None
    solved_levels: int | None = None
    winning_draws: int | None = None
    replay_errors: int = 0


def _select_levels(level_ids: Sequence[str] | None) -> tuple[Hard50LevelSpec, ...]:
    all_levels = hard50_levels()
    if not level_ids:
        return all_levels
    by_id = {spec.level_id: spec for spec in all_levels}
    out: list[Hard50LevelSpec] = []
    seen: set[str] = set()
    for lid in level_ids:
        if lid not in by_id:
            raise ValueError(f"Unknown Baba Bench Hard level_id {lid!r}")
        if lid not in seen:
            seen.add(lid)
            out.append(by_id[lid])
    return tuple(out)


def _answer_settings(cfg: OpenRouterRunConfig) -> dict[str, Any]:
    """What an answer depends on besides the prompt. Answers made with other settings must not end up in one result."""
    return {
        "reasoning_effort": cfg.reasoning_effort,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "provider": cfg.provider,
        "continue_on_length": cfg.continue_on_length,
        "context_length": cfg.context_length,
    }


def _refuse_other_settings(cfg: OpenRouterRunConfig, raw: dict[str, Any], path: Path) -> None:
    now = {"model": cfg.model, **_answer_settings(cfg)}
    before = {"model": raw.get("model"), **(raw.get("settings") or {})}
    changed = [f"{k} was {before[k]!r} and is now {v!r}" for k, v in now.items() if k in before and before[k] != v]
    if changed:
        raise ValueError(
            f"{path.parent.parent} already has answers made with other settings ({'; '.join(changed)}). "
            "Use another --output for this run."
        )


def _resolve_prompts(
    cfg: OpenRouterRunConfig,
    selected: Sequence[Hard50LevelSpec],
    log,
) -> dict[str, str]:
    """Load extracted /5 prompts, auto-extracting from --game if needed."""
    prompts_root = (cfg.prompts_dir or cfg.output_dir / "prompts").expanduser().resolve()

    def _prompt_file(root: Path, lid: str) -> Path:
        nested = root / "prompts" / f"{lid}.txt"
        if nested.is_file():
            return nested
        return root / f"{lid}.txt"

    missing = [spec.level_id for spec in selected if not _prompt_file(prompts_root, spec.level_id).is_file()]
    if missing:
        if cfg.game_path is None:
            raise FileNotFoundError(
                f"Missing {len(missing)} extracted prompt file(s) under {prompts_root} "
                f"(e.g. {missing[0]}.txt). Run 'biy-hard50 extract-prompts' first or pass --game."
            )
        print(f"Extracting {len(missing)} prompts from the game", file=log, flush=True)
        extract_hard50_prompts(
            cfg.game_path,
            prompts_root,
            level_ids=missing,
            strict_481d=cfg.strict_481d,
            use_xvfb=cfg.use_xvfb,
        )

    prompts: dict[str, str] = {}
    for spec in selected:
        p = _prompt_file(prompts_root, spec.level_id)
        prompts[spec.level_id] = p.read_text(encoding="utf-8")
    other = [
        spec.level_id
        for spec in selected
        if hashlib.sha256(prompts[spec.level_id].encode("utf-8")).hexdigest() != spec.reference_481d_prompt_sha256
    ]
    if other:
        print(
            f"Warning: {len(other)} of {len(selected)} prompts differ from the published ones (e.g. {other[0]}), "
            f"so the results won't be fully comparable. The published runs used version {REFERENCE_GAME_VERSION} of the game.",
            file=log,
        )
    return prompts


def _draw_record_from_raw_and_verdict(
    spec: Hard50LevelSpec,
    sample_index: int,
    raw: dict[str, Any],
    verdict: ReplayVerdict,
) -> dict[str, Any]:
    won = bool(verdict.won)
    win_idx = verdict.win_step_index
    moves_to_win = (
        (win_idx + 1)
        if (won and win_idx is not None)
        else (verdict.executed_actions if won else None)
    )
    answer = str(raw.get("answer") or "")
    rec: dict[str, Any] = {
        "level_id": spec.level_id,
        "name": spec.name,
        "sample_index": sample_index,
        "outcome": verdict.outcome,
        "won": won,
        "requested_actions": verdict.requested_actions,
        "executed_actions": verdict.executed_actions,
        "moves_to_win": moves_to_win,
        "win_step_index": win_idx if won else None,
        "stop_reason": verdict.stop_reason,
        "action_digest": verdict.action_digest,
        "input_tokens": raw.get("input_tokens"),
        "output_tokens": raw.get("output_tokens"),
        "thinking_tokens": raw.get("thinking_tokens"),
        "cached_tokens": raw.get("cached_tokens"),
        "cache_write_tokens": raw.get("cache_write_tokens"),
        "reasoning_bytes": raw.get("reasoning_bytes"),
        "wall_seconds": raw.get("wall_seconds"),
        "cost_usd": raw.get("cost_usd"),
        "cost_source": "openrouter" if raw.get("cost_usd") is not None else None,
        "finish_reason": raw.get("finish_reason"),
        "native_finish_reason": raw.get("native_finish_reason"),
        "rounds": raw.get("rounds", 1),
        "continued": bool(raw.get("continued", False)),
        "route": raw.get("route"),
        "provider_echo": raw.get("provider_echo"),
        "model_echo": raw.get("model_echo"),
        "evaluator_id12": verdict.evaluator_id12,
        "game_version": verdict.game_version or REFERENCE_GAME_VERSION,
        "evaluated_at": verdict.evaluated_at,
        "anomaly_flags": list(raw.get("anomaly_flags") or []),
        "answer": answer,
        "answer_chars": len(answer),
        "redacted": False,
    }
    if verdict.level_transformation is not None:
        rec["level_transformation"] = dict(verdict.level_transformation)
    return rec


def run_openrouter_benchmark(
    cfg: OpenRouterRunConfig,
    *,
    api_key: str | None = None,
    progress_stream=None,
) -> OpenRouterRunSummary:
    """Run Baba Bench Hard prompts through OpenRouter with resume, budget cap, and optional replay."""

    log = progress_stream if progress_stream is not None else sys.stderr
    selected = _select_levels(cfg.level_ids)
    out_root = cfg.output_dir.expanduser().resolve()
    raw_dir = out_root / "raw"
    slug = cfg.slug or _slugify(cfg.model, cfg.reasoning_effort)
    display_name = cfg.display_name or cfg.model
    if not SLUG_RE.match(slug):
        raise ValueError(f"{slug!r} can't be used as a slug. Use only a-z, 0-9, '.', '_' and '-', such as mistral-5-nano-max.")

    try:
        key = api_key if api_key is not None else load_api_key(env_file=cfg.env_file)
    except ApiKeyError:
        # The list of models and prices is public.
        if not cfg.dry_run or cfg.env_file is not None:
            raise
        key = ""

    try:
        model_info = fetch_model_info(
            cfg.model,
            api_key=key,
            models_url=cfg.models_url,
            timeout_s=cfg.connect_timeout_s,
        )
    except (OpenRouterError, OSError, http.client.HTTPException, ValueError) as exc:
        print(
            f"Warning: could not fetch OpenRouter model metadata ({redact_secret(str(exc), key)}); continuing.",
            file=log,
        )
        model_info = ModelInfo(model_id=cfg.model)
    else:
        if not model_info.listed:
            print(f"Warning: OpenRouter doesn't list a model called {cfg.model!r}.", file=log)
        elif cfg.reasoning_effort != "omit" and model_info.supported_efforts and cfg.reasoning_effort not in model_info.supported_efforts:
            print(
                f"Warning: {cfg.model} doesn't support reasoning effort {cfg.reasoning_effort!r}, "
                f"only {', '.join(model_info.supported_efforts)}.",
                file=log,
            )

    effective_context = cfg.context_length or model_info.context_length
    slots = [(spec, si) for spec in selected for si in range(cfg.samples)]

    # Check already completed draws for resume / dry-run reporting.
    existing_raw: dict[tuple[str, int], dict[str, Any]] = {}
    wanted = {(spec.level_id, si) for spec, si in slots}
    for rp in sorted(raw_dir.glob("*_d*.json")):
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("status") == "ok":
            # Also for levels that this run doesn't ask for: they belong to the same result.
            _refuse_other_settings(cfg, data, rp)
            slot = (data.get("level_id"), data.get("sample_index"))
            if slot in wanted:
                existing_raw[slot] = data

    if cfg.dry_run:
        spent = sum(float(d.get("cost_usd") or 0.0) for d in existing_raw.values())
        return OpenRouterRunSummary(
            model=cfg.model,
            slug=slug,
            output_dir=out_root,
            dry_run=True,
            scheduled_draws=len(slots),
            completed_draws=len(existing_raw),
            reused_draws=len(existing_raw),
            failed_draws=0,
            budget_stopped=False,
            total_cost_usd=round(spent, 6),
            model_info=model_info,
        )

    if cfg.game_path is not None and not cfg.game_path.expanduser().exists():
        # Not after hours of paid answers.
        raise FileNotFoundError(f"There is no game at {cfg.game_path}")
    if cfg.game_path is not None and not cfg.skip_replay:
        resolve_game_source(cfg.game_path, strict_481d=cfg.strict_481d)
    prompts = _resolve_prompts(cfg, selected, log)
    prompt_hashes = {lid: hashlib.sha256(text.encode("utf-8")).hexdigest() for lid, text in prompts.items()}
    for (lid, si), data in existing_raw.items():
        if data.get("prompt_sha256", prompt_hashes[lid]) != prompt_hashes[lid]:
            raise ValueError(
                f"The answer in {raw_dir / f'{lid}_d{si}.json'} was made with another prompt. Use another --output for this run."
            )
    out_root.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    pending = [(spec, si) for spec, si in slots if (spec.level_id, si) not in existing_raw]
    spend_lock = threading.Lock()
    stop_event = threading.Event()  # No new questions; the ones on their way are finished.
    abort_event = threading.Event()  # Those are cut off too.
    budget_stopped = False
    fatal_error: BaseException | None = None
    cumulative_cost = sum(float(d.get("cost_usd") or 0.0) for d in existing_raw.values())
    failed_count = 0
    results_by_slot: dict[tuple[str, int], dict[str, Any]] = dict(existing_raw)

    def _add_cost(usd: float) -> None:
        nonlocal cumulative_cost
        with spend_lock:
            cumulative_cost += usd

    def _run_one(spec: Hard50LevelSpec, si: int) -> tuple[tuple[str, int], dict[str, Any] | None, BaseException | None]:
        nonlocal budget_stopped
        with spend_lock:
            if stop_event.is_set():
                return (spec.level_id, si), None, None
            if cfg.budget_usd is not None and cumulative_cost >= cfg.budget_usd:
                budget_stopped = True
                stop_event.set()
                return (spec.level_id, si), None, None

        try:
            comp: CompletionResult = complete_prompt_with_continuations(
                api_key=key,
                model=cfg.model,
                prompt=prompts[spec.level_id],
                max_tokens=cfg.max_tokens,
                temperature=cfg.temperature,
                reasoning_effort=cfg.reasoning_effort,
                provider=cfg.provider,
                zdr=cfg.zdr,
                data_collection_deny=cfg.data_collection_deny,
                continue_on_length=cfg.continue_on_length,
                context_length=effective_context,
                max_retries=cfg.max_retries,
                chat_url=cfg.chat_url,
                connect_timeout_s=cfg.connect_timeout_s,
                idle_read_timeout_s=cfg.idle_read_timeout_s,
                deadline_s=cfg.deadline_s,
                sleep_fn=abort_event.wait,
                should_stop=abort_event.is_set,
                on_cost=_add_cost,
                on_retry=lambda why: print(f"  RETRY {spec.level_id} d{si}: {why}", file=log, flush=True),
            )
        except OpenRouterFatalError as exc:
            stop_event.set()
            return (spec.level_id, si), None, exc
        except BaseException as exc:  # noqa: BLE001
            return (spec.level_id, si), None, exc

        raw_payload: dict[str, Any] = {
            "schema": "biy-hard50-openrouter-draw/1",
            "status": "ok",
            "model": cfg.model,
            "level_id": spec.level_id,
            "name": spec.name,
            "sample_index": si,
            "settings": _answer_settings(cfg),
            "prompt_sha256": prompt_hashes[spec.level_id],
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "answer": comp.content,
            "reasoning": comp.reasoning,
            "reasoning_bytes": len(comp.reasoning.encode("utf-8")) if comp.reasoning else 0,
            "input_tokens": comp.input_tokens,
            "output_tokens": comp.output_tokens,
            "thinking_tokens": comp.thinking_tokens,
            "cached_tokens": comp.cached_tokens,
            "cache_write_tokens": comp.cache_write_tokens,
            "cost_usd": comp.cost_usd,
            "wall_seconds": comp.wall_seconds,
            "finish_reason": comp.finish_reason,
            "native_finish_reason": comp.native_finish_reason,
            "provider_safety_block": comp.provider_safety_block,
            "rounds": comp.rounds,
            "continued": comp.continued,
            "per_round": comp.per_round,
            "route": f"openrouter/{cfg.provider}" if cfg.provider else "openrouter/auto",
            "provider_echo": comp.provider_echo,
            "model_echo": comp.model_echo,
            "generation_id": comp.generation_id,
            "anomaly_flags": comp.anomaly_flags,
        }
        _atomic_write_json(raw_dir / f"{spec.level_id}_d{si}.json", raw_payload)
        return (spec.level_id, si), raw_payload, None

    if pending:
        n_workers = max(1, min(int(cfg.workers), len(pending)))
        print(
            f"Asking {cfg.model} for {len(pending)} answers, {n_workers} at a time"
            + (f" ({len(existing_raw)} are already there)" if existing_raw else ""),
            file=log,
            flush=True,
        )
        pool = ThreadPoolExecutor(max_workers=n_workers)
        try:
            futures = {pool.submit(_run_one, spec, si): (spec, si) for spec, si in pending}
            for fut in as_completed(futures):
                slot_key, payload, err = fut.result()
                if err is not None:
                    if isinstance(err, OpenRouterFatalError) and fatal_error is None:
                        fatal_error = err
                    failed_count += 1
                    print(
                        f"  ERROR {slot_key[0]} d{slot_key[1]}: {redact_secret(str(err), key)}",
                        file=log,
                        flush=True,
                    )
                elif payload is not None:
                    results_by_slot[slot_key] = payload
                    cost_s = f"${payload['cost_usd']:.4f}" if payload.get("cost_usd") is not None else "n/a"
                    print(
                        f"  DONE {slot_key[0]:8s} d{slot_key[1]}  "
                        f"out={payload.get('output_tokens')}  "
                        f"wall={payload.get('wall_seconds')}s  "
                        f"rounds={payload.get('rounds')}  "
                        f"finish={payload.get('finish_reason')}  "
                        f"cost={cost_s}",
                        file=log,
                        flush=True,
                    )
        except BaseException:
            # Ctrl+C: without this the pool would go on and ask all the remaining questions.
            stop_event.set()
            abort_event.set()
            print("Stopping. This can take up to 3 minutes if a provider doesn't react.", file=log, flush=True)
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    if fatal_error is not None:
        raise fatal_error

    # Write submissions.jsonl for all completed draws in canonical order.
    submissions_path = out_root / "submissions.jsonl"
    ordered_slots = [(spec, si) for spec, si in slots if (spec.level_id, si) in results_by_slot]
    with submissions_path.open("w", encoding="utf-8") as f:
        for spec, si in ordered_slots:
            raw = results_by_slot[(spec.level_id, si)]
            f.write(
                json.dumps(
                    {
                        "level_id": spec.level_id,
                        "sample_index": si,
                        "answer": raw.get("answer", ""),
                        "finish_reason": raw.get("finish_reason"),
                        "provider_safety_block": bool(raw.get("provider_safety_block", False)),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    verdicts_path: Path | None = None
    model_bundle_dir: Path | None = None
    solved_levels: int | None = None
    winning_draws: int | None = None
    replay_errors = 0

    if cfg.game_path is not None and not cfg.skip_replay and ordered_slots:
        subs = [
            ReplaySubmission(
                level_id=spec.level_id,
                sample_index=si,
                answer=str(results_by_slot[(spec.level_id, si)].get("answer") or ""),
                finish_reason=results_by_slot[(spec.level_id, si)].get("finish_reason"),
                provider_safety_block=bool(
                    results_by_slot[(spec.level_id, si)].get("provider_safety_block", False)
                ),
            )
            for spec, si in ordered_slots
        ]
        print(f"Replaying {len(subs)} answers in the game", file=log, flush=True)
        verdicts = replay_submissions(
            cfg.game_path,
            subs,
            workers=cfg.replay_workers,
            strict_481d=cfg.strict_481d,
            use_xvfb=cfg.use_xvfb,
        )
        verdicts_path = out_root / "verdicts.json"
        _atomic_write_json(
            verdicts_path,
            {
                "schema": "biy-hard50-replay-verdicts/1",
                "count": len(verdicts),
                "solved": sum(1 for v in verdicts if v.won),
                "verdicts": [v.to_dict() for v in verdicts],
            },
        )
        failed_replays = [v for v in verdicts if v.outcome == "infrastructure_error"]
        replay_errors = len(failed_replays)
        if failed_replays:
            print(
                f"Warning: the game couldn't replay {replay_errors} of {len(verdicts)} answers, so the results are incomplete. "
                f"The first error was: {failed_replays[0].replay_error}",
                file=log,
            )
        winning_draws = sum(1 for v in verdicts if v.won)
        solved_levels = len({v.level_id for v in verdicts if v.won})

        # Build metadata.json + draws.json bundle (answers + metadata only; no raw thinking/prompts).
        draw_records = [
            _draw_record_from_raw_and_verdict(
                spec, si, results_by_slot[(spec.level_id, si)], v
            )
            for (spec, si), v in zip(ordered_slots, verdicts)
        ]
        prov_label = f"OpenRouter ({cfg.provider})" if cfg.provider else "OpenRouter"
        ev_id = verdicts[0].evaluator_id12 if verdicts else EvaluatorIdentity().evaluator_id12()
        metadata: dict[str, Any] = {
            "schema": MODEL_METADATA_SCHEMA,
            "slug": slug,
            "display_name": display_name,
            "model_id": cfg.model,
            "family": cfg.family or _default_family(cfg.model),
            "effort": cfg.reasoning_effort if cfg.reasoning_effort != "omit" else "default",
            "provider": prov_label,
            "harness": "openrouter-api",
            "temperature": cfg.temperature if cfg.temperature is not None else "default",
            "prompt_template_version": PROMPT_TEMPLATE_V5,
            "evaluator_id12": ev_id,
            "reference_game_version": REFERENCE_GAME_VERSION,
            "reasoning_included": False,
            "notes": "",
            "metrics": compute_model_metrics(draw_records),
        }
        draws_doc: dict[str, Any] = {
            "schema": MODEL_DRAWS_SCHEMA,
            "slug": slug,
            "draws": draw_records,
        }
        model_bundle_dir = out_root / "model"
        _atomic_write_json(model_bundle_dir / "metadata.json", metadata)
        _atomic_write_json(model_bundle_dir / "draws.json", draws_doc)

        # A full 50x3 run is ready for add-model, unless something in it isn't allowed there.
        if cfg.samples == SAMPLES_PER_LEVEL and len(selected) == len(hard50_levels()) == len(draw_records) // SAMPLES_PER_LEVEL:
            errs = validate_model_payload(metadata, draws_doc)
            if errs:
                print(f"Warning: add-model won't accept {model_bundle_dir}: {'; '.join(errs[:5])}", file=log)

    _atomic_write_json(
        out_root / "run_manifest.json",
        {
            "schema": "biy-hard50-openrouter-run/1",
            "benchmark_id": BENCHMARK_ID,
            "model": cfg.model,
            "slug": slug,
            "reasoning_effort": cfg.reasoning_effort,
            "max_tokens": cfg.max_tokens,
            "temperature": cfg.temperature,
            "provider": cfg.provider,
            "zdr": cfg.zdr,
            "continue_on_length": cfg.continue_on_length,
            "context_length": effective_context,
            "scheduled_draws": len(slots),
            "completed_draws": len(results_by_slot),
            "reused_draws": len(existing_raw),
            "failed_draws": failed_count,
            "budget_stopped": budget_stopped,
            "total_cost_usd": round(cumulative_cost, 6),
            "solved_levels": solved_levels,
            "winning_draws": winning_draws,
        },
    )

    return OpenRouterRunSummary(
        model=cfg.model,
        slug=slug,
        output_dir=out_root,
        dry_run=False,
        scheduled_draws=len(slots),
        completed_draws=len(results_by_slot),
        reused_draws=len(existing_raw),
        failed_draws=failed_count,
        budget_stopped=budget_stopped,
        total_cost_usd=round(cumulative_cost, 6),
        model_info=model_info,
        submissions_path=submissions_path,
        verdicts_path=verdicts_path,
        model_bundle_dir=model_bundle_dir,
        solved_levels=solved_levels,
        winning_draws=winning_draws,
        replay_errors=replay_errors,
    )


__all__ = [
    "OpenRouterRunConfig",
    "OpenRouterRunSummary",
    "run_openrouter_benchmark",
]
