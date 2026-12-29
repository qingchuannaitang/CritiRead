"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  KeyRound,
  Loader2,
  Pencil,
  PlugZap,
  Plus,
  Route,
  ScanText,
  Trash2,
  X,
} from "lucide-react";
import {
  createOcrEngine,
  deleteOcrEngine,
  openExternalUrl,
  testOcrEngineConnection,
  updateOcrEngine,
  updateOcrRouting,
} from "@/lib/api";
import {
  OCR_AUTH_LABELS,
  OCR_PRESETS,
  OCR_PROVIDER_LABELS,
  type OcrPreset,
} from "@/lib/ocrPresets";
import type {
  OcrAuthScheme,
  OcrEnginePublic,
  OcrEngineTestResult,
  OcrProviderType,
  OcrRoutingConfig,
  OcrSettingsResponse,
} from "@/types/ocr";

interface OcrSettingsTabProps {
  ocrSettings: OcrSettingsResponse | null;
  onOcrSettingsChange: (next: OcrSettingsResponse) => void;
}

interface OcrFormState {
  name: string;
  provider_type: OcrProviderType;
  api_url: string;
  api_key: string;
  model: string;
  auth_scheme: OcrAuthScheme;
  enabled: boolean;
}

const EMPTY_OCR_FORM: OcrFormState = {
  name: "GLM-OCR (智谱)",
  provider_type: "glm_ocr",
  api_url: "https://open.bigmodel.cn/api/paas/v4/layout_parsing",
  api_key: "",
  model: "glm-ocr",
  auth_scheme: "Bearer",
  enabled: true,
};

export function OcrSettingsTab({
  ocrSettings,
  onOcrSettingsChange,
}: OcrSettingsTabProps) {
  const engines = ocrSettings?.engines ?? [];
  const serverRouting: OcrRoutingConfig = ocrSettings?.routing ?? {
    parse_strategy: "pymupdf_default",
    primary_engine_id: null,
    fallback_engine_ids: [],
    fallback_to_pymupdf: true,
  };

  const [routingDraft, setRoutingDraft] =
    useState<OcrRoutingConfig>(serverRouting);
  const [savingRouting, setSavingRouting] = useState(false);
  const [routingFeedback, setRoutingFeedback] = useState<{
    kind: "ok" | "error";
    text: string;
  } | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editingEngine, setEditingEngine] = useState<OcrEnginePublic | null>(
    null
  );
  const [form, setForm] = useState<OcrFormState>(EMPTY_OCR_FORM);
  const [savingForm, setSavingForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [testingDraft, setTestingDraft] = useState(false);
  const [draftTestResult, setDraftTestResult] =
    useState<OcrEngineTestResult | null>(null);

  const [testingId, setTestingId] = useState<string | null>(null);
  const [cardTestResults, setCardTestResults] = useState<
    Record<string, OcrEngineTestResult>
  >({});
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [ocrGuideOpen, setOcrGuideOpen] = useState<boolean>(
    engines.length === 0
  );

  useEffect(() => {
    if (engines.length === 0) {
      setOcrGuideOpen(true);
    }
  }, [engines.length]);

  useEffect(() => {
    setRoutingDraft(serverRouting);
  }, [
    serverRouting.parse_strategy,
    serverRouting.primary_engine_id,
    serverRouting.fallback_to_pymupdf,
    serverRouting.fallback_engine_ids.join(","),
  ]);

  const enabledEngines = useMemo(
    () => engines.filter((e) => e.enabled),
    [engines]
  );

  const fallbackCandidates = useMemo(
    () =>
      enabledEngines.filter((e) => e.id !== routingDraft.primary_engine_id),
    [enabledEngines, routingDraft.primary_engine_id]
  );

  const orderedFallbackList = [
    ...routingDraft.fallback_engine_ids
      .map((id) => fallbackCandidates.find((e) => e.id === id))
      .filter((e): e is OcrEnginePublic => Boolean(e)),
    ...fallbackCandidates.filter(
      (e) => !routingDraft.fallback_engine_ids.includes(e.id)
    ),
  ];

  const activePresetHint = useMemo(
    () => OCR_PRESETS.find((p) => p.provider_type === form.provider_type),
    [form.provider_type]
  );

  const mineruPreset = useMemo(
    () => OCR_PRESETS.find((p) => p.provider_type === "mineru")!,
    []
  );

  const paddlePreset = useMemo(
    () => OCR_PRESETS.find((p) => p.provider_type === "paddle_ocr")!,
    []
  );

  const openPresetQuickAdd = (preset: OcrPreset) => {
    setEditingEngine(null);
    setForm({
      name: preset.label,
      provider_type: preset.provider_type,
      api_url: preset.api_url,
      api_key: "",
      model: preset.model,
      auth_scheme: preset.auth_scheme,
      enabled: true,
    });
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const applyPreset = (preset: OcrPreset) => {
    setForm((prev) => ({
      ...prev,
      name: preset.label,
      provider_type: preset.provider_type,
      api_url: preset.api_url,
      model: preset.model,
      auth_scheme: preset.auth_scheme,
    }));
    setFormError(null);
    setDraftTestResult(null);
  };

  const openAddForm = () => {
    setEditingEngine(null);
    setForm(EMPTY_OCR_FORM);
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const openEditForm = (engine: OcrEnginePublic) => {
    setEditingEngine(engine);
    setForm({
      name: engine.name,
      provider_type: engine.provider_type,
      api_url: engine.api_url,
      api_key: "",
      model: engine.model,
      auth_scheme: engine.auth_scheme,
      enabled: engine.enabled,
    });
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const handleSaveRouting = async () => {
    setSavingRouting(true);
    setRoutingFeedback(null);
    try {
      const cleanedFallbacks = routingDraft.fallback_engine_ids.filter(
        (id) => id !== routingDraft.primary_engine_id
      );
      const next = await updateOcrRouting({
        parse_strategy: routingDraft.parse_strategy,
        primary_engine_id: routingDraft.primary_engine_id || null,
        fallback_engine_ids: cleanedFallbacks,
        fallback_to_pymupdf: routingDraft.fallback_to_pymupdf,
      });
      onOcrSettingsChange(next);
      setRoutingFeedback({ kind: "ok", text: "文档解析策略与回退路由已保存" });
    } catch (err) {
      setRoutingFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "保存解析策略失败",
      });
    } finally {
      setSavingRouting(false);
    }
  };

  const toggleFallback = (engineId: string) => {
    setRoutingFeedback(null);
    setRoutingDraft((prev) => {
      const exists = prev.fallback_engine_ids.includes(engineId);
      return {
        ...prev,
        fallback_engine_ids: exists
          ? prev.fallback_engine_ids.filter((id) => id !== engineId)
          : [...prev.fallback_engine_ids, engineId],
      };
    });
  };

  const moveFallback = (engineId: string, direction: -1 | 1) => {
    setRoutingFeedback(null);
    setRoutingDraft((prev) => {
      const list = [...prev.fallback_engine_ids];
      const idx = list.indexOf(engineId);
      if (idx === -1) return prev;
      const targetIdx = idx + direction;
      if (targetIdx < 0 || targetIdx >= list.length) return prev;
      [list[idx], list[targetIdx]] = [list[targetIdx], list[idx]];
      return { ...prev, fallback_engine_ids: list };
    });
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!form.name.trim()) {
      setFormError("请填写 OCR 引擎显示名称");
      return;
    }
    if (!form.api_url.trim().match(/^https?:\/\//i)) {
      setFormError("API URL 必须以 http:// 或 https:// 开头");
      return;
    }
    if (form.api_url.includes("<你的实例>") || form.api_url.includes("<instance>")) {
      setFormError("请先将 API URL 中的占位符替换为你的真实实例地址");
      return;
    }

    setSavingForm(true);
    try {
      let next: OcrSettingsResponse;
      if (editingEngine) {
        next = await updateOcrEngine(editingEngine.id, {
          name: form.name.trim(),
          provider_type: form.provider_type,
          api_url: form.api_url.trim(),
          api_key: form.api_key.trim() ? form.api_key.trim() : undefined,
          model: form.model.trim(),
          auth_scheme: form.auth_scheme,
          enabled: form.enabled,
        });
      } else {
        next = await createOcrEngine({
          name: form.name.trim(),
          provider_type: form.provider_type,
          api_url: form.api_url.trim(),
          api_key: form.api_key.trim(),
          model: form.model.trim(),
          auth_scheme: form.auth_scheme,
          enabled: form.enabled,
        });
      }
      onOcrSettingsChange(next);
      setFormOpen(false);
      setEditingEngine(null);
      setDraftTestResult(null);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "保存 OCR 引擎失败");
    } finally {
      setSavingForm(false);
    }
  };

  const handleTestDraft = async () => {
    setFormError(null);
    setDraftTestResult(null);
    if (!form.api_url.trim().match(/^https?:\/\//i)) {
      setFormError("请先填写有效的 API URL");
      return;
    }
    setTestingDraft(true);
    try {
      const result = await testOcrEngineConnection({
        engine_id: editingEngine ? editingEngine.id : undefined,
        engine: {
          name: form.name.trim() || undefined,
          provider_type: form.provider_type,
          api_url: form.api_url.trim(),
          api_key: form.api_key.trim() || undefined,
          model: form.model.trim(),
          auth_scheme: form.auth_scheme,
          enabled: form.enabled,
        },
      });
      setDraftTestResult(result);
    } catch (err) {
      setDraftTestResult({
        ok: false,
        latency_ms: null,
        engine_id: editingEngine?.id ?? null,
        provider_type: form.provider_type,
        detail: "",
        error: err instanceof Error ? err.message : "连通性测试失败",
        status_code: null,
      });
    } finally {
      setTestingDraft(false);
    }
  };

  const handleTestCard = async (engine: OcrEnginePublic) => {
    setTestingId(engine.id);
    setListError(null);
    try {
      const result = await testOcrEngineConnection({ engine_id: engine.id });
      setCardTestResults((prev) => ({ ...prev, [engine.id]: result }));
    } catch (err) {
      setCardTestResults((prev) => ({
        ...prev,
        [engine.id]: {
          ok: false,
          latency_ms: null,
          engine_id: engine.id,
          provider_type: engine.provider_type,
          detail: "",
          error: err instanceof Error ? err.message : "测试失败",
          status_code: null,
        },
      }));
    } finally {
      setTestingId(null);
    }
  };

  const handleDeleteCard = async (engineId: string) => {
    setDeletingId(engineId);
    setListError(null);
    try {
      const next = await deleteOcrEngine(engineId);
      onOcrSettingsChange(next);
      setConfirmDeleteId(null);
      if (editingEngine?.id === engineId) {
        setFormOpen(false);
        setEditingEngine(null);
      }
    } catch (err) {
      setListError(err instanceof Error ? err.message : "删除 OCR 引擎失败");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-5">
      {/* Section 1: Parse Strategy & Fallback Routing */}
      <section className="rounded-2xl bg-[#F4F6F9] p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <div className="flex items-center gap-2">
            <Route className="h-4 w-4 text-[#5F6368]" />
            <div>
              <h3 className="text-xs font-semibold text-[#1F1F1F]">
                文档解析策略与自动回退链
              </h3>
              <p className="text-[11px] text-[#5F6368]">
                PyMuPDF 作为零成本极速基线；OCR 重跑后依然严格遵守第 1–5 步 0 字节防剧透红线。
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={savingRouting}
            onClick={() => void handleSaveRouting()}
            className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:opacity-45"
          >
            {savingRouting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            保存解析策略
          </button>
        </div>

        <div className="mt-2 grid grid-cols-1 gap-2.5 md:grid-cols-2">
          <label
            className={`flex cursor-pointer items-start gap-2.5 rounded-2xl p-3.5 transition-all ${
              routingDraft.parse_strategy === "pymupdf_default"
                ? "bg-white ring-2 ring-[#8FA8C8]"
                : "bg-white/70 hover:bg-white"
            }`}
          >
            <input
              type="radio"
              name="ocr_parse_strategy"
              checked={routingDraft.parse_strategy === "pymupdf_default"}
              onChange={() => {
                setRoutingFeedback(null);
                setRoutingDraft((prev) => ({
                  ...prev,
                  parse_strategy: "pymupdf_default",
                }));
              }}
              className="mt-0.5 h-4 w-4 accent-[#5F7B9E]"
            />
            <div>
              <div className="text-xs font-semibold text-[#1F1F1F]">
                PyMuPDF 本地极速默认（推荐）
              </div>
              <p className="mt-0.5 text-[11px] leading-relaxed text-[#5F6368]">
                导入秒开零费用；遇扫描件自动浮现提醒，随时点击左栏「高精度重跑」按需升级。
              </p>
            </div>
          </label>

          <label
            className={`flex cursor-pointer items-start gap-2.5 rounded-2xl p-3.5 transition-all ${
              routingDraft.parse_strategy === "auto_ocr"
                ? "bg-white ring-2 ring-[#8FA8C8]"
                : "bg-white/70 hover:bg-white"
            }`}
          >
            <input
              type="radio"
              name="ocr_parse_strategy"
              checked={routingDraft.parse_strategy === "auto_ocr"}
              onChange={() => {
                setRoutingFeedback(null);
                setRoutingDraft((prev) => ({
                  ...prev,
                  parse_strategy: "auto_ocr",
                }));
              }}
              className="mt-0.5 h-4 w-4 accent-[#5F7B9E]"
            />
            <div>
              <div className="text-xs font-semibold text-[#1F1F1F]">
                导入时自动启用高精度 OCR
              </div>
              <p className="mt-0.5 text-[11px] leading-relaxed text-[#5F6368]">
                每次导入 PDF 自动调用主力 OCR 引擎还原复杂双栏、公式与表格，失败时按策略回退。
              </p>
            </div>
          </label>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3.5 md:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-[#1F1F1F]">
              主力 OCR 引擎
            </label>
            <select
              value={routingDraft.primary_engine_id ?? ""}
              onChange={(e) => {
                const nextId = e.target.value || null;
                setRoutingFeedback(null);
                setRoutingDraft((prev) => ({
                  ...prev,
                  primary_engine_id: nextId,
                  fallback_engine_ids: prev.fallback_engine_ids.filter(
                    (id) => id !== nextId
                  ),
                }));
              }}
              className="mt-1.5 w-full rounded-xl bg-white px-3 py-2 text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
            >
              <option value="">未指定</option>
              {enabledEngines.map((eng) => (
                <option key={eng.id} value={eng.id}>
                  {eng.name} ({OCR_PROVIDER_LABELS[eng.provider_type]})
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-end pb-1">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#1F1F1F]">
              <input
                type="checkbox"
                checked={routingDraft.fallback_to_pymupdf}
                onChange={(e) => {
                  setRoutingFeedback(null);
                  setRoutingDraft((prev) => ({
                    ...prev,
                    fallback_to_pymupdf: e.target.checked,
                  }));
                }}
                className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
              />
              <span>全部 OCR 引擎失败时自动优雅回退至本地 PyMuPDF</span>
            </label>
          </div>
        </div>

        {/* Fallback chain */}
        <div className="mt-3.5">
          <div className="text-xs font-medium text-[#1F1F1F]">
            备用回退 OCR 引擎（遇 429 / 5xx / 超时自动顺延切换）
          </div>
          {orderedFallbackList.length === 0 ? (
            <p className="mt-1.5 rounded-xl bg-white/75 px-3.5 py-2 text-xs text-[#5F6368]">
              配置至少 2 个已启用的 OCR 引擎后，可在此勾选并排序备用回退链。
            </p>
          ) : (
            <div className="mt-2 space-y-1.5">
              {orderedFallbackList.map((eng) => {
                const checkedIdx = routingDraft.fallback_engine_ids.indexOf(
                  eng.id
                );
                const checked = checkedIdx !== -1;
                return (
                  <div
                    key={eng.id}
                    className={`flex items-center justify-between rounded-xl px-3.5 py-2 text-xs ${
                      checked
                        ? "bg-white shadow-[0_1px_2px_rgba(31,31,31,0.04)]"
                        : "bg-white/60"
                    }`}
                  >
                    <label className="flex cursor-pointer items-center gap-2.5">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleFallback(eng.id)}
                        className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
                      />
                      {checked && (
                        <span className="rounded-full bg-[#E8EEF6] px-2 py-0.5 font-mono text-[10px] font-medium text-[#1F1F1F]">
                          #{checkedIdx + 1}
                        </span>
                      )}
                      <span className="font-medium text-[#1F1F1F]">
                        {eng.name}
                      </span>
                      <span className="text-[11px] text-[#5F6368]">
                        {OCR_PROVIDER_LABELS[eng.provider_type]}
                      </span>
                    </label>

                    {checked && (
                      <div className="flex items-center gap-0.5">
                        <button
                          type="button"
                          disabled={checkedIdx === 0}
                          onClick={() => moveFallback(eng.id, -1)}
                          className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.05] hover:text-[#1F1F1F] disabled:opacity-30"
                        >
                          <ArrowUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={
                            checkedIdx ===
                            routingDraft.fallback_engine_ids.length - 1
                          }
                          onClick={() => moveFallback(eng.id, 1)}
                          className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.05] hover:text-[#1F1F1F] disabled:opacity-30"
                        >
                          <ArrowDown className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {routingFeedback && (
          <div
            className={`mt-3 rounded-xl px-3.5 py-2 text-xs ${
              routingFeedback.kind === "ok"
                ? "bg-[#E7F5EC] text-[#1E6E3E]"
                : "bg-[#FCECEE] text-[#A62936]"
            }`}
          >
            {routingFeedback.text}
          </div>
        )}
      </section>

      {/* Section 2: OCR Engines Management */}
      <section className="rounded-2xl bg-[#F4F6F9] p-5">
        <div className="flex items-center justify-between pb-3">
          <div className="flex items-center gap-2">
            <ScanText className="h-4 w-4 text-[#5F6368]" />
            <div>
              <h3 className="text-xs font-semibold text-[#1F1F1F]">
                已配置高精度 OCR 引擎（{engines.length}）
              </h3>
              <p className="text-[11px] text-[#5F6368]">
                密钥保存于 backend/data/ocr_settings.json（0600 权限），编辑留空保留原密钥。
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={openAddForm}
            className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
          >
            <Plus className="h-3.5 w-3.5" />
            添加 OCR 引擎
          </button>
        </div>

        {listError && (
          <div className="mt-2 rounded-xl bg-[#FCECEE] px-3.5 py-2 text-xs text-[#A62936]">
            {listError}
          </div>
        )}

        {/* MinerU & Baidu PaddleOCR API Key Onboarding Guides */}
        <div className="mt-2.5 rounded-2xl bg-white/95 p-3.5 shadow-[0_1px_2px_rgba(31,31,31,0.04)]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setOcrGuideOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-left text-xs font-semibold text-[#1F1F1F] hover:text-[#333333]"
            >
              <KeyRound className="h-3.5 w-3.5 text-[#5F6368]" />
              <span>MinerU 与百度飞桨 PaddleOCR API Key 申请引导</span>
              {ocrGuideOpen ? (
                <ChevronUp className="h-3.5 w-3.5 text-[#80868B]" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5 text-[#80868B]" />
              )}
            </button>
            <span className="text-[11px] text-[#80868B]">
              两者均提供免费解析额度，按需配置即可
            </span>
          </div>

          {ocrGuideOpen && (
            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              {[mineruPreset, paddlePreset].map((preset) => (
                <div
                  key={preset.key}
                  className="flex flex-col justify-between rounded-xl bg-[#F4F6F9] p-3.5"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[#1F1F1F]">
                        {preset.label}
                      </span>
                      <span className="rounded-full bg-white px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
                        {preset.auth_scheme}
                      </span>
                    </div>
                    <ol className="mt-2 list-decimal space-y-1 pl-4 text-[11px] leading-relaxed text-[#5F6368]">
                      {preset.guideSteps.map((step, idx) => (
                        <li key={idx}>{step}</li>
                      ))}
                    </ol>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => openPresetQuickAdd(preset)}
                      className="inline-flex items-center gap-1 rounded-full bg-[#E8EEF6] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
                    >
                      <Plus className="h-3 w-3" />
                      <span>一键预填</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void openExternalUrl(preset.applyUrl)}
                      className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] transition-colors hover:bg-[#E8EEF6]"
                    >
                      <span>{preset.applyLabel}</span>
                      <ExternalLink className="h-3 w-3 text-[#5F6368]" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {formOpen && (
          <form
            onSubmit={handleSaveForm}
            className="mt-3 space-y-4 rounded-2xl bg-white p-4 shadow-[0_2px_10px_rgba(31,31,31,0.05)]"
          >
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold text-[#1F1F1F]">
                {editingEngine
                  ? `编辑 OCR 引擎：${editingEngine.name}`
                  : "添加高精度 OCR 引擎"}
              </h4>
              <button
                type="button"
                onClick={() => {
                  setFormOpen(false);
                  setEditingEngine(null);
                  setDraftTestResult(null);
                }}
                className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {!editingEngine && (
              <div>
                <div className="text-[11px] font-medium text-[#5F6368]">
                  快捷预设一键填充（支持 GLM-OCR / MinerU / 百度飞桨 PaddleOCR）
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {OCR_PRESETS.map((preset) => (
                    <button
                      key={preset.key}
                      type="button"
                      onClick={() => applyPreset(preset)}
                      className={`rounded-full px-3 py-1 text-xs transition-colors ${
                        form.provider_type === preset.provider_type
                          ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                          : "bg-[#F4F6F9] text-[#1F1F1F] hover:bg-[#E8EEF6]"
                      }`}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {activePresetHint && (
              <div className="rounded-xl bg-[#F4F6F9] px-3.5 py-2.5 text-[11px] leading-relaxed text-[#5F6368]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-[#1F1F1F]">
                    {activePresetHint.label} 接入说明
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      void openExternalUrl(activePresetHint.applyUrl)
                    }
                    className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] hover:bg-[#E8EEF6]"
                  >
                    <span>{activePresetHint.applyLabel}</span>
                    <ExternalLink className="h-3 w-3 text-[#5F6368]" />
                  </button>
                </div>
                <p className="mt-1">{activePresetHint.tip}</p>
                {activePresetHint.guideSteps.length > 0 && (
                  <ol className="mt-1.5 list-decimal space-y-0.5 pl-4">
                    {activePresetHint.guideSteps.map((step, idx) => (
                      <li key={idx}>{step}</li>
                    ))}
                  </ol>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#5F6368]">
                  显示名称
                </label>
                <input
                  type="text"
                  value={form.name}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, name: e.target.value }))
                  }
                  placeholder="例如 GLM-OCR (智谱)"
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#5F6368]">
                  协议适配器
                </label>
                <select
                  value={form.provider_type}
                  onChange={(e) => {
                    const nextType = e.target.value as OcrProviderType;
                    const preset = OCR_PRESETS.find(
                      (p) => p.provider_type === nextType
                    );
                    setForm((prev) => ({
                      ...prev,
                      provider_type: nextType,
                      auth_scheme: preset?.auth_scheme ?? prev.auth_scheme,
                      model:
                        nextType === "glm_ocr"
                          ? prev.model || "glm-ocr"
                          : "",
                    }));
                  }}
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                >
                  <option value="glm_ocr">GLM-OCR (智谱 layout_parsing)</option>
                  <option value="mineru">MinerU 云端 v4（四步异步流水线）</option>
                  <option value="paddle_ocr">
                    百度飞桨 PaddleOCR / PaddleX (/layout-parsing)
                  </option>
                </select>
              </div>

              <div className="md:col-span-2">
                <label className="block text-xs font-medium text-[#5F6368]">
                  接口地址（API URL）
                </label>
                <input
                  type="text"
                  value={form.api_url}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, api_url: e.target.value }))
                  }
                  placeholder={activePresetHint?.urlPlaceholder}
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#5F6368]">
                  鉴权头格式（Auth Scheme）
                </label>
                <select
                  value={form.auth_scheme}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      auth_scheme: e.target.value as OcrAuthScheme,
                    }))
                  }
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                >
                  <option value="Bearer">{OCR_AUTH_LABELS.Bearer}</option>
                  <option value="token">{OCR_AUTH_LABELS.token}</option>
                  <option value="none">{OCR_AUTH_LABELS.none}</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-[#5F6368]">
                  模型名（GLM-OCR 默认 glm-ocr，其他可留空）
                </label>
                <input
                  type="text"
                  value={form.model}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, model: e.target.value }))
                  }
                  placeholder={form.provider_type === "glm_ocr" ? "glm-ocr" : "可选留空"}
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>

              <div className="md:col-span-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="block text-xs font-medium text-[#5F6368]">
                    {activePresetHint?.keyLabel ?? "API Key / Token"}
                  </label>
                  {activePresetHint && (
                    <button
                      type="button"
                      onClick={() =>
                        void openExternalUrl(activePresetHint.applyUrl)
                      }
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5F6368] transition-colors hover:text-[#1F1F1F]"
                    >
                      <span>{activePresetHint.applyLabel}</span>
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  )}
                </div>
                <input
                  type="password"
                  autoComplete="off"
                  value={form.api_key}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, api_key: e.target.value }))
                  }
                  placeholder={
                    editingEngine?.has_api_key
                      ? `已保存 ${editingEngine.api_key_preview}，留空保持不变`
                      : form.auth_scheme === "none"
                        ? "无鉴权本地服务可留空"
                        : "填入 API Key 或 Access Token"
                  }
                  className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                />
              </div>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#1F1F1F]">
              <input
                type="checkbox"
                checked={form.enabled}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, enabled: e.target.checked }))
                }
                className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
              />
              <span>启用该 OCR 引擎</span>
            </label>

            {formError && (
              <div className="rounded-xl bg-[#FCECEE] px-3.5 py-2 text-xs text-[#A62936]">
                {formError}
              </div>
            )}

            {draftTestResult && (
              <div
                className={`flex items-start gap-2 rounded-xl px-3.5 py-2 text-xs ${
                  draftTestResult.ok
                    ? "bg-[#E7F5EC] text-[#1E6E3E]"
                    : "bg-[#FCECEE] text-[#A62936]"
                }`}
              >
                {draftTestResult.ok ? (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                ) : (
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                )}
                <span className="min-w-0 break-all">
                  {draftTestResult.ok
                    ? `${draftTestResult.detail} · ${draftTestResult.latency_ms ?? 0} ms`
                    : `测试失败：${draftTestResult.error ?? "未知错误"}`}
                </span>
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={testingDraft}
                onClick={() => void handleTestDraft()}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#F4F6F9] px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] hover:bg-[#E8EEF6] disabled:opacity-50"
              >
                {testingDraft ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <PlugZap className="h-3.5 w-3.5 text-[#5F6368]" />
                )}
                测试连接
              </button>

              <button
                type="submit"
                disabled={savingForm}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-1.5 text-xs font-medium text-[#1F1F1F] hover:bg-[#DCE5F2] disabled:opacity-50"
              >
                {savingForm && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                )}
                {editingEngine ? "保存修改" : "保存引擎"}
              </button>
            </div>
          </form>
        )}

        {/* Engine Cards List */}
        <div className="mt-3 space-y-2.5">
          {engines.length === 0 ? (
            <div className="rounded-2xl bg-white/80 px-4 py-7 text-center text-xs text-[#5F6368]">
              尚未配置高精度 OCR 引擎（当前默认使用本地极速 PyMuPDF）。点击右上角「添加 OCR 引擎」可一键配置 GLM-OCR、MinerU 或百度飞桨。
            </div>
          ) : (
            engines.map((engine) => {
              const testRes = cardTestResults[engine.id];
              const isPrimary = serverRouting.primary_engine_id === engine.id;

              return (
                <div
                  key={engine.id}
                  className="rounded-2xl bg-white p-4 shadow-[0_1px_2px_rgba(31,31,31,0.04)]"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-[#1F1F1F]">
                          {engine.name}
                        </span>
                        <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 text-[10px] text-[#5F6368]">
                          {OCR_PROVIDER_LABELS[engine.provider_type]}
                        </span>
                        <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
                          auth: {engine.auth_scheme}
                        </span>
                        {!engine.enabled && (
                          <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 text-[10px] text-[#80868B]">
                            已停用
                          </span>
                        )}
                        {isPrimary && (
                          <span className="rounded-full bg-[#E8EEF6] px-2 py-0.5 text-[10px] font-medium text-[#1F1F1F]">
                            主力 OCR
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-[11px] text-[#5F6368]">
                        <span className="max-w-sm truncate">
                          {engine.api_url}
                        </span>
                        {engine.model && <span>model: {engine.model}</span>}
                        <span>
                          Key:{" "}
                          {engine.has_api_key
                            ? engine.api_key_preview
                            : "未设置 Key"}
                        </span>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        disabled={testingId === engine.id}
                        onClick={() => void handleTestCard(engine)}
                        className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#E8EEF6] disabled:opacity-50"
                      >
                        {testingId === engine.id ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          <PlugZap className="h-3 w-3 text-[#5F6368]" />
                        )}
                        测试连接
                      </button>

                      <button
                        type="button"
                        onClick={() => openEditForm(engine)}
                        title="编辑"
                        className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>

                      {confirmDeleteId === engine.id ? (
                        <div className="flex items-center gap-1.5 rounded-full bg-[#FCECEE] px-2.5 py-1 text-[11px]">
                          <button
                            type="button"
                            disabled={deletingId === engine.id}
                            onClick={() => void handleDeleteCard(engine.id)}
                            className="font-medium text-[#A62936] hover:underline"
                          >
                            {deletingId === engine.id ? "删除中..." : "确认删除"}
                          </button>
                          <span className="text-[#A62936]/30">|</span>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="text-[#5F6368] hover:underline"
                          >
                            取消
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(engine.id)}
                          title="删除"
                          className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-[#FCECEE] hover:text-[#A62936]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {testRes && (
                    <div
                      className={`mt-2.5 flex items-start gap-1.5 rounded-xl px-3 py-2 text-[11px] ${
                        testRes.ok
                          ? "bg-[#E7F5EC] text-[#1E6E3E]"
                          : "bg-[#FCECEE] text-[#A62936]"
                      }`}
                    >
                      {testRes.ok ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      ) : (
                        <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      )}
                      <span className="min-w-0 break-all">
                        {testRes.ok
                          ? `${testRes.detail} · ${testRes.latency_ms ?? 0} ms`
                          : `失败：${testRes.error ?? "未知错误"}`}
                      </span>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </section>
    </div>
  );
}
