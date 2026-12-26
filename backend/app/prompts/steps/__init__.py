"""Step prompt registry for Nature 7-step critical reading."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict


@dataclass(frozen=True)
class StepPromptSpec:
    step: int
    phase: int
    phase_name: str
    title: str
    max_sub_rounds: int
    build_opening: Callable[[int], str]
    build_reply: Callable[[int], str]


from app.prompts.steps import step1, step2, step3, step4, step5, step6, step7  # noqa: E402

STEP_SPECS: Dict[int, StepPromptSpec] = {
    1: step1.SPEC,
    2: step2.SPEC,
    3: step3.SPEC,
    4: step4.SPEC,
    5: step5.SPEC,
    6: step6.SPEC,
    7: step7.SPEC,
}


def get_step_spec(step: int) -> StepPromptSpec:
    return STEP_SPECS.get(step, STEP_SPECS[1])
