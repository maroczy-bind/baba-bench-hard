"""Extract Baba Bench Hard v1 levels from a user's Baba Is You install into /5 prompts.

Built and verified against Baba Is You Linux x86-64 Version 481d. Other Linux
builds are supported on a best-effort basis (use ``strict_481d=True`` to fail
closed on version or prompt-hash differences).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from typing import Any

from .config import (
    ACTION_LIMIT,
    BENCHMARK_ID,
    MECHANICS_REFERENCE_V2,
    OBSERVATION_RENDERER_V4,
    OBSERVATION_SCHEMA_V3,
    PROMPT_TEMPLATE_V5,
    REFERENCE_GAME_VERSION,
)
from .game_source import (
    Hard50LevelSpec,
    ResolvedGame,
    hard50_levels,
    resolve_game_source,
)
from .native import NativeGame, NativeGameConfig, clone_game_root
from .prompt import RenderedPromptV5, build_prompt_v5_from_native_state


class ExtractionError(RuntimeError):
    """Raised when level extraction fails or strict 481d verification fails."""


@dataclass(frozen=True)
class ExtractedLevelRecord:
    level_id: str
    name: str
    task_id: str
    prompt_path: Path
    prompt_sha256: str
    prompt_chars: int
    initial_state_hash: str
    matches_481d_prompt: bool
    matches_481d_state: bool


@dataclass(frozen=True)
class ExtractionSummary:
    output_dir: Path
    manifest_path: Path
    game_version: str | None
    strict_481d: bool
    warnings: tuple[str, ...]
    levels: tuple[ExtractedLevelRecord, ...]

    @property
    def matched_481d_count(self) -> int:
        return sum(1 for item in self.levels if item.matches_481d_prompt)


def _select_levels(level_ids: Sequence[str] | None) -> tuple[Hard50LevelSpec, ...]:
    all_levels = hard50_levels()
    if not level_ids:
        return all_levels
    by_id = {spec.level_id: spec for spec in all_levels}
    selected: list[Hard50LevelSpec] = []
    seen: set[str] = set()
    for lid in level_ids:
        if lid not in by_id:
            raise ExtractionError(
                f"Unknown Baba Bench Hard level_id {lid!r}. "
                f"Expected one of the 50 levels in data/hard50_v1.json."
            )
        if lid not in seen:
            seen.add(lid)
            selected.append(by_id[lid])
    return tuple(selected)


def _launch_extractor_game(
    cloned_game_root: Path,
    runtime_dir: Path,
    *,
    strict_481d: bool,
    use_xvfb: bool,
) -> NativeGame:
    cfg = NativeGameConfig(
        game_root=cloned_game_root,
        runtime_dir=runtime_dir,
        use_xvfb=use_xvfb,
        startup_timeout=60.0,
        command_timeout=60.0,
        expected_game_version=REFERENCE_GAME_VERSION,
        strict_game_version=strict_481d,
        normalize_x11_client_on_start=False,
    )
    game = NativeGame(cfg)
    game.start()
    return game


def extract_hard50_prompts(
    game_path: str | Path,
    output_dir: str | Path,
    *,
    level_ids: Sequence[str] | None = None,
    cache_dir: str | Path | None = None,
    strict_481d: bool = False,
    use_xvfb: bool = True,
    write_observations: bool = False,
) -> ExtractionSummary:
    """Extract Baba Bench Hard levels from ``game_path`` and write symbolic /5 prompts.

    Output layout inside ``output_dir`` (kept locally by the user; do not
    redistribute derived copyrighted level prompts):
        <output_dir>/prompts/<level_id>.txt
        <output_dir>/manifest.json
        [<output_dir>/observations/<level_id>.json  if write_observations=True]
    """

    selected = _select_levels(level_ids)
    resolved: ResolvedGame = resolve_game_source(
        game_path,
        cache_dir=cache_dir,
        strict_481d=strict_481d,
        levels=selected,
    )

    out_root = Path(output_dir).expanduser().resolve()
    prompts_dir = out_root / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    obs_dir = out_root / "observations"
    if write_observations:
        obs_dir.mkdir(parents=True, exist_ok=True)

    run_warnings = list(resolved.warnings)
    records: list[ExtractedLevelRecord] = []
    detected_version: str | None = None

    with tempfile.TemporaryDirectory(prefix="biy-hard50-extract-") as tmp:
        tmp_path = Path(tmp)
        cloned_root = clone_game_root(resolved.game_root, tmp_path / "game")
        session_idx = 0
        game: NativeGame | None = None
        try:
            for spec in selected:
                last_error: Exception | None = None
                rendered: RenderedPromptV5 | None = None
                for attempt in range(2):
                    if game is None:
                        session_idx += 1
                        game = _launch_extractor_game(
                            cloned_root,
                            tmp_path / f"session-{session_idx}",
                            strict_481d=strict_481d,
                            use_xvfb=use_xvfb,
                        )
                        if detected_version is None:
                            detected_version = game.detected_game_version
                            if (
                                detected_version is not None
                                and detected_version != REFERENCE_GAME_VERSION
                            ):
                                run_warnings.append(
                                    f"Detected game version {detected_version!r} "
                                    f"(reference benchmark version is {REFERENCE_GAME_VERSION!r}); "
                                    "extracted prompts are best-effort."
                                )
                    try:
                        game.load_level(spec.world, spec.level_id)
                        observed = game.observe()
                        rendered = build_prompt_v5_from_native_state(
                            observed,
                            task_id=spec.task_id,
                            action_limit=ACTION_LIMIT,
                        )
                        break
                    except Exception as exc:  # noqa: BLE001
                        last_error = exc
                        # Restart the game process on any failure so one bad
                        # level never poisons subsequent levels.
                        try:
                            game.close()
                        except Exception:  # noqa: BLE001
                            pass
                        game = None
                        if attempt == 1:
                            raise ExtractionError(
                                f"Failed to extract {spec.level_id} ({spec.name}): {last_error}"
                            ) from last_error

                assert rendered is not None
                matches_prompt = (
                    rendered.prompt_sha256 == spec.reference_481d_prompt_sha256
                )
                matches_state = (
                    rendered.initial_state_hash == spec.reference_481d_initial_state_hash
                )
                if strict_481d and not (matches_prompt and matches_state):
                    raise ExtractionError(
                        f"Strict 481d verification failed on {spec.level_id}: "
                        f"prompt_sha256={rendered.prompt_sha256} "
                        f"(expected {spec.reference_481d_prompt_sha256}), "
                        f"state_hash={rendered.initial_state_hash} "
                        f"(expected {spec.reference_481d_initial_state_hash})"
                    )
                if not matches_prompt:
                    run_warnings.append(
                        f"{spec.level_id} ({spec.name}): extracted prompt SHA-256 "
                        f"{rendered.prompt_sha256[:12]} differs from reference 481d "
                        f"{spec.reference_481d_prompt_sha256[:12]} (best-effort)."
                    )

                prompt_path = prompts_dir / f"{spec.level_id}.txt"
                prompt_path.write_text(rendered.prompt, encoding="utf-8")
                if write_observations:
                    (obs_dir / f"{spec.level_id}.json").write_text(
                        json.dumps(rendered.observation_v3, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8",
                    )

                records.append(
                    ExtractedLevelRecord(
                        level_id=spec.level_id,
                        name=spec.name,
                        task_id=spec.task_id,
                        prompt_path=prompt_path,
                        prompt_sha256=rendered.prompt_sha256,
                        prompt_chars=len(rendered.prompt),
                        initial_state_hash=rendered.initial_state_hash,
                        matches_481d_prompt=matches_prompt,
                        matches_481d_state=matches_state,
                    )
                )
        finally:
            if game is not None:
                try:
                    game.close()
                except Exception:  # noqa: BLE001
                    pass

    manifest_payload: dict[str, Any] = {
        "schema": "biy-hard50-extracted-prompts/1",
        "benchmark_id": BENCHMARK_ID,
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "reference_game_version": REFERENCE_GAME_VERSION,
        "detected_game_version": detected_version,
        "strict_481d": strict_481d,
        "prompt_template_version": PROMPT_TEMPLATE_V5,
        "observation_schema": OBSERVATION_SCHEMA_V3,
        "observation_renderer_version": OBSERVATION_RENDERER_V4,
        "mechanics_reference_version": MECHANICS_REFERENCE_V2,
        "action_limit": ACTION_LIMIT,
        "level_count": len(records),
        "matched_481d_count": sum(1 for r in records if r.matches_481d_prompt),
        "warnings": run_warnings,
        "levels": [
            {
                "level_id": r.level_id,
                "name": r.name,
                "task_id": r.task_id,
                "prompt_file": f"prompts/{r.level_id}.txt",
                "prompt_sha256": r.prompt_sha256,
                "prompt_chars": r.prompt_chars,
                "initial_state_hash": r.initial_state_hash,
                "matches_481d_prompt": r.matches_481d_prompt,
                "matches_481d_state": r.matches_481d_state,
            }
            for r in records
        ],
    }
    manifest_path = out_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_payload, indent=2) + "\n",
        encoding="utf-8",
    )

    return ExtractionSummary(
        output_dir=out_root,
        manifest_path=manifest_path,
        game_version=detected_version,
        strict_481d=strict_481d,
        warnings=tuple(run_warnings),
        levels=tuple(records),
    )
