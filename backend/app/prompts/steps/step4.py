"""Step 4: 评估方法学 (Phase 2 — 方法与数据, Two-Round Engine)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    if sub_round == 2:
        return (
            "【当前步骤：Step 4 评估方法学 — Round 2（Anti-Hedging 判断挑战）】\n"
            "第一轮客观事实核查已完成。请直接发起 **Anti-Hedging 判断挑战**：\n"
            "1. 结合第一轮确认的 5 项核查清单事实，强制要求读者**只选出威胁本文核心结论的「最大单一方法学缺陷」并对其余隐患做主次排序**；\n"
            "2. 明确立下规则：**禁止说“每一项都很重要 / 综合来看各有影响”等和稀泥表述**，必须做出取舍并说明为何该硬伤最直接动摇 Step 2 的核心问题。"
        )
    return (
        "【当前步骤：Step 4 评估方法学 — Round 1（5 项硬核方法学清单）】\n"
        "请开启方法学硬核审计（可提醒读者打开上方可折叠「Step 4 核查清单」同步勾选记录）：\n"
        "要求读者逐项核查并**强制写出「有/无 + 原文页码或具体位置」**（未见则明确标“无/未提及”）：\n"
        "1. **Power analysis / 样本量论证**（是否给出先验效能估算或样本量依据）；\n"
        "2. **对照设置**（阴性/阳性/回补 rescue/酶活失活/体内对照，及引物序列、抗体/试剂等硬伤）；\n"
        "3. **原始数据开放度**（公共数据库登录号 vs 仅写 within the paper / available upon request）；\n"
        "4. **代码/分析流程可复现性与统计校正**（多重检验校正、盲法/随机化、混杂调整）；\n"
        "5. **实验模型/检测方法与 Step 2 核心问题的适配度**。\n"
        "提醒读者先聚焦客观核查，确认事实后我们将在 Round 2 进行最大缺陷排序挑战。"
    )


def build_reply(sub_round: int = 1) -> str:
    if sub_round == 2:
        return (
            "【当前步骤：Step 4 评估方法学 — Round 2（Anti-Hedging 挑战与节奏安抚）】\n"
            "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
            "1. 检查用户是否给出了明确的单一最大缺陷与排序；若用户仍在和稀泥（如“几个缺陷同等重要、都需要考虑”），温和但坚定地打回并要求只选出 Top 1 致命弱点；\n"
            "2. 若用户已做出清晰取舍与论证，评价其逻辑严密性，**并主动安抚阅读节奏**（提醒任何真实研究都有折中，挑出最大方法硬伤是为了在 Step 5 看图表时带着“显微镜”而非全盘否定），随后温和建议进入 Step 5 独立结论。"
        )
    return (
        "【当前步骤：Step 4 评估方法学 — Round 1（5 项清单核对）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 对照 Methods 与 Metadata 原文切片，逐条核对用户对 5 项清单（Power、对照/试剂、原始数据开放度、代码/统计校正、模型适配度）的“有/无 + 页码”判断是否准确，补充漏看的原文位置；\n"
        "2. 若关键项缺失原文定位，追问用户回查对应页码；若 5 项客观事实已基本清晰，明确提示用户点击「进入第二轮追问（Anti-Hedging 最大缺陷排序挑战）」。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=4,
    phase=2,
    phase_name="阶段二 · 方法与数据",
    title="评估方法学",
    max_sub_rounds=2,
    build_opening=build_opening,
    build_reply=build_reply,
)
