"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  ArrowUpCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  ExternalLink,
  Eye,
  FolderOutput,
  KeyRound,
  Loader2,
  Pencil,
  PlugZap,
  Plus,
  RefreshCw,
  Route,
  ScanText,
  Settings2,
  Trash2,
  X,
} from "lucide-react";
import {
  createProvider,
  deleteProvider,
  getFileManagerLabel,
  openExternalUrl,
  testProviderConnection,
  updateProvider,
  updateRouting,
} from "@/lib/api";
import {
  PROTOCOL_LABELS,
  PROVIDER_PRESETS,
  type ProviderPreset,
} from "@/lib/providerPresets";
import { OcrSettingsTab } from "@/components/OcrSettingsTab";
import { StorageSettingsTab } from "@/components/StorageSettingsTab";
import type { ExportSettingsResponse, SettingsTab } from "@/types/export";
import type { OcrSettingsResponse } from "@/types/ocr";
import type {
  ProtocolType,
  ProviderPublic,
  ProviderTestResult,
  RoutingConfig,
  SettingsResponse,
} from "@/types/provider";
import { APP_VERSION, type UpdateCheckResponse } from "@/types/system";

interface ModelSettingsModalProps {
  open: boolean;
  initialTab?: SettingsTab;
  settings: SettingsResponse | null;
  ocrSettings: OcrSettingsResponse | null;
  exportSettings: ExportSettingsResponse | null;
  updateInfo?: UpdateCheckResponse | null;
  checkingUpdate?: boolean;
  onCheckUpdate?: (force: boolean) => void;
  onOpenUpdateModal?: () => void;
  onClose: () => void;
  onSettingsChange: (next: SettingsResponse) => void;
  onOcrSettingsChange: (next: OcrSettingsResponse) => void;
  onExportSettingsChange: (next: ExportSettingsResponse) => void;
}

interface ProviderFormState {
  name: string;
  protocol: ProtocolType;
  base_url: string;
  api_key: string;
  model: string;
  supports_vision: boolean;
  enabled: boolean;
}

const EMPTY_FORM: ProviderFormState = {
  name: "",
  protocol: "openai_compatible",
  base_url: "https://api.openai.com/v1",
  api_key: "",
  model: "",
  supports_vision: false,
  enabled: true,
};

export function ModelSettingsModal({
  open,
  initialTab = "models",
  settings,
  ocrSettings,
  exportSettings,
  updateInfo = null,
  checkingUpdate = false,
  onCheckUpdate,
  onOpenUpdateModal,
  onClose,
  onSettingsChange,
  onOcrSettingsChange,
  onExportSettingsChange,
}: ModelSettingsModalProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);
  const providers = settings?.providers ?? [];
  const serverRouting = settings?.routing ?? {
    chat_provider_id: null,
    vision_provider_id: null,
    fallback_provider_ids: [],
  };

  const [routingDraft, setRoutingDraft] =
    useState<RoutingConfig>(serverRouting);
  const [savingRouting, setSavingRouting] = useState(false);
  const [routingFeedback, setRoutingFeedback] = useState<{
    kind: "ok" | "error";
    text: string;
  } | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editingProvider, setEditingProvider] = useState<ProviderPublic | null>(
    null
  );
  const [form, setForm] = useState<ProviderFormState>(EMPTY_FORM);
  const [savingForm, setSavingForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [testingDraft, setTestingDraft] = useState(false);
  const [draftTestResult, setDraftTestResult] =
    useState<ProviderTestResult | null>(null);

  const [testingId, setTestingId] = useState<string | null>(null);
  const [cardTestResults, setCardTestResults] = useState<
    Record<string, ProviderTestResult>
  >({});
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [deepseekGuideOpen, setDeepseekGuideOpen] = useState<boolean>(
    providers.length === 0
  );
  const [manualCheckFeedback, setManualCheckFeedback] = useState<string | null>(
    null
  );

  useEffect(() => {
    if (providers.length === 0) {
      setDeepseekGuideOpen(true);
    }
  }, [providers.length]);

  useEffect(() => {
    setRoutingDraft(serverRouting);
  }, [
    serverRouting.chat_provider_id,
    serverRouting.vision_provider_id,
    serverRouting.fallback_provider_ids.join(","),
  ]);

  useEffect(() => {
    if (open) {
      setActiveTab(initialTab);
    }
  }, [open, initialTab]);

  useEffect(() => {
    if (!open) {
      setFormOpen(false);
      setEditingProvider(null);
      setForm(EMPTY_FORM);
      setFormError(null);
      setDraftTestResult(null);
      setRoutingFeedback(null);
      setConfirmDeleteId(null);
      setListError(null);
    }
  }, [open]);

  const enabledProviders = useMemo(
    () => providers.filter((p) => p.enabled),
    [providers]
  );
  const visionProviders = useMemo(
    () => providers.filter((p) => p.enabled && p.supports_vision),
    [providers]
  );
  const fallbackCandidates = useMemo(
    () =>
      enabledProviders.filter((p) => p.id !== routingDraft.chat_provider_id),
    [enabledProviders, routingDraft.chat_provider_id]
  );

  const deepseekPreset = useMemo(
    () => PROVIDER_PRESETS.find((p) => p.key === "deepseek")!,
    []
  );

  const matchedFormPreset = useMemo(() => {
    const urlLower = form.base_url.trim().toLowerCase();
    const nameLower = form.name.trim().toLowerCase();
    return (
      PROVIDER_PRESETS.find(
        (p) =>
          p.key !== "custom_openai" &&
          (urlLower.includes(
            p.base_url.replace(/^https?:\/\//i, "").split("/")[0].toLowerCase()
          ) ||
            nameLower === p.label.toLowerCase())
      ) ?? null
    );
  }, [form.base_url, form.name]);

  if (!open) return null;

  const openDeepseekQuickAdd = () => {
    setEditingProvider(null);
    setForm({
      name: deepseekPreset.label,
      protocol: deepseekPreset.protocol,
      base_url: deepseekPreset.base_url,
      api_key: "",
      model: deepseekPreset.model,
      supports_vision: deepseekPreset.supports_vision,
      enabled: true,
    });
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const openAddForm = () => {
    setEditingProvider(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const openEditForm = (provider: ProviderPublic) => {
    setEditingProvider(provider);
    setForm({
      name: provider.name,
      protocol: provider.protocol,
      base_url: provider.base_url,
      api_key: "",
      model: provider.model,
      supports_vision: provider.supports_vision,
      enabled: provider.enabled,
    });
    setFormError(null);
    setDraftTestResult(null);
    setFormOpen(true);
  };

  const applyPreset = (preset: ProviderPreset) => {
    setForm((prev) => ({
      ...prev,
      name: preset.label,
      protocol: preset.protocol,
      base_url: preset.base_url,
      model: preset.model,
      supports_vision: preset.supports_vision,
    }));
    setDraftTestResult(null);
    setFormError(null);
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!form.name.trim()) {
      setFormError("请填写供应商显示名称");
      return;
    }
    if (!form.base_url.trim().match(/^https?:\/\//i)) {
      setFormError("Base URL 必须以 http:// 或 https:// 开头");
      return;
    }
    if (!form.model.trim()) {
      setFormError("请填写模型名（支持手动自由修改）");
      return;
    }

    setSavingForm(true);
    try {
      let next: SettingsResponse;
      if (editingProvider) {
        next = await updateProvider(editingProvider.id, {
          name: form.name.trim(),
          protocol: form.protocol,
          base_url: form.base_url.trim(),
          api_key: form.api_key.trim() ? form.api_key.trim() : undefined,
          model: form.model.trim(),
          supports_vision: form.supports_vision,
          enabled: form.enabled,
        });
      } else {
        next = await createProvider({
          name: form.name.trim(),
          protocol: form.protocol,
          base_url: form.base_url.trim(),
          api_key: form.api_key.trim(),
          model: form.model.trim(),
          supports_vision: form.supports_vision,
          enabled: form.enabled,
        });
      }
      onSettingsChange(next);
      setForm(EMPTY_FORM);
      setEditingProvider(null);
      setDraftTestResult(null);
      setFormOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "保存供应商配置失败");
    } finally {
      setSavingForm(false);
    }
  };

  const handleTestDraft = async () => {
    setFormError(null);
    setDraftTestResult(null);
    if (!form.base_url.trim().match(/^https?:\/\//i)) {
      setFormError("请先填写有效的 Base URL（以 http:// 或 https:// 开头）");
      return;
    }
    if (!form.model.trim()) {
      setFormError("请先填写要测试的模型名");
      return;
    }

    setTestingDraft(true);
    try {
      const result = await testProviderConnection({
        provider_id: editingProvider ? editingProvider.id : undefined,
        provider: {
          name: form.name.trim() || undefined,
          protocol: form.protocol,
          base_url: form.base_url.trim(),
          api_key: form.api_key.trim() || undefined,
          model: form.model.trim(),
          supports_vision: form.supports_vision,
          enabled: form.enabled,
        },
      });
      setDraftTestResult(result);
    } catch (err) {
      setDraftTestResult({
        ok: false,
        latency_ms: null,
        provider_id: editingProvider?.id ?? null,
        model: form.model.trim(),
        reply: "",
        error: err instanceof Error ? err.message : "测试请求失败",
        status_code: null,
      });
    } finally {
      setTestingDraft(false);
    }
  };

  const handleTestCard = async (provider: ProviderPublic) => {
    setTestingId(provider.id);
    setListError(null);
    try {
      const result = await testProviderConnection({
        provider_id: provider.id,
      });
      setCardTestResults((prev) => ({ ...prev, [provider.id]: result }));
    } catch (err) {
      setCardTestResults((prev) => ({
        ...prev,
        [provider.id]: {
          ok: false,
          latency_ms: null,
          provider_id: provider.id,
          model: provider.model,
          reply: "",
          error: err instanceof Error ? err.message : "连接测试失败",
          status_code: null,
        },
      }));
    } finally {
      setTestingId(null);
    }
  };

  const handleDeleteCard = async (providerId: string) => {
    setDeletingId(providerId);
    setListError(null);
    try {
      const next = await deleteProvider(providerId);
      onSettingsChange(next);
      setConfirmDeleteId(null);
      if (editingProvider?.id === providerId) {
        setFormOpen(false);
        setEditingProvider(null);
      }
    } catch (err) {
      setListError(err instanceof Error ? err.message : "删除供应商失败");
    } finally {
      setDeletingId(null);
    }
  };

  const toggleFallback = (providerId: string) => {
    setRoutingFeedback(null);
    setRoutingDraft((prev) => {
      const exists = prev.fallback_provider_ids.includes(providerId);
      const nextList = exists
        ? prev.fallback_provider_ids.filter((id) => id !== providerId)
        : [...prev.fallback_provider_ids, providerId];
      return { ...prev, fallback_provider_ids: nextList };
    });
  };

  const moveFallback = (providerId: string, direction: -1 | 1) => {
    setRoutingFeedback(null);
    setRoutingDraft((prev) => {
      const list = [...prev.fallback_provider_ids];
      const idx = list.indexOf(providerId);
      if (idx === -1) return prev;
      const targetIdx = idx + direction;
      if (targetIdx < 0 || targetIdx >= list.length) return prev;
      [list[idx], list[targetIdx]] = [list[targetIdx], list[idx]];
      return { ...prev, fallback_provider_ids: list };
    });
  };

  const handleSaveRouting = async () => {
    setSavingRouting(true);
    setRoutingFeedback(null);
    try {
      const cleanedFallbacks = routingDraft.fallback_provider_ids.filter(
        (id) => id !== routingDraft.chat_provider_id
      );
      const next = await updateRouting({
        chat_provider_id: routingDraft.chat_provider_id || null,
        vision_provider_id: routingDraft.vision_provider_id || null,
        fallback_provider_ids: cleanedFallbacks,
      });
      onSettingsChange(next);
      setRoutingFeedback({ kind: "ok", text: "角色路由配置已保存" });
    } catch (err) {
      setRoutingFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "保存路由配置失败",
      });
    } finally {
      setSavingRouting(false);
    }
  };

  const orderedFallbackList = [
    ...routingDraft.fallback_provider_ids
      .map((id) => fallbackCandidates.find((p) => p.id === id))
      .filter((p): p is ProviderPublic => Boolean(p)),
    ...fallbackCandidates.filter(
      (p) => !routingDraft.fallback_provider_ids.includes(p.id)
    ),
  ];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="CritiRead 设置"
      className="fixed inset-0 z-[60] flex items-center justify-center bg-[#1F1F1F]/22 p-4 backdrop-blur-xs"
    >
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-3xl bg-white shadow-[0_18px_56px_rgba(31,31,31,0.14)] ring-1 ring-black/[0.05]">
        {/* Header: Row 1 pinned title + close (×), Row 2 clean 3-tab bar */}
        <div className="shrink-0 border-b border-black/[0.05] px-6 py-4">
          <div className="flex items-start justify-between gap-4">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl bg-[#E8EEF6] text-[#1F1F1F]">
                <Settings2 className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-[#1F1F1F]">
                  CritiRead 设置
                </h2>
                <p className="mt-0.5 truncate text-xs text-[#5F6368]">
                  {activeTab === "models"
                    ? "API Key 仅保存在本机 backend/data/providers.json（0600 权限），永不回显明文。"
                    : activeTab === "ocr"
                      ? "配置 GLM-OCR / MinerU / 百度飞桨高精度解析引擎与自动回退，严守第 1–5 步物理防剧透。"
                      : `配置本地独立工作区或 Obsidian 仓库目录，一键保存并在${getFileManagerLabel()}中定位精读笔记。`}
                </p>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {updateInfo?.has_update && updateInfo.latest_version ? (
                <button
                  type="button"
                  onClick={() => onOpenUpdateModal?.()}
                  className="inline-flex items-center gap-1.5 rounded-full bg-[#E7F5EC] px-3 py-1 text-[11px] font-medium text-[#1E6E3E] transition-colors hover:bg-[#D8EFE1]"
                >
                  <ArrowUpCircle className="h-3.5 w-3.5" />
                  <span>新版本 v{updateInfo.latest_version} · 下载</span>
                </button>
              ) : (
                <div className="flex items-center gap-1.5">
                  <span className="rounded-full bg-[#F4F6F9] px-2.5 py-1 font-mono text-[11px] text-[#5F6368]">
                    v{updateInfo?.current_version ?? APP_VERSION}
                  </span>
                  {onCheckUpdate && (
                    <button
                      type="button"
                      disabled={checkingUpdate}
                      onClick={() => {
                        setManualCheckFeedback("checked");
                        onCheckUpdate(true);
                      }}
                      className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-2.5 py-1 text-[11px] font-medium text-[#5F6368] transition-colors hover:bg-[#E8EEF6] hover:text-[#1F1F1F] disabled:opacity-50"
                      title="检查 GitHub 最新版本"
                    >
                      <RefreshCw
                        className={`h-3 w-3 ${checkingUpdate ? "animate-spin" : ""}`}
                      />
                      <span>
                        {checkingUpdate
                          ? "检查中..."
                          : manualCheckFeedback &&
                              updateInfo?.checked &&
                              !updateInfo.has_update
                            ? "已是最新"
                            : "检查更新"}
                      </span>
                    </button>
                  )}
                </div>
              )}

              <button
                type="button"
                onClick={onClose}
                className="shrink-0 rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                aria-label="关闭设置"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="mt-3 flex items-center">
            <div
              role="tablist"
              aria-label="设置分区切换"
              className="inline-flex items-center rounded-full bg-[#EEF2F7] p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "models"}
                onClick={() => setActiveTab("models")}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 text-xs transition-all ${
                  activeTab === "models"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                <Cpu className="h-3.5 w-3.5" />
                模型大脑
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "ocr"}
                onClick={() => setActiveTab("ocr")}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 text-xs transition-all ${
                  activeTab === "ocr"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                <ScanText className="h-3.5 w-3.5" />
                文档解析 (OCR)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "storage"}
                onClick={() => setActiveTab("storage")}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 text-xs transition-all ${
                  activeTab === "storage"
                    ? "bg-white font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.06)]"
                    : "text-[#5F6368] hover:text-[#1F1F1F]"
                }`}
              >
                <FolderOutput className="h-3.5 w-3.5" />
                存储与导出
              </button>
            </div>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {activeTab === "storage" ? (
            <StorageSettingsTab
              exportSettings={exportSettings}
              onExportSettingsChange={onExportSettingsChange}
            />
          ) : activeTab === "ocr" ? (
            <OcrSettingsTab
              ocrSettings={ocrSettings}
              onOcrSettingsChange={onOcrSettingsChange}
            />
          ) : (
            <>
          {/* Section 1: Role Routing */}
          <section className="rounded-2xl bg-[#F4F6F9] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
              <div className="flex items-center gap-2">
                <Route className="h-4 w-4 text-[#5F6368]" />
                <div>
                  <h3 className="text-xs font-semibold text-[#1F1F1F]">
                    角色路由与自动回退链
                  </h3>
                  <p className="text-[11px] text-[#5F6368]">
                    主模型遇 429 / 5xx / 超时或网络异常时按备用顺位自动降级切换。
                  </p>
                </div>
              </div>

              <button
                type="button"
                disabled={savingRouting || providers.length === 0}
                onClick={() => void handleSaveRouting()}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-4 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {savingRouting && (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                )}
                保存路由
              </button>
            </div>

            <div className="mt-2 grid grid-cols-1 gap-3.5 md:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[#1F1F1F]">
                  主精读对话模型
                </label>
                <select
                  value={routingDraft.chat_provider_id ?? ""}
                  onChange={(e) => {
                    const nextId = e.target.value || null;
                    setRoutingFeedback(null);
                    setRoutingDraft((prev) => ({
                      ...prev,
                      chat_provider_id: nextId,
                      fallback_provider_ids: prev.fallback_provider_ids.filter(
                        (id) => id !== nextId
                      ),
                    }));
                  }}
                  className="mt-1.5 w-full rounded-xl bg-white px-3 py-2 text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                >
                  <option value="">未指定</option>
                  {enabledProviders.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.model} ({PROTOCOL_LABELS[p.protocol]})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="flex items-center justify-between text-xs font-medium text-[#1F1F1F]">
                  <span>多模态读图模型</span>
                  <span className="text-[11px] font-normal text-[#5F6368]">
                    用于第 5 步核查图表
                  </span>
                </label>
                <select
                  value={routingDraft.vision_provider_id ?? ""}
                  onChange={(e) => {
                    setRoutingFeedback(null);
                    setRoutingDraft((prev) => ({
                      ...prev,
                      vision_provider_id: e.target.value || null,
                    }));
                  }}
                  className="mt-1.5 w-full rounded-xl bg-white px-3 py-2 text-xs text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.04)] focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                >
                  <option value="">未指定（将回退至支持读图的主/备用模型）</option>
                  {visionProviders.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.model}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Fallback chain checkboxes + reorder */}
            <div className="mt-4">
              <div className="text-xs font-medium text-[#1F1F1F]">
                备用回退模型（勾选启用，上下按钮调整顺位）
              </div>
              {orderedFallbackList.length === 0 ? (
                <p className="mt-1.5 rounded-xl bg-white/75 px-3.5 py-2.5 text-xs text-[#5F6368]">
                  添加至少 2 个已启用模型后，可在此勾选并排序备用回退链。
                </p>
              ) : (
                <div className="mt-2 space-y-1.5">
                  {orderedFallbackList.map((p) => {
                    const checkedIdx =
                      routingDraft.fallback_provider_ids.indexOf(p.id);
                    const checked = checkedIdx !== -1;
                    return (
                      <div
                        key={p.id}
                        className={`flex items-center justify-between rounded-xl px-3.5 py-2 text-xs transition-colors ${
                          checked ? "bg-white shadow-[0_1px_2px_rgba(31,31,31,0.04)]" : "bg-white/60"
                        }`}
                      >
                        <label className="flex cursor-pointer items-center gap-2.5">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleFallback(p.id)}
                            className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
                          />
                          {checked && (
                            <span className="rounded-full bg-[#E8EEF6] px-2 py-0.5 font-mono text-[10px] font-medium text-[#1F1F1F]">
                              #{checkedIdx + 1}
                            </span>
                          )}
                          <span className="font-medium text-[#1F1F1F]">
                            {p.name}
                          </span>
                          <span className="font-mono text-[11px] text-[#5F6368]">
                            {p.model}
                          </span>
                          {p.supports_vision && (
                            <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 text-[10px] text-[#5F6368]">
                              读图
                            </span>
                          )}
                        </label>

                        {checked && (
                          <div className="flex items-center gap-0.5">
                            <button
                              type="button"
                              disabled={checkedIdx === 0}
                              onClick={() => moveFallback(p.id, -1)}
                              title="上移顺位"
                              className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.05] hover:text-[#1F1F1F] disabled:opacity-30"
                            >
                              <ArrowUp className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={
                                checkedIdx ===
                                routingDraft.fallback_provider_ids.length - 1
                              }
                              onClick={() => moveFallback(p.id, 1)}
                              title="下移顺位"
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

          {/* Section 2: Providers List + Add Button */}
          <section className="rounded-2xl bg-[#F4F6F9] p-5">
            <div className="flex items-center justify-between pb-3">
              <div>
                <h3 className="text-xs font-semibold text-[#1F1F1F]">
                  已配置供应商（{providers.length}）
                </h3>
                <p className="text-[11px] text-[#5F6368]">
                  支持 Gemini、Anthropic 与任意 OpenAI 兼容服务商；测试连接仅在手动点击时触发。
                </p>
              </div>
              <button
                type="button"
                onClick={openAddForm}
                className="inline-flex items-center gap-1.5 rounded-full bg-[#E8EEF6] px-3.5 py-1.5 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
              >
                <Plus className="h-3.5 w-3.5" />
                添加模型
              </button>
            </div>

            {listError && (
              <div className="mt-2 rounded-xl bg-[#FCECEE] px-3.5 py-2 text-xs text-[#A62936]">
                {listError}
              </div>
            )}

            {/* DeepSeek API Key Onboarding Guide Card */}
            <div className="mt-2.5 rounded-2xl bg-white/95 p-3.5 shadow-[0_1px_2px_rgba(31,31,31,0.04)]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setDeepseekGuideOpen((prev) => !prev)}
                  className="inline-flex items-center gap-1.5 text-left text-xs font-semibold text-[#1F1F1F] hover:text-[#333333]"
                >
                  <KeyRound className="h-3.5 w-3.5 text-[#5F6368]" />
                  <span>DeepSeek API Key 申请与快速配置引导（默认 deepseek-flash）</span>
                  {deepseekGuideOpen ? (
                    <ChevronUp className="h-3.5 w-3.5 text-[#80868B]" />
                  ) : (
                    <ChevronDown className="h-3.5 w-3.5 text-[#80868B]" />
                  )}
                </button>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={openDeepseekQuickAdd}
                    className="inline-flex items-center gap-1 rounded-full bg-[#E8EEF6] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] transition-colors hover:bg-[#DCE5F2]"
                  >
                    <Plus className="h-3 w-3" />
                    <span>一键预填 DeepSeek</span>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void openExternalUrl(
                        deepseekPreset.applyUrl ??
                          "https://platform.deepseek.com/api_keys"
                      )
                    }
                    className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-[11px] font-medium text-[#1F1F1F] transition-colors hover:bg-[#E8EEF6]"
                  >
                    <span>前往申请 API Key</span>
                    <ExternalLink className="h-3 w-3 text-[#5F6368]" />
                  </button>
                </div>
              </div>

              {deepseekGuideOpen && deepseekPreset.guideSteps && (
                <ol className="mt-2.5 list-decimal space-y-1 pl-4 text-[11px] leading-relaxed text-[#5F6368]">
                  {deepseekPreset.guideSteps.map((step, idx) => (
                    <li key={idx}>{step}</li>
                  ))}
                </ol>
              )}
            </div>

            {/* Add / Edit Form Panel */}
            {formOpen && (
              <form
                onSubmit={handleSaveForm}
                className="mt-3 space-y-4 rounded-2xl bg-white p-4 shadow-[0_2px_10px_rgba(31,31,31,0.05)]"
              >
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold text-[#1F1F1F]">
                    {editingProvider
                      ? `编辑供应商：${editingProvider.name}`
                      : "添加新模型供应商"}
                  </h4>
                  <button
                    type="button"
                    onClick={() => {
                      setFormOpen(false);
                      setEditingProvider(null);
                      setDraftTestResult(null);
                    }}
                    className="rounded-full p-1 text-[#5F6368] hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                {!editingProvider && (
                  <div>
                    <div className="text-[11px] font-medium text-[#5F6368]">
                      快捷预设一键填充（模型名与 Base URL 均可自由手动修改）
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {PROVIDER_PRESETS.map((preset) => {
                        const isSelected =
                          matchedFormPreset?.key === preset.key;
                        return (
                          <button
                            key={preset.key}
                            type="button"
                            onClick={() => applyPreset(preset)}
                            className={`rounded-full px-3 py-1 text-xs transition-colors ${
                              isSelected
                                ? "bg-[#E8EEF6] font-medium text-[#1F1F1F]"
                                : "bg-[#F4F6F9] text-[#1F1F1F] hover:bg-[#E8EEF6]"
                            }`}
                          >
                            {preset.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {matchedFormPreset?.guideSteps && (
                  <div className="rounded-xl bg-[#F4F6F9] px-3.5 py-2.5 text-[11px] leading-relaxed text-[#5F6368]">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-[#1F1F1F]">
                      <span>{matchedFormPreset.label} 申请指引</span>
                      {matchedFormPreset.applyUrl && (
                        <button
                          type="button"
                          onClick={() =>
                            void openExternalUrl(matchedFormPreset.applyUrl!)
                          }
                          className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#1F1F1F] shadow-[0_1px_2px_rgba(31,31,31,0.05)] hover:bg-[#E8EEF6]"
                        >
                          <span>{matchedFormPreset.applyLabel}</span>
                          <ExternalLink className="h-3 w-3 text-[#5F6368]" />
                        </button>
                      )}
                    </div>
                    <ol className="mt-1.5 list-decimal space-y-0.5 pl-4">
                      {matchedFormPreset.guideSteps.map((step, idx) => (
                        <li key={idx}>{step}</li>
                      ))}
                    </ol>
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
                      placeholder="例如 DeepSeek / Gemini Flash"
                      className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[#5F6368]">
                      协议类型
                    </label>
                    <select
                      value={form.protocol}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          protocol: e.target.value as ProtocolType,
                        }))
                      }
                      className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    >
                      <option value="gemini">Gemini 原生 (gemini)</option>
                      <option value="anthropic">
                        Anthropic 原生 (anthropic)
                      </option>
                      <option value="openai_compatible">
                        OpenAI 兼容 (openai_compatible)
                      </option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[#5F6368]">
                      Base URL
                    </label>
                    <input
                      type="text"
                      value={form.base_url}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          base_url: e.target.value,
                        }))
                      }
                      placeholder="https://api.openai.com/v1"
                      className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-[#5F6368]">
                      模型名（Model ID）
                    </label>
                    <input
                      type="text"
                      value={form.model}
                      onChange={(e) =>
                        setForm((prev) => ({ ...prev, model: e.target.value }))
                      }
                      placeholder="可手动填写任意模型 ID"
                      className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="block text-xs font-medium text-[#5F6368]">
                        API Key
                      </label>
                      {matchedFormPreset?.applyUrl && (
                        <button
                          type="button"
                          onClick={() =>
                            void openExternalUrl(matchedFormPreset.applyUrl!)
                          }
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5F6368] transition-colors hover:text-[#1F1F1F]"
                        >
                          <span>
                            {matchedFormPreset.applyLabel ?? "前往获取 API Key"}
                          </span>
                          <ExternalLink className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                    <input
                      type="password"
                      autoComplete="off"
                      value={form.api_key}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          api_key: e.target.value,
                        }))
                      }
                      placeholder={
                        editingProvider?.has_api_key
                          ? `已保存 ${editingProvider.api_key_preview}，留空保持不变`
                          : "输入 API Key（本地 Ollama 可留空）"
                      }
                      className="mt-1 w-full rounded-xl bg-[#F4F6F9] px-3 py-2 font-mono text-xs text-[#1F1F1F] focus:bg-white focus:ring-2 focus:ring-[#8FA8C8] focus:outline-none"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-5 text-xs text-[#1F1F1F]">
                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      checked={form.supports_vision}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          supports_vision: e.target.checked,
                        }))
                      }
                      className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
                    />
                    <span>支持多模态读图（可作为图表核查模型）</span>
                  </label>

                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      checked={form.enabled}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          enabled: e.target.checked,
                        }))
                      }
                      className="h-3.5 w-3.5 rounded accent-[#5F7B9E]"
                    />
                    <span>启用该模型</span>
                  </label>
                </div>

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
                    <div className="min-w-0">
                      {draftTestResult.ok ? (
                        <span>
                          已连通 · {draftTestResult.latency_ms ?? 0} ms · 回复：
                          <span className="font-mono">
                            {draftTestResult.reply}
                          </span>
                        </span>
                      ) : (
                        <span>
                          测试失败：{draftTestResult.error ?? "未知错误"}
                        </span>
                      )}
                    </div>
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
                    {editingProvider ? "保存修改" : "保存供应商"}
                  </button>
                </div>
              </form>
            )}

            {/* Existing Provider Cards */}
            <div className="mt-3 space-y-2.5">
              {providers.length === 0 ? (
                <div className="rounded-2xl bg-white/80 px-4 py-8 text-center text-xs text-[#5F6368]">
                  尚未配置任何大模型供应商，点击右上角「添加模型」即可从预设快速开始。
                </div>
              ) : (
                providers.map((provider) => {
                  const testRes = cardTestResults[provider.id];
                  const isChatPrimary =
                    serverRouting.chat_provider_id === provider.id;
                  const isVisionPrimary =
                    serverRouting.vision_provider_id === provider.id;

                  return (
                    <div
                      key={provider.id}
                      className="rounded-2xl bg-white p-4 shadow-[0_1px_2px_rgba(31,31,31,0.04)]"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-semibold text-[#1F1F1F]">
                              {provider.name}
                            </span>
                            <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 font-mono text-[10px] text-[#5F6368]">
                              {PROTOCOL_LABELS[provider.protocol]}
                            </span>
                            {provider.supports_vision && (
                              <span className="inline-flex items-center gap-0.5 rounded-full bg-[#F4F6F9] px-2 py-0.5 text-[10px] text-[#5F6368]">
                                <Eye className="h-2.5 w-2.5" />
                                读图
                              </span>
                            )}
                            {!provider.enabled && (
                              <span className="rounded-full bg-[#F4F6F9] px-2 py-0.5 text-[10px] text-[#80868B]">
                                已停用
                              </span>
                            )}
                            {isChatPrimary && (
                              <span className="rounded-full bg-[#E8EEF6] px-2 py-0.5 text-[10px] font-medium text-[#1F1F1F]">
                                主对话
                              </span>
                            )}
                            {isVisionPrimary && (
                              <span className="rounded-full bg-[#E8EEF6]/70 px-2 py-0.5 text-[10px] text-[#1F1F1F]">
                                读图主力
                              </span>
                            )}
                          </div>

                          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-[11px] text-[#5F6368]">
                            <span>model: {provider.model}</span>
                            <span className="max-w-xs truncate">
                              {provider.base_url}
                            </span>
                            <span>
                              Key:{" "}
                              {provider.has_api_key
                                ? provider.api_key_preview
                                : "未设置 Key"}
                            </span>
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            disabled={testingId === provider.id}
                            onClick={() => void handleTestCard(provider)}
                            className="inline-flex items-center gap-1 rounded-full bg-[#F4F6F9] px-3 py-1 text-xs font-medium text-[#1F1F1F] transition-colors hover:bg-[#E8EEF6] disabled:opacity-50"
                          >
                            {testingId === provider.id ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <PlugZap className="h-3 w-3 text-[#5F6368]" />
                            )}
                            测试连接
                          </button>

                          <button
                            type="button"
                            onClick={() => openEditForm(provider)}
                            title="编辑"
                            className="rounded-full p-1.5 text-[#5F6368] transition-colors hover:bg-black/[0.045] hover:text-[#1F1F1F]"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>

                          {confirmDeleteId === provider.id ? (
                            <div className="flex items-center gap-1.5 rounded-full bg-[#FCECEE] px-2.5 py-1 text-[11px]">
                              <button
                                type="button"
                                disabled={deletingId === provider.id}
                                onClick={() =>
                                  void handleDeleteCard(provider.id)
                                }
                                className="font-medium text-[#A62936] hover:underline"
                              >
                                {deletingId === provider.id
                                  ? "删除中..."
                                  : "确认删除"}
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
                              onClick={() => setConfirmDeleteId(provider.id)}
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
                              ? `已连通 · ${testRes.latency_ms ?? 0} ms · ${testRes.reply}`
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
            </>
          )}
        </div>
      </div>
    </div>
  );
}
