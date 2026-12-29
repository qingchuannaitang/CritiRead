"use client";

import { useState } from "react";
import {
  ArrowUpCircle,
  Check,
  Copy,
  Download,
  ExternalLink,
  ShieldCheck,
  X,
} from "lucide-react";
import { detectClientPlatform, openExternalUrl } from "@/lib/api";
import { MarkdownContent } from "@/components/MarkdownContent";
import type { UpdateCheckResponse } from "@/types/system";

interface UpdateModalProps {
  open: boolean;
  updateInfo: UpdateCheckResponse | null;
  onClose: () => void;
  onDismissVersion?: (version: string) => void;
}

function formatBytesMb(bytes: number | undefined): string {
  if (!bytes || bytes <= 0) return "";
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function UpdateModal({
  open,
  updateInfo,
  onClose,
  onDismissVersion,
}: UpdateModalProps) {
  const [copiedCmd, setCopiedCmd] = useState(false);

  if (!open || !updateInfo) return null;

  const platform = detectClientPlatform();
  const isMac = platform === "macos";
  const isWindows = platform === "windows";
  const primaryAsset = isMac
    ? updateInfo.macos_asset
    : isWindows
      ? updateInfo.windows_asset
      : null;

  const primaryDownloadUrl =
    primaryAsset?.download_url || updateInfo.release_url;
  const primaryLabel = isMac
    ? "下载 macOS 安装包 (.dmg)"
    : isWindows
      ? "下载 Windows 安装程序 (.exe)"
      : "前往 GitHub 下载安装包";
  const primarySize = formatBytesMb(primaryAsset?.size_bytes);
  const macAllowCmd = "xattr -cr /Applications/CritiRead.app";

  const handleCopyMacCmd = async () => {
    try {
      await navigator.clipboard.writeText(macAllowCmd);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      // ignore clipboard denial
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/25 p-4 backdrop-blur-[3px]">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="发现 CritiRead 新版本"
        className="flex max-h-[86vh] w-full max-w-xl flex-col overflow-hidden rounded-3xl bg-white shadow-[0_24px_64px_rgba(31,31,31,0.16)]"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-black/[0.06] px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[#E7F5EC] text-[#1E6E3E]">
              <ArrowUpCircle className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-[#1F1F1F]">
                发现 CritiRead 新版本
              </h2>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-[#5F6368]">
                <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 font-mono text-[11px]">
                  当前 v{updateInfo.current_version}
                </span>
                <span>→</span>
                <span className="rounded-full bg-[#E7F5EC] px-2 py-0.5 font-mono text-[11px] font-medium text-[#1E6E3E]">
                  最新 v{updateInfo.latest_version ?? "新版"}
                </span>
                {updateInfo.published_at && (
                  <span className="text-[11px] text-[#80868B]">
                    {updateInfo.published_at.slice(0, 10)}
                  </span>
                )}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="关闭更新弹窗"
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {/* Platform-aware Download CTA */}
          <div className="rounded-2xl bg-[#F4F6F9] p-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => void openExternalUrl(primaryDownloadUrl)}
                className="inline-flex items-center gap-2 rounded-full bg-[#1F1F1F] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#333333]"
              >
                <Download className="h-3.5 w-3.5" />
                <span>{primaryLabel}</span>
                {primarySize && (
                  <span className="rounded-full bg-white/15 px-1.5 py-0.5 font-mono text-[10px]">
                    {primarySize}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => void openExternalUrl(updateInfo.release_url)}
                className="inline-flex items-center gap-1.5 rounded-full bg-white px-3.5 py-2 text-xs font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6]"
              >
                <ExternalLink className="h-3.5 w-3.5 text-[#5F6368]" />
                <span>查看 GitHub Release 页面</span>
              </button>
            </div>

            <div className="mt-3 flex items-start gap-2 text-[11px] leading-relaxed text-[#5F6368]">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#1E6E3E]" />
              <span>
                {isMac
                  ? "下载新 .dmg 后拖入「应用程序」覆盖即可，已导入的本地文献库与 API Key 独立保存在系统数据目录，升级不会丢失数据。"
                  : isWindows
                    ? "下载并运行新版安装程序即可覆盖升级，已导入的本地文献库与 API Key 均保存在系统应用数据目录，升级不会丢失数据。"
                    : "下载对应平台最新安装包覆盖升级，所有本地文献库与 API Key 配置均自动保留。"}
              </span>
            </div>

            {isMac && (
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-white px-3 py-2 text-[11px] text-[#5F6368]">
                <div className="min-w-0">
                  <span className="mr-1.5 text-[#1F1F1F]">
                    macOS 首次打开未公证放行命令：
                  </span>
                  <code className="font-mono text-[11px] text-[#1F1F1F]">
                    {macAllowCmd}
                  </code>
                </div>
                <button
                  type="button"
                  onClick={() => void handleCopyMacCmd()}
                  className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#F4F6F9] px-2.5 py-1 text-[11px] font-medium text-[#1F1F1F] hover:bg-[#E8EEF6]"
                >
                  {copiedCmd ? (
                    <>
                      <Check className="h-3 w-3 text-[#1E6E3E]" />
                      <span>已复制</span>
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3 text-[#5F6368]" />
                      <span>复制命令</span>
                    </>
                  )}
                </button>
              </div>
            )}
          </div>

          {/* Release Notes */}
          {updateInfo.release_notes && (
            <div className="rounded-2xl border border-black/[0.06] bg-white p-4">
              <div className="mb-2 text-xs font-semibold text-[#1F1F1F]">
                更新说明
              </div>
              <div className="max-h-56 overflow-y-auto pr-1 text-xs leading-relaxed text-[#3C4043]">
                <MarkdownContent content={updateInfo.release_notes} />
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 border-t border-black/[0.06] px-6 py-3.5">
          {updateInfo.latest_version && onDismissVersion ? (
            <button
              type="button"
              onClick={() => {
                onDismissVersion(updateInfo.latest_version!);
                onClose();
              }}
              className="rounded-full px-3 py-1.5 text-xs text-[#5F6368] transition-colors hover:bg-black/[0.04] hover:text-[#1F1F1F]"
            >
              跳过本次版本提醒
            </button>
          ) : (
            <span />
          )}

          <button
            type="button"
            onClick={onClose}
            className="rounded-full bg-[#F4F6F9] px-4 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#E8EEF6]"
          >
            稍后再说
          </button>
        </div>
      </div>
    </div>
  );
}
