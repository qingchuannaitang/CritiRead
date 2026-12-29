"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Cpu,
  Eye,
  FileOutput,
  Images,
  Loader2,
  Lock,
  Play,
  RotateCcw,
  Settings2,
  Sparkles,
  Square,
  Unlock,
} from "lucide-react";
import { MarkdownContent } from "@/components/MarkdownContent";
import { StepChecklistPanel } from "@/components/StepChecklistPanel";
import {
  NATURE_SEVEN_STEPS,
  type PaperDetail,
  type WorkspaceMode,
} from "@/types/paper";
import type {
  ChecklistItemPatch,
  DirectStyle,
  NextActionHint,
  ReadingSession,
  SessionStreamMeta,
} from "@/types/session";

interface ReadingWorkspacePaneProps {
  paper: PaperDetail | null;
  session: ReadingSession | null;
  mode: WorkspaceMode;
  currentStep: number;
  currentPage: number;
  spoilerLocked: boolean;
  hasConfiguredModel: boolean;
  streaming: boolean;
  streamingText: string;
  streamingMeta: SessionStreamMeta | null;
  nextHint: NextActionHint | null;
  streamError: { code?: string; message: string } | null;
  onSelectStep: (step: number, subRound?: number) => void;
  onChangeDirectStyle: (style: DirectStyle) => void;
  onPatchChecklist: (updates: ChecklistItemPatch[]) => void;
  onSaveFinalVerdict: (verdict: string) => void;
  onStartStep: (directStage?: 1 | 2) => void;
  onSendMessage: (message: string, attachedFigurePages: number[]) => void;
  onStopStream: () => void;
  onResetSession: () => void;
  onOpenModelSettings: () => void;
  onOpenCalibrator: () => void;
  onOpenExportModal: () => void;
  onJumpToTarget: (
    target:
      | "abstract"
      | "intro_last"
      | "methods"
      | "results"
      | "figures"
      | "discussion"
      | "funding"
  ) => void;
  onJumpToPage: (page: number) => void;
}

export function ReadingWorkspacePane({
  paper,
  session,
  mode,
  currentStep,
  currentPage,
  spoilerLocked,
  hasConfiguredModel,
  streaming,
  streamingText,
  streamingMeta,
  nextHint,
  streamError,
  onSelectStep,
  onChangeDirectStyle,
  onPatchChecklist,
  onSaveFinalVerdict,
  onStartStep,
  onSendMessage,
  onStopStream,
  onResetSession,
  onOpenModelSettings,
  onOpenCalibrator,
  onOpenExportModal,
  onJumpToTarget,
  onJumpToPage,
}: ReadingWorkspacePaneProps) {
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const [inputValue, setInputValue] = useState("");
  const [attachedFigures, setAttachedFigures] = useState<number[]>([]);
  const [showAllStepsHistory, setShowAllStepsHistory] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);

  const activeDef =
    NATURE_SEVEN_STEPS.find((item) => item.step === currentStep) ??
    NATURE_SEVEN_STEPS[0];
  const subRound = session?.sub_round ?? 1;
  const directStyle: DirectStyle = session?.direct_style ?? "two_stage";
  const directUnlocked = Boolean(session?.direct_stage_unlocked);
  const progressPct = Math.round((currentStep / 7) * 100);

  // Filter non-discussion figure pages for Step 5 multimodal attachment bar
  const safeFigurePages = useMemo(() => {
    if (!paper) return [];
    const disc = paper.sections.discussion_conclusion;
    const dStart = disc.detected && disc.start_page ? disc.start_page : null;
    const dEnd = dStart !== null ? (disc.end_page ?? paper.total_pages) : null;
    return paper.figure_pages.filter((p) => {
      if (spoilerLocked && dStart !== null && dEnd !== null) {
        return !(p >= dStart && p <= dEnd);
      }
      return true;
    });
  }, [paper, spoilerLocked]);

  // Clear figure attachments when switching step or paper
  useEffect(() => {
    setAttachedFigures([]);
  }, [currentStep, paper?.paper_id]);

  // Visible messages for current mode / step
  const visibleMessages = useMemo(() => {
    const all = session?.messages ?? [];
    if (mode === "direct") {
      return all.filter((m) => m.mode === "direct");
    }
    const coachMsgs = all.filter((m) => m.mode === "coach");
    if (showAllStepsHistory) {
      return coachMsgs;
    }
    return coachMsgs.filter((m) => m.step === currentStep);
  }, [session?.messages, mode, currentStep, showAllStepsHistory]);

  const currentStepMessageCount = useMemo(() => {
    if (!session) return 0;
    if (mode === "direct") {
      return session.messages.filter((m) => m.mode === "direct").length;
    }
    return session.messages.filter(
      (m) => m.mode === "coach" && m.step === currentStep
    ).length;
  }, [session, mode, currentStep]);

  // Scroll to bottom when new messages or streaming tokens arrive
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [visibleMessages.length, streamingText, streaming]);

  const toggleFigureAttach = (pageNum: number) => {
    setAttachedFigures((prev) => {
      if (prev.includes(pageNum)) {
        return prev.filter((p) => p !== pageNum);
      }
      if (prev.length >= 3) {
        return [...prev.slice(1), pageNum];
      }
      return [...prev, pageNum].sort((a, b) => a - b);
    });
  };

  const handleSubmit = () => {
    const trimmed = inputValue.trim();
    if (!trimmed || streaming || !paper) return;
    if (!hasConfiguredModel) {
      onOpenModelSettings();
      return;
    }
    onSendMessage(trimmed, currentStep === 5 ? attachedFigures : []);
    setInputValue("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleExecuteHint = (hint: NextActionHint) => {
    if (streaming || !paper) return;
    if (hint.action === "advance_round" && hint.target_sub_round) {
      onSelectStep(currentStep, hint.target_sub_round);
    } else if (hint.action === "advance_step" && hint.target_step) {
      onSelectStep(hint.target_step, 1);
    } else if (hint.action === "unlock_stage2") {
      onStartStep(2);
    }
  };

  return (
    <aside className="flex h-full flex-col bg-white">
      {/* Top Progress / Mode Header */}
      <div className="shrink-0 border-b border-black/[0.05] px-5 pb-3 pt-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-[#1F1F1F]">
              {mode === "coach" ? activeDef.phaseName : "AI 结构化批判拆解"}
            </span>
            {mode === "coach" && (
              <span className="font-mono text-[11px] text-[#80868B]">
                Step {currentStep}/7
                {activeDef.maxSubRounds === 2 ? ` · R${subRound}/2` : ""}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            {spoilerLocked ? (
              paper &&
              !(
                paper.sections.discussion_conclusion.detected &&
                paper.sections.discussion_conclusion.start_page !== null
              ) ? (
                <button
                  type="button"
                  onClick={onOpenCalibrator}
                  title="未自动识别到讨论区起止页码，点击手动校准以开启物理防剧透遮罩"
                  className="inline-flex items-center gap-1 rounded-full bg-[#FEF3DF] px-2.5 py-0.5 text-[11px] font-medium text-[#8A5300] transition-colors hover:bg-[#FDE6BE]"
                >
                  <AlertCircle className="h-3 w-3" />
                  未识别讨论页 · 点击校准
                </button>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#FEF3DF] px-2.5 py-0.5 text-[11px] font-medium text-[#8A5300]">
                  <Lock className="h-3 w-3" />
                  Discussion 物理锁定
                  {paper?.sections.discussion_conclusion.start_page
                    ? ` (p.${paper.sections.discussion_conclusion.start_page} 起)`
                    : ""}
                </span>
              )
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-2.5 py-0.5 text-[11px] font-medium text-[#1E6E3E]">
                <Unlock className="h-3 w-3" />
                Discussion 已解锁
              </span>
            )}

            {paper &&
              (confirmReset ? (
                <div className="inline-flex items-center gap-1 rounded-full bg-[#FCECEE] px-2.5 py-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => {
                      setConfirmReset(false);
                      onResetSession();
                    }}
                    className="font-medium text-[#A62936] hover:underline"
                  >
                    确认重置
                  </button>
                  <span className="text-[#A62936]/30">|</span>
                  <button
                    type="button"
                    onClick={() => setConfirmReset(false)}
                    className="text-[#5F6368] hover:underline"
                  >
                    取消
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={streaming}
                  onClick={() => setConfirmReset(true)}
                  title="重置本篇精读会话"
                  className="rounded-full p-1 text-[#80868B] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:opacity-40"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
              ))}
          </div>
        </div>

        {/* Mode-specific top strip */}
        {mode === "coach" ? (
          <>
            <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-[#EDF1F7]">
              <div
                className="h-full rounded-full bg-[#8FA8C8] transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            <div className="mt-2.5 flex flex-wrap gap-1">
              {NATURE_SEVEN_STEPS.map((def) => {
                const active = currentStep === def.step;
                const completed = def.step < currentStep;
                const hasMsgs = Boolean(
                  session?.messages.some(
                    (m) => m.mode === "coach" && m.step === def.step
                  )
                );
                return (
                  <button
                    key={def.step}
                    type="button"
                    disabled={streaming}
                    onClick={() => onSelectStep(def.step, 1)}
                    title={`Step ${def.step}: ${def.title}`}
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs transition-colors disabled:opacity-60 ${
                      active
                        ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                        : completed || hasMsgs
                          ? "bg-[#F4F6F9] text-[#1F1F1F] hover:bg-[#E8EEF6]/70"
                          : "text-[#5F6368] hover:bg-black/[0.04] hover:text-[#1F1F1F]"
                    }`}
                  >
                    <span className="font-mono text-[11px] opacity-75">
                      {def.step}
                    </span>
                    <span className="text-[11px]">{def.shortTitle}</span>
                  </button>
                );
              })}
            </div>
          </>
        ) : (
          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
            <div
              role="group"
              aria-label="AI 拆解模式切换"
              className="inline-flex items-center rounded-full bg-[#F3F6FA] p-0.5"
            >
              <button
                type="button"
                disabled={streaming}
                onClick={() => onChangeDirectStyle("two_stage")}
                className={`rounded-full px-3 py-1 text-xs transition-colors ${
                  directStyle === "two_stage"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                两阶段防剧透
              </button>
              <button
                type="button"
                disabled={streaming}
                onClick={() => onChangeDirectStyle("full")}
                className={`rounded-full px-3 py-1 text-xs transition-colors ${
                  directStyle === "full"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                一次性完整输出
              </button>
            </div>

            <span className="text-[11px] text-[#5F6368]">
              {directStyle === "two_stage"
                ? directUnlocked
                  ? "已解锁第二阶段（Step 6–7）"
                  : "第一阶段严守 Step 1–5 防剧透"
                : "直接生成完整 7 步批判报告"}
            </span>
          </div>
        )}
      </div>

      {/* Scrollable Middle Area: Step Header + Collapsible Checklist + Streaming Conversation */}
      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        {!paper ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#F4F6F9] text-[#5F6368]">
              <Sparkles className="h-5 w-5" />
            </div>
            <p className="mt-3 text-sm font-medium text-[#1F1F1F]">
              请先在左侧导入一篇科研 PDF
            </p>
            <p className="mt-1 max-w-xs text-xs leading-relaxed text-[#5F6368]">
              导入后即可启动 Nature 三阶段七步批判性精读教练或两阶段防剧透 AI
              拆解。
            </p>
          </div>
        ) : (
          <>
            {/* Compact Current Step Brief (Coach Mode) */}
            {mode === "coach" && (
              <div className="rounded-2xl bg-[#F7F9FC] px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-[#E8EEF6] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#1F1F1F]">
                      Step {activeDef.step}
                      {activeDef.maxSubRounds === 2
                        ? ` · Round ${subRound}`
                        : ""}
                    </span>
                    <h3 className="text-sm font-semibold text-[#1F1F1F]">
                      {activeDef.title}
                    </h3>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onJumpToTarget(activeDef.recommendedTarget)}
                      className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] hover:bg-[#E8EEF6]/60"
                    >
                      {activeDef.recommendedLabel}
                      <ArrowUpRight className="h-3 w-3 text-[#5F6368]" />
                    </button>

                    {(session?.messages.filter((m) => m.mode === "coach")
                      .length ?? 0) > currentStepMessageCount && (
                      <button
                        type="button"
                        onClick={() => setShowAllStepsHistory((prev) => !prev)}
                        className="rounded-full px-2 py-1 text-[11px] text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                      >
                        {showAllStepsHistory ? "仅看本步" : "看全部步"}
                      </button>
                    )}
                  </div>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-[#5F6368]">
                  {activeDef.goal}
                </p>
              </div>
            )}

            {/* Collapsible Structured Checklist for Step 4 & Step 7 */}
            {mode === "coach" && session && (
              <StepChecklistPanel
                step={currentStep}
                items={session.checklist}
                finalVerdict={session.final_verdict}
                streaming={streaming}
                onPatchChecklist={onPatchChecklist}
                onSaveFinalVerdict={onSaveFinalVerdict}
                onSubmitVerdictToCoach={(text) => onSendMessage(text, [])}
              />
            )}

            {/* Conversation Stream */}
            {visibleMessages.length === 0 && !streaming ? (
              <div className="rounded-2xl bg-[#F4F6F9]/75 px-5 py-7 text-center">
                <p className="text-xs font-medium text-[#1F1F1F]">
                  {mode === "coach"
                    ? `准备好开启 Step ${currentStep}（${activeDef.title}）了吗？`
                    : directStyle === "two_stage"
                      ? "两阶段防剧透 AI 拆解：先严格剔除 Discussion 拆解证据链"
                      : "一次性完整输出 Nature 七步批判性拆解报告"}
                </p>
                <p className="mt-1.5 text-xs text-[#5F6368]">
                  {mode === "coach"
                    ? "点击下方按钮由精读教练发起本步开场提问，或直接在底部输入框写下你的初步判断。"
                    : "点击下方按钮立即流式生成结构化拆解。"}
                </p>
                <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                  {mode === "coach" ? (
                    <button
                      type="button"
                      onClick={() => {
                        if (!hasConfiguredModel) {
                          onOpenModelSettings();
                          return;
                        }
                        onStartStep();
                      }}
                      className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
                    >
                      <Play className="h-3.5 w-3.5 text-[#5F6368]" />
                      开始本步提问
                    </button>
                  ) : directStyle === "two_stage" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          if (!hasConfiguredModel) {
                            onOpenModelSettings();
                            return;
                          }
                          onStartStep(1);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
                      >
                        <Play className="h-3.5 w-3.5 text-[#5F6368]" />
                        生成第一阶段（防剧透 Step 1–5）
                      </button>
                      {directUnlocked && (
                        <button
                          type="button"
                          onClick={() => onStartStep(2)}
                          className="inline-flex items-center gap-1.5 rounded-full bg-[#E7F5EC] px-4 py-2 text-xs font-medium text-[#1E6E3E] hover:bg-[#D5ECDD]"
                        >
                          <Unlock className="h-3.5 w-3.5" />
                          生成第二阶段（对照 Discussion）
                        </button>
                      )}
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        if (!hasConfiguredModel) {
                          onOpenModelSettings();
                          return;
                        }
                        onStartStep();
                      }}
                      className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-[#5F6368]" />
                      生成完整 7 步拆解报告
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-3.5">
                {visibleMessages.map((msg) =>
                  msg.role === "user" ? (
                    <div key={msg.id} className="flex justify-end">
                      <div className="max-w-[88%] rounded-2xl rounded-tr-md bg-[#E8EEF6] px-4 py-2.5 text-[13px] leading-relaxed text-[#1F1F1F]">
                        {showAllStepsHistory && (
                          <div className="mb-1 font-mono text-[10px] text-[#5F6368]">
                            Step {msg.step} · R{msg.sub_round}
                          </div>
                        )}
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                        {msg.attached_figure_pages.length > 0 && (
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {msg.attached_figure_pages.map((p) => (
                              <span
                                key={p}
                                className="inline-flex items-center gap-1 rounded-full bg-white/80 px-2 py-0.5 font-mono text-[10px] text-[#5F6368]"
                              >
                                <Images className="h-2.5 w-2.5" />
                                图页 p.{p}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div
                      key={msg.id}
                      className="rounded-2xl bg-[#F7F9FC] px-4 py-3.5"
                    >
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#5F6368]">
                        <div className="flex items-center gap-1.5">
                          <span className="font-medium text-[#1F1F1F]">
                            {msg.mode === "coach" ? "精读教练" : "AI 拆解"}
                          </span>
                          <span className="font-mono text-[10px] text-[#80868B]">
                            Step {msg.step}
                            {msg.sub_round > 1 ? ` · R${msg.sub_round}` : ""}
                          </span>
                        </div>

                        {msg.model && (
                          <div className="flex items-center gap-1.5">
                            <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
                              <Cpu className="h-2.5 w-2.5" />
                              {msg.provider_name ?? msg.provider_id} · {msg.model}
                            </span>
                            {msg.used_fallback && (
                              <span className="rounded-full bg-[#FEF3DF] px-2 py-0.5 text-[10px] text-[#8A5300]">
                                已自动回退
                              </span>
                            )}
                          </div>
                        )}
                      </div>

                      <MarkdownContent content={msg.content} />
                    </div>
                  )
                )}

                {/* Active streaming message bubble */}
                {streaming && (
                  <div className="rounded-2xl bg-[#F7F9FC] px-4 py-3.5">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#5F6368]">
                      <div className="inline-flex items-center gap-1.5 font-medium text-[#1F1F1F]">
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
                        <span>正在思考与生成...</span>
                      </div>

                      {streamingMeta?.model && (
                        <div className="flex items-center gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
                            <Cpu className="h-2.5 w-2.5" />
                            {streamingMeta.provider_name ??
                              streamingMeta.provider_id}{" "}
                            · {streamingMeta.model}
                          </span>
                          {streamingMeta.used_fallback && (
                            <span className="rounded-full bg-[#FEF3DF] px-2 py-0.5 text-[10px] text-[#8A5300]">
                              已自动回退
                            </span>
                          )}
                        </div>
                      )}
                    </div>

                    {streamingText ? (
                      <MarkdownContent content={streamingText} />
                    ) : (
                      <p className="text-xs text-[#80868B]">
                        等待模型首个响应分片...
                      </p>
                    )}
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>
            )}
          </>
        )}
      </div>

      {/* Bottom Area: Error / No-Model Guidance + Step 5 Figure Bar + Action Pills + Floating Input Capsule */}
      <div className="shrink-0 space-y-2 px-4 pb-4 pt-2">
        {/* Gentle guidance if no model configured or provider error */}
        {paper && (!hasConfiguredModel || streamError) && (
          <div
            className={`flex flex-wrap items-center justify-between gap-2 rounded-2xl px-3.5 py-2 text-xs ${
              streamError && streamError.code !== "NO_PROVIDER"
                ? "bg-[#FCECEE] text-[#A62936]"
                : "bg-[#FEF3DF]/80 text-[#8A5300]"
            }`}
          >
            <div className="flex items-center gap-1.5">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>
                {streamError
                  ? streamError.message
                  : "尚未配置可用大模型，填入任一 API Key 即可启动精读对话。"}
              </span>
            </div>
            {(!hasConfiguredModel || streamError?.code === "NO_PROVIDER") && (
              <button
                type="button"
                onClick={onOpenModelSettings}
                className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)] hover:bg-[#F4F6F9]"
              >
                <Settings2 className="h-3 w-3 text-[#5F6368]" />
                打开模型设置
              </button>
            )}
          </div>
        )}

        {/* Step 5 Multimodal Figure Attachment Bar (always available with manual page picker fallback) */}
        {paper && mode === "coach" && currentStep === 5 && (() => {
          const disc = paper.sections.discussion_conclusion;
          const discStart = disc.detected ? disc.start_page : null;
          const discEnd = discStart !== null ? (disc.end_page ?? paper.total_pages) : null;
          const isSafePage = (p: number) =>
            !(spoilerLocked && discStart !== null && discEnd !== null && p >= discStart && p <= discEnd);
          const allSafePages = Array.from(
            { length: paper.total_pages },
            (_, i) => i + 1
          ).filter(isSafePage);
          const displayedPages = Array.from(
            new Set([...safeFigurePages, ...attachedFigures])
          ).sort((a, b) => a - b);
          const canQuickAttachCurrent =
            currentPage >= 1 &&
            currentPage <= paper.total_pages &&
            isSafePage(currentPage) &&
            !attachedFigures.includes(currentPage) &&
            attachedFigures.length < 3;

          return (
            <div className="flex flex-wrap items-center gap-1.5 rounded-2xl bg-[#F4F6F9] px-3 py-2">
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5F6368]">
                <Images className="h-3.5 w-3.5" />
                {safeFigurePages.length > 0
                  ? "附带图表页读图（选 1–3 页）："
                  : "手动附带页码读图（最多 3 页）："}
              </span>

              {displayedPages.map((pNum) => {
                const selected = attachedFigures.includes(pNum);
                return (
                  <div
                    key={pNum}
                    className={`inline-flex items-center rounded-full text-[11px] transition-colors ${
                      selected
                        ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                        : "bg-white text-[#5F6368] hover:bg-[#E8EEF6]/60"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => toggleFigureAttach(pNum)}
                      className="px-2.5 py-0.5"
                    >
                      p.{pNum}
                    </button>
                    <button
                      type="button"
                      onClick={() => onJumpToPage(pNum)}
                      title={`在左侧定位到第 ${pNum} 页`}
                      className="pr-2 text-[#80868B] hover:text-[#1F1F1F]"
                    >
                      <Eye className="h-3 w-3" />
                    </button>
                  </div>
                );
              })}

              {canQuickAttachCurrent && (
                <button
                  type="button"
                  onClick={() => toggleFigureAttach(currentPage)}
                  className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] hover:bg-[#E8EEF6]"
                >
                  + 当前页 (p.{currentPage})
                </button>
              )}

              {attachedFigures.length < 3 && allSafePages.length > 0 && (
                <select
                  aria-label="手动选择附带页码"
                  value=""
                  onChange={(e) => {
                    const p = Number(e.target.value);
                    if (Number.isFinite(p) && p >= 1 && !attachedFigures.includes(p)) {
                      toggleFigureAttach(p);
                    }
                  }}
                  className="rounded-full bg-white px-2.5 py-0.5 text-[11px] text-[#5F6368] focus:outline-none"
                >
                  <option value="">+ 自选页码</option>
                  {allSafePages
                    .filter((p) => !attachedFigures.includes(p))
                    .map((p) => (
                      <option key={p} value={p}>
                        第 {p} 页
                      </option>
                    ))}
                </select>
              )}
            </div>
          );
        })()}

        {/* Contextual Action Pills (Start / Round 2 / Next Step / Direct Stage 2) */}
        {paper && (
          <div className="flex flex-wrap items-center gap-1.5">
            {mode === "coach" ? (
              <>
                {currentStepMessageCount === 0 &&
                  !streaming &&
                  visibleMessages.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        if (!hasConfiguredModel) {
                          onOpenModelSettings();
                          return;
                        }
                        onStartStep();
                      }}
                      className="inline-flex items-center gap-1 rounded-full bg-[#E8EEF6] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] hover:bg-[#DCE5F2]"
                    >
                      <Play className="h-3 w-3 text-[#5F6368]" />
                      开始本步提问
                    </button>
                  )}

                {activeDef.maxSubRounds === 2 && subRound === 1 && (
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={() => onSelectStep(currentStep, 2)}
                    className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] hover:bg-[#E8EEF6] disabled:opacity-50"
                  >
                    <ArrowRight className="h-3 w-3 text-[#5F6368]" />
                    {currentStep === 4
                      ? "进入第二轮追问（最大缺陷挑战）"
                      : "进入第二轮（三栏底稿与裁决）"}
                  </button>
                )}

                {currentStep < 7 && (
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={() => onSelectStep(currentStep + 1, 1)}
                    className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-medium transition-colors disabled:opacity-50 ${
                      currentStep === 5
                        ? "bg-[#E7F5EC] text-[#1E6E3E] hover:bg-[#D5ECDD]"
                        : "bg-[#F4F6F9] text-[#1F1F1F] hover:bg-[#E8EEF6]"
                    }`}
                  >
                    {currentStep === 5 ? (
                      <>
                        <Unlock className="h-3 w-3" />
                        进入 Step 6 · 解锁 Discussion
                      </>
                    ) : (
                      <>
                        <ArrowRight className="h-3 w-3 text-[#5F6368]" />
                        进入下一步（Step {currentStep + 1}）
                      </>
                    )}
                  </button>
                )}
                {currentStep === 7 && (
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={onOpenExportModal}
                    className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-3 py-1 text-[11px] font-medium text-[#1E6E3E] transition-colors hover:bg-[#D5ECDD] disabled:opacity-50"
                  >
                    <FileOutput className="h-3 w-3" />
                    导出精读笔记
                  </button>
                )}
              </>
            ) : (
              <>
                {directStyle === "two_stage" && !directUnlocked && (
                  <button
                    type="button"
                    disabled={streaming}
                    onClick={() => {
                      if (!hasConfiguredModel) {
                        onOpenModelSettings();
                        return;
                      }
                      onStartStep(2);
                    }}
                    className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-3 py-1 text-[11px] font-medium text-[#1E6E3E] hover:bg-[#D5ECDD] disabled:opacity-50"
                  >
                    <Unlock className="h-3 w-3" />
                    解锁并生成第二阶段（对照 Discussion）
                  </button>
                )}
                {visibleMessages.length > 0 && (
                  <>
                    <button
                      type="button"
                      disabled={streaming}
                      onClick={() => {
                        if (!hasConfiguredModel) {
                          onOpenModelSettings();
                          return;
                        }
                        onStartStep(
                          directStyle === "two_stage"
                            ? directUnlocked
                              ? 2
                              : 1
                            : undefined
                        );
                      }}
                      className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-[11px] font-medium text-[#5F6368] hover:bg-[#E8EEF6] hover:text-[#1F1F1F] disabled:opacity-50"
                    >
                      <RotateCcw className="h-3 w-3" />
                      重新生成拆解
                    </button>
                    <button
                      type="button"
                      disabled={streaming}
                      onClick={onOpenExportModal}
                      className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-3 py-1 text-[11px] font-medium text-[#1E6E3E] hover:bg-[#D5ECDD] disabled:opacity-50"
                    >
                      <FileOutput className="h-3 w-3" />
                      导出精读笔记
                    </button>
                  </>
                )}
              </>
            )}

            {/* Gentle backend next_hint pill when actionable and distinct */}
            {nextHint &&
              (nextHint.action === "advance_round" ||
                nextHint.action === "advance_step" ||
                nextHint.action === "unlock_stage2") && (
                <button
                  type="button"
                  disabled={streaming}
                  onClick={() => handleExecuteHint(nextHint)}
                  className="ml-auto hidden items-center gap-1 rounded-full bg-[#E8EEF6]/70 px-2.5 py-1 text-[11px] text-[#1F1F1F] hover:bg-[#DCE5F2] xl:inline-flex"
                >
                  <span>建议：{nextHint.label}</span>
                </button>
              )}
          </div>
        )}

        {/* Gemini Mac Floating rounded-3xl Input Capsule */}
        <div className="rounded-3xl bg-[#F0F4F9] px-4 py-3 shadow-[0_1px_2px_rgba(31,31,31,0.04)]">
          <div className="flex items-end gap-2.5">
            <div className="min-w-0 flex-1">
              <textarea
                rows={2}
                disabled={!paper || streaming}
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={
                  !paper
                    ? "请先在左侧导入 PDF 文献..."
                    : mode === "coach"
                      ? `输入你在 Step ${currentStep}（${activeDef.shortTitle}）的思考与原文定位...（Cmd/Ctrl + Enter 发送）`
                      : "针对拆解报告继续追问细节...（Cmd/Ctrl + Enter 发送）"
                }
                className="max-h-36 w-full resize-none bg-transparent py-0.5 text-xs leading-relaxed text-[#1F1F1F] placeholder:text-[#80868B] focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              />
            </div>

            {streaming ? (
              <button
                type="button"
                onClick={onStopStream}
                title="停止生成"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#FCECEE] text-[#A62936] transition-colors hover:bg-[#FAD6DB]"
              >
                <Square className="h-3.5 w-3.5 fill-current" />
              </button>
            ) : (
              <button
                type="button"
                disabled={!paper || !inputValue.trim()}
                onClick={handleSubmit}
                title="发送（Cmd/Ctrl + Enter）"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#E8EEF6] text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:cursor-not-allowed disabled:opacity-45"
              >
                <ArrowUp className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>
      </div>
    </aside>
  );
}
