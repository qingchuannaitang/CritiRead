"use client";

import { useState } from "react";
import { Loader2, ShieldAlert, X } from "lucide-react";
import type {
  PaperDetail,
  PaperSectionsPatchRequest,
  SectionKey,
} from "@/types/paper";

interface SectionCalibratorModalProps {
  paper: PaperDetail;
  saving: boolean;
  onClose: () => void;
  onSave: (payload: PaperSectionsPatchRequest) => Promise<void>;
}

interface RowFormState {
  start: string;
  end: string;
}

const CALIBRATED_ROWS: {
  key: SectionKey;
  label: string;
  hint?: string;
  highlight?: boolean;
}[] = [
  { key: "abstract", label: "摘要 (Abstract)" },
  { key: "introduction", label: "引言 (Introduction)" },
  { key: "methods", label: "方法 (Methods)" },
  { key: "results", label: "结果 (Results)" },
  {
    key: "discussion_conclusion",
    label: "讨论 / 结论 (Discussion)",
    hint: "防剧透遮罩与后端物理剔除的核心起始页",
    highlight: true,
  },
  { key: "references", label: "参考文献 (References)" },
];

function toInput(val: number | null | undefined): string {
  return val != null ? String(val) : "";
}

export function SectionCalibratorModal({
  paper,
  saving,
  onClose,
  onSave,
}: SectionCalibratorModalProps) {
  const [rows, setRows] = useState<Record<SectionKey, RowFormState>>({
    metadata: {
      start: toInput(paper.sections.metadata.start_page),
      end: toInput(paper.sections.metadata.end_page),
    },
    abstract: {
      start: toInput(paper.sections.abstract.start_page),
      end: toInput(paper.sections.abstract.end_page),
    },
    introduction: {
      start: toInput(paper.sections.introduction.start_page),
      end: toInput(paper.sections.introduction.end_page),
    },
    methods: {
      start: toInput(paper.sections.methods.start_page),
      end: toInput(paper.sections.methods.end_page),
    },
    results: {
      start: toInput(paper.sections.results.start_page),
      end: toInput(paper.sections.results.end_page),
    },
    discussion_conclusion: {
      start: toInput(paper.sections.discussion_conclusion.start_page),
      end: toInput(paper.sections.discussion_conclusion.end_page),
    },
    references: {
      start: toInput(paper.sections.references.start_page),
      end: toInput(paper.sections.references.end_page),
    },
  });

  const [introLastPage, setIntroLastPage] = useState<string>(
    toInput(paper.sections.introduction.last_paragraph_page)
  );
  const [fundingPage, setFundingPage] = useState<string>(
    toInput(
      paper.sections.metadata.funding_page ??
        paper.sections.metadata.competing_interests_page
    )
  );
  const [error, setError] = useState<string | null>(null);

  const parseOptionalPage = (raw: string, label: string): number | null => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    const num = Number(trimmed);
    if (!Number.isInteger(num) || num < 1 || num > paper.total_pages) {
      throw new Error(
        `「${label}」页码必须为 1–${paper.total_pages} 之间的整数`
      );
    }
    return num;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    try {
      const sectionsPatch: PaperSectionsPatchRequest["sections"] = {};

      for (const item of CALIBRATED_ROWS) {
        const startVal = parseOptionalPage(
          rows[item.key].start,
          `${item.label} 起始页`
        );
        const endVal = parseOptionalPage(
          rows[item.key].end,
          `${item.label} 结束页`
        );

        if (startVal === null && endVal === null) {
          sectionsPatch[item.key] = { detected: false };
        } else {
          const finalStart = startVal ?? endVal!;
          const finalEnd = endVal ?? finalStart;
          if (finalStart > finalEnd) {
            throw new Error(
              `「${item.label}」起始页 (${finalStart}) 不能大于结束页 (${finalEnd})`
            );
          }
          sectionsPatch[item.key] = {
            detected: true,
            start_page: finalStart,
            end_page: finalEnd,
          };
        }
      }

      const parsedIntroLast = parseOptionalPage(introLastPage, "引言末段页");
      if (parsedIntroLast !== null) {
        sectionsPatch.introduction = {
          ...sectionsPatch.introduction,
          last_paragraph_page: parsedIntroLast,
        };
      }

      const parsedFunding = parseOptionalPage(fundingPage, "资助/利益声明页");
      if (parsedFunding !== null) {
        sectionsPatch.metadata = {
          funding_page: parsedFunding,
        };
      }

      await onSave({ sections: sectionsPatch });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存章节校准失败");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F1F1F]/20 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-3xl bg-white shadow-[0_16px_48px_rgba(31,31,31,0.14)] ring-1 ring-black/[0.05]">
        <div className="flex items-center justify-between px-6 pb-3 pt-5">
          <div>
            <h2 className="text-sm font-semibold text-[#1F1F1F]">
              校准章节起止页码
            </h2>
            <p className="mt-0.5 text-xs text-[#5F6368]">
              共 {paper.total_pages} 页（1-based）；留空则标记该章节未识别。
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full p-1.5 text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-6 pb-5 pt-2">
          <div className="space-y-2">
            {CALIBRATED_ROWS.map((item) => (
              <div
                key={item.key}
                className={`rounded-2xl px-3.5 py-2.5 ${
                  item.highlight ? "bg-[#FEF3DF]/75" : "bg-[#F4F6F9]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5 text-xs font-medium text-[#1F1F1F]">
                      {item.highlight && (
                        <ShieldAlert className="h-3.5 w-3.5 text-[#8A5300]" />
                      )}
                      {item.label}
                    </div>
                    {item.hint && (
                      <p className="mt-0.5 text-[11px] text-[#8A5300]">
                        {item.hint}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5 text-xs text-[#5F6368]">
                    <span>第</span>
                    <input
                      type="number"
                      min={1}
                      max={paper.total_pages}
                      placeholder="起"
                      value={rows[item.key].start}
                      onChange={(e) =>
                        setRows((prev) => ({
                          ...prev,
                          [item.key]: {
                            ...prev[item.key],
                            start: e.target.value,
                          },
                        }))
                      }
                      className="w-15 rounded-full bg-white px-2 py-1 text-center font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                    <span>–</span>
                    <input
                      type="number"
                      min={1}
                      max={paper.total_pages}
                      placeholder="止"
                      value={rows[item.key].end}
                      onChange={(e) =>
                        setRows((prev) => ({
                          ...prev,
                          [item.key]: {
                            ...prev[item.key],
                            end: e.target.value,
                          },
                        }))
                      }
                      className="w-15 rounded-full bg-white px-2 py-1 text-center font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                    <span>页</span>
                  </div>
                </div>
              </div>
            ))}

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-2xl bg-[#F4F6F9] px-3.5 py-2.5">
                <span className="text-xs font-medium text-[#1F1F1F]">
                  引言末段页
                </span>
                <input
                  type="number"
                  min={1}
                  max={paper.total_pages}
                  placeholder="页码"
                  value={introLastPage}
                  onChange={(e) => setIntroLastPage(e.target.value)}
                  className="w-15 rounded-full bg-white px-2 py-1 text-center font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>

              <div className="flex items-center justify-between rounded-2xl bg-[#F4F6F9] px-3.5 py-2.5">
                <span className="text-xs font-medium text-[#1F1F1F]">
                  资助/声明页
                </span>
                <input
                  type="number"
                  min={1}
                  max={paper.total_pages}
                  placeholder="页码"
                  value={fundingPage}
                  onChange={(e) => setFundingPage(e.target.value)}
                  className="w-15 rounded-full bg-white px-2 py-1 text-center font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>
            </div>
          </div>

          {error && (
            <div className="rounded-2xl bg-[#FCECEE] px-3.5 py-2 text-xs text-[#A62936]">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-full px-4 py-1.5 text-xs font-medium text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-5 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-60"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              保存校准
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
