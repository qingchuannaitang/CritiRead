"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Check,
  Code2,
  Copy,
  Cpu,
  Download,
  ExternalLink,
  Eye,
  FolderOpen,
  FolderOutput,
  Loader2,
  RefreshCw,
  Settings2,
  Sparkles,
  X,
} from "lucide-react";
import {
  generatePaperMarkdown,
  getFileManagerLabel,
  openExportFolder,
  savePaperMarkdownToLocal,
} from "@/lib/api";
import { MarkdownContent } from "@/components/MarkdownContent";
import type {
  ExportMarkdownResponse,
  ExportSettingsResponse,
  ExportStyle,
} from "@/types/export";
import type { PaperDetail } from "@/types/paper";

interface ExportMarkdownModalProps {
  open: boolean;
  paper: PaperDetail | null;
  hasConfiguredModel: boolean;
  exportSettings: ExportSettingsResponse | null;
  onClose: () => void;
  onOpenModelSettings: () => void;
  onSwitchStorageLocation: () => void;
}

interface ParsedFrontmatter {
  entries: Array<{ key: string; value: string }>;
  body: string;
}

const FRONTMATTER_LABELS: Record<string, string> = {
  title: "标题",
  authors: "作者",
  year: "年份",
  file_name: "文件名",
  study_design: "研究设计",
  evidence_level: "证据强度",
  verdict: "最终裁决",
  progress: "精读进度",
  date_read: "精读日期",
  tags: "标签",
};

function parseFrontmatter(markdown: string): ParsedFrontmatter {
  const match = markdown.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!match) {
    return { entries: [], body: markdown };
  }
  const rawYaml = match[1];
  const body = match[2].trim();
  const entries: Array<{ key: string; value: string }> = [];

  for (const rawLine of rawYaml.split(/\r?\n/)) {
    const idx = rawLine.indexOf(":");
    if (idx <= 0) continue;
    const key = rawLine.slice(0, idx).trim();
    let val = rawLine.slice(idx + 1).trim();
    if (val.startsWith('"') && val.endsWith('"') && val.length >= 2) {
      val = val.slice(1, -1).replace(/\\"/g, '"').replace(/\\\\/g, "\\");
    }
    entries.push({ key, value: val });
  }
  return { entries, body };
}

export function ExportMarkdownModal({
  open,
  paper,
  hasConfiguredModel,
  exportSettings,
  onClose,
  onOpenModelSettings,
  onSwitchStorageLocation,
}: ExportMarkdownModalProps) {
  const [style, setStyle] = useState<ExportStyle>("template");
  const [viewMode, setViewMode] = useState<"preview" | "source">("preview");
  const [loadingGen, setLoadingGen] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);

  const [templateDraft, setTemplateDraft] =
    useState<ExportMarkdownResponse | null>(null);
  const [aiDraft, setAiDraft] = useState<ExportMarkdownResponse | null>(null);
  const [editedMarkdown, setEditedMarkdown] = useState("");
  const [suggestedFilename, setSuggestedFilename] = useState("精读笔记.md");

  // Action feedback
  const [copied, setCopied] = useState(false);
  const [savingLocal, setSavingLocal] = useState(false);
  const [revealingFinder, setRevealingFinder] = useState(false);
  const [fileManagerLabel, setFileManagerLabel] = useState("访达");

  useEffect(() => {
    setFileManagerLabel(getFileManagerLabel());
  }, []);
  const [saveFeedback, setSaveFeedback] = useState<{
    kind: "ok" | "error";
    text: string;
    savedPath?: string;
  } | null>(null);

  const activeDraft = style === "template" ? templateDraft : aiDraft;

  const activeModeBadge = useMemo(() => {
    if (!exportSettings || exportSettings.storage_mode === "standalone") {
      return "独立工作区 · notes/";
    }
    const sub = exportSettings.obsidian_subfolder.trim();
    return sub ? `Obsidian · ${sub}/` : "Obsidian · 仓库根目录";
  }, [exportSettings]);

  const effectiveTargetDir = exportSettings?.effective_notes_dir || "";

  const loadExportNote = useCallback(
    async (paperId: string, targetStyle: ExportStyle) => {
      setLoadingGen(true);
      setGenError(null);
      setSaveFeedback(null);
      try {
        const res = await generatePaperMarkdown(paperId, targetStyle);
        if (targetStyle === "template") {
          setTemplateDraft(res);
        } else {
          setAiDraft(res);
        }
        setEditedMarkdown(res.markdown);
        setSuggestedFilename(res.suggested_filename);
      } catch (err) {
        setGenError(
          err instanceof Error ? err.message : "生成 Markdown 笔记失败"
        );
      } finally {
        setLoadingGen(false);
      }
    },
    []
  );

  // Initialize when modal opens
  useEffect(() => {
    if (!open || !paper) return;
    setStyle("template");
    setViewMode("preview");
    setTemplateDraft(null);
    setAiDraft(null);
    setEditedMarkdown("");
    setGenError(null);
    setSaveFeedback(null);
    setCopied(false);

    void loadExportNote(paper.paper_id, "template");
  }, [open, paper, loadExportNote]);

  const handleSwitchStyle = (nextStyle: ExportStyle) => {
    if (!paper || loadingGen) return;
    if (nextStyle === "ai_polish" && !hasConfiguredModel) {
      setGenError("AI 提炼润色需要先配置主对话大模型 API Key。");
      return;
    }
    setStyle(nextStyle);
    setGenError(null);
    setSaveFeedback(null);

    if (nextStyle === "template" && templateDraft) {
      setEditedMarkdown(templateDraft.markdown);
      setSuggestedFilename(templateDraft.suggested_filename);
      return;
    }
    if (nextStyle === "ai_polish" && aiDraft) {
      setEditedMarkdown(aiDraft.markdown);
      setSuggestedFilename(aiDraft.suggested_filename);
      return;
    }
    void loadExportNote(paper.paper_id, nextStyle);
  };

  const handleCopyMarkdown = async () => {
    if (!editedMarkdown.trim()) return;
    try {
      await navigator.clipboard.writeText(editedMarkdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setSaveFeedback({
        kind: "error",
        text: "剪贴板复制失败，请手动在源码视图复制",
      });
    }
  };

  const handleDownloadFile = () => {
    if (!editedMarkdown.trim()) return;
    const blob = new Blob([editedMarkdown], {
      type: "text/markdown;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = suggestedFilename || "critiread-note.md";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleSaveToLocalDir = async () => {
    if (!paper || !editedMarkdown.trim()) return;
    setSavingLocal(true);
    setSaveFeedback(null);
    try {
      const res = await savePaperMarkdownToLocal(paper.paper_id, {
        markdown: editedMarkdown,
        filename: suggestedFilename,
      });
      setSaveFeedback({
        kind: "ok",
        text: `已保存至：${res.saved_path}`,
        savedPath: res.saved_path,
      });
    } catch (err) {
      setSaveFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "保存到本地目录失败",
      });
    } finally {
      setSavingLocal(false);
    }
  };

  const handleRevealInFinder = async (savedPath: string) => {
    setRevealingFinder(true);
    try {
      await openExportFolder(savedPath);
    } catch (err) {
      setSaveFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : `无法在${fileManagerLabel}中定位该文件`,
      });
    } finally {
      setRevealingFinder(false);
    }
  };

  const parsedPreview = useMemo(
    () => parseFrontmatter(editedMarkdown),
    [editedMarkdown]
  );

  if (!open || !paper) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="导出结构化精读笔记"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F1F1F]/25 p-4 backdrop-blur-sm"
    >
      <div className="flex h-[88vh] w-full max-w-4xl flex-col overflow-hidden rounded-3xl bg-white shadow-[0_24px_64px_rgba(31,31,31,0.16)] ring-1 ring-black/[0.06]">
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-black/[0.06] px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-[#1F1F1F]">
              导出结构化精读笔记
            </h2>
            <p className="mt-0.5 truncate text-xs text-[#5F6368]">
              {paper.title} · {suggestedFilename}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.05] hover:text-[#1F1F1F]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mode & View Switch Bar */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 bg-[#F7F9FC] px-6 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="导出生成模式"
              className="inline-flex items-center rounded-full bg-[#E8EEF6]/70 p-0.5"
            >
              <button
                type="button"
                disabled={loadingGen}
                onClick={() => handleSwitchStyle("template")}
                className={`rounded-full px-3 py-1 text-xs transition-all ${
                  style === "template"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                快速汇编（零消耗）
              </button>
              <button
                type="button"
                disabled={loadingGen}
                onClick={() => handleSwitchStyle("ai_polish")}
                className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs transition-all ${
                  style === "ai_polish"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                <Sparkles className="h-3 w-3" />
                AI 提炼润色
              </button>
            </div>

            {style === "ai_polish" && activeDraft?.model && (
              <span className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] text-[#5F6368]">
                <Cpu className="h-3 w-3" />
                {activeDraft.provider_name ?? activeDraft.provider_id} ·{" "}
                {activeDraft.model}
              </span>
            )}

            {style === "ai_polish" && aiDraft && !loadingGen && (
              <button
                type="button"
                onClick={() => void loadExportNote(paper.paper_id, "ai_polish")}
                className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
              >
                <RefreshCw className="h-3 w-3" />
                重新提炼
              </button>
            )}
          </div>

          <div
            role="group"
            aria-label="预览与源码切换"
            className="inline-flex items-center rounded-full bg-[#E8EEF6]/70 p-0.5"
          >
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs transition-all ${
                viewMode === "preview"
                  ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                  : "text-[#5F6368] hover:text-[#1F1F1F]"
              }`}
            >
              <Eye className="h-3 w-3" />
              渲染预览
            </button>
            <button
              type="button"
              onClick={() => setViewMode("source")}
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs transition-all ${
                viewMode === "source"
                  ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                  : "text-[#5F6368] hover:text-[#1F1F1F]"
              }`}
            >
              <Code2 className="h-3 w-3" />
              Markdown 源码
            </button>
          </div>
        </div>

        {/* Error banner */}
        {genError && (
          <div className="mx-6 mt-3 flex shrink-0 items-center justify-between gap-2 rounded-2xl bg-[#FCECEE] px-4 py-2 text-xs text-[#A62936]">
            <div className="flex items-center gap-1.5">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{genError}</span>
            </div>
            {!hasConfiguredModel && (
              <button
                type="button"
                onClick={onOpenModelSettings}
                className="shrink-0 rounded-full bg-white px-3 py-1 text-[11px] font-medium text-[#1F1F1F]"
              >
                打开模型设置
              </button>
            )}
          </div>
        )}

        {/* Main Content Preview / Editable Source */}
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-4">
          {loadingGen ? (
            <div className="flex h-full flex-col items-center justify-center gap-2.5 text-xs text-[#5F6368]">
              <Loader2 className="h-5 w-5 animate-spin" />
              <span>
                {style === "ai_polish"
                  ? "正在调用主精读模型提炼一页纸高密度笔记..."
                  : "正在汇编 7 步结构化精读笔记..."}
              </span>
            </div>
          ) : viewMode === "preview" ? (
            <div className="space-y-4">
              {parsedPreview.entries.length > 0 && (
                <div className="rounded-2xl bg-[#F4F6F9] p-4">
                  <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[#5F6368]">
                    YAML Frontmatter 元数据属性
                  </div>
                  <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2">
                    {parsedPreview.entries.map((entry) => (
                      <div
                        key={entry.key}
                        className="flex min-w-0 items-baseline gap-2"
                      >
                        <span className="shrink-0 font-medium text-[#5F6368]">
                          {FRONTMATTER_LABELS[entry.key] ?? entry.key}:
                        </span>
                        <span
                          className="truncate text-[#1F1F1F]"
                          title={entry.value}
                        >
                          {entry.value || "—"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="rounded-2xl bg-white px-1">
                <MarkdownContent content={parsedPreview.body} />
              </div>
            </div>
          ) : (
            <textarea
              value={editedMarkdown}
              onChange={(e) => setEditedMarkdown(e.target.value)}
              spellCheck={false}
              className="h-full min-h-[360px] w-full resize-none rounded-2xl bg-[#F4F6F9] p-4 font-mono text-xs leading-relaxed text-[#1F1F1F] focus:bg-white focus:ring-1 focus:ring-[#8FA8C8] focus:outline-none"
            />
          )}
        </div>

        {/* Footer: Active Storage Mode Bar + Save Feedback with Finder Reveal + 3 Actions */}
        <div className="shrink-0 space-y-2.5 border-t border-black/[0.06] bg-[#F7F9FC] px-6 py-3.5">
          {/* Active storage location strip */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-white px-3.5 py-2 shadow-[0_1px_2px_rgba(31,31,31,0.04)]">
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#E8EEF6] px-2.5 py-0.5 text-[11px] font-medium text-[#1F1F1F]">
                <FolderOpen className="h-3 w-3 text-[#5F6368]" />
                {activeModeBadge}
              </span>
              <span
                className="min-w-0 truncate font-mono text-[11px] text-[#5F6368]"
                title={effectiveTargetDir}
              >
                {effectiveTargetDir || "尚未配置保存路径"}
              </span>
            </div>

            <button
              type="button"
              onClick={onSwitchStorageLocation}
              className="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium text-[#5F6368] transition-colors hover:bg-[#E8EEF6]/70 hover:text-[#1F1F1F]"
            >
              <Settings2 className="h-3 w-3" />
              切换存储位置
            </button>
          </div>

          {saveFeedback && (
            <div
              className={`flex flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2 text-xs ${
                saveFeedback.kind === "ok"
                  ? "bg-[#E7F5EC] text-[#1E6E3E]"
                  : "bg-[#FCECEE] text-[#A62936]"
              }`}
            >
              <span className="min-w-0 flex-1 break-all">
                {saveFeedback.text}
              </span>
              {saveFeedback.kind === "ok" && saveFeedback.savedPath && (
                <button
                  type="button"
                  disabled={revealingFinder}
                  onClick={() =>
                    void handleRevealInFinder(saveFeedback.savedPath!)
                  }
                  className="inline-flex shrink-0 items-center gap-1 rounded-full bg-white px-3 py-1 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)] transition-colors hover:bg-[#F4F6F9] disabled:opacity-50"
                >
                  {revealingFinder ? (
                    <Loader2 className="h-3 w-3 animate-spin text-[#5F6368]" />
                  ) : (
                    <ExternalLink className="h-3 w-3 text-[#5F6368]" />
                  )}
                  在{fileManagerLabel}中定位
                </button>
              )}
            </div>
          )}

          {/* 3 Primary Actions */}
          <div className="flex flex-wrap items-center justify-end gap-2 pt-0.5">
            <button
              type="button"
              disabled={loadingGen || !editedMarkdown.trim()}
              onClick={() => void handleCopyMarkdown()}
              className="inline-flex items-center gap-1.5 rounded-full bg-white px-4 py-2 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6] disabled:opacity-45"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-[#1E6E3E]" />
                  已复制 Markdown
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5 text-[#5F6368]" />
                  一键复制 Markdown
                </>
              )}
            </button>

            <button
              type="button"
              disabled={loadingGen || !editedMarkdown.trim()}
              onClick={handleDownloadFile}
              className="inline-flex items-center gap-1.5 rounded-full bg-white px-4 py-2 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6] disabled:opacity-45"
            >
              <Download className="h-3.5 w-3.5 text-[#5F6368]" />
              下载 .md 文件
            </button>

            <button
              type="button"
              disabled={loadingGen || savingLocal || !editedMarkdown.trim()}
              onClick={() => void handleSaveToLocalDir()}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-45"
            >
              {savingLocal ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
              ) : (
                <FolderOutput className="h-3.5 w-3.5 text-[#5F6368]" />
              )}
              保存到本地目录
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
