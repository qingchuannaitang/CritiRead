"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Gavel,
  ListChecks,
  Save,
  Send,
} from "lucide-react";
import type { ChecklistItem, ChecklistItemPatch } from "@/types/session";

interface StepChecklistPanelProps {
  step: number;
  items: ChecklistItem[];
  finalVerdict: string;
  streaming: boolean;
  onPatchChecklist: (updates: ChecklistItemPatch[]) => void;
  onSaveFinalVerdict: (verdict: string) => void;
  onSubmitVerdictToCoach: (verdict: string) => void;
}

export function StepChecklistPanel({
  step,
  items,
  finalVerdict,
  streaming,
  onPatchChecklist,
  onSaveFinalVerdict,
  onSubmitVerdictToCoach,
}: StepChecklistPanelProps) {
  const [expanded, setExpanded] = useState(true);
  const [localLocators, setLocalLocators] = useState<Record<string, string>>(
    {}
  );
  const [localNotes, setLocalNotes] = useState<Record<string, string>>({});
  const [verdictDraft, setVerdictDraft] = useState(finalVerdict);
  const [verdictSavedTip, setVerdictSavedTip] = useState(false);

  const stepItems = items.filter((item) => item.step === step);

  useEffect(() => {
    const locs: Record<string, string> = {};
    const notes: Record<string, string> = {};
    for (const item of items) {
      locs[item.id] = item.locator;
      notes[item.id] = item.note;
    }
    setLocalLocators(locs);
    setLocalNotes(notes);
  }, [items]);

  useEffect(() => {
    setVerdictDraft(finalVerdict);
  }, [finalVerdict]);

  if (step !== 4 && step !== 7) {
    return null;
  }

  const completedCount = stepItems.filter((item) => item.checked).length;

  const commitItem = (id: string, checkedOverride?: boolean) => {
    const current = stepItems.find((i) => i.id === id);
    if (!current) return;
    onPatchChecklist([
      {
        id,
        checked: checkedOverride ?? current.checked,
        locator: localLocators[id] ?? current.locator,
        note: localNotes[id] ?? current.note,
      },
    ]);
  };

  return (
    <section className="rounded-2xl bg-[#F4F6F9] px-4 py-3">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between text-left"
      >
        <div className="flex items-center gap-2">
          <ListChecks className="h-4 w-4 text-[#5F6368]" />
          <span className="text-xs font-semibold text-[#1F1F1F]">
            {step === 4
              ? "Step 4 方法学 5 项硬核核查清单"
              : "Step 7 唱反调 3 项清单与一句话最终裁决"}
          </span>
          <span className="rounded-full bg-white px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
            {completedCount}/{stepItems.length}
          </span>
        </div>
        {expanded ? (
          <ChevronUp className="h-4 w-4 text-[#5F6368]" />
        ) : (
          <ChevronDown className="h-4 w-4 text-[#5F6368]" />
        )}
      </button>

      {expanded && (
        <div className="mt-3 max-h-[36vh] space-y-2 overflow-y-auto pr-1">
          {stepItems.map((item) => (
            <div
              key={item.id}
              className="rounded-xl bg-white p-2.5 shadow-[0_1px_2px_rgba(31,31,31,0.03)]"
            >
              <div className="flex items-start gap-2">
                <button
                  type="button"
                  onClick={() => commitItem(item.id, !item.checked)}
                  className="mt-0.5 shrink-0 text-[#5F6368] hover:text-[#1F1F1F]"
                  aria-label={item.label}
                >
                  {item.checked ? (
                    <CheckCircle2 className="h-4 w-4 text-[#1E6E3E]" />
                  ) : (
                    <Circle className="h-4 w-4 text-[#9AA0A6]" />
                  )}
                </button>
                <div className="min-w-0 flex-1">
                  <div
                    className={`text-xs leading-snug ${
                      item.checked
                        ? "font-medium text-[#1F1F1F]"
                        : "text-[#1F1F1F]"
                    }`}
                  >
                    {item.label}
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    <input
                      type="text"
                      value={localLocators[item.id] ?? ""}
                      onChange={(e) =>
                        setLocalLocators((prev) => ({
                          ...prev,
                          [item.id]: e.target.value,
                        }))
                      }
                      onBlur={() => commitItem(item.id)}
                      placeholder="有/无 + 原文位置（如 p.4 Methods）"
                      className="rounded-lg bg-[#F4F6F9] px-2.5 py-1 text-[11px] text-[#1F1F1F] placeholder:text-[#80868B] focus:bg-white focus:ring-1 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                    <input
                      type="text"
                      value={localNotes[item.id] ?? ""}
                      onChange={(e) =>
                        setLocalNotes((prev) => ({
                          ...prev,
                          [item.id]: e.target.value,
                        }))
                      }
                      onBlur={() => commitItem(item.id)}
                      placeholder="简记关键细节或硬伤"
                      className="rounded-lg bg-[#F4F6F9] px-2.5 py-1 text-[11px] text-[#1F1F1F] placeholder:text-[#80868B] focus:bg-white focus:ring-1 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                  </div>
                </div>
              </div>
            </div>
          ))}

          {/* Step 7 One-Sentence Final Verdict Box */}
          {step === 7 && (
            <div className="mt-2.5 rounded-xl bg-white p-3 shadow-[0_1px_2px_rgba(31,31,31,0.04)]">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#1F1F1F]">
                  <Gavel className="h-3.5 w-3.5 text-[#5F6368]" />
                  <span>一句话最终裁决（证据等级 + 结论可信度）</span>
                </div>
                {verdictSavedTip && (
                  <span className="text-[11px] text-[#1E6E3E]">已保存</span>
                )}
              </div>
              <textarea
                rows={2}
                value={verdictDraft}
                onChange={(e) => {
                  setVerdictDraft(e.target.value);
                  setVerdictSavedTip(false);
                }}
                placeholder="例：体外+动物机制证据较稳健，但临床回顾性队列缺少混杂校正，结论外推可信度中等偏低。"
                className="mt-2 w-full resize-none rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] placeholder:text-[#80868B] focus:bg-white focus:ring-1 focus:ring-[#8FA8C8] focus:outline-none"
              />
              <div className="mt-2 flex flex-wrap items-center justify-end gap-1.5">
                <button
                  type="button"
                  disabled={!verdictDraft.trim()}
                  onClick={() => {
                    onSaveFinalVerdict(verdictDraft.trim());
                    setVerdictSavedTip(true);
                  }}
                  className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] hover:bg-[#E8EEF6] disabled:opacity-45"
                >
                  <Save className="h-3 w-3 text-[#5F6368]" />
                  仅保存裁决
                </button>
                <button
                  type="button"
                  disabled={streaming || !verdictDraft.trim()}
                  onClick={() => {
                    const trimmed = verdictDraft.trim();
                    onSaveFinalVerdict(trimmed);
                    setVerdictSavedTip(true);
                    onSubmitVerdictToCoach(`我的一句话最终裁决：${trimmed}`);
                  }}
                  className="inline-flex items-center gap-1 rounded-full bg-[#E8EEF6] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] hover:bg-[#DCE5F2] disabled:opacity-45"
                >
                  <Send className="h-3 w-3 text-[#5F6368]" />
                  保存并请教练点评自洽性
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
