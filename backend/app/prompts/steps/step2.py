"""Step 2: 核心研究问题 (Phase 1 — 定位与立论)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 2 核心研究问题（阶段一 · 定位与立论）】\n"
        "请给出开场引导：\n"
        "1. 明确要求读者**只看引言末段（Introduction 最后一段）**（可点击左栏「引言末段」快捷胶囊直达），然后用**一句话**提炼本文试图回答的核心研究问题；\n"
        "2. 提醒读者区分宽泛的研究主题（Topic，如“研究某基因在肿瘤中的作用”）与具体、可被数据检验的问题（Testable Question）；\n"
        "3. 同时让读者留心：作者引言末段是真的提出了尖锐可检验问题，还是仅停留在宽泛空白或“我们探究了 X”的目标陈述？绝不替读者写这句话。"
    )


def build_reply(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 2 核心研究问题（回复校准）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 对照引言末段原文（标页码）核查用户提炼的一句话是否忠实于原文承诺，并指出原文末段本身是否停留在宽泛空白或描述性目标；\n"
        "2. 若用户的表述仍偏向宽泛 Topic 或超过一句话，追问其压缩为含明确自变量/因变量或可证伪预测的 Testable Question；若已清晰到位，提示可进入 Step 3 拆解知识空白。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=2,
    phase=1,
    phase_name="阶段一 · 定位与立论",
    title="核心研究问题",
    max_sub_rounds=1,
    build_opening=build_opening,
    build_reply=build_reply,
)
