"""Build byte-exact Baba Bench Hard v1 symbolic /5 prompts directly from native state."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
from typing import Any

from .config import (
    ACTION_LIMIT,
    MECHANICS_REFERENCE_V2,
    OBSERVATION_RENDERER_V4,
    OBSERVATION_SCHEMA_V3,
    PROMPT_TEMPLATE_V5,
)
from .mechanics_reference import render_symbolic_mechanics_reference_v2
from .observations import mode1_prompt, semantic_state_hash
from .solver_observations import solver_observation
from .solver_observations_v3 import (
    render_solver_observation_v4,
    solver_observation_v3_from_v2,
)


@dataclass(frozen=True)
class RenderedPromptV5:
    world: str
    level_id: str
    task_id: str
    initial_state_hash: str
    prompt: str
    prompt_sha256: str
    observation_v3: dict[str, Any]
    prompt_template_version: str = PROMPT_TEMPLATE_V5
    observation_schema: str = OBSERVATION_SCHEMA_V3
    observation_renderer_version: str = OBSERVATION_RENDERER_V4
    mechanics_reference_version: str = MECHANICS_REFERENCE_V2


def build_prompt_v5_from_native_state(
    native_state: Mapping[str, Any],
    *,
    task_id: str,
    action_limit: int = ACTION_LIMIT,
) -> RenderedPromptV5:
    """Convert a native Lua bridge state snapshot directly into a /5 prompt.

    Pipeline (identical to the published Baba Bench Hard v1):
        native_state (biy-native-state/1)
          -> solver_observation()          (biy-solver-observation/2)
          -> solver_observation_v3_from_v2 (biy-solver-observation/3)
          -> render_solver_observation_v4  (BIY-ROWS/4)
          -> render_symbolic_mechanics_reference_v2 (biy-mechanics-reference/2)
          -> mode1_prompt(..., template_version='biy-mode1-open-loop/5')
    """

    state = native_state.get("state", native_state)
    if not isinstance(state, Mapping):
        raise ValueError("native_state must be a mapping or contain a 'state' mapping")

    state_hash = semantic_state_hash(state)
    obs_v2 = solver_observation(state)
    obs_v3 = solver_observation_v3_from_v2(obs_v2)
    rows_text = render_solver_observation_v4(obs_v3)
    mechanics_text = render_symbolic_mechanics_reference_v2(obs_v3)
    prompt_text = mode1_prompt(
        observation_kind="symbolic",
        max_actions=action_limit,
        solver_text=rows_text,
        mechanics_text=mechanics_text,
        prompt_template_version=PROMPT_TEMPLATE_V5,
    )
    prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
    return RenderedPromptV5(
        world=str(obs_v3["world"]),
        level_id=str(obs_v3["level"]),
        task_id=task_id,
        initial_state_hash=state_hash,
        prompt=prompt_text,
        prompt_sha256=prompt_sha,
        observation_v3=obs_v3,
    )
