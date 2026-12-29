"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowUpCircle,
  BookOpen,
  ChevronDown,
  Cpu,
  FileOutput,
  FileText,
  Loader2,
  PanelLeft,
  PanelLeftClose,
  Settings2,
  Upload,
  X,
} from "lucide-react";
import { isTauriMacOS } from "@/lib/api";
import type { PaperSummary, WorkspaceMode } from "@/types/paper";
import type { UpdateCheckResponse } from "@/types/system";

export type HealthState = "checking" | "connected" | "disconnected";

interface TopNavbarProps {
  papers: PaperSummary[];
  currentPaper: PaperSummary | null;
  uploading: boolean;
  healthState: HealthState;
  healthError: string | null;
  mode: WorkspaceMode;
  activeModelLabel: string | null;
  sidebarOpen: boolean;
  updateInfo?: UpdateCheckResponse | null;
  onToggleSidebar: () => void;
  onModeChange: (mode: WorkspaceMode) => void;
  onUploadFile: (file: File) => void;
  onSelectPaper: (paperId: string) => void;
  onRecheckHealth: () => void;
  onOpenModelSettings: () => void;
  onOpenExportModal: () => void;
  onOpenUpdateModal?: () => void;
}

export function TopNavbar({
  papers,
  currentPaper,
  uploading,
  healthState,
  healthError,
  mode,
  activeModelLabel,
  sidebarOpen,
  updateInfo = null,
  onToggleSidebar,
  onModeChange,
  onUploadFile,
  onSelectPaper,
  onRecheckHealth,
  onOpenModelSettings,
  onOpenExportModal,
  onOpenUpdateModal,
}: TopNavbarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [paperMenuOpen, setPaperMenuOpen] = useState(false);
  const [isMacDesktop, setIsMacDesktop] = useState(false);

  useEffect(() => {
    setIsMacDesktop(isTauriMacOS());
  }, []);

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      onUploadFile(file);
    }
    event.target.value = "";
  };

  const dotClass =
    healthState === "connected"
      ? "bg-[#2E8B57]"
      : healthState === "checking"
        ? "bg-[#9AA0A6] animate-pulse"
        : "bg-[#D93025]";

  const statusText =
    healthState === "connected"
      ? "服务在线"
      : healthState === "checking"
        ? "检测中"
        : "服务离线";

  return (
    <header
      data-tauri-drag-region
      className={`relative z-30 flex h-13 shrink-0 items-center justify-between gap-3 bg-[#F3F6FA] ${
        isMacDesktop ? "pl-[84px] pr-4" : "px-4"
      }`}
    >
      {/* Left: Sidebar Toggle + Brand + Soft Tonal Import Pill + Paper Switcher */}
      <div className="flex min-w-0 items-center gap-2.5">
        <button
          type="button"
          onClick={onToggleSidebar}
          title={sidebarOpen ? "收起文献库侧边栏" : "展开文献库侧边栏"}
          aria-label={sidebarOpen ? "收起文献库侧边栏" : "展开文献库侧边栏"}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[#5F6368] transition-colors hover:bg-black/[0.05] hover:text-[#1F1F1F]"
        >
          {sidebarOpen ? (
            <PanelLeftClose className="h-4 w-4" />
          ) : (
            <PanelLeft className="h-4 w-4" />
          )}
        </button>

        <div className="flex shrink-0 items-center gap-2 pr-1">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#E8EEF6] text-[#1F1F1F]">
            <BookOpen className="h-4 w-4" />
          </div>
          <span className="text-[15px] font-semibold tracking-tight text-[#1F1F1F]">
            CritiRead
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
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-[#E8EEF6] px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] active:bg-[#D2DDEC] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {uploading ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
          ) : (
            <Upload className="h-3.5 w-3.5 text-[#5F6368]" />
          )}
          {uploading ? "解析中..." : "导入 PDF"}
        </button>

        {/* Current paper pill & local switcher */}
        <div className="relative min-w-0 shrink">
          {currentPaper ? (
            <button
              type="button"
              onClick={() => setPaperMenuOpen((prev) => !prev)}
              className="flex max-w-[160px] items-center gap-1.5 rounded-full bg-white/90 px-3 py-1.5 text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-white md:max-w-[220px] xl:max-w-[320px]"
              title={currentPaper.filename}
            >
              <FileText className="h-3.5 w-3.5 shrink-0 text-[#5F6368]" />
              <span className="truncate font-medium">
                {currentPaper.filename}
              </span>
              <span className="shrink-0 font-mono text-[11px] text-[#5F6368]">
                {currentPaper.total_pages}p
              </span>
              {papers.length > 1 && (
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#80868B]" />
              )}
            </button>
          ) : (
            <span className="truncate px-1 text-xs text-[#80868B]">
              尚未导入 PDF 文献
            </span>
          )}

          {paperMenuOpen && papers.length > 0 && (
            <div className="absolute left-0 top-full z-40 mt-2 w-80 rounded-2xl bg-white p-2 shadow-[0_12px_32px_rgba(31,31,31,0.10)] ring-1 ring-black/[0.06]">
              <div className="flex items-center justify-between px-2.5 py-1.5 text-[11px] font-medium text-[#5F6368]">
                <span>本地已解析文献 ({papers.length})</span>
                <button
                  type="button"
                  onClick={() => setPaperMenuOpen(false)}
                  className="rounded-full p-1 text-[#80868B] hover:bg-black/[0.04] hover:text-[#1F1F1F]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="max-h-64 space-y-0.5 overflow-y-auto">
                {papers.map((item) => {
                  const active = item.paper_id === currentPaper?.paper_id;
                  return (
                    <button
                      key={item.paper_id}
                      type="button"
                      onClick={() => {
                        onSelectPaper(item.paper_id);
                        setPaperMenuOpen(false);
                      }}
                      className={`flex w-full items-start justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs transition-colors ${
                        active
                          ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                          : "text-[#1F1F1F] hover:bg-[#F4F6F9]"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="truncate">{item.filename}</div>
                        <div className="mt-0.5 truncate text-[11px] font-normal text-[#5F6368]">
                          {item.title}
                        </div>
                      </div>
                      <span className="shrink-0 font-mono text-[11px] text-[#5F6368]">
                        {item.total_pages}p
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Dedicated draggable empty titlebar spacer for Tauri desktop */}
      <div
        data-tauri-drag-region
        className="hidden min-w-4 flex-1 self-stretch sm:block"
      />

      {/* Right: Backend status dot + Mode Switch + Active Model Pill + Settings */}
      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          onClick={onRecheckHealth}
          title={
            healthError
              ? `后端连接异常：${healthError}（点击重新检测）`
              : `${statusText}（点击重新检测）`
          }
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-xs text-[#5F6368] transition-colors hover:bg-black/[0.04] hover:text-[#1F1F1F]"
        >
          <span className={`h-2 w-2 rounded-full ${dotClass}`} />
          <span className="hidden xl:inline">{statusText}</span>
        </button>

        {/* Soft rounded-full segmented mode switch */}
        <div
          role="group"
          aria-label="精读模式切换"
          className="hidden items-center rounded-full bg-[#E5EBF3]/80 p-0.5 md:flex"
        >
          <button
            type="button"
            onClick={() => onModeChange("coach")}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-all ${
              mode === "coach"
                ? "bg-white text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                : "text-[#5F6368] hover:text-[#1F1F1F]"
            }`}
          >
            精读教练
          </button>
          <button
            type="button"
            onClick={() => onModeChange("direct")}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-all ${
              mode === "direct"
                ? "bg-white text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                : "text-[#5F6368] hover:text-[#1F1F1F]"
            }`}
          >
            AI 拆解
          </button>
        </div>

        {/* Active primary model lightweight pill */}
        <button
          type="button"
          onClick={onOpenModelSettings}
          title={
            activeModelLabel
              ? `当前主精读模型：${activeModelLabel}`
              : "尚未配置主精读模型，点击配置"
          }
          className={`hidden max-w-[205px] items-center gap-1.5 rounded-full px-3 py-1.5 text-xs transition-colors lg:inline-flex ${
            activeModelLabel
              ? "bg-white/85 text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] hover:bg-white"
              : "bg-transparent text-[#5F6368] hover:bg-black/[0.04]"
          }`}
        >
          <Cpu className="h-3.5 w-3.5 shrink-0 text-[#5F6368]" />
          <span className="truncate">
            {activeModelLabel ? activeModelLabel : "未配置模型"}
          </span>
        </button>

        {updateInfo?.has_update && updateInfo.latest_version && onOpenUpdateModal && (
          <button
            type="button"
            onClick={onOpenUpdateModal}
            title={`发现 CritiRead 新版本 v${updateInfo.latest_version}，点击查看更新并下载`}
            className="inline-flex items-center gap-1.5 rounded-full bg-[#E7F5EC] px-3 py-1.5 text-xs font-medium text-[#1E6E3E] transition-colors hover:bg-[#D8EFE1]"
          >
            <ArrowUpCircle className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden sm:inline">
              新版本 v{updateInfo.latest_version}
            </span>
          </button>
        )}

        <button
          type="button"
          aria-disabled={!currentPaper}
          onClick={() => {
            if (currentPaper) {
              onOpenExportModal();
            }
          }}
          title={
            currentPaper
              ? "导出结构化 Markdown 精读笔记"
              : "请先从左侧选择或导入一篇论文"
          }
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${
            currentPaper
              ? "bg-[#E8EEF6] text-[#1F1F1F] hover:bg-[#DCE5F2]"
              : "cursor-not-allowed bg-[#EEF2F7] text-[#9AA0A6]"
          }`}
        >
          <FileOutput
            className={`h-3.5 w-3.5 ${
              currentPaper ? "text-[#5F6368]" : "text-[#B0B5BA]"
            }`}
          />
          <span>导出笔记</span>
        </button>

        <button
          type="button"
          onClick={onOpenModelSettings}
          title="模型大脑与存储导出设置"
          className="inline-flex items-center gap-1.5 rounded-full bg-white/90 px-3 py-1.5 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-white"
        >
          <Settings2 className="h-3.5 w-3.5 text-[#5F6368]" />
          <span>设置</span>
        </button>
      </div>
    </header>
  );
}
