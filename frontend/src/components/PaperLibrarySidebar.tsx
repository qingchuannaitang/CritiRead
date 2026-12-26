"use client";

import { useRef, useState } from "react";
import {
  CheckCircle2,
  Clock,
  FileText,
  Library,
  Loader2,
  Plus,
  Trash2,
} from "lucide-react";
import type { PaperSummary } from "@/types/paper";

interface PaperLibrarySidebarProps {
  papers: PaperSummary[];
  activePaperId: string | null;
  uploading: boolean;
  deletingId: string | null;
  onSelectPaper: (paperId: string) => void;
  onUploadFile: (file: File) => void;
  onDeletePaper: (paperId: string) => void;
}

function formatShortTime(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const mm = String(dt.getMonth() + 1).padStart(2, "0");
  const dd = String(dt.getDate()).padStart(2, "0");
  const hh = String(dt.getHours()).padStart(2, "0");
  const min = String(dt.getMinutes()).padStart(2, "0");
  return `${mm}-${dd} ${hh}:${min}`;
}

export function PaperLibrarySidebar({
  papers,
  activePaperId,
  uploading,
  deletingId,
  onSelectPaper,
  onUploadFile,
  onDeletePaper,
}: PaperLibrarySidebarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      onUploadFile(file);
    }
    event.target.value = "";
  };

  return (
    <aside
      aria-label="本地文献库"
      className="flex h-full w-64 shrink-0 flex-col overflow-hidden rounded-2xl bg-[#F8FAFD] shadow-[0_1px_3px_rgba(31,31,31,0.035),0_4px_14px_rgba(31,31,31,0.02)] xl:w-[272px]"
    >
      {/* Header */}
      <div className="flex shrink-0 items-center justify-between gap-2 px-3.5 pb-2.5 pt-3.5">
        <div className="flex items-center gap-1.5">
          <Library className="h-4 w-4 text-[#5F6368]" />
          <span className="text-xs font-semibold text-[#1F1F1F]">文献库</span>
          <span className="rounded-full bg-[#E8EEF6] px-2 py-0.5 font-mono text-[10px] font-medium text-[#5F6368]">
            {papers.length}
          </span>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          onChange={handleFileChange}
          className="hidden"
        />
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
          className="inline-flex items-center gap-1 rounded-full bg-[#E8EEF6] px-2.5 py-1 text-[11px] font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-50"
        >
          {uploading ? (
            <Loader2 className="h-3 w-3 animate-spin text-[#5F6368]" />
          ) : (
            <Plus className="h-3 w-3 text-[#5F6368]" />
          )}
          导入
        </button>
      </div>

      {/* Paper Cards List */}
      <div className="flex-1 space-y-1.5 overflow-y-auto px-2.5 pb-3">
        {papers.length === 0 ? (
          <div className="mt-4 rounded-2xl bg-white/80 px-4 py-6 text-center">
            <FileText className="mx-auto h-5 w-5 text-[#9AA0A6]" />
            <p className="mt-2 text-xs font-medium text-[#1F1F1F]">
              暂无本地文献
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-[#5F6368]">
              导入 PDF 后将自动持久化至本地 SQLite，每篇独立保存 7 步精读进度。
            </p>
          </div>
        ) : (
          papers.map((item) => {
            const active = item.paper_id === activePaperId;
            const isConfirming = confirmDeleteId === item.paper_id;
            const isDeleting = deletingId === item.paper_id;
            const stepNum = item.current_step ?? 1;
            const completed = Boolean(item.is_completed);
            const hasActivity = Boolean(item.has_session_activity);
            const timeLabel = formatShortTime(
              item.last_read_at ?? item.updated_at
            );

            return (
              <div
                key={item.paper_id}
                className={`group relative rounded-2xl p-3 transition-colors ${
                  active
                    ? "bg-[#E8EEF6] shadow-[0_1px_2px_rgba(31,31,31,0.04)]"
                    : "bg-white/85 hover:bg-white"
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    setConfirmDeleteId(null);
                    onSelectPaper(item.paper_id);
                  }}
                  className="block w-full text-left"
                >
                  <div className="pr-6 text-xs font-medium leading-snug text-[#1F1F1F] line-clamp-2">
                    {item.title || item.filename}
                  </div>
                  <div className="mt-1 truncate text-[11px] text-[#5F6368]">
                    {item.filename}
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    {completed ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-2 py-0.5 text-[10px] font-medium text-[#1E6E3E]">
                        <CheckCircle2 className="h-2.5 w-2.5" />
                        已完成
                      </span>
                    ) : (
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-medium ${
                          hasActivity
                            ? active
                              ? "bg-white/90 text-[#1F1F1F]"
                              : "bg-[#E8EEF6] text-[#1F1F1F]"
                            : "bg-[#EEF1F6] text-[#5F6368]"
                        }`}
                      >
                        Step {stepNum}/7
                      </span>
                    )}

                    <span className="font-mono text-[10px] text-[#5F6368]">
                      {item.total_pages}p
                    </span>

                    {timeLabel && (
                      <span className="ml-auto inline-flex items-center gap-0.5 text-[10px] text-[#80868B]">
                        <Clock className="h-2.5 w-2.5" />
                        {timeLabel}
                      </span>
                    )}
                  </div>
                </button>

                {/* Delete button (hover reveal) */}
                {!isConfirming && (
                  <button
                    type="button"
                    disabled={isDeleting}
                    onClick={(e) => {
                      e.stopPropagation();
                      setConfirmDeleteId(item.paper_id);
                    }}
                    title="删除这篇文献及精读记录"
                    className="absolute right-2 top-2.5 rounded-full p-1 text-[#80868B] opacity-0 transition-all hover:bg-[#FCECEE] hover:text-[#A62936] focus:opacity-100 group-hover:opacity-100"
                  >
                    {isDeleting ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" />
                    )}
                  </button>
                )}

                {/* Inline two-step delete confirmation */}
                {isConfirming && (
                  <div className="mt-2.5 flex items-center justify-between gap-2 rounded-xl bg-[#FCECEE] px-2.5 py-1.5 text-[11px]">
                    <span className="font-medium text-[#A62936]">
                      确认删除记录与原文件？
                    </span>
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded-full bg-white px-2 py-0.5 text-[10px] text-[#5F6368] hover:text-[#1F1F1F]"
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => {
                          setConfirmDeleteId(null);
                          onDeletePaper(item.paper_id);
                        }}
                        className="rounded-full bg-[#A62936] px-2 py-0.5 text-[10px] font-medium text-white hover:bg-[#8E202C] disabled:opacity-60"
                      >
                        删除
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
