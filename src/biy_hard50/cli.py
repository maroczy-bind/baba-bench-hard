"""Command-line interface for Baba Bench Hard v1."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from .config import REFERENCE_GAME_VERSION
from .evaluate import ReplaySubmission, replay_submissions
from .extract import ExtractionError, extract_hard50_prompts
from .game_source import GameSourceError
from .native import NativeError
from .openrouter import DEFAULT_DEADLINE_S, REASONING_EFFORTS, OpenRouterError
from .results_schema import add_model, rebuild_summary, validate_model_payload
from .run_openrouter import OpenRouterRunConfig, run_openrouter_benchmark


def _load_submissions(path: Path) -> list[ReplaySubmission]:
    """Load submissions from JSONL, JSON array, or a directory of <level>_d<0|1|2>.txt files."""

    submissions: list[ReplaySubmission] = []
    if path.is_file():
        text = path.read_text(encoding="utf-8").strip()
        if path.suffix == ".jsonl" or (text and not text.startswith("[") and not text.startswith("{")):
            records = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            parsed = json.loads(text)
            records = parsed["draws"] if isinstance(parsed, dict) and "draws" in parsed else parsed
        for rec in records:
            submissions.append(
                ReplaySubmission(
                    level_id=str(rec["level_id"]),
                    sample_index=int(rec.get("sample_index", 0)),
                    answer=str(rec.get("answer") or rec.get("content") or ""),
                    finish_reason=rec.get("finish_reason"),
                    provider_safety_block=bool(rec.get("provider_safety_block", False)),
                )
            )
    elif path.is_dir():
        for fp in sorted(path.glob("*.txt")):
            stem = fp.stem
            if "_d" in stem:
                lid, idx_str = stem.rsplit("_d", 1)
                sample_index = int(idx_str)
            else:
                lid, sample_index = stem, 0
            submissions.append(
                ReplaySubmission(
                    level_id=lid,
                    sample_index=sample_index,
                    answer=fp.read_text(encoding="utf-8"),
                )
            )
    else:
        raise FileNotFoundError(f"Submissions path does not exist: {path}")
    return submissions


def _cmd_extract_prompts(args: argparse.Namespace) -> int:
    summary = extract_hard50_prompts(
        args.game_path,
        args.output,
        level_ids=args.level or None,
        cache_dir=args.cache_dir,
        strict_481d=args.strict_481d,
        use_xvfb=not args.no_xvfb,
        write_observations=args.write_observations,
    )
    print(
        f"Extracted {len(summary.levels)} Baba Bench Hard /5 prompts to {summary.output_dir} "
        f"(game_version={summary.game_version!r}, "
        f"481d_prompt_matches={summary.matched_481d_count}/{len(summary.levels)})"
    )
    for w in summary.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    submissions = _load_submissions(Path(args.responses))
    verdicts = replay_submissions(
        args.game_path,
        submissions,
        workers=args.workers,
        cache_dir=args.cache_dir,
        strict_481d=args.strict_481d,
        use_xvfb=not args.no_xvfb,
        deduplicate=not args.no_dedupe,
    )
    out_path = Path(args.output).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "biy-hard50-replay-verdicts/1",
        "count": len(verdicts),
        "solved": sum(1 for v in verdicts if v.won),
        "verdicts": [v.to_dict() for v in verdicts],
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"Replayed {len(verdicts)} submissions -> {payload['solved']} solved; wrote {out_path}"
    )
    failed = [v for v in verdicts if v.outcome == "infrastructure_error"]
    if failed:
        print(f"WARNING: the game couldn't replay {len(failed)} of them. The first error was: {failed[0].replay_error}", file=sys.stderr)
        return 1
    return 0


def _cmd_add_model(args: argparse.Namespace) -> int:
    summary = add_model(
        args.source,
        args.results_dir,
        overwrite=args.overwrite,
    )
    print(
        f"Added model from {args.source}. Rebuilt {args.results_dir} "
        f"({summary['model_count']} models, {summary['total_draws']} observed draws)."
    )
    return 0


def _cmd_rebuild_summary(args: argparse.Namespace) -> int:
    summary = rebuild_summary(args.results_dir)
    print(
        f"Rebuilt unified results in {args.results_dir}: "
        f"{summary['model_count']} models, {summary['total_draws']} observed draws."
    )
    return 0


def _cmd_verify_results(args: argparse.Namespace) -> int:
    models_root = Path(args.results_dir).expanduser().resolve() / "models"
    total = 0
    failed = 0
    for model_dir in sorted(p for p in models_root.iterdir() if p.is_dir()):
        total += 1
        meta = json.loads((model_dir / "metadata.json").read_text(encoding="utf-8"))
        draws = json.loads((model_dir / "draws.json").read_text(encoding="utf-8"))
        errs = validate_model_payload(meta, draws)
        if errs:
            failed += 1
            print(f"FAIL {model_dir.name}: {errs}", file=sys.stderr)
    if failed:
        print(f"Verified {total} models: {failed} failed.", file=sys.stderr)
        return 1
    print(f"Verified {total} models: all clean (schema + PII + copyright checks passed).")
    return 0


def _parse_temperature(text: str) -> float | None:
    low = text.strip().lower()
    if low in {"omit", "none", "default"}:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid temperature {text!r}; expected a float or 'omit'"
        ) from exc


def _parse_continue_on_length(text: str) -> str | int:
    low = text.strip().lower()
    if low == "context":
        return "context"
    if low.isdigit():
        return int(low)
    raise argparse.ArgumentTypeError(
        f"invalid --continue-on-length {text!r}; expected 'context' or a non-negative integer"
    )


def _cmd_run_openrouter(args: argparse.Namespace) -> int:
    cfg = OpenRouterRunConfig(
        model=args.model,
        output_dir=Path(args.output),
        prompts_dir=Path(args.prompts) if args.prompts else None,
        game_path=Path(args.game) if args.game else None,
        samples=args.samples,
        level_ids=tuple(args.level) if args.level else None,
        workers=args.workers,
        replay_workers=args.replay_workers,
        reasoning_effort=args.reasoning_effort,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        provider=args.provider,
        zdr=args.zdr,
        data_collection_deny=args.data_collection_deny,
        continue_on_length=args.continue_on_length,
        context_length=args.context_length,
        budget_usd=args.budget_usd,
        max_retries=args.max_retries,
        deadline_s=args.timeout_minutes * 60.0,
        env_file=Path(args.env_file) if args.env_file else None,
        dry_run=args.dry_run,
        skip_replay=args.skip_replay,
        strict_481d=args.strict_481d,
        use_xvfb=not args.no_xvfb,
        slug=args.slug,
        display_name=args.display_name,
        family=args.family,
    )
    try:
        summary = run_openrouter_benchmark(cfg)
    except KeyboardInterrupt:
        print(f"Stopped. The answers so far are in {cfg.output_dir}. Run the same command again to go on.", file=sys.stderr)
        return 130
    except (OpenRouterError, GameSourceError, ExtractionError, NativeError, FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if summary.dry_run:
        mi = summary.model_info
        p_in = f"${mi.prompt_price_per_token * 1e6:.3f}/M" if mi.prompt_price_per_token is not None else "unknown"
        p_out = f"${mi.completion_price_per_token * 1e6:.3f}/M" if mi.completion_price_per_token is not None else "unknown"
        print(
            f"Dry run for {summary.model} (slug={summary.slug}): "
            f"context_length={mi.context_length or 'unknown'}, "
            f"pricing in={p_in} out={p_out}, "
            f"draws={summary.scheduled_draws} ({summary.reused_draws} already completed)"
        )
        return 0

    parts = [
        f"OpenRouter run complete for {summary.model}: "
        f"{summary.completed_draws}/{summary.scheduled_draws} draws "
        f"(reused={summary.reused_draws}, failed={summary.failed_draws}), "
        f"cost=${summary.total_cost_usd:.4f}"
    ]
    if summary.budget_stopped:
        parts.append("stopped early at --budget-usd cap")
    if summary.solved_levels is not None and summary.winning_draws is not None:
        parts.append(f"replay: {summary.solved_levels} levels solved, {summary.winning_draws} winning draws")
    if summary.model_bundle_dir is not None:
        parts.append(f"model bundle: {summary.model_bundle_dir}")
    print("; ".join(parts))
    if summary.failed_draws:
        print("Run the same command again to ask only for the answers that failed.", file=sys.stderr)
    if summary.replay_errors:
        print("Run the same command again to repeat the replay. The model isn't asked anything again.", file=sys.stderr)
    return 1 if summary.failed_draws or summary.replay_errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="biy-hard50",
        description=(
            "Baba Bench Hard v1 CLI. Verified against Linux x86-64 "
            f"Version {REFERENCE_GAME_VERSION}; other game versions are best-effort."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser(
        "extract-prompts",
        help="Extract Baba Bench Hard levels from a local Baba Is You install into /5 prompts.",
    )
    p_ext.add_argument(
        "game_path",
        help="Path to extracted Baba Is You directory or Linux .tar.gz archive.",
    )
    p_ext.add_argument(
        "--output",
        "--out",
        "-o",
        default="extracted_prompts",
        help="Output directory for local prompt files (default: extracted_prompts).",
    )
    p_ext.add_argument(
        "--level",
        action="append",
        help="Extract only specific Baba Bench Hard level ID(s) (repeatable, e.g. --level n1level).",
    )
    p_ext.add_argument("--cache-dir", default=None, help="Archive extraction cache directory.")
    p_ext.add_argument(
        "--strict-481d",
        action="store_true",
        help="Fail closed if game version or prompt SHA-256 differs from reference Linux 481d.",
    )
    p_ext.add_argument("--no-xvfb", action="store_true", help="Use existing DISPLAY instead of Xvfb.")
    p_ext.add_argument(
        "--write-observations",
        action="store_true",
        help="Also write structured symbolic v3 JSON observations locally.",
    )
    p_ext.set_defaults(func=_cmd_extract_prompts)

    p_rep = sub.add_parser(
        "replay",
        help="Replay submitted plans in the local Baba Is You engine.",
    )
    p_rep.add_argument("game_path", help="Path to Baba Is You directory or .tar.gz archive.")
    p_rep.add_argument(
        "--responses",
        required=True,
        help="JSON/JSONL file of submissions or directory of <level>_d<0|1|2>.txt files.",
    )
    p_rep.add_argument("--output", "--out", "-o", required=True, help="Path for output verdicts JSON.")
    p_rep.add_argument("--workers", type=int, default=2, help="Parallel native game workers.")
    p_rep.add_argument("--cache-dir", default=None, help="Archive extraction cache directory.")
    p_rep.add_argument("--strict-481d", action="store_true", help="Require exact Linux 481d.")
    p_rep.add_argument("--no-xvfb", action="store_true", help="Use existing DISPLAY instead of Xvfb.")
    p_rep.add_argument("--no-dedupe", action="store_true", help="Disable identical-plan deduplication.")
    p_rep.set_defaults(func=_cmd_replay)

    p_add = sub.add_parser(
        "add-model",
        help="Validate and add a new model's results into results/models/ and rebuild summaries.",
    )
    p_add.add_argument(
        "source",
        help="Directory with metadata.json + draws.json, or single bundle JSON file.",
    )
    p_add.add_argument("--results-dir", default="results", help="Results directory (default: results).")
    p_add.add_argument("--overwrite", action="store_true", help="Replace an existing model slug.")
    p_add.set_defaults(func=_cmd_add_model)

    p_reb = sub.add_parser(
        "rebuild-summary",
        help="Rebuild summary.json, leaderboard.csv, matrix.csv, and levels.json.",
    )
    p_reb.add_argument("--results-dir", default="results", help="Results directory (default: results).")
    p_reb.set_defaults(func=_cmd_rebuild_summary)

    p_ver = sub.add_parser(
        "verify-results",
        help="Validate every model in results/models/ for schema integrity, PII, and copyright hygiene.",
    )
    p_ver.add_argument("--results-dir", default="results", help="Results directory (default: results).")
    p_ver.set_defaults(func=_cmd_verify_results)

    p_or = sub.add_parser(
        "run-openrouter",
        help="Ask a model for answers to the Baba Bench Hard prompts through OpenRouter, and replay them in the game.",
    )
    p_or.add_argument("--model", required=True, help="OpenRouter model ID (e.g. deepseek/deepseek-v4.1-flash-1214).")
    p_or.add_argument("--output", "--out", "-o", required=True, help="Output directory for raw draws, submissions, and optional replay bundle.")
    p_or.add_argument("--prompts", default=None, help="Directory of extracted /5 prompts (auto-extracted if --game is provided).")
    p_or.add_argument("--game", default=None, help="Optional Baba Is You directory or .tar.gz for auto-extraction and native replay.")
    p_or.add_argument("--samples", type=int, default=3, help="Draws per level (default: 3).")
    p_or.add_argument("--level", action="append", help="Restrict to specific Baba Bench Hard level ID(s) (repeatable, e.g. --level 315level).")
    p_or.add_argument("--workers", type=int, default=8, help="Concurrent OpenRouter requests (default: 8).")
    p_or.add_argument("--replay-workers", type=int, default=2, help="Parallel native game replay workers (default: 2).")
    p_or.add_argument("--reasoning-effort", choices=REASONING_EFFORTS, default="max", help="OpenRouter reasoning effort (default: max; use 'omit' for non-reasoning models).")
    p_or.add_argument("--max-tokens", type=int, default=None, help="Optional max_tokens per request round.")
    p_or.add_argument("--temperature", type=_parse_temperature, default=None, help="Sampling temperature float, or 'omit' to use provider default.")
    p_or.add_argument("--provider", default=None, help="Optional OpenRouter provider tag to pin (e.g. fireworks, modal).")
    p_or.add_argument("--zdr", action="store_true", help="Require Zero Data Retention endpoints (sets provider.zdr=true and data_collection=deny).")
    p_or.add_argument("--data-collection-deny", action="store_true", help="Set provider.data_collection='deny'.")
    p_or.add_argument("--continue-on-length", type=_parse_continue_on_length, default="context", help="Auto-continue when finish_reason=='length': 'context' (default), integer max extra rounds, or 0 to disable.")
    p_or.add_argument("--context-length", type=int, default=None, help="Override model context length (otherwise fetched from /api/v1/models).")
    p_or.add_argument("--budget-usd", type=float, default=None, help="Send no new questions once the finished answers have cost this many USD, including those from earlier runs in the same folder.")
    p_or.add_argument("--max-retries", type=int, default=5, help="Retries per round on transient errors (default: 5).")
    p_or.add_argument("--timeout-minutes", type=float, default=DEFAULT_DEADLINE_S / 60, help="Give up on a request after this long, without asking again (default: %(default).0f).")
    p_or.add_argument("--env-file", default=None, help="Optional mode-0600 .env file containing OPENROUTER_API_KEY.")
    p_or.add_argument("--dry-run", action="store_true", help="Show prices, context length and the number of answers to ask for, without asking for any. Needs no API key.")
    p_or.add_argument("--skip-replay", action="store_true", help="Skip native replay even when --game is provided.")
    p_or.add_argument("--strict-481d", action="store_true", help="Require exact Linux Version 481d during extraction/replay.")
    p_or.add_argument("--no-xvfb", action="store_true", help="Use existing DISPLAY instead of Xvfb.")
    p_or.add_argument("--slug", default=None, help="Custom model slug for the generated model bundle.")
    p_or.add_argument("--display-name", default=None, help="Custom display name for the generated model bundle.")
    p_or.add_argument("--family", default=None, help="Custom family label for the generated model bundle.")
    p_or.set_defaults(func=_cmd_run_openrouter)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
