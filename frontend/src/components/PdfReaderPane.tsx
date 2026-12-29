"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsLeftRight,
  Eye,
  File,
  FileUp,
  Images,
  Loader2,
  Lock,
  RotateCcw,
  Rows3,
  ScanText,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type {
  PDFDocumentLoadingTask,
  PDFDocumentProxy,
  RenderTask,
} from "pdfjs-dist";
import { getPaperPageImageUrl, getPaperPdfUrl } from "@/lib/api";
import type { OcrEnginePublic } from "@/types/ocr";
import type { PaperDetail, PaperSummary } from "@/types/paper";

type PdfViewMode = "continuous" | "single";

interface PdfReaderPaneProps {
  paper: PaperDetail | null;
  papers: PaperSummary[];
  currentStep: number;
  spoilerLocked: boolean;
  currentPage: number;
  jumpSeq: number;
  selectedSectionId: string | null;
  figureDrawerOpen: boolean;
  uploading: boolean;
  reparsing: boolean;
  ocrEngines: OcrEnginePublic[];
  onPageChange: (
    page: number,
    sectionId?: string | null,
    isUserJump?: boolean
  ) => void;
  onToggleFigureDrawer: (open: boolean) => void;
  onOpenCalibrator: () => void;
  onOpenOcrSettings: () => void;
  onReparsePaper: (engineId: string | null) => void;
  onUploadFile: (file: File) => void;
  onSelectPaper: (paperId: string) => void;
}

interface QuickJumpItem {
  id: string;
  label: string;
  targetPage: number | null;
  detected: boolean;
  isDiscussion?: boolean;
  hint: string;
}

interface PageDim {
  width: number;
  height: number;
}

const PRIMARY_JUMP_PRIORITY = [
  "abstract",
  "intro_last",
  "methods",
  "results",
  "discussion",
  "funding",
] as const;

interface PdfPageCanvasProps {
  pdfDoc: PDFDocumentProxy;
  pageNum: number;
  scale: number;
  blurred: boolean;
  onMeasured?: (pageNum: number, dim: PageDim) => void;
}

function PdfPageCanvas({
  pdfDoc,
  pageNum,
  scale,
  blurred,
  onMeasured,
}: PdfPageCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderTaskRef = useRef<RenderTask | null>(null);
  const [rendering, setRendering] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const draw = async () => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      if (renderTaskRef.current) {
        try {
          renderTaskRef.current.cancel();
        } catch {
          // ignore
        }
        renderTaskRef.current = null;
      }

      setRendering(true);
      try {
        const page = await pdfDoc.getPage(pageNum);
        if (cancelled) return;

        const baseVp = page.getViewport({ scale: 1 });
        onMeasured?.(pageNum, { width: baseVp.width, height: baseVp.height });

        const viewport = page.getViewport({ scale });
        const dpr =
          typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
        const context = canvas.getContext("2d");
        if (!context) return;

        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;

        const task = page.render({
          canvas,
          canvasContext: context,
          viewport,
          transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined,
        });
        renderTaskRef.current = task;
        await task.promise;
      } catch (err) {
        const name = err instanceof Error ? err.name : "";
        if (!cancelled && name !== "RenderingCancelledException") {
          // Silent per-page render error handled cleanly
        }
      } finally {
        if (!cancelled) {
          setRendering(false);
        }
      }
    };

    void draw();

    return () => {
      cancelled = true;
      if (renderTaskRef.current) {
        try {
          renderTaskRef.current.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [pdfDoc, pageNum, scale, onMeasured]);

  return (
    <div className="relative">
      {rendering && (
        <div className="pointer-events-none absolute right-2.5 top-2.5 z-10 inline-flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-0.5 text-[10px] text-[#5F6368] shadow-[0_1px_4px_rgba(31,31,31,0.08)]">
          <Loader2 className="h-2.5 w-2.5 animate-spin" />
          p.{pageNum}
        </div>
      )}
      <canvas
        ref={canvasRef}
        className={`block transition-all ${blurred ? "select-none blur-md" : ""}`}
      />
    </div>
  );
}

export default function PdfReaderPane({
  paper,
  papers,
  currentStep,
  spoilerLocked,
  currentPage,
  jumpSeq,
  selectedSectionId,
  figureDrawerOpen,
  uploading,
  reparsing,
  ocrEngines,
  onPageChange,
  onToggleFigureDrawer,
  onOpenCalibrator,
  onOpenOcrSettings,
  onReparsePaper,
  onUploadFile,
  onSelectPaper,
}: PdfReaderPaneProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const pageSlotRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const loadingTaskRef = useRef<PDFDocumentLoadingTask | null>(null);
  const dropInputRef = useRef<HTMLInputElement | null>(null);
  const programmaticScrollUntilRef = useRef<number>(0);
  const scrollRafRef = useRef<number | null>(null);

  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [pdfNumPages, setPdfNumPages] = useState<number>(0);
  const [baseDim, setBaseDim] = useState<PageDim>({ width: 595, height: 842 });
  const [pageDims, setPageDims] = useState<Record<number, PageDim>>({});
  const [viewMode, setViewMode] = useState<PdfViewMode>("continuous");
  const [scale, setScale] = useState<number>(1.15);
  const [fitWidthMode, setFitWidthMode] = useState<boolean>(false);
  const [pageInput, setPageInput] = useState<string>("1");
  const [loadingPdf, setLoadingPdf] = useState<boolean>(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState<boolean>(false);
  const [dropNotice, setDropNotice] = useState<string | null>(null);
  const dragDepthRef = useRef<number>(0);
  const [nearPages, setNearPages] = useState<Set<number>>(() => new Set([1, 2, 3]));

  // Temporary escape hatch state for Discussion mask
  const [tempUnlocked, setTempUnlocked] = useState<boolean>(false);
  const [confirmTempPage, setConfirmTempPage] = useState<number | null>(null);
  const [reparseMenuOpen, setReparseMenuOpen] = useState<boolean>(false);
  const [dismissedOcrBannerIds, setDismissedOcrBannerIds] = useState<Set<string>>(
    () => new Set()
  );

  const enabledOcrEngines = useMemo(
    () => ocrEngines.filter((e) => e.enabled),
    [ocrEngines]
  );

  const totalPages = paper?.total_pages ?? pdfNumPages;
  const discSection = paper?.sections.discussion_conclusion;
  const discStart =
    discSection?.detected && discSection.start_page
      ? discSection.start_page
      : null;
  const discEnd =
    discStart !== null
      ? (discSection?.end_page ?? paper?.total_pages ?? discStart)
      : null;

  const isPageInDiscussion = useCallback(
    (pageNum: number): boolean => {
      if (discStart === null || discEnd === null) return false;
      return pageNum >= discStart && pageNum <= discEnd;
    },
    [discStart, discEnd]
  );

  const shouldMaskPage = useCallback(
    (pageNum: number): boolean => {
      return (
        Boolean(paper) &&
        spoilerLocked &&
        isPageInDiscussion(pageNum) &&
        !tempUnlocked
      );
    },
    [paper, spoilerLocked, isPageInDiscussion, tempUnlocked]
  );

  const handleMeasured = useCallback((pageNum: number, dim: PageDim) => {
    setPageDims((prev) => {
      const existing = prev[pageNum];
      if (
        existing &&
        Math.abs(existing.width - dim.width) < 1 &&
        Math.abs(existing.height - dim.height) < 1
      ) {
        return prev;
      }
      return { ...prev, [pageNum]: dim };
    });
  }, []);

  // Reset temporary unlock when lock state, step, or paper changes
  useEffect(() => {
    setTempUnlocked(false);
    setConfirmTempPage(null);
  }, [currentStep, spoilerLocked, paper?.paper_id]);

  useEffect(() => {
    setPageInput(String(currentPage));
  }, [currentPage]);

  // Fetch PDF via fetch() -> ArrayBuffer -> Uint8Array + local worker/cmaps/fonts/wasm
  useEffect(() => {
    let cancelled = false;
    const abortController = new AbortController();

    const cleanupDoc = (docToClean?: PDFDocumentProxy | null) => {
      if (docToClean) {
        void docToClean.cleanup();
      }
      if (loadingTaskRef.current) {
        void loadingTaskRef.current.destroy();
        loadingTaskRef.current = null;
      }
    };

    if (!paper) {
      cleanupDoc(pdfDoc);
      setPdfDoc(null);
      setPdfNumPages(0);
      setPageDims({});
      setPdfError(null);
      return;
    }

    const loadDocument = async () => {
      setPdfDoc((prev) => {
        if (prev) void prev.cleanup();
        return null;
      });
      cleanupDoc(null);
      setLoadingPdf(true);
      setPdfError(null);
      setPageDims({});
      setNearPages(new Set([1, 2, 3]));

      const fileUrl = getPaperPdfUrl(paper.paper_id);
      try {
        let response: Response;
        try {
          response = await fetch(fileUrl, {
            method: "GET",
            cache: "no-store",
            signal: abortController.signal,
          });
        } catch (fetchErr) {
          if (cancelled || abortController.signal.aborted) return;
          const reason =
            fetchErr instanceof Error ? fetchErr.message : String(fetchErr);
          throw new Error(
            `无法拉取 PDF 文件流（${fileUrl}）：${reason}。请确认本地后端已启动并允许跨域访问。`
          );
        }

        if (!response.ok) {
          let detail = "";
          try {
            const rawText = await response.text();
            if (rawText) {
              try {
                const parsed = JSON.parse(rawText) as { detail?: string };
                detail = parsed.detail ?? rawText.slice(0, 200);
              } catch {
                detail = rawText.slice(0, 200);
              }
            }
          } catch {
            // ignore
          }
          throw new Error(
            `HTTP ${response.status} ${response.statusText}${detail ? `：${detail}` : ""}`
          );
        }

        const arrayBuffer = await response.arrayBuffer();
        if (cancelled) return;
        if (arrayBuffer.byteLength === 0) {
          throw new Error("后端返回的 PDF 文件内容为空（0 bytes）");
        }

        const pdfjsLib = await import("pdfjs-dist");
        pdfjsLib.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

        const loadingTask = pdfjsLib.getDocument({
          data: new Uint8Array(arrayBuffer),
          cMapUrl: "/pdfjs/cmaps/",
          cMapPacked: true,
          standardFontDataUrl: "/pdfjs/standard_fonts/",
          wasmUrl: "/pdfjs/wasm/",
        });
        loadingTaskRef.current = loadingTask;
        const loadedDoc = await loadingTask.promise;

        if (cancelled) {
          void loadedDoc.cleanup();
          void loadingTask.destroy();
          return;
        }

        // Measure Page 1 baseline dimensions for accurate skeleton sizing
        try {
          const p1 = await loadedDoc.getPage(1);
          if (!cancelled) {
            const vp1 = p1.getViewport({ scale: 1 });
            setBaseDim({ width: vp1.width, height: vp1.height });
            setPageDims({ 1: { width: vp1.width, height: vp1.height } });
          }
        } catch {
          // keep default A4 aspect ratio
        }

        if (!cancelled) {
          setPdfNumPages(loadedDoc.numPages);
          setPdfDoc(loadedDoc);
        }
      } catch (err) {
        if (!cancelled && !abortController.signal.aborted) {
          setPdfError(
            err instanceof Error ? err.message : "PDF 加载失败，请确认后端运行正常"
          );
        }
      } finally {
        if (!cancelled) {
          setLoadingPdf(false);
        }
      }
    };

    void loadDocument();

    return () => {
      cancelled = true;
      abortController.abort();
      if (loadingTaskRef.current) {
        void loadingTaskRef.current.destroy();
        loadingTaskRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paper?.paper_id]);

  // IntersectionObserver for lazy canvas mounting in continuous scroll mode
  useEffect(() => {
    if (viewMode !== "continuous" || !pdfDoc || !scrollContainerRef.current) {
      return;
    }
    const rootEl = scrollContainerRef.current;
    const observer = new IntersectionObserver(
      (entries) => {
        setNearPages((prev) => {
          let changed = false;
          const next = new Set(prev);
          for (const entry of entries) {
            const pAttr = (entry.target as HTMLElement).dataset.pageNum;
            const pNum = Number(pAttr);
            if (!Number.isInteger(pNum) || pNum < 1) continue;
            if (entry.isIntersecting) {
              if (!next.has(pNum)) {
                next.add(pNum);
                changed = true;
              }
            } else if (next.has(pNum)) {
              next.delete(pNum);
              changed = true;
            }
          }
          return changed ? next : prev;
        });
      },
      {
        root: rootEl,
        rootMargin: "1400px 0px 1400px 0px",
        threshold: 0.01,
      }
    );

    for (let p = 1; p <= pdfDoc.numPages; p += 1) {
      const el = pageSlotRefs.current[p];
      if (el) observer.observe(el);
    }

    return () => {
      observer.disconnect();
    };
  }, [viewMode, pdfDoc, pdfNumPages, scale]);

  // Smooth scroll to target page when user explicitly clicks a jump control (jumpSeq increments)
  useEffect(() => {
    if (viewMode !== "continuous" || !pdfDoc || jumpSeq === 0) return;
    const targetEl = pageSlotRefs.current[currentPage];
    if (!targetEl) return;
    programmaticScrollUntilRef.current = performance.now() + 520;
    targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [jumpSeq, currentPage, viewMode, pdfDoc]);

  // Keep viewport synced with active page on manual scroll in continuous mode
  const handleScroll = useCallback(() => {
    if (viewMode !== "continuous" || !pdfDoc || !scrollContainerRef.current) {
      return;
    }
    if (performance.now() < programmaticScrollUntilRef.current) {
      return;
    }
    if (scrollRafRef.current !== null) return;

    scrollRafRef.current = window.requestAnimationFrame(() => {
      scrollRafRef.current = null;
      const container = scrollContainerRef.current;
      if (!container || !pdfDoc) return;

      const anchorY = container.scrollTop + container.clientHeight * 0.28;
      let bestPage = currentPage;
      let bestDist = Number.POSITIVE_INFINITY;

      for (let p = 1; p <= pdfDoc.numPages; p += 1) {
        const el = pageSlotRefs.current[p];
        if (!el) continue;
        const top = el.offsetTop;
        const bottom = top + el.offsetHeight;
        if (anchorY >= top && anchorY <= bottom) {
          bestPage = p;
          bestDist = 0;
          break;
        }
        const dist = Math.min(Math.abs(anchorY - top), Math.abs(anchorY - bottom));
        if (dist < bestDist) {
          bestDist = dist;
          bestPage = p;
        }
      }

      if (bestPage !== currentPage) {
        onPageChange(bestPage, null, false);
      }
    });
  }, [viewMode, pdfDoc, currentPage, onPageChange]);

  useEffect(() => {
    return () => {
      if (scrollRafRef.current !== null) {
        window.cancelAnimationFrame(scrollRafRef.current);
      }
    };
  }, []);

  const quickJumps: QuickJumpItem[] = useMemo(() => {
    if (!paper) return [];
    const s = paper.sections;
    const introLast =
      s.introduction.last_paragraph_page ??
      s.introduction.end_page ??
      s.introduction.start_page;
    const fundingTarget =
      s.metadata.funding_page ?? s.metadata.competing_interests_page;

    return [
      {
        id: "abstract",
        label: "摘要",
        targetPage: s.abstract.start_page,
        detected: s.abstract.detected && s.abstract.start_page !== null,
        hint: s.abstract.start_page
          ? `第 ${s.abstract.start_page} 页`
          : "未自动识别摘要，可点击「校准」手动指定",
      },
      {
        id: "intro_last",
        label: "引言末段",
        targetPage: introLast,
        detected: s.introduction.detected && introLast !== null,
        hint: introLast
          ? `第 ${introLast} 页（核心假说所在段）`
          : "未自动识别引言，可点击「校准」手动指定",
      },
      {
        id: "methods",
        label: "方法",
        targetPage: s.methods.start_page,
        detected: s.methods.detected && s.methods.start_page !== null,
        hint: s.methods.start_page
          ? `第 ${s.methods.start_page}–${s.methods.end_page ?? s.methods.start_page} 页`
          : "未自动识别方法区，可点击「校准」手动指定",
      },
      {
        id: "results",
        label: "结果",
        targetPage: s.results.start_page,
        detected: s.results.detected && s.results.start_page !== null,
        hint: s.results.start_page
          ? `第 ${s.results.start_page}–${s.results.end_page ?? s.results.start_page} 页`
          : "未自动识别结果区，可点击「校准」手动指定",
      },
      {
        id: "discussion",
        label: "讨论",
        targetPage: s.discussion_conclusion.start_page,
        detected:
          s.discussion_conclusion.detected &&
          s.discussion_conclusion.start_page !== null,
        isDiscussion: true,
        hint: s.discussion_conclusion.start_page
          ? spoilerLocked
            ? `第 ${s.discussion_conclusion.start_page} 页起（Step 1–5 已锁定防剧透）`
            : `第 ${s.discussion_conclusion.start_page}–${s.discussion_conclusion.end_page ?? paper.total_pages} 页`
          : "未自动识别讨论区，请点击「校准」指定防剧透起始页",
      },
      {
        id: "funding",
        label: "资助声明",
        targetPage: fundingTarget,
        detected: fundingTarget !== null,
        hint: fundingTarget
          ? `第 ${fundingTarget} 页（Funding / Competing interests）`
          : "未检出独立资助/利益冲突声明，可点击「校准」指定页码",
      },
    ];
  }, [paper, spoilerLocked]);

  // Single-active-pill resolution
  const activeJumpId = useMemo<string | null>(() => {
    if (!quickJumps.length) return null;
    if (selectedSectionId) {
      const explicit = quickJumps.find(
        (item) =>
          item.id === selectedSectionId &&
          item.detected &&
          item.targetPage === currentPage
      );
      if (explicit) return explicit.id;
    }
    for (const id of PRIMARY_JUMP_PRIORITY) {
      const found = quickJumps.find(
        (item) =>
          item.id === id && item.detected && item.targetPage === currentPage
      );
      if (found) return found.id;
    }
    return null;
  }, [quickJumps, selectedSectionId, currentPage]);

  const commitPageInput = () => {
    if (!totalPages) return;
    const parsed = Number(pageInput);
    if (!Number.isFinite(parsed)) {
      setPageInput(String(currentPage));
      return;
    }
    const clamped = Math.min(Math.max(1, Math.round(parsed)), totalPages);
    onPageChange(clamped, null, true);
    setPageInput(String(clamped));
  };

  const computeFittedScale = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return null;
    const dim = pageDims[currentPage] ?? baseDim;
    if (!dim || dim.width <= 0) return null;
    const availableWidth = Math.max(240, container.clientWidth - 40);
    const rawScale = availableWidth / dim.width;
    return Math.min(2.4, Math.max(0.6, Number(rawScale.toFixed(2))));
  }, [pageDims, currentPage, baseDim]);

  const handleFitWidth = () => {
    setFitWidthMode(true);
    const fitted = computeFittedScale();
    if (fitted !== null) {
      setScale(fitted);
    }
  };

  // Auto re-fit PDF width when sidebar toggles or splitter resizes while fitWidthMode is active
  useEffect(() => {
    if (!fitWidthMode || !paper) return;
    const container = scrollContainerRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      const fitted = computeFittedScale();
      if (fitted !== null) {
        setScale((prev) => (Math.abs(prev - fitted) >= 0.02 ? fitted : prev));
      }
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, [fitWidthMode, paper, computeFittedScale]);

  const handleDragEnter = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current += 1;
    setDragActive(true);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!dragActive) {
      setDragActive(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = 0;
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (
      file.type === "application/pdf" ||
      file.name.toLowerCase().endsWith(".pdf")
    ) {
      setDropNotice(null);
      onUploadFile(file);
    } else {
      setDropNotice("仅支持导入 .pdf 格式的科研文献文件");
      window.setTimeout(() => setDropNotice(null), 3500);
    }
  };

  const renderSpoilerMask = (pageNum: number) => (
    <div className="absolute inset-0 z-20 flex items-center justify-center bg-white/82 p-5 backdrop-blur-lg">
      <div className="w-full max-w-sm rounded-3xl bg-white/95 p-5 text-center shadow-[0_12px_36px_rgba(31,31,31,0.10)] ring-1 ring-black/[0.05]">
        <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-[#FEF3DF] text-[#8A5300]">
          <Lock className="h-4 w-4" />
        </div>

        <h3 className="mt-3 text-xs font-semibold leading-relaxed text-[#1F1F1F]">
          当前处于第 {currentStep} 步，已锁定 Discussion
          防止先入为主（第 6 步自动解锁）
        </h3>

        <p className="mt-1.5 text-[11px] leading-relaxed text-[#5F6368]">
          第 {pageNum} 页位于讨论/结论区间（p.{discStart}–{discEnd}）。后端已物理屏蔽
          Discussion，推进至 Step 6 后自动全面解锁。
        </p>

        {confirmTempPage !== pageNum ? (
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {discStart !== null && discStart > 1 && (
              <button
                type="button"
                onClick={() => onPageChange(discStart - 1, null, true)}
                className="rounded-full bg-[#E8EEF6] px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
              >
                返回安全页（p.{discStart - 1}）
              </button>
            )}
            <button
              type="button"
              onClick={() => setConfirmTempPage(pageNum)}
              className="inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-medium text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
            >
              <Eye className="h-3.5 w-3.5" />
              临时查看
            </button>
          </div>
        ) : (
          <div className="mt-3.5 rounded-2xl bg-[#FEF3DF]/75 p-3.5 text-left">
            <p className="text-xs font-semibold text-[#7A4700]">
              二次确认：确定临时揭开遮罩吗？
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-[#8A5300]">
              仅解除前端画布遮罩，后端仍绝不把 Discussion 发送给大模型。
            </p>
            <div className="mt-2.5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmTempPage(null)}
                className="rounded-full bg-white px-3 py-1 text-xs font-medium text-[#5F6368] hover:text-[#1F1F1F]"
              >
                保持锁定
              </button>
              <button
                type="button"
                onClick={() => {
                  setTempUnlocked(true);
                  setConfirmTempPage(null);
                }}
                className="rounded-full bg-[#E8EEF6] px-3 py-1 text-xs font-medium text-[#1F1F1F] hover:bg-[#DCE5F2]"
              >
                确认临时查看
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  // Empty state before any PDF is loaded (entire pane accepts drag & drop)
  if (!paper) {
    return (
      <section
        onDragEnter={handleDragEnter}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className="flex h-full flex-col items-center justify-center bg-white p-6"
      >
        <div
          className={`w-full max-w-md rounded-3xl p-8 text-center transition-all ${
            dragActive
              ? "bg-[#E8EEF6]/80 ring-2 ring-dashed ring-[#8FA8C8]"
              : "bg-[#F4F6F9]"
          }`}
        >
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-[#1F1F1F] shadow-[0_1px_3px_rgba(31,31,31,0.06)]">
            {uploading ? (
              <Loader2 className="h-5 w-5 animate-spin text-[#5F6368]" />
            ) : (
              <FileUp className="h-5 w-5 text-[#5F6368]" />
            )}
          </div>
          <h2 className="mt-4 text-base font-semibold text-[#1F1F1F]">
            导入科研文献 PDF
          </h2>
          <p className="mt-1.5 text-xs leading-relaxed text-[#5F6368]">
            本地解析章节结构、自动识别图表页与 Discussion 起始页。第 1–5
            步自动开启物理防剧透，不上传任何外部服务器。
          </p>

          <input
            ref={dropInputRef}
            type="file"
            accept="application/pdf,.pdf"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadFile(file);
              e.target.value = "";
            }}
            className="hidden"
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => dropInputRef.current?.click()}
            className="mt-5 inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-5 py-2 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-60"
          >
            {uploading ? "正在解析 PDF..." : "选择本地 PDF 文件"}
          </button>
          <p className="mt-2.5 text-[11px] text-[#80868B]">
            {dragActive ? "松开鼠标即可导入此 PDF" : "或直接将 PDF 文件拖拽到此区域"}
          </p>
          {dropNotice && (
            <p className="mt-2 text-xs font-medium text-[#A62936]">
              {dropNotice}
            </p>
          )}
        </div>

        {papers.length > 0 && (
          <div className="mt-6 w-full max-w-md rounded-2xl bg-[#F4F6F9] p-4">
            <div className="px-1 text-xs font-medium text-[#5F6368]">
              最近本地文献 ({papers.length})
            </div>
            <div className="mt-2.5 max-h-48 space-y-1.5 overflow-y-auto">
              {papers.map((item) => (
                <button
                  key={item.paper_id}
                  type="button"
                  onClick={() => onSelectPaper(item.paper_id)}
                  className="flex w-full items-center justify-between gap-2 rounded-xl bg-white px-3.5 py-2.5 text-left text-xs shadow-[0_1px_2px_rgba(31,31,31,0.04)] transition-colors hover:bg-[#E8EEF6]/50"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[#1F1F1F]">
                      {item.filename}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-[#5F6368]">
                      {item.title}
                    </div>
                  </div>
                  <span className="shrink-0 font-mono text-[11px] text-[#5F6368]">
                    {item.total_pages}p
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </section>
    );
  }

  const pageNumbers = Array.from(
    { length: pdfDoc?.numPages ?? totalPages },
    (_, idx) => idx + 1
  );

  return (
    <section
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className="relative flex h-full flex-col bg-white"
    >
      {dragActive && (
        <div className="pointer-events-none absolute inset-3 z-40 flex flex-col items-center justify-center rounded-3xl border-2 border-dashed border-[#8FA8C8] bg-white/88 backdrop-blur-xs">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#E8EEF6] text-[#1F1F1F]">
            <FileUp className="h-5 w-5" />
          </div>
          <p className="mt-3 text-sm font-semibold text-[#1F1F1F]">
            松开鼠标即可导入新的 PDF 文献
          </p>
          <p className="mt-1 text-xs text-[#5F6368]">
            本地解析章节与图表页，不上传第三方服务器
          </p>
        </div>
      )}
      {dropNotice && (
        <div className="absolute bottom-4 left-1/2 z-40 -translate-x-1/2 rounded-full bg-[#FCECEE] px-4 py-1.5 text-xs font-medium text-[#A62936] shadow-sm">
          {dropNotice}
        </div>
      )}
      {/* Compact Single-Layer Airy Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-2 gap-y-1.5 border-b border-black/[0.05] bg-white px-3 py-2">
        {/* Left cluster: pagination + zoom + view mode toggle */}
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            disabled={currentPage <= 1}
            onClick={() => onPageChange(Math.max(1, currentPage - 1), null, true)}
            title="上一页"
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>

          <div className="flex items-center gap-1 rounded-full bg-[#F3F6FA] px-2 py-0.5 text-xs text-[#5F6368]">
            <input
              type="number"
              min={1}
              max={totalPages || 1}
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value)}
              onBlur={commitPageInput}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  commitPageInput();
                }
              }}
              aria-label="当前页码"
              className="w-8 bg-transparent text-center font-mono text-xs font-medium text-[#1F1F1F] focus:outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
            />
            <span className="font-mono text-[11px] text-[#80868B]">
              / {totalPages}
            </span>
          </div>

          <button
            type="button"
            disabled={currentPage >= totalPages}
            onClick={() =>
              onPageChange(Math.min(totalPages, currentPage + 1), null, true)
            }
            title="下一页"
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:cursor-not-allowed disabled:opacity-35"
          >
            <ChevronRight className="h-4 w-4" />
          </button>

          <div className="mx-1 h-3.5 w-px bg-black/[0.08]" />

          <button
            type="button"
            disabled={scale <= 0.6}
            onClick={() => {
              setFitWidthMode(false);
              setScale((prev) => Math.max(0.6, Number((prev - 0.15).toFixed(2))));
            }}
            title="缩小"
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:opacity-35"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setFitWidthMode(false);
              setScale(1.15);
            }}
            title="重置默认缩放"
            className="rounded-full px-1.5 py-0.5 font-mono text-[11px] text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
          >
            {Math.round(scale * 100)}%
          </button>
          <button
            type="button"
            disabled={scale >= 2.4}
            onClick={() => {
              setFitWidthMode(false);
              setScale((prev) => Math.min(2.4, Number((prev + 0.15).toFixed(2))));
            }}
            title="放大"
            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F] disabled:opacity-35"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleFitWidth}
            title="适应左栏当前宽度（展开/收起侧边栏自动跟随）"
            className={`inline-flex items-center gap-1 rounded-full px-2 py-1 text-[11px] transition-colors ${
              fitWidthMode
                ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                : "text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
            }`}
          >
            <ChevronsLeftRight className="h-3 w-3" />
            <span>适应宽度</span>
          </button>

          <div className="mx-1 h-3.5 w-px bg-black/[0.08]" />

          {/* Continuous Scroll vs Single Page Toggle */}
          <div
            role="group"
            aria-label="PDF 阅读视图切换"
            className="inline-flex items-center rounded-full bg-[#F3F6FA] p-0.5"
          >
            <button
              type="button"
              onClick={() => setViewMode("continuous")}
              title="上下连续滚动模式（默认）"
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] transition-colors ${
                viewMode === "continuous"
                  ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                  : "text-[#5F6368] hover:text-[#1F1F1F]"
              }`}
            >
              <Rows3 className="h-3 w-3" />
              <span>连续</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("single")}
              title="单页翻页模式"
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] transition-colors ${
                viewMode === "single"
                  ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                  : "text-[#5F6368] hover:text-[#1F1F1F]"
              }`}
            >
              <File className="h-3 w-3" />
              <span>单页</span>
            </button>
          </div>
        </div>

        {/* Right cluster: section jump pills + figure drawer + calibrate */}
        <div className="flex flex-wrap items-center gap-1">
          {quickJumps.map((item) => {
            const isActive = activeJumpId === item.id;
            const lockedDiscussionPill = Boolean(
              item.isDiscussion && spoilerLocked
            );

            return (
              <button
                key={item.id}
                type="button"
                disabled={!item.detected || item.targetPage === null}
                title={item.hint}
                onClick={() => {
                  if (item.targetPage !== null) {
                    onPageChange(item.targetPage, item.id, true);
                  }
                }}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs transition-colors ${
                  !item.detected
                    ? "cursor-not-allowed text-[#9AA0A6]"
                    : lockedDiscussionPill
                      ? isActive
                        ? "bg-[#FCE5B8] font-medium text-[#7A4700]"
                        : "bg-[#FEF3DF] text-[#8A5300] hover:bg-[#FDE9C4]"
                      : isActive
                        ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                        : "text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                }`}
              >
                {lockedDiscussionPill && (
                  <Lock className="h-3 w-3 text-[#9B6200]" />
                )}
                <span>{item.label}</span>
                {item.targetPage !== null && (
                  <span className="font-mono text-[10px] opacity-65">
                    {item.targetPage}
                  </span>
                )}
              </button>
            );
          })}

          <div className="mx-0.5 h-3.5 w-px bg-black/[0.08]" />

          <button
            type="button"
            onClick={() => onToggleFigureDrawer(!figureDrawerOpen)}
            title="展开/收起图表页缩略图抽屉"
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium transition-colors ${
              figureDrawerOpen
                ? "bg-[#E8EEF6] text-[#1F1F1F]"
                : "text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
            }`}
          >
            <Images className="h-3.5 w-3.5" />
            <span>图表</span>
            <span className="rounded-full bg-black/[0.06] px-1.5 font-mono text-[10px] text-[#5F6368]">
              {paper.figure_pages.length}
            </span>
          </button>

          <button
            type="button"
            onClick={onOpenCalibrator}
            title="手动校准章节起止页码"
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>校准</span>
          </button>

          <div className="mx-0.5 h-3.5 w-px bg-black/[0.08]" />

          {/* Parse Engine Status Capsule + High-Precision Reparse Menu */}
          <div className="relative flex items-center gap-1">
            <span
              title={
                paper.extracted_figures_count
                  ? `当前解析引擎：${paper.parse_engine_name ?? "PyMuPDF"}（已提取 ${paper.extracted_figures_count} 张配图）`
                  : `当前解析引擎：${paper.parse_engine_name ?? "PyMuPDF"}`
              }
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium ${
                (paper.parse_engine ?? "pymupdf") === "pymupdf"
                  ? "bg-[#F3F6FA] text-[#5F6368]"
                  : "bg-[#E8EEF6] text-[#1F1F1F]"
              }`}
            >
              <ScanText className="h-3 w-3 opacity-75" />
              <span>解析: {paper.parse_engine_name || "PyMuPDF"}</span>
            </span>

            <button
              type="button"
              disabled={reparsing}
              onClick={() => setReparseMenuOpen((prev) => !prev)}
              title="使用高精度 OCR 引擎重跑或切换解析引擎"
              className="inline-flex items-center gap-1 rounded-full bg-[#F3F6FA] px-2.5 py-1 text-[11px] font-medium text-[#1F1F1F] transition-colors hover:bg-[#E8EEF6] disabled:opacity-60"
            >
              {reparsing ? (
                <>
                  <Loader2 className="h-3 w-3 animate-spin text-[#5F6368]" />
                  <span>解析中...</span>
                </>
              ) : (
                <>
                  <Sparkles className="h-3 w-3 text-[#5F6368]" />
                  <span>高精度重跑</span>
                  <ChevronDown className="h-3 w-3 text-[#80868B]" />
                </>
              )}
            </button>

            {reparseMenuOpen && !reparsing && (
              <div className="absolute right-0 top-full z-40 mt-1.5 w-60 rounded-2xl bg-white p-1.5 shadow-[0_12px_32px_rgba(31,31,31,0.12)] ring-1 ring-black/[0.06]">
                {enabledOcrEngines.length > 0 ? (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setReparseMenuOpen(false);
                        onReparsePaper(null);
                      }}
                      className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-xs font-medium text-[#1F1F1F] hover:bg-[#E8EEF6]/70"
                    >
                      <span>按主力路由一键重跑</span>
                      <Sparkles className="h-3.5 w-3.5 text-[#5F6368]" />
                    </button>
                    <div className="my-1 h-px bg-black/[0.05]" />
                    {enabledOcrEngines.map((eng) => (
                      <button
                        key={eng.id}
                        type="button"
                        onClick={() => {
                          setReparseMenuOpen(false);
                          onReparsePaper(eng.id);
                        }}
                        className="flex w-full items-center justify-between rounded-xl px-3 py-1.5 text-left text-xs text-[#1F1F1F] hover:bg-[#F4F6F9]"
                      >
                        <span className="truncate">{eng.name}</span>
                        <span className="ml-2 shrink-0 font-mono text-[10px] text-[#80868B]">
                          {eng.provider_type}
                        </span>
                      </button>
                    ))}
                  </>
                ) : (
                  <div className="px-3 py-2 text-[11px] leading-relaxed text-[#5F6368]">
                    尚未配置 OCR 引擎（支持 GLM-OCR / MinerU / 百度飞桨）。
                  </div>
                )}

                {(paper.parse_engine ?? "pymupdf") !== "pymupdf" && (
                  <>
                    <div className="my-1 h-px bg-black/[0.05]" />
                    <button
                      type="button"
                      onClick={() => {
                        setReparseMenuOpen(false);
                        onReparsePaper("pymupdf");
                      }}
                      className="flex w-full items-center justify-between rounded-xl px-3 py-1.5 text-left text-xs text-[#5F6368] hover:bg-[#F4F6F9] hover:text-[#1F1F1F]"
                    >
                      <span>切回本地 PyMuPDF</span>
                      <RotateCcw className="h-3 w-3" />
                    </button>
                  </>
                )}

                <div className="my-1 h-px bg-black/[0.05]" />
                <button
                  type="button"
                  onClick={() => {
                    setReparseMenuOpen(false);
                    onOpenOcrSettings();
                  }}
                  className="flex w-full items-center gap-1.5 rounded-xl px-3 py-1.5 text-left text-xs text-[#5F6368] hover:bg-[#F4F6F9] hover:text-[#1F1F1F]"
                >
                  <Settings2 className="h-3.5 w-3.5" />
                  <span>配置 OCR 引擎…</span>
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Dismissible Soft Amber Scan / Sparse-Text OCR Reminder Banner */}
      {paper.needs_ocr &&
        (paper.parse_engine ?? "pymupdf") === "pymupdf" &&
        !dismissedOcrBannerIds.has(paper.paper_id) && (
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 bg-[#FEF3DF] px-4 py-2 text-xs text-[#8A5300]">
            <div className="flex items-center gap-1.5">
              <ScanText className="h-3.5 w-3.5 shrink-0" />
              <span>
                检测到该 PDF 文字层稀疏（可能是扫描件），点击一键使用高精度 OCR 解析
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={reparsing}
                onClick={() => {
                  if (enabledOcrEngines.length > 0) {
                    onReparsePaper(null);
                  } else {
                    onOpenOcrSettings();
                  }
                }}
                className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-[11px] font-medium text-[#7A4700] shadow-[0_1px_2px_rgba(31,31,31,0.06)] transition-colors hover:bg-[#FFF9EE] disabled:opacity-50"
              >
                {reparsing ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Sparkles className="h-3 w-3" />
                )}
                {enabledOcrEngines.length > 0 ? "一键高精度解析" : "前往配置 OCR"}
              </button>
              <button
                type="button"
                onClick={() =>
                  setDismissedOcrBannerIds((prev) => {
                    const next = new Set(prev);
                    next.add(paper.paper_id);
                    return next;
                  })
                }
                aria-label="关闭扫描件提醒"
                className="rounded-full p-1 text-[#8A5300]/70 hover:bg-black/[0.05] hover:text-[#7A4700]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

      {/* Temporary unlock active banner */}
      {tempUnlocked && spoilerLocked && (
        <div className="flex shrink-0 items-center justify-between gap-2 bg-[#FEF3DF] px-4 py-1.5 text-xs text-[#8A5300]">
          <div className="flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5" />
            <span>
              当前为 Discussion 临时查看模式（后端仍物理屏蔽，绝不发送给模型）。
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              setTempUnlocked(false);
              setConfirmTempPage(null);
            }}
            className="inline-flex items-center gap-1 rounded-full bg-white/80 px-2.5 py-0.5 text-[11px] font-medium text-[#7A4700] hover:bg-white"
          >
            <RotateCcw className="h-3 w-3" />
            恢复遮罩
          </button>
        </div>
      )}

      {/* Collapsible Figure Pages Thumbnail Drawer */}
      {figureDrawerOpen && (
        <div className="shrink-0 bg-[#F4F6F9] px-4 py-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-medium text-[#1F1F1F]">
              图表页缩略图抽屉（2x PNG 本地缓存）
            </span>
            <button
              type="button"
              onClick={() => onToggleFigureDrawer(false)}
              className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.05] hover:text-[#1F1F1F]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          {paper.figure_pages.length === 0 ? (
            <p className="rounded-xl bg-white/80 px-3 py-4 text-center text-xs text-[#5F6368]">
              未在正文中扫描到包含 Fig / Figure / Table 的页面。
            </p>
          ) : (
            <div className="flex gap-3 overflow-x-auto pb-1">
              {paper.figure_pages.map((pNum) => {
                const lockedThumb =
                  spoilerLocked && isPageInDiscussion(pNum) && !tempUnlocked;
                const activeThumb = currentPage === pNum;
                return (
                  <button
                    key={pNum}
                    type="button"
                    onClick={() => onPageChange(pNum, null, true)}
                    className={`group relative flex w-28 shrink-0 flex-col overflow-hidden rounded-xl bg-white text-left shadow-[0_1px_3px_rgba(31,31,31,0.06)] transition-all ${
                      activeThumb
                        ? "ring-2 ring-[#8FA8C8]"
                        : "hover:shadow-[0_4px_12px_rgba(31,31,31,0.10)]"
                    }`}
                  >
                    <div className="relative h-36 w-full overflow-hidden bg-[#F4F6F9]">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={getPaperPageImageUrl(paper.paper_id, pNum)}
                        alt={`第 ${pNum} 页图表预览`}
                        loading="lazy"
                        className={`h-full w-full object-cover object-top ${
                          lockedThumb ? "blur-md opacity-40" : ""
                        }`}
                      />
                      {lockedThumb && (
                        <div className="absolute inset-0 flex flex-col items-center justify-center bg-white/65 p-1 text-center">
                          <Lock className="h-4 w-4 text-[#8A5300]" />
                          <span className="mt-1 text-[10px] font-medium text-[#8A5300]">
                            讨论页锁定
                          </span>
                        </div>
                      )}
                    </div>
                    <div className="flex items-center justify-between px-2.5 py-1.5 text-[11px]">
                      <span className="font-mono font-medium text-[#1F1F1F]">
                        Page {pNum}
                      </span>
                      {activeThumb && (
                        <span className="text-[10px] text-[#5F6368]">当前</span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Main PDF Scroll Viewport — pure top-down flow layout, zero top/left clipping at high zoom */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="relative flex-1 overflow-auto bg-[#F7F9FC] px-4 py-5"
      >
        {pdfError ? (
          <div className="mx-auto max-w-lg rounded-2xl bg-white p-6 text-center shadow-[0_2px_12px_rgba(31,31,31,0.06)]">
            <p className="text-sm font-semibold text-[#A62936]">PDF 渲染出错</p>
            <p className="mt-2 break-all rounded-xl bg-[#FCECEE] px-3.5 py-2.5 font-mono text-xs text-[#A62936]">
              {pdfError}
            </p>
          </div>
        ) : loadingPdf || !pdfDoc ? (
          <div className="mx-auto flex max-w-md items-center justify-center gap-2 rounded-2xl bg-white py-12 text-xs text-[#5F6368] shadow-[0_2px_12px_rgba(31,31,31,0.05)]">
            <Loader2 className="h-4 w-4 animate-spin" />
            正在本地解码 PDF 文献...
          </div>
        ) : viewMode === "continuous" ? (
          <div className="mx-auto w-fit space-y-5">
            {pageNumbers.map((pNum) => {
              const dim = pageDims[pNum] ?? baseDim;
              const slotW = Math.floor(dim.width * scale);
              const slotH = Math.floor(dim.height * scale);
              const masked = shouldMaskPage(pNum);
              const shouldMountCanvas =
                nearPages.has(pNum) || Math.abs(pNum - currentPage) <= 1;

              return (
                <div
                  key={pNum}
                  data-page-num={pNum}
                  ref={(el) => {
                    pageSlotRefs.current[pNum] = el;
                  }}
                  style={{ width: slotW, minHeight: slotH }}
                  className="relative mx-auto overflow-hidden rounded-xl bg-white shadow-[0_2px_14px_rgba(31,31,31,0.07)]"
                >
                  {shouldMountCanvas ? (
                    <PdfPageCanvas
                      pdfDoc={pdfDoc}
                      pageNum={pNum}
                      scale={scale}
                      blurred={masked}
                      onMeasured={handleMeasured}
                    />
                  ) : (
                    <div
                      style={{ width: slotW, height: slotH }}
                      className="flex flex-col items-center justify-center bg-[#F4F6F9]/70 text-xs text-[#80868B]"
                    >
                      <span className="font-mono">Page {pNum}</span>
                    </div>
                  )}

                  {masked && renderSpoilerMask(pNum)}
                </div>
              );
            })}
          </div>
        ) : (
          <div className="mx-auto w-fit">
            {(() => {
              const safePage = Math.min(Math.max(1, currentPage), pdfDoc.numPages);
              const dim = pageDims[safePage] ?? baseDim;
              const slotW = Math.floor(dim.width * scale);
              const slotH = Math.floor(dim.height * scale);
              const masked = shouldMaskPage(safePage);
              return (
                <div
                  style={{ width: slotW, minHeight: slotH }}
                  className="relative mx-auto overflow-hidden rounded-xl bg-white shadow-[0_2px_14px_rgba(31,31,31,0.07)]"
                >
                  <PdfPageCanvas
                    pdfDoc={pdfDoc}
                    pageNum={safePage}
                    scale={scale}
                    blurred={masked}
                    onMeasured={handleMeasured}
                  />
                  {masked && renderSpoilerMask(safePage)}
                </div>
              );
            })()}
          </div>
        )}
      </div>
    </section>
  );
}
