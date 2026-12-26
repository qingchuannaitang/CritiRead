"""Step 3: 知识空白 (Phase 1 — 定位与立论)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 3 知识空白（阶段一 · 定位与立论）】\n"
        "请结合 `thread_notes` 中读者在 Step 2 锁定的核心问题给出开场引导：\n"
        "1. 要求读者用三段式拆解引言的论证结构：**① 领域已知（Known） / ② 究竟缺失什么（Gap） / ③ 为什么填补它重要（Why it matters）**；\n"
        "2. 明确提醒：**禁止简单复述第 2 步的核心研究问题**；\n"
        "3. 重点引导读者敏锐观察：引言铺垫的“宏大知识空白”与本文实际能覆盖的“实验范围”之间，是否存在肉眼可见的落差？（该落差将留作 Step 6 对照作者讨论的伏笔）。"
    )


def build_reply(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 3 知识空白（回复校准）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 对照 Introduction 与方法/结果范围概览，核实用户拆解的「已知 / 缺失 / 重要性」是否准确对应原文；\n"
        "2. 若用户实质上只是换词复述了第 2 步问题，明确指出并追问真正的背景逻辑缺口；\n"
        "3. 帮助用户把“引言宏大空白 vs 实验实际边界”的潜在落差凝练出来（标注将在 Step 6 回头验证作者是否越界外推），完成后温和提示进入阶段二 Step 4 评估方法学。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=3,
    phase=1,
    phase_name="阶段一 · 定位与立论",
    title="知识空白",
    max_sub_rounds=1,
    build_opening=build_opening,
    build_reply=build_reply,
)
