"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BookMarked,
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  FolderSearch,
  HardDrive,
  Loader2,
  RotateCcw,
  Save,
} from "lucide-react";
import {
  getFileManagerLabel,
  openExportFolder,
  pickExportFolder,
  updateExportSettings,
} from "@/lib/api";
import type { ExportSettingsResponse, StorageMode } from "@/types/export";

interface StorageSettingsTabProps {
  exportSettings: ExportSettingsResponse | null;
  onExportSettingsChange: (next: ExportSettingsResponse) => void;
}

const SUBDIR_LABELS: Record<string, string> = {
  notes: "notes/ · 精读笔记",
  cards: "cards/ · 提炼卡片",
  figures: "figures/ · 图表快照",
};

export function StorageSettingsTab({
  exportSettings,
  onExportSettingsChange,
}: StorageSettingsTabProps) {
  const [mode, setMode] = useState<StorageMode>(
    exportSettings?.storage_mode ?? "standalone"
  );
  const [standaloneDir, setStandaloneDir] = useState<string>(
    exportSettings?.standalone_dir ?? ""
  );
  const [obsidianVaultDir, setObsidianVaultDir] = useState<string>(
    exportSettings?.obsidian_vault_dir ?? ""
  );
  const [obsidianSubfolder, setObsidianSubfolder] = useState<string>(
    exportSettings?.obsidian_subfolder ?? "CritiRead"
  );
  const [pickedObsidianHint, setPickedObsidianHint] = useState<boolean | null>(
    null
  );

  const [saving, setSaving] = useState(false);
  const [pickingFor, setPickingFor] = useState<StorageMode | null>(null);
  const [openingFinder, setOpeningFinder] = useState(false);
  const [fileManagerLabel, setFileManagerLabel] = useState("访达");

  useEffect(() => {
    setFileManagerLabel(getFileManagerLabel());
  }, []);
  const [feedback, setFeedback] = useState<{
    kind: "ok" | "error" | "info";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!exportSettings) return;
    setMode(exportSettings.storage_mode);
    setStandaloneDir(exportSettings.standalone_dir);
    setObsidianVaultDir(exportSettings.obsidian_vault_dir);
    setObsidianSubfolder(exportSettings.obsidian_subfolder);
    setPickedObsidianHint(null);
  }, [exportSettings]);

  const liveObsidianPreview = useMemo(() => {
    const vault = obsidianVaultDir.trim().replace(/\/+$/, "");
    if (!vault) return "请先选择或填写 Obsidian 仓库根目录";
    const sub = obsidianSubfolder
      .trim()
      .replace(/\\/g, "/")
      .replace(/^\/+|\/+$/g, "");
    return sub ? `${vault}/${sub}` : vault;
  }, [obsidianVaultDir, obsidianSubfolder]);

  const effectiveDisplayPath = useMemo(() => {
    if (exportSettings?.effective_notes_dir) {
      return exportSettings.effective_notes_dir;
    }
    if (mode === "standalone") {
      const base = standaloneDir.trim().replace(/\/+$/, "");
      return base ? `${base}/notes` : "~/Documents/CritiRead/notes";
    }
    return liveObsidianPreview;
  }, [exportSettings, mode, standaloneDir, liveObsidianPreview]);

  const showObsidianDetected =
    pickedObsidianHint !== null
      ? pickedObsidianHint
      : Boolean(
          exportSettings &&
            obsidianVaultDir.trim() === exportSettings.obsidian_vault_dir &&
            exportSettings.is_valid_obsidian_vault
        );

  const persistSettings = async (override?: {
    storage_mode?: StorageMode;
    standalone_dir?: string;
    reset_standalone_dir?: boolean;
    obsidian_vault_dir?: string;
    obsidian_subfolder?: string;
  }) => {
    setSaving(true);
    setFeedback(null);
    try {
      const next = await updateExportSettings({
        storage_mode: override?.storage_mode ?? mode,
        standalone_dir:
          override?.reset_standalone_dir
            ? undefined
            : (override?.standalone_dir ?? standaloneDir),
        reset_standalone_dir: override?.reset_standalone_dir ?? false,
        obsidian_vault_dir: override?.obsidian_vault_dir ?? obsidianVaultDir,
        obsidian_subfolder: override?.obsidian_subfolder ?? obsidianSubfolder,
      });
      onExportSettingsChange(next);
      setPickedObsidianHint(null);
      setFeedback({
        kind: "ok",
        text: "产物存储与导出配置已保存并立即生效。",
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "保存存储配置失败",
      });
    } finally {
      setSaving(false);
    }
  };

  const handlePickFolder = async (target: StorageMode) => {
    setPickingFor(target);
    setFeedback(null);
    try {
      const prompt =
        target === "standalone"
          ? "请选择 CritiRead 独立工作区根目录"
          : "请选择你的 Obsidian 仓库根目录";
      const res = await pickExportFolder(prompt);
      if (!res.supported) {
        setFeedback({
          kind: "info",
          text: res.message ?? "当前平台请手动输入文件夹路径",
        });
        return;
      }
      if (res.cancelled || !res.path) {
        return;
      }

      if (target === "standalone") {
        setMode("standalone");
        setStandaloneDir(res.path);
        await persistSettings({
          storage_mode: "standalone",
          standalone_dir: res.path,
        });
      } else {
        setMode("obsidian");
        setObsidianVaultDir(res.path);
        setPickedObsidianHint(res.is_valid_obsidian_vault);
        await persistSettings({
          storage_mode: "obsidian",
          obsidian_vault_dir: res.path,
          obsidian_subfolder: obsidianSubfolder,
        });
      }
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "调用系统文件夹选择器失败",
      });
    } finally {
      setPickingFor(null);
    }
  };

  const handleOpenInFinder = async () => {
    setOpeningFinder(true);
    setFeedback(null);
    try {
      await openExportFolder();
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : `打开${fileManagerLabel}失败`,
      });
    } finally {
      setOpeningFinder(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Top Active Effective Destination Banner */}
      <section className="rounded-2xl bg-[#F4F6F9] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-[#1F1F1F]">
                当前生效的精读笔记保存目录
              </span>
              <span className="rounded-full bg-[#E8EEF6] px-2.5 py-0.5 text-[11px] font-medium text-[#1F1F1F]">
                {exportSettings?.storage_mode === "obsidian"
                  ? "Obsidian 仓库模式"
                  : "独立本地工作区"}
              </span>
            </div>
            <p
              className="mt-1.5 truncate font-mono text-xs text-[#5F6368]"
              title={effectiveDisplayPath}
            >
              {effectiveDisplayPath}
            </p>
          </div>

          <button
            type="button"
            disabled={openingFinder || !exportSettings?.is_valid}
            onClick={() => void handleOpenInFinder()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-white px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6] disabled:cursor-not-allowed disabled:opacity-45"
          >
            {openingFinder ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
            ) : (
              <ExternalLink className="h-3.5 w-3.5 text-[#5F6368]" />
            )}
            在{fileManagerLabel}中打开
          </button>
        </div>
      </section>

      {/* Two Radio Mode Cards */}
      <div className="space-y-3">
        {/* Card 1: Standalone Local Workspace */}
        <section
          onClick={() => setMode("standalone")}
          className={`cursor-pointer rounded-2xl p-5 transition-all ${
            mode === "standalone"
              ? "bg-[#F4F7FB] ring-2 ring-[#8FA8C8]"
              : "bg-[#F4F6F9]/75 ring-1 ring-black/[0.05] hover:bg-[#F4F6F9]"
          }`}
        >
          <div className="flex items-start justify-between gap-3">
            <label className="flex cursor-pointer items-start gap-3">
              <input
                type="radio"
                name="storage_mode"
                checked={mode === "standalone"}
                onChange={() => setMode("standalone")}
                className="mt-0.5 h-4 w-4 accent-[#5F7B9E]"
              />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <HardDrive className="h-4 w-4 text-[#5F6368]" />
                  <span className="text-xs font-semibold text-[#1F1F1F]">
                    独立本地工作区（默认，开箱即用）
                  </span>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-[#5F6368]">
                  自动维护清晰的本地产物目录，默认位于{" "}
                  <span className="font-mono">~/Documents/CritiRead</span>
                  ，精读笔记自动归档至 <span className="font-mono">notes/</span>。
                </p>
              </div>
            </label>
          </div>

          <div
            className="mt-3.5 space-y-2.5 pl-7"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={standaloneDir}
                onChange={(e) => {
                  setMode("standalone");
                  setStandaloneDir(e.target.value);
                  setFeedback(null);
                }}
                placeholder={
                  exportSettings?.default_standalone_dir ||
                  "~/Documents/CritiRead"
                }
                className="min-w-[240px] flex-1 rounded-xl bg-white px-3 py-2 font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
              />

              <button
                type="button"
                disabled={pickingFor !== null || saving}
                onClick={() => void handlePickFolder("standalone")}
                className="inline-flex items-center gap-1.5 rounded-full bg-white px-3.5 py-2 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6] disabled:opacity-50"
              >
                {pickingFor === "standalone" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
                ) : (
                  <FolderSearch className="h-3.5 w-3.5 text-[#5F6368]" />
                )}
                选择文件夹…
              </button>

              <button
                type="button"
                disabled={saving}
                onClick={() =>
                  void persistSettings({
                    storage_mode: "standalone",
                    reset_standalone_dir: true,
                  })
                }
                className="inline-flex items-center gap-1 rounded-full px-3 py-2 text-xs text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                恢复默认路径
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {(exportSettings?.standalone_subdirs ?? [
                "notes",
                "cards",
                "figures",
              ]).map((sub) => (
                <span
                  key={sub}
                  className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] text-[#5F6368] shadow-[0_1px_2px_rgba(31,31,31,0.03)]"
                >
                  {SUBDIR_LABELS[sub] ?? `${sub}/`}
                </span>
              ))}
            </div>
          </div>
        </section>

        {/* Card 2: Obsidian Vault Mode */}
        <section
          onClick={() => setMode("obsidian")}
          className={`cursor-pointer rounded-2xl p-5 transition-all ${
            mode === "obsidian"
              ? "bg-[#F4F7FB] ring-2 ring-[#8FA8C8]"
              : "bg-[#F4F6F9]/75 ring-1 ring-black/[0.05] hover:bg-[#F4F6F9]"
          }`}
        >
          <div className="flex items-start justify-between gap-3">
            <label className="flex cursor-pointer items-start gap-3">
              <input
                type="radio"
                name="storage_mode"
                checked={mode === "obsidian"}
                onChange={() => setMode("obsidian")}
                className="mt-0.5 h-4 w-4 accent-[#5F7B9E]"
              />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <BookMarked className="h-4 w-4 text-[#5F6368]" />
                  <span className="text-xs font-semibold text-[#1F1F1F]">
                    Obsidian 仓库模式
                  </span>
                  {obsidianVaultDir.trim() &&
                    (showObsidianDetected ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[#E7F5EC] px-2.5 py-0.5 text-[10px] font-medium text-[#1E6E3E]">
                        <CheckCircle2 className="h-3 w-3" />
                        已识别到 .obsidian 仓库
                      </span>
                    ) : (
                      <span className="rounded-full bg-[#FEF3DF] px-2.5 py-0.5 text-[10px] text-[#8A5300]">
                        未检测到 .obsidian 目录（仍可正常保存）
                      </span>
                    ))}
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-[#5F6368]">
                  直接写入你的 Obsidian 知识库，带完整 YAML Frontmatter 属性与标签；归档子目录保存时按需自动递归创建。
                </p>
              </div>
            </label>
          </div>

          <div
            className="mt-3.5 space-y-3 pl-7"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={obsidianVaultDir}
                onChange={(e) => {
                  setMode("obsidian");
                  setObsidianVaultDir(e.target.value);
                  setPickedObsidianHint(null);
                  setFeedback(null);
                }}
                placeholder="~/Documents/MyObsidianVault"
                className="min-w-[240px] flex-1 rounded-xl bg-white px-3 py-2 font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
              />
              <button
                type="button"
                disabled={pickingFor !== null || saving}
                onClick={() => void handlePickFolder("obsidian")}
                className="inline-flex items-center gap-1.5 rounded-full bg-white px-3.5 py-2 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6] disabled:opacity-50"
              >
                {pickingFor === "obsidian" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
                ) : (
                  <FolderOpen className="h-3.5 w-3.5 text-[#5F6368]" />
                )}
                选择仓库…
              </button>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label className="block text-[11px] font-medium text-[#5F6368]">
                  归档子目录（留空则存仓库根目录）
                </label>
                <input
                  type="text"
                  value={obsidianSubfolder}
                  onChange={(e) => {
                    setMode("obsidian");
                    setObsidianSubfolder(e.target.value);
                    setFeedback(null);
                  }}
                  placeholder="CritiRead（可填多级如 Papers/CritiRead）"
                  className="mt-1 w-full rounded-xl bg-white px-3 py-1.5 font-mono text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>
              <div className="flex flex-col justify-end">
                <span className="text-[11px] font-medium text-[#5F6368]">
                  最终落盘路径实时预览
                </span>
                <div
                  className="mt-1 truncate rounded-xl bg-white/80 px-3 py-1.5 font-mono text-xs text-[#1F1F1F]"
                  title={liveObsidianPreview}
                >
                  {liveObsidianPreview}
                </div>
              </div>
            </div>
          </div>
        </section>
      </div>

      {/* Feedback & Save Button */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="min-w-0 flex-1">
          {feedback && (
            <div
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs ${
                feedback.kind === "ok"
                  ? "bg-[#E7F5EC] text-[#1E6E3E]"
                  : feedback.kind === "error"
                    ? "bg-[#FCECEE] text-[#A62936]"
                    : "bg-[#E8EEF6] text-[#1F1F1F]"
              }`}
            >
              {feedback.kind === "ok" ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              )}
              <span>{feedback.text}</span>
            </div>
          )}
        </div>

        <button
          type="button"
          disabled={saving}
          onClick={() => void persistSettings()}
          className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-5 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-50"
        >
          {saving ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-[#5F6368]" />
          ) : (
            <Save className="h-3.5 w-3.5 text-[#5F6368]" />
          )}
          保存存储设置
        </button>
      </div>
    </div>
  );
}
