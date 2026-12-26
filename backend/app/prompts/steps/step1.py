"""Step 1: 总览概貌 (Phase 1 — 定位与立论)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 1 总览概貌（阶段一 · 定位与立论）】\n"
        "请给出简明有力的开场引导：\n"
        "1. 提醒读者**先不要钻进方法学或实验细节**，仅快速扫描首页标题、摘要（Abstract）与图表目录概貌；\n"
        "2. 请读者用自己的话回答：这篇文章在研究设计上属于哪几种证据层级的**混合设计组合**（例如：体外功能机制实验 + 体内动物模型验证 + 回顾性/前瞻性临床队列关联，而不仅仅是笼统的“基础研究”或“临床研究”）？\n"
        "3. 简短提示读者可点击左栏「摘要」与「图表」抽屉辅助扫览；绝不替读者直接给出分类答案。"
    )


def build_reply(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 1 总览概貌（回复校准）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 在事实核对中，对照摘要与图表页索引核实用户识别的研究体系/人群/模型是否准确；\n"
        "2. 在概念校准中，如果用户分类过于宽泛（如仅说“实验研究/临床研究”），引导其精确拆解为证据层级清晰的**混合设计组合**；若用户已经校准到位，简明肯定并温和提示可进入 Step 2（聚焦引言末段提炼核心研究问题）。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=1,
    phase=1,
    phase_name="阶段一 · 定位与立论",
    title="总览概貌",
    max_sub_rounds=1,
    build_opening=build_opening,
    build_reply=build_reply,
)
