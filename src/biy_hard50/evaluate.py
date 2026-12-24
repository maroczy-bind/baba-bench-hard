"""Native replay evaluator for Baba Bench Hard v1 submissions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import queue
import tempfile
import time
from typing import Any

from .config import (
    ACTION_LIMIT,
    ACTION_PARSER_VERSION,
    HARD50_WORLD,
    HARNESS_NAME,
    HARNESS_VERSION,
    NATIVE_REPLAY_BACKEND,
    REFERENCE_GAME_VERSION,
    REPLAY_COMMAND_TIMEOUT_S,
    REPLAY_FIXTURE_MODE,
    REPLAY_FIXTURE_MODES,
    REPLAY_MAX_ATTEMPTS,
    REPLAY_POLL_EVERY_FRAMES,
    REPLAY_RECYCLE_EVERY,
    REPLAY_SETTLE_FRAMES_AFTER_STEP,
    REPLAY_STARTUP_TIMEOUT_S,
)
from .game_source import resolve_game_source
from .native import NativeGame, NativeGameConfig, clone_game_root
from .protocol import (
    InvalidActionSequence,
    StopReason,
    canonical_actions,
    parse_actions_v2,
)


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def action_digest(actions: Sequence[str]) -> str:
    """Compact move string (U/D/L/R/W, where W = WAIT) matching results/models/*/draws.json."""
    return "".join("W" if a == "WAIT" else a for a in actions)


@dataclass(frozen=True)
class EvaluatorIdentity:
    """Versioned replay evaluator identity.

    Matches the production Baba Bench Hard v1 identity (``91d239e7781c``). Only
    ``fixture_mode="load"`` is supported; the field is retained in ``to_dict()``
    so historical evaluator IDs stay byte-identical.
    """

    harness: str = HARNESS_NAME
    harness_version: str = HARNESS_VERSION
    action_parser: str = ACTION_PARSER_VERSION
    replay_backend: str = NATIVE_REPLAY_BACKEND
    settle_frames_after_step: int = REPLAY_SETTLE_FRAMES_AFTER_STEP
    poll_every_frames: int = REPLAY_POLL_EVERY_FRAMES
    fixture_mode: str = REPLAY_FIXTURE_MODE

    def __post_init__(self) -> None:
        if self.fixture_mode not in REPLAY_FIXTURE_MODES:
            raise ValueError(
                f"Unsupported fixture_mode {self.fixture_mode!r}; "
                f"only {REPLAY_FIXTURE_MODES!r} is supported."
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "harness": self.harness,
            "harness_version": self.harness_version,
            "action_parser": self.action_parser,
            "replay_backend": self.replay_backend,
            "settle_frames_after_step": self.settle_frames_after_step,
            "poll_every_frames": self.poll_every_frames,
            "fixture_mode": self.fixture_mode,
        }

    def evaluator_id12(self) -> str:
        return hashlib.sha256(_canonical_json(self.to_dict()).encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class ReplaySubmission:
    level_id: str
    sample_index: int
    answer: str
    world: str = HARD50_WORLD
    finish_reason: str | None = None
    provider_safety_block: bool = False
    metadata: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ReplayVerdict:
    level_id: str
    sample_index: int
    outcome: str
    won: bool
    requested_actions: int | None
    executed_actions: int | None
    win_step_index: int | None
    stop_reason: str | None
    action_digest: str | None
    initial_state_hash: str | None
    parse_error: str | None
    replay_error: str | None
    game_version: str | None
    evaluator_id12: str
    evaluated_at: str
    replay_seconds: float
    level_transformation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "level_id": self.level_id,
            "sample_index": self.sample_index,
            "outcome": self.outcome,
            "won": self.won,
            "requested_actions": self.requested_actions,
            "executed_actions": self.executed_actions,
            "win_step_index": self.win_step_index,
            "stop_reason": self.stop_reason,
            "action_digest": self.action_digest,
            "initial_state_hash": self.initial_state_hash,
            "parse_error": self.parse_error,
            "replay_error": self.replay_error,
            "game_version": self.game_version,
            "evaluator_id12": self.evaluator_id12,
            "evaluated_at": self.evaluated_at,
            "replay_seconds": round(self.replay_seconds, 3),
        }
        if self.level_transformation is not None:
            payload["level_transformation"] = dict(self.level_transformation)
        return payload


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pre_replay_check(
    submission: ReplaySubmission,
    *,
    evaluator_id12: str,
    action_limit: int,
) -> tuple[ReplayVerdict | None, tuple[str, ...] | None]:
    """Classify non-playable submissions (safety, length, abstain, invalid) without launching the game."""

    if submission.provider_safety_block:
        return (
            ReplayVerdict(
                level_id=submission.level_id,
                sample_index=submission.sample_index,
                outcome="provider_safety",
                won=False,
                requested_actions=0,
                executed_actions=None,
                win_step_index=None,
                stop_reason=None,
                action_digest=None,
                initial_state_hash=None,
                parse_error=None,
                replay_error=None,
                game_version=None,
                evaluator_id12=evaluator_id12,
                evaluated_at=_now_iso(),
                replay_seconds=0.0,
            ),
            None,
        )

    try:
        parsed = parse_actions_v2(
            submission.answer,
            max_actions=action_limit,
            allow_empty=True,
        )
    except InvalidActionSequence as exc:
        outcome = "length" if submission.finish_reason == "length" else "invalid_submission"
        return (
            ReplayVerdict(
                level_id=submission.level_id,
                sample_index=submission.sample_index,
                outcome=outcome,
                won=False,
                requested_actions=None,
                executed_actions=None,
                win_step_index=None,
                stop_reason=None,
                action_digest=None,
                initial_state_hash=None,
                parse_error=str(exc),
                replay_error=None,
                game_version=None,
                evaluator_id12=evaluator_id12,
                evaluated_at=_now_iso(),
                replay_seconds=0.0,
            ),
            None,
        )

    if not parsed:
        outcome = "length" if submission.finish_reason == "length" else "abstained"
        return (
            ReplayVerdict(
                level_id=submission.level_id,
                sample_index=submission.sample_index,
                outcome=outcome,
                won=False,
                requested_actions=0,
                executed_actions=None,
                win_step_index=None,
                stop_reason=None,
                action_digest=None,
                initial_state_hash=None,
                parse_error=None,
                replay_error=None,
                game_version=None,
                evaluator_id12=evaluator_id12,
                evaluated_at=_now_iso(),
                replay_seconds=0.0,
            ),
            None,
        )

    return None, tuple(canonical_actions(parsed))


class _WorkerState:
    def __init__(
        self,
        worker_id: int,
        game_root: Path,
        base_tmp: Path,
        *,
        evaluator: EvaluatorIdentity,
        strict_481d: bool,
        use_xvfb: bool,
    ) -> None:
        self.worker_id = worker_id
        self.work_dir = base_tmp / f"worker-{worker_id}"
        self.cloned_game = clone_game_root(game_root, self.work_dir / "game")
        self.evaluator = evaluator
        self.strict_481d = strict_481d
        self.use_xvfb = use_xvfb
        self.game: NativeGame | None = None
        self.jobs_since_start = 0
        self.session_counter = 0

    def ensure_game(self) -> NativeGame:
        if self.game is None:
            self.session_counter += 1
            cfg = NativeGameConfig(
                game_root=self.cloned_game,
                runtime_dir=self.work_dir / f"session-{self.session_counter}",
                use_xvfb=self.use_xvfb,
                startup_timeout=REPLAY_STARTUP_TIMEOUT_S,
                command_timeout=REPLAY_COMMAND_TIMEOUT_S,
                action_limit=ACTION_LIMIT,
                expected_game_version=REFERENCE_GAME_VERSION,
                strict_game_version=self.strict_481d,
                settle_frames_after_step=self.evaluator.settle_frames_after_step,
                poll_every_frames=self.evaluator.poll_every_frames,
                normalize_x11_client_on_start=False,
            )
            game = NativeGame(cfg)
            game.start()
            self.game = game
            self.jobs_since_start = 0
        return self.game

    def drop_game(self) -> None:
        if self.game is not None:
            try:
                self.game.close()
            except Exception:  # noqa: BLE001
                pass
            self.game = None
            self.jobs_since_start = 0

    def run_one(
        self,
        submission: ReplaySubmission,
        actions: tuple[str, ...],
    ) -> ReplayVerdict:
        digest = action_digest(actions)
        eid = self.evaluator.evaluator_id12()
        started = time.monotonic()
        last_error: str | None = None

        for attempt in range(REPLAY_MAX_ATTEMPTS):
            try:
                game = self.ensure_game()
                game.load_level(submission.world, submission.level_id)
                trace = game.execute(actions, action_limit=ACTION_LIMIT)
                self.jobs_since_start += 1
                elapsed = time.monotonic() - started
                win_idx = next((s.index for s in trace.steps if s.won), None)
                init_hash = None
                if isinstance(trace.initial_observation, Mapping):
                    from .observations import semantic_state_hash

                    state = trace.initial_observation.get("state", trace.initial_observation)
                    if isinstance(state, Mapping):
                        init_hash = semantic_state_hash(state)

                verdict = ReplayVerdict(
                    level_id=submission.level_id,
                    sample_index=submission.sample_index,
                    outcome="solved" if trace.won else "not_solved",
                    won=bool(trace.won),
                    requested_actions=len(actions),
                    executed_actions=len(trace.executed_actions),
                    win_step_index=win_idx,
                    stop_reason=trace.stop_reason.value,
                    action_digest=digest,
                    initial_state_hash=init_hash,
                    parse_error=None,
                    replay_error=None,
                    game_version=game.detected_game_version,
                    evaluator_id12=eid,
                    evaluated_at=_now_iso(),
                    replay_seconds=elapsed,
                    level_transformation=(
                        dict(trace.metadata["level_transformation"])
                        if isinstance(trace.metadata.get("level_transformation"), Mapping)
                        else None
                    ),
                )

                # Drop the game process after WIN (avoids WINTIMER -> uplevel()
                # post-win idle hang) or LEVEL_TRANSFORMED (exited
                # playfield), or on periodic recycle.
                if (
                    trace.stop_reason in (StopReason.WIN, StopReason.LEVEL_TRANSFORMED)
                    or self.jobs_since_start >= REPLAY_RECYCLE_EVERY
                ):
                    self.drop_game()
                return verdict
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {exc}"
                self.drop_game()
                if attempt + 1 >= REPLAY_MAX_ATTEMPTS:
                    break

        return ReplayVerdict(
            level_id=submission.level_id,
            sample_index=submission.sample_index,
            outcome="infrastructure_error",
            won=False,
            requested_actions=len(actions),
            executed_actions=None,
            win_step_index=None,
            stop_reason=None,
            action_digest=digest,
            initial_state_hash=None,
            parse_error=None,
            replay_error=last_error,
            game_version=None,
            evaluator_id12=eid,
            evaluated_at=_now_iso(),
            replay_seconds=time.monotonic() - started,
        )


def replay_submissions(
    game_path: str | Path,
    submissions: Sequence[ReplaySubmission],
    *,
    workers: int = 2,
    cache_dir: str | Path | None = None,
    strict_481d: bool = False,
    use_xvfb: bool = True,
    evaluator: EvaluatorIdentity | None = None,
    deduplicate: bool = True,
) -> list[ReplayVerdict]:
    """Replay a batch of Baba Bench Hard submissions in parallel native game workers."""

    ev = evaluator or EvaluatorIdentity()
    eid = ev.evaluator_id12()
    results: list[ReplayVerdict | None] = [None] * len(submissions)

    playable: list[tuple[int, ReplaySubmission, tuple[str, ...]]] = []
    for idx, sub in enumerate(submissions):
        immediate, actions = _pre_replay_check(
            sub, evaluator_id12=eid, action_limit=ACTION_LIMIT
        )
        if immediate is not None:
            results[idx] = immediate
        else:
            assert actions is not None
            playable.append((idx, sub, actions))

    if not playable:
        return [r for r in results if r is not None]

    resolved = resolve_game_source(
        game_path, cache_dir=cache_dir, strict_481d=strict_481d
    )

    # Deduplicate identical (world, level_id, action_digest) plans within the batch.
    unique_jobs: list[tuple[tuple[str, str, str], ReplaySubmission, tuple[str, ...]]] = []
    key_to_indices: dict[tuple[str, str, str], list[int]] = {}
    for idx, sub, actions in playable:
        key = (sub.world, sub.level_id, action_digest(actions))
        if deduplicate and key in key_to_indices:
            key_to_indices[key].append(idx)
        else:
            key_to_indices.setdefault(key, []).append(idx)
            unique_jobs.append((key, sub, actions))

    n_workers = max(1, min(int(workers), len(unique_jobs)))
    with tempfile.TemporaryDirectory(prefix="biy-hard50-replay-") as tmp:
        tmp_path = Path(tmp)
        worker_pool: queue.Queue[_WorkerState] = queue.Queue()
        worker_objs: list[_WorkerState] = []
        for wid in range(n_workers):
            w = _WorkerState(
                wid,
                resolved.game_root,
                tmp_path,
                evaluator=ev,
                strict_481d=strict_481d,
                use_xvfb=use_xvfb,
            )
            worker_objs.append(w)
            worker_pool.put(w)

        def _execute(
            key: tuple[str, str, str],
            sub: ReplaySubmission,
            actions: tuple[str, ...],
        ) -> tuple[tuple[str, str, str], ReplayVerdict]:
            w = worker_pool.get()
            try:
                return key, w.run_one(sub, actions)
            finally:
                worker_pool.put(w)

        try:
            with ThreadPoolExecutor(max_workers=n_workers) as pool:
                futs = [
                    pool.submit(_execute, key, sub, actions)
                    for key, sub, actions in unique_jobs
                ]
                try:
                    for fut in as_completed(futs):
                        key, verdict = fut.result()
                        for idx in key_to_indices[key]:
                            orig = submissions[idx]
                            if orig.sample_index == verdict.sample_index:
                                results[idx] = verdict
                            else:
                                results[idx] = ReplayVerdict(
                                    level_id=orig.level_id,
                                    sample_index=orig.sample_index,
                                    outcome=verdict.outcome,
                                    won=verdict.won,
                                    requested_actions=verdict.requested_actions,
                                    executed_actions=verdict.executed_actions,
                                    win_step_index=verdict.win_step_index,
                                    stop_reason=verdict.stop_reason,
                                    action_digest=verdict.action_digest,
                                    initial_state_hash=verdict.initial_state_hash,
                                    parse_error=verdict.parse_error,
                                    replay_error=verdict.replay_error,
                                    game_version=verdict.game_version,
                                    evaluator_id12=verdict.evaluator_id12,
                                    evaluated_at=verdict.evaluated_at,
                                    replay_seconds=0.0,
                                )
                except BaseException:
                    # Ctrl+C: otherwise the pool would first replay everything that's left.
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
        finally:
            for w in worker_objs:
                w.drop_game()

    return [r for r in results if r is not None]
