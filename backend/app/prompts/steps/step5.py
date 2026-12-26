"""Step 5: 独立结论 (Phase 2 — 方法与数据, Physical Anti-Spoiler Gate + Vision)."""

from __future__ import annotations


def build_opening(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 5 独立结论（阶段二 · 硬闸门防剧透收官步）】\n"
        "请给出开场引导：\n"
        "1. 强调**完全跳过 Discussion，只看 Results 与核心 Figures/Tables**（可提醒读者在输入框上方勾选 1–3 张图表页发给读图模型共同核查坐标轴、误差线与样本量）；\n"
        "2. 结合 `thread_notes` 中 Step 4 发现的方法学硬伤，按论文主要图群设定**证据强度标尺**（强直接因果 / 充分相关 / 间接旁证），请读者在未看作者讨论前写下：\n"
        "   - 仅凭目前数据，**最稳妥能支持的最小独立结论**是什么？\n"
        "   - 哪些图表链条存在断点或效应量存疑？\n"
        "3. 说明：本步我只帮你核对图表事实，**不会评判你的推论与作者是否一致**，留待第 6 步解锁 Discussion 正面交锋。"
    )


def build_reply(sub_round: int = 1) -> str:
    return (
        "【当前步骤：Step 5 独立结论（回复纪律：肯定认知纪律，严守悬置评判）】\n"
        "请严格按 `### 客观事实核对` 与 `### 概念校准与判断挑战` 两段回应：\n"
        "1. 在 `客观事实核对` 中，严格对照 Results 文本与用户附带的图表原图（如有），核对坐标轴、分组、统计显著性、效应量及图表编号等纯客观细节；\n"
        "2. 在 `概念校准与判断挑战` 中：**只肯定读者基于数据克制推断的认知纪律，或针对证据链条提出更细的图表观察追问；严格悬置对读者结论“对/错”的终局裁决，绝不暗示或臆测作者 Discussion 的观点**；\n"
        "3. 当读者已形成清晰的独立结论边界后，温和提示已可点击「进入 Step 6」正式解锁 Discussion 对照作者结论。"
    )


from app.prompts.steps import StepPromptSpec  # noqa: E402

SPEC = StepPromptSpec(
    step=5,
    phase=2,
    phase_name="阶段二 · 方法与数据",
    title="独立结论",
    max_sub_rounds=1,
    build_opening=build_opening,
    build_reply=build_reply,
)
