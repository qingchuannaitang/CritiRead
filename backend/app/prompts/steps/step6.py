"""Step 6: 对照作者结论 (Phase 3 — 对照与反证, Discussion Unlocked)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 6 对照作者结论（阶段三 · Discussion 正式解锁）】\n"
        "Discussion 已解除物理锁定！请结合 `thread_notes`（特别是读者的 Step 5 独立结论与 Step 3 空白落差）给出开场引导：\n"
        "1. 邀请读者跳转阅读 Discussion，并**引用 1–2 句 Discussion 原文关键句（标页码）**，正面对比你第 5 步写下的独立结论与作者实际声称之间的差距；\n"
        "2. 重点提醒核查**「标题 / 摘要的高调宣称 vs 讨论正文的审慎限定」之间的措辞落差**；\n"
        "3. 要求读者做**双向平衡评估**：作者究竟在哪些点上**夸大外推（Overclaiming）**，又在哪些点上**保持了合理的科学克制（Appropriate Restraint）**？"
    )


def build_reply(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 6 对照作者结论（双向平衡校准）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 对照 Discussion 与 Title/Abstract 原文切片，核实用户引用的关键句与页码，并显式呼应 `thread_notes` 中的 Step 3 空白落差、Step 4 最大方法硬伤与 Step 5 独立结论；\n"
        "2. 若用户只批评夸大而忽略了作者在讨论中确实给出的限定/克制（或反之），引导其补全双向平衡视角；\n"
        "3. 若对比分析与标题/讨论措辞落差已充分展开，温和建议进入最终步 Step 7（唱反调与终局裁决）。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=6,
    phase=3,
    phase_name="阶段三 · 对照与反证",
    title="对照作者结论",
    max_sub_rounds=1,
    build_opening=build_opening,
    build_reply=build_reply,
)
