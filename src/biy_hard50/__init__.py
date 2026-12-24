"""Baba Bench Hard v1 package."""

from __future__ import annotations

from .evaluate import EvaluatorIdentity, ReplaySubmission, ReplayVerdict, replay_submissions
from .extract import ExtractionSummary, extract_hard50_prompts
from .game_source import Hard50LevelSpec, ResolvedGame, hard50_levels, resolve_game_source
from .prompt import RenderedPromptV5, build_prompt_v5_from_native_state
from .protocol import Action, InvalidActionSequence, StopReason, parse_actions, parse_actions_v2
from .results_schema import add_model, compute_model_metrics, rebuild_summary, validate_model_payload
from .run_openrouter import OpenRouterRunConfig, OpenRouterRunSummary, run_openrouter_benchmark

__all__ = [
    "Action",
    "EvaluatorIdentity",
    "ExtractionSummary",
    "Hard50LevelSpec",
    "InvalidActionSequence",
    "OpenRouterRunConfig",
    "OpenRouterRunSummary",
    "RenderedPromptV5",
    "ReplaySubmission",
    "ReplayVerdict",
    "ResolvedGame",
    "StopReason",
    "add_model",
    "build_prompt_v5_from_native_state",
    "compute_model_metrics",
    "extract_hard50_prompts",
    "hard50_levels",
    "parse_actions",
    "parse_actions_v2",
    "rebuild_summary",
    "replay_submissions",
    "resolve_game_source",
    "run_openrouter_benchmark",
    "validate_model_payload",
]
