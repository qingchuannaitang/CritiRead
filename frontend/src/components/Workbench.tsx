"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, ArrowUpCircle, Loader2, X } from "lucide-react";
import {
  deletePaper,
  fetchExportSettings,
  fetchHealth,
  fetchOcrSettings,
  fetchPaperDetail,
  fetchPapers,
  fetchPaperSession,
  fetchProviderSettings,
  fetchTauriBackendInfo,
  fetchUpdateCheck,
  getApiBaseUrl,
  isTauriDesktop,
  patchPaperSections,
  patchPaperSession,
  reparsePaper,
  resetPaperSession,
  streamSessionChat,
  streamSessionStart,
  uploadPaperPdf,
} from "@/lib/api";
import { ExportMarkdownModal } from "@/components/ExportMarkdownModal";
import { ModelSettingsModal } from "@/components/ModelSettingsModal";
import { PaperLibrarySidebar } from "@/components/PaperLibrarySidebar";
import { ReadingWorkspacePane } from "@/components/ReadingWorkspacePane";
import { SectionCalibratorModal } from "@/components/SectionCalibratorModal";
import { TopNavbar, type HealthState } from "@/components/TopNavbar";
import { UpdateModal } from "@/components/UpdateModal";
import type { ExportSettingsResponse, SettingsTab } from "@/types/export";
import type { OcrSettingsResponse } from "@/types/ocr";
import type {
  PaperDetail,
  PaperSectionsPatchRequest,
  PaperSummary,
  WorkspaceMode,
} from "@/types/paper";
import type { SettingsResponse } from "@/types/provider";
import type {
  ChecklistItemPatch,
  DirectStyle,
  NextActionHint,
  ReadingSession,
  SessionStreamEvent,
  SessionStreamMeta,
} from "@/types/session";
import type { UpdateCheckResponse } from "@/types/system";

const PdfReaderPane = dynamic(() => import("@/components/PdfReaderPane"), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center rounded-2xl bg-white text-xs text-[#5F6368]">
      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
      正在初始化本地 PDF 阅读器...
    </div>
  ),
});

export function Workbench() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const draggingRef = useRef<boolean>(false);
  const streamAbortRef = useRef<AbortController | null>(null);

  const [leftWidthPct, setLeftWidthPct] = useState<number>(56);
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [paper, setPaper] = useState<PaperDetail | null>(null);
  const [session, setSession] = useState<ReadingSession | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [jumpSeq, setJumpSeq] = useState<number>(0);
  const [selectedSectionId, setSelectedSectionId] = useState<string | null>(
    null
  );
  const [fallbackStep, setFallbackStep] = useState<number>(1);
  const [fallbackMode, setFallbackMode] = useState<WorkspaceMode>("coach");
  const [figureDrawerOpen, setFigureDrawerOpen] = useState<boolean>(false);
  const [calibratorOpen, setCalibratorOpen] = useState<boolean>(false);
  const [modelSettingsOpen, setModelSettingsOpen] = useState<boolean>(false);
  const [settingsInitialTab, setSettingsInitialTab] =
    useState<SettingsTab>("models");
  const [exportModalOpen, setExportModalOpen] = useState<boolean>(false);
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(true);
  const [deletingPaperId, setDeletingPaperId] = useState<string | null>(null);
  const [providerSettings, setProviderSettings] =
    useState<SettingsResponse | null>(null);
  const [ocrSettings, setOcrSettings] = useState<OcrSettingsResponse | null>(
    null
  );
  const [exportSettings, setExportSettings] =
    useState<ExportSettingsResponse | null>(null);
  const [uploading, setUploading] = useState<boolean>(false);
  const [reparsing, setReparsing] = useState<boolean>(false);
  const [savingSections, setSavingSections] = useState<boolean>(false);
  const [bannerNotice, setBannerNotice] = useState<{
    kind: "error" | "info";
    text: string;
  } | null>(null);

  // Streaming conversation state
  const [streaming, setStreaming] = useState<boolean>(false);
  const [streamingText, setStreamingText] = useState<string>("");
  const [streamingMeta, setStreamingMeta] = useState<SessionStreamMeta | null>(
    null
  );
  const [nextHint, setNextHint] = useState<NextActionHint | null>(null);
  const [streamError, setStreamError] = useState<{
    code?: string;
    message: string;
  } | null>(null);

  const [healthState, setHealthState] = useState<HealthState>("checking");
  const [healthError, setHealthError] = useState<string | null>(null);
  const [desktopBooting, setDesktopBooting] = useState<boolean>(false);
  const [desktopBootStatus, setDesktopBootStatus] = useState<string>(
    "正在启动本地精读引擎..."
  );
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResponse | null>(
    null
  );
  const [checkingUpdate, setCheckingUpdate] = useState<boolean>(false);
  const [updateModalOpen, setUpdateModalOpen] = useState<boolean>(false);
  const [updateBannerDismissed, setUpdateBannerDismissed] =
    useState<boolean>(false);
  const initialUpdateCheckedRef = useRef<boolean>(false);

  const mode: WorkspaceMode = session?.mode ?? fallbackMode;
  const currentStep = session?.current_step ?? fallbackStep;

  const spoilerLocked = session
    ? session.mode === "coach"
      ? session.current_step <= 5
      : session.direct_style === "two_stage" && !session.direct_stage_unlocked
    : currentStep <= 5;
  const includeDiscussion = !spoilerLocked;

  const checkHealth = useCallback(async () => {
    setHealthState("checking");
    setHealthError(null);
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 5000);
    try {
      const data = await fetchHealth(controller.signal);
      if (data.status === "ok") {
        setHealthState("connected");
      } else {
        throw new Error("健康检查返回状态异常");
      }
    } catch (err) {
      setHealthState("disconnected");
      setHealthError(
        err instanceof Error ? err.message : `无法连接到 ${getApiBaseUrl()}`
      );
    } finally {
      window.clearTimeout(timer);
    }
  }, []);

  const refreshPaperList = useCallback(async () => {
    try {
      const list = await fetchPapers();
      setPapers(list);
    } catch {
      // Backend might be offline; health indicator already reflects state
    }
  }, []);

  const refreshProviderSettings = useCallback(async () => {
    try {
      const data = await fetchProviderSettings();
      setProviderSettings(data);
    } catch {
      // Backend might be offline; ignore silently
    }
  }, []);

  const refreshExportSettings = useCallback(async () => {
    try {
      const data = await fetchExportSettings();
      setExportSettings(data);
    } catch {
      // Backend might be offline; ignore silently
    }
  }, []);

  const refreshOcrSettings = useCallback(async () => {
    try {
      const data = await fetchOcrSettings();
      setOcrSettings(data);
    } catch {
      // Backend might be offline; ignore silently
    }
  }, []);

  const handleCheckUpdate = useCallback(async (force = false) => {
    setCheckingUpdate(true);
    try {
      const res = await fetchUpdateCheck(force);
      setUpdateInfo(res);
      if (res.has_update && res.latest_version) {
        try {
          const dismissed = window.localStorage.getItem(
            "critiread_dismissed_update_version"
          );
          setUpdateBannerDismissed(!force && dismissed === res.latest_version);
        } catch {
          setUpdateBannerDismissed(false);
        }
        if (force) {
          setUpdateModalOpen(true);
        }
      }
    } catch {
      // Ignore silent update check failures
    } finally {
      setCheckingUpdate(false);
    }
  }, []);

  const handleDismissUpdateVersion = useCallback((version: string) => {
    setUpdateBannerDismissed(true);
    try {
      window.localStorage.setItem(
        "critiread_dismissed_update_version",
        version
      );
    } catch {
      // ignore storage errors
    }
  }, []);

  useEffect(() => {
    if (healthState === "connected" && !initialUpdateCheckedRef.current) {
      initialUpdateCheckedRef.current = true;
      const timer = window.setTimeout(() => {
        void handleCheckUpdate(false);
      }, 1500);
      return () => window.clearTimeout(timer);
    }
  }, [healthState, handleCheckUpdate]);

  const openUnifiedSettings = useCallback(
    (tab: SettingsTab = "models") => {
      setSettingsInitialTab(tab);
      void refreshProviderSettings();
      void refreshOcrSettings();
      void refreshExportSettings();
      setModelSettingsOpen(true);
    },
    [refreshProviderSettings, refreshOcrSettings, refreshExportSettings]
  );

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("critiread.sidebarOpen");
      if (saved === "false") {
        setSidebarOpen(false);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    const bootstrap = async () => {
      if (!isTauriDesktop()) {
        void checkHealth();
        void refreshPaperList();
        void refreshProviderSettings();
        void refreshOcrSettings();
        void refreshExportSettings();
        return;
      }

      // Desktop mode: show calm daylight boot state while Python Sidecar warms up
      setDesktopBooting(true);
      setHealthState("checking");
      setHealthError(null);
      const deadline = Date.now() + 45000;

      while (!cancelled && Date.now() < deadline) {
        const info = await fetchTauriBackendInfo();
        if (cancelled) return;
        if (info?.error) {
          setHealthState("disconnected");
          setHealthError(info.error);
          setDesktopBooting(false);
          return;
        }
        if (info?.status_message) {
          setDesktopBootStatus(info.status_message);
        }
        if (info?.ready && info.base_url) {
          setHealthState("connected");
          setDesktopBooting(false);
          void Promise.all([
            refreshPaperList(),
            refreshProviderSettings(),
            refreshOcrSettings(),
            refreshExportSettings(),
          ]);
          return;
        }
        if (info?.base_url) {
          try {
            const controller = new AbortController();
            const timer = window.setTimeout(() => controller.abort(), 800);
            const h = await fetchHealth(controller.signal);
            window.clearTimeout(timer);
            if (!cancelled && h.status === "ok") {
              setHealthState("connected");
              setDesktopBooting(false);
              void Promise.all([
                refreshPaperList(),
                refreshProviderSettings(),
                refreshOcrSettings(),
                refreshExportSettings(),
              ]);
              return;
            }
          } catch {
            // Sidecar still starting up; continue silent polling
          }
        }
        await new Promise((resolve) => window.setTimeout(resolve, 120));
      }

      if (!cancelled) {
        setDesktopBooting(false);
        void checkHealth();
      }
    };

    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [
    checkHealth,
    refreshPaperList,
    refreshProviderSettings,
    refreshOcrSettings,
    refreshExportSettings,
  ]);

  // Prevent accidental WebView navigation when dropping files outside the PDF drop zone
  useEffect(() => {
    const preventNav = (e: DragEvent) => {
      e.preventDefault();
    };
    window.addEventListener("dragover", preventNav);
    window.addEventListener("drop", preventNav);
    return () => {
      window.removeEventListener("dragover", preventNav);
      window.removeEventListener("drop", preventNav);
    };
  }, []);

  const handleToggleSidebar = () => {
    setSidebarOpen((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("critiread.sidebarOpen", String(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const stopActiveStream = useCallback(() => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort();
      streamAbortRef.current = null;
    }
    setStreaming(false);
  }, []);

  // Keep backend physical anti-spoiler paper payload synced with spoilerLocked
  const activePaperId = paper?.paper_id ?? null;
  useEffect(() => {
    if (!activePaperId) return;
    let cancelled = false;
    const syncDetail = async () => {
      try {
        const refreshed = await fetchPaperDetail(
          activePaperId,
          includeDiscussion
        );
        if (!cancelled) {
          setPaper(refreshed);
        }
      } catch {
        // Keep existing state if refresh fails transiently
      }
    };
    void syncDetail();
    return () => {
      cancelled = true;
    };
  }, [activePaperId, includeDiscussion]);

  const loadSessionForPaper = useCallback(async (paperId: string) => {
    try {
      const loaded = await fetchPaperSession(paperId);
      setSession(loaded);
      setFallbackStep(loaded.current_step);
      setFallbackMode(loaded.mode);
      setNextHint(null);
      setStreamError(null);
    } catch {
      setSession(null);
    }
  }, []);

  const handleUploadFile = async (file: File) => {
    stopActiveStream();
    setUploading(true);
    setBannerNotice(null);
    try {
      const detail = await uploadPaperPdf(file, false);
      setPaper(detail);
      setCurrentPage(1);
      setJumpSeq((s) => s + 1);
      setSelectedSectionId(null);
      setFigureDrawerOpen(false);
      if (detail.ocr_notice) {
        setBannerNotice({ kind: "info", text: detail.ocr_notice });
      }
      await Promise.all([
        refreshPaperList(),
        loadSessionForPaper(detail.paper_id),
      ]);
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "PDF 上传解析失败",
      });
    } finally {
      setUploading(false);
    }
  };

  const handleSelectPaper = async (paperId: string) => {
    stopActiveStream();
    setBannerNotice(null);
    try {
      const loadedSession = await fetchPaperSession(paperId);
      const nextLocked =
        loadedSession.mode === "coach"
          ? loadedSession.current_step <= 5
          : loadedSession.direct_style === "two_stage" &&
            !loadedSession.direct_stage_unlocked;
      const detail = await fetchPaperDetail(paperId, !nextLocked);
      setSession(loadedSession);
      setFallbackStep(loadedSession.current_step);
      setFallbackMode(loadedSession.mode);
      setPaper(detail);
      setCurrentPage(1);
      setJumpSeq((s) => s + 1);
      setSelectedSectionId(null);
      setFigureDrawerOpen(false);
      setNextHint(null);
      setStreamError(null);
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "加载论文失败",
      });
    }
  };

  const handleDeletePaper = async (paperId: string) => {
    stopActiveStream();
    setDeletingPaperId(paperId);
    setBannerNotice(null);
    try {
      await deletePaper(paperId);
      const remaining = papers.filter((p) => p.paper_id !== paperId);
      setPapers(remaining);
      if (paper?.paper_id === paperId) {
        if (remaining.length > 0) {
          await handleSelectPaper(remaining[0].paper_id);
        } else {
          setPaper(null);
          setSession(null);
          setCurrentPage(1);
          setSelectedSectionId(null);
          setFigureDrawerOpen(false);
          setExportModalOpen(false);
          setNextHint(null);
          setStreamError(null);
        }
      }
      await refreshPaperList();
      setBannerNotice({ kind: "info", text: "已删除该文献及本地精读记录。" });
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "删除文献失败",
      });
    } finally {
      setDeletingPaperId(null);
    }
  };

  const handleSaveCalibration = async (payload: PaperSectionsPatchRequest) => {
    if (!paper) return;
    setSavingSections(true);
    try {
      const updated = await patchPaperSections(
        paper.paper_id,
        payload,
        includeDiscussion
      );
      setPaper(updated);
      await refreshPaperList();
      setBannerNotice({
        kind: "info",
        text: "章节页码校准已保存并即时生效。",
      });
    } finally {
      setSavingSections(false);
    }
  };

  const handleReparsePaper = async (engineId: string | null) => {
    if (!paper || reparsing) return;
    stopActiveStream();
    setReparsing(true);
    setBannerNotice(null);
    try {
      const updated = await reparsePaper(
        paper.paper_id,
        engineId,
        includeDiscussion
      );
      setPaper(updated);
      await refreshPaperList();
      if (updated.ocr_notice) {
        setBannerNotice({ kind: "info", text: updated.ocr_notice });
      } else {
        const figNote =
          updated.extracted_figures_count && updated.extracted_figures_count > 0
            ? `（提取 ${updated.extracted_figures_count} 张配图）`
            : "";
        setBannerNotice({
          kind: "info",
          text: `已使用 ${updated.parse_engine_name || "PyMuPDF"} 完成重新解析并刷新章节文本${figNote}。`,
        });
      }
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "高精度 OCR 重跑失败",
      });
    } finally {
      setReparsing(false);
    }
  };

  const handlePageChange = useCallback(
    (page: number, sectionId: string | null = null, isUserJump = true) => {
      setCurrentPage(page);
      setSelectedSectionId(sectionId);
      if (isUserJump) {
        setJumpSeq((s) => s + 1);
      }
    },
    []
  );

  const handleJumpToTarget = (
    target:
      | "abstract"
      | "intro_last"
      | "methods"
      | "results"
      | "figures"
      | "discussion"
      | "funding"
  ) => {
    if (!paper) return;
    const s = paper.sections;
    if (target === "figures") {
      setFigureDrawerOpen(true);
      if (paper.figure_pages.length > 0) {
        handlePageChange(paper.figure_pages[0], null, true);
      }
      return;
    }

    let page: number | null = null;
    if (target === "abstract") page = s.abstract.start_page;
    else if (target === "intro_last")
      page =
        s.introduction.last_paragraph_page ??
        s.introduction.end_page ??
        s.introduction.start_page;
    else if (target === "methods") page = s.methods.start_page;
    else if (target === "results") page = s.results.start_page;
    else if (target === "discussion") page = s.discussion_conclusion.start_page;
    else if (target === "funding")
      page = s.metadata.funding_page ?? s.metadata.competing_interests_page;

    if (page !== null) {
      handlePageChange(page, target, true);
    } else {
      setBannerNotice({
        kind: "info",
        text: "该章节未自动识别到页码，请点击左栏「校准」手动指定。",
      });
    }
  };

  // Session mutations
  const handleModeChange = async (nextMode: WorkspaceMode) => {
    stopActiveStream();
    setFallbackMode(nextMode);
    setNextHint(null);
    setStreamError(null);
    if (!paper) return;
    try {
      const updated = await patchPaperSession(paper.paper_id, {
        mode: nextMode,
      });
      setSession(updated);
      void refreshPaperList();
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "切换模式失败",
      });
    }
  };

  const handleChangeDirectStyle = async (style: DirectStyle) => {
    stopActiveStream();
    setNextHint(null);
    setStreamError(null);
    if (!paper) return;
    try {
      const updated = await patchPaperSession(paper.paper_id, {
        direct_style: style,
      });
      setSession(updated);
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "切换拆解风格失败",
      });
    }
  };

  const handleSelectStep = async (step: number, subRound?: number) => {
    stopActiveStream();
    setFallbackStep(step);
    setNextHint(null);
    setStreamError(null);
    if (!paper) return;
    try {
      const updated = await patchPaperSession(paper.paper_id, {
        current_step: step,
        sub_round: subRound,
      });
      setSession(updated);
      void refreshPaperList();
      // If advancing explicitly into Round 2 on Step 4 or Step 7 with no Round 2 opening yet, auto-start Round 2 prompt
      if (
        subRound === 2 &&
        hasConfiguredModel &&
        !updated.messages.some(
          (m) =>
            m.mode === "coach" && m.step === step && m.sub_round === 2
        )
      ) {
        void handleStartStep();
      }
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "切换步骤失败",
      });
    }
  };

  const handlePatchChecklist = async (updates: ChecklistItemPatch[]) => {
    if (!paper) return;
    try {
      const updated = await patchPaperSession(paper.paper_id, {
        checklist_updates: updates,
      });
      setSession(updated);
      void refreshPaperList();
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "保存核查清单失败",
      });
    }
  };

  const handleSaveFinalVerdict = async (verdict: string) => {
    if (!paper) return;
    try {
      const updated = await patchPaperSession(paper.paper_id, {
        final_verdict: verdict,
      });
      setSession(updated);
      void refreshPaperList();
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "保存最终裁决失败",
      });
    }
  };

  const handleResetSession = async () => {
    stopActiveStream();
    if (!paper) return;
    try {
      const fresh = await resetPaperSession(paper.paper_id);
      setSession(fresh);
      setFallbackStep(fresh.current_step);
      setFallbackMode(fresh.mode);
      setNextHint(null);
      setStreamError(null);
      void refreshPaperList();
      setBannerNotice({ kind: "info", text: "已重置本篇文献的精读会话。" });
    } catch (err) {
      setBannerNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "重置会话失败",
      });
    }
  };

  const handleStreamEvent = useCallback(
    (ev: SessionStreamEvent) => {
      if (ev.type === "meta") {
        setStreamingMeta(ev);
      } else if (ev.type === "delta") {
        setStreamingText((prev) => prev + ev.text);
      } else if (ev.type === "done") {
        setSession(ev.session);
        setNextHint(ev.next_hint);
        setStreamingText("");
        setStreamingMeta(null);
        void refreshPaperList();
      } else if (ev.type === "error") {
        setStreamError({ code: ev.code, message: ev.message });
      }
    },
    [refreshPaperList]
  );

  const handleStartStep = async (directStage?: 1 | 2) => {
    if (!paper || streaming) return;
    stopActiveStream();
    const controller = new AbortController();
    streamAbortRef.current = controller;

    setStreaming(true);
    setStreamingText("");
    setStreamingMeta(null);
    setStreamError(null);
    setNextHint(null);

    try {
      await streamSessionStart(
        paper.paper_id,
        { directStage },
        handleStreamEvent,
        controller.signal
      );
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setStreamError({
          message: err instanceof Error ? err.message : "流式启动失败",
        });
      }
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null;
      }
      setStreaming(false);
    }
  };

  const handleSendMessage = async (
    message: string,
    attachedFigurePages: number[]
  ) => {
    if (!paper || streaming) return;
    stopActiveStream();
    const controller = new AbortController();
    streamAbortRef.current = controller;

    // Optimistic local echo of user's message so UI feels instant
    setSession((prev) =>
      prev
        ? {
            ...prev,
            messages: [
              ...prev.messages,
              {
                id: `optimistic-${Date.now()}`,
                role: "user",
                content: message,
                step: prev.current_step,
                sub_round: prev.sub_round,
                mode: prev.mode,
                direct_stage:
                  prev.mode === "direct"
                    ? prev.direct_stage_unlocked
                      ? 2
                      : 1
                    : null,
                attached_figure_pages: attachedFigurePages,
                provider_id: null,
                provider_name: null,
                model: null,
                used_fallback: false,
                created_at: "",
              },
            ],
          }
        : prev
    );

    setStreaming(true);
    setStreamingText("");
    setStreamingMeta(null);
    setStreamError(null);
    setNextHint(null);

    try {
      await streamSessionChat(
        paper.paper_id,
        { message, attached_figure_pages: attachedFigurePages },
        handleStreamEvent,
        controller.signal
      );
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setStreamError({
          message: err instanceof Error ? err.message : "流式对话中断",
        });
      }
      // Refresh authoritative session state from disk on abort/error
      void loadSessionForPaper(paper.paper_id);
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null;
      }
      setStreaming(false);
    }
  };

  // Drag resize handlers
  const handleDividerPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    draggingRef.current = true;
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";

    const handleMove = (moveEvent: PointerEvent) => {
      if (!draggingRef.current || !containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      if (rect.width <= 0) return;
      const rawPct = ((moveEvent.clientX - rect.left) / rect.width) * 100;
      const clamped = Math.min(72, Math.max(32, rawPct));
      setLeftWidthPct(clamped);
    };

    const handleUp = () => {
      draggingRef.current = false;
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
    };

    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
  };

  const activeChatProvider = providerSettings?.providers.find(
    (p) => p.id === providerSettings.routing.chat_provider_id && p.enabled
  );
  const hasConfiguredModel = Boolean(activeChatProvider);
  const activeModelLabel = activeChatProvider
    ? `${activeChatProvider.name} · ${activeChatProvider.model}`
    : null;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#F3F6FA] text-[#1F1F1F]">
      <TopNavbar
        papers={papers}
        currentPaper={paper}
        uploading={uploading}
        healthState={healthState}
        healthError={healthError}
        mode={mode}
        activeModelLabel={activeModelLabel}
        sidebarOpen={sidebarOpen}
        updateInfo={updateInfo}
        onToggleSidebar={handleToggleSidebar}
        onModeChange={(nextMode) => void handleModeChange(nextMode)}
        onUploadFile={handleUploadFile}
        onSelectPaper={handleSelectPaper}
        onRecheckHealth={() => void checkHealth()}
        onOpenModelSettings={() => openUnifiedSettings("models")}
        onOpenExportModal={() => {
          void refreshExportSettings();
          setExportModalOpen(true);
        }}
        onOpenUpdateModal={() => setUpdateModalOpen(true)}
      />

      {desktopBooting && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#F3F6FA]/95 backdrop-blur-xs">
          <div className="flex flex-col items-center rounded-3xl bg-white px-8 py-7 text-center shadow-[0_12px_36px_rgba(31,31,31,0.08)] ring-1 ring-black/[0.04]">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#E8EEF6] text-[#1F1F1F]">
              <Loader2 className="h-5 w-5 animate-spin text-[#5F6368]" />
            </div>
            <div className="mt-3.5 text-sm font-semibold text-[#1F1F1F]">
              CritiRead
            </div>
            <p className="mt-1 text-xs text-[#5F6368]">{desktopBootStatus}</p>
          </div>
        </div>
      )}

      {updateInfo?.has_update &&
        updateInfo.latest_version &&
        !updateBannerDismissed && (
          <div className="mx-3 mb-2 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-2xl bg-[#E7F5EC] px-4 py-2 text-xs text-[#1E6E3E]">
            <div className="flex items-center gap-2">
              <ArrowUpCircle className="h-4 w-4 shrink-0" />
              <span>
                发现 CritiRead 新版本{" "}
                <strong className="font-mono">
                  v{updateInfo.latest_version}
                </strong>
                （当前 v{updateInfo.current_version}），支持下载覆盖升级且完整保留本地文献与
                API Key。
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setUpdateModalOpen(true)}
                className="rounded-full bg-[#1E6E3E] px-3 py-1 text-[11px] font-medium text-white transition-colors hover:bg-[#165730]"
              >
                查看更新并下载
              </button>
              <button
                type="button"
                onClick={() =>
                  handleDismissUpdateVersion(updateInfo.latest_version!)
                }
                className="rounded-full px-2 py-1 text-[11px] text-[#1E6E3E]/80 hover:bg-black/[0.05] hover:text-[#1E6E3E]"
              >
                稍后提醒
              </button>
            </div>
          </div>
        )}

      {bannerNotice && (
        <div
          className={`mx-3 mb-2 flex shrink-0 items-center justify-between gap-2 rounded-2xl px-4 py-2 text-xs ${
            bannerNotice.kind === "error"
              ? "bg-[#FCECEE] text-[#A62936]"
              : "bg-[#E8EEF6] text-[#1F1F1F]"
          }`}
        >
          <div className="flex items-center gap-1.5">
            {bannerNotice.kind === "error" && (
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
            )}
            <span>{bannerNotice.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setBannerNotice(null)}
            className="rounded-full p-0.5 opacity-70 hover:bg-black/[0.06] hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Collapsible Library Sidebar + Draggable Floating Dual-Pane Workspace */}
      <div className="flex min-h-0 flex-1 gap-2.5 overflow-hidden px-3 pb-3">
        {sidebarOpen && (
          <div className="hidden min-h-0 shrink-0 md:flex">
            <PaperLibrarySidebar
              papers={papers}
              activePaperId={paper?.paper_id ?? null}
              uploading={uploading}
              deletingId={deletingPaperId}
              onSelectPaper={(id) => void handleSelectPaper(id)}
              onUploadFile={(f) => void handleUploadFile(f)}
              onDeletePaper={(id) => void handleDeletePaper(id)}
            />
          </div>
        )}

        <main
          ref={containerRef}
          className="flex min-h-0 min-w-0 flex-1 flex-col gap-2 overflow-hidden lg:flex-row lg:gap-0"
        >
          <div
            style={{ flexBasis: `${leftWidthPct}%` }}
            className="min-h-0 min-w-0 flex-1 overflow-hidden rounded-2xl bg-white shadow-[0_1px_3px_rgba(31,31,31,0.04),0_4px_16px_rgba(31,31,31,0.025)] lg:flex-none"
          >
            <PdfReaderPane
              paper={paper}
              papers={papers}
              currentStep={currentStep}
              spoilerLocked={spoilerLocked}
              currentPage={currentPage}
              jumpSeq={jumpSeq}
              selectedSectionId={selectedSectionId}
              figureDrawerOpen={figureDrawerOpen}
              uploading={uploading}
              reparsing={reparsing}
              ocrEngines={ocrSettings?.engines ?? []}
              onPageChange={handlePageChange}
              onToggleFigureDrawer={setFigureDrawerOpen}
              onOpenCalibrator={() => setCalibratorOpen(true)}
              onOpenOcrSettings={() => openUnifiedSettings("ocr")}
              onReparsePaper={(eid) => void handleReparsePaper(eid)}
              onUploadFile={handleUploadFile}
              onSelectPaper={handleSelectPaper}
            />
          </div>

          {/* Subtle Gemini-style Drag Handle */}
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="拖拽调整左右栏宽度"
            onPointerDown={handleDividerPointerDown}
            className="group relative hidden w-3 shrink-0 cursor-col-resize items-center justify-center lg:flex"
          >
            <div className="h-9 w-1 rounded-full bg-black/[0.09] transition-all group-hover:h-12 group-hover:bg-black/25 active:bg-black/35" />
          </div>

          <div className="min-h-0 min-w-0 flex-1 overflow-hidden rounded-2xl bg-white shadow-[0_1px_3px_rgba(31,31,31,0.04),0_4px_16px_rgba(31,31,31,0.025)]">
            <ReadingWorkspacePane
              paper={paper}
              session={session}
              mode={mode}
              currentStep={currentStep}
              currentPage={currentPage}
              spoilerLocked={spoilerLocked}
              hasConfiguredModel={hasConfiguredModel}
              streaming={streaming}
              streamingText={streamingText}
              streamingMeta={streamingMeta}
              nextHint={nextHint}
              streamError={streamError}
              onSelectStep={(step, sr) => void handleSelectStep(step, sr)}
              onChangeDirectStyle={(style) =>
                void handleChangeDirectStyle(style)
              }
              onPatchChecklist={(u) => void handlePatchChecklist(u)}
              onSaveFinalVerdict={(v) => void handleSaveFinalVerdict(v)}
              onStartStep={(stage) => void handleStartStep(stage)}
              onSendMessage={(msg, figs) => void handleSendMessage(msg, figs)}
              onStopStream={stopActiveStream}
              onResetSession={() => void handleResetSession()}
              onOpenModelSettings={() => openUnifiedSettings("models")}
              onOpenCalibrator={() => setCalibratorOpen(true)}
              onOpenExportModal={() => {
                void refreshExportSettings();
                setExportModalOpen(true);
              }}
              onJumpToTarget={handleJumpToTarget}
              onJumpToPage={(p) => handlePageChange(p, null, true)}
            />
          </div>
        </main>
      </div>

      {calibratorOpen && paper && (
        <SectionCalibratorModal
          paper={paper}
          saving={savingSections}
          onClose={() => setCalibratorOpen(false)}
          onSave={handleSaveCalibration}
        />
      )}

      <ModelSettingsModal
        open={modelSettingsOpen}
        initialTab={settingsInitialTab}
        settings={providerSettings}
        ocrSettings={ocrSettings}
        exportSettings={exportSettings}
        updateInfo={updateInfo}
        checkingUpdate={checkingUpdate}
        onCheckUpdate={(force) => void handleCheckUpdate(force)}
        onOpenUpdateModal={() => {
          setModelSettingsOpen(false);
          setUpdateModalOpen(true);
        }}
        onClose={() => setModelSettingsOpen(false)}
        onSettingsChange={(next) => {
          setProviderSettings(next);
          setStreamError(null);
        }}
        onOcrSettingsChange={(next) => {
          setOcrSettings(next);
        }}
        onExportSettingsChange={(next) => {
          setExportSettings(next);
        }}
      />

      <UpdateModal
        open={updateModalOpen}
        updateInfo={updateInfo}
        onClose={() => setUpdateModalOpen(false)}
        onDismissVersion={handleDismissUpdateVersion}
      />

      <ExportMarkdownModal
        open={exportModalOpen}
        paper={paper}
        hasConfiguredModel={hasConfiguredModel}
        exportSettings={exportSettings}
        onClose={() => setExportModalOpen(false)}
        onOpenModelSettings={() => openUnifiedSettings("models")}
        onSwitchStorageLocation={() => openUnifiedSettings("storage")}
      />
    </div>
  );
}
