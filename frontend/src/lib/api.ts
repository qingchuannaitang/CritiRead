import type {
  ExportMarkdownResponse,
  ExportSaveResponse,
  ExportSettingsResponse,
  ExportSettingsUpdatePayload,
  ExportStyle,
  OpenFolderResponse,
  PickFolderResponse,
} from "@/types/export";
import type {
  OcrEngineCreatePayload,
  OcrEngineTestRequest,
  OcrEngineTestResult,
  OcrEngineUpdatePayload,
  OcrRoutingConfig,
  OcrSettingsResponse,
} from "@/types/ocr";
import type {
  PaperDetail,
  PaperSectionsPatchRequest,
  PaperSummary,
} from "@/types/paper";
import type {
  ProviderCreatePayload,
  ProviderTestRequest,
  ProviderTestResult,
  ProviderUpdatePayload,
  RoutingConfig,
  SettingsResponse,
} from "@/types/provider";
import type {
  ReadingSession,
  SessionPatchPayload,
  SessionStreamEvent,
} from "@/types/session";
import type { UpdateCheckResponse } from "@/types/system";

const DEFAULT_WEB_API_BASE = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

let _activeApiBaseUrl: string = DEFAULT_WEB_API_BASE;
let _tauriBaseResolved = false;

export interface TauriBackendInfo {
  base_url: string;
  ready: boolean;
  mode: string;
  data_dir: string;
  status_message?: string | null;
  error: string | null;
}

export function isTauriDesktop(): boolean {
  return (
    typeof window !== "undefined" &&
    Boolean(
      (window as unknown as { __TAURI_INTERNALS__?: unknown })
        .__TAURI_INTERNALS__
    )
  );
}

export type ClientPlatform = "macos" | "windows" | "linux";

export function detectClientPlatform(): ClientPlatform {
  if (typeof navigator === "undefined") {
    return "macos";
  }
  const uaDataPlatform = (
    navigator as unknown as { userAgentData?: { platform?: string } }
  ).userAgentData?.platform;
  const raw = `${uaDataPlatform || ""} ${navigator.platform || ""} ${navigator.userAgent || ""}`.toLowerCase();
  if (raw.includes("win")) {
    return "windows";
  }
  if (raw.includes("mac")) {
    return "macos";
  }
  return "linux";
}

export function isTauriMacOS(): boolean {
  return isTauriDesktop() && detectClientPlatform() === "macos";
}

export function getFileManagerLabel(): string {
  const plat = detectClientPlatform();
  if (plat === "windows") {
    return "资源管理器";
  }
  if (plat === "macos") {
    return "访达";
  }
  return "文件管理器";
}

export function getApiBaseUrl(): string {
  return _activeApiBaseUrl;
}

export async function fetchTauriBackendInfo(): Promise<TauriBackendInfo | null> {
  if (!isTauriDesktop()) {
    return null;
  }
  try {
    const { invoke } = await import("@tauri-apps/api/core");
    const info = await invoke<TauriBackendInfo>("get_backend_info");
    if (info?.base_url) {
      _activeApiBaseUrl = info.base_url.replace(/\/$/, "");
      _tauriBaseResolved = true;
    }
    return info;
  } catch {
    return null;
  }
}

export async function resolveApiBaseUrl(): Promise<string> {
  if (!isTauriDesktop()) {
    return _activeApiBaseUrl;
  }
  if (_tauriBaseResolved && _activeApiBaseUrl) {
    return _activeApiBaseUrl;
  }
  await fetchTauriBackendInfo();
  return _activeApiBaseUrl;
}

export interface HealthResponse {
  status: string;
  service: string;
}

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`.trim();
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/health`, {
    method: "GET",
    cache: "no-store",
    signal,
  });
  return parseJsonOrThrow<HealthResponse>(response);
}

export async function fetchPapers(): Promise<PaperSummary[]> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/papers`, {
    method: "GET",
    cache: "no-store",
  });
  return parseJsonOrThrow<PaperSummary[]>(response);
}

export async function uploadPaperPdf(
  file: File,
  includeDiscussion: boolean
): Promise<PaperDetail> {
  const baseUrl = await resolveApiBaseUrl();
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(
    `${baseUrl}/api/papers/upload?include_discussion=${includeDiscussion}`,
    {
      method: "POST",
      body: formData,
    }
  );
  return parseJsonOrThrow<PaperDetail>(response);
}

export async function fetchPaperDetail(
  paperId: string,
  includeDiscussion: boolean
): Promise<PaperDetail> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}?include_discussion=${includeDiscussion}`,
    {
      method: "GET",
      cache: "no-store",
    }
  );
  return parseJsonOrThrow<PaperDetail>(response);
}

export async function patchPaperSections(
  paperId: string,
  payload: PaperSectionsPatchRequest,
  includeDiscussion: boolean
): Promise<PaperDetail> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/sections?include_discussion=${includeDiscussion}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<PaperDetail>(response);
}

export function getPaperPdfUrl(paperId: string): string {
  return `${getApiBaseUrl()}/api/papers/${encodeURIComponent(paperId)}/file`;
}

export function getPaperPageImageUrl(paperId: string, pageNum: number): string {
  return `${getApiBaseUrl()}/api/papers/${encodeURIComponent(paperId)}/page/${pageNum}/image`;
}

// ---------------------------------------------------------------------------
// Milestone 3: BYOK Multi-Model Provider Settings & Routing APIs
// ---------------------------------------------------------------------------

export async function fetchProviderSettings(): Promise<SettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/providers`, {
    method: "GET",
    cache: "no-store",
  });
  return parseJsonOrThrow<SettingsResponse>(response);
}

export async function createProvider(
  payload: ProviderCreatePayload
): Promise<SettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/providers`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SettingsResponse>(response);
}

export async function updateProvider(
  providerId: string,
  payload: ProviderUpdatePayload
): Promise<SettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/settings/providers/${encodeURIComponent(providerId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<SettingsResponse>(response);
}

export async function deleteProvider(
  providerId: string
): Promise<SettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/settings/providers/${encodeURIComponent(providerId)}`,
    {
      method: "DELETE",
    }
  );
  return parseJsonOrThrow<SettingsResponse>(response);
}

export async function updateRouting(
  payload: RoutingConfig
): Promise<SettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/routing`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SettingsResponse>(response);
}

export async function testProviderConnection(
  payload: ProviderTestRequest
): Promise<ProviderTestResult> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/providers/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProviderTestResult>(response);
}

// ---------------------------------------------------------------------------
// Milestone 4: 7-Step Reading Session & SSE Streaming APIs
// ---------------------------------------------------------------------------

export async function fetchPaperSession(
  paperId: string
): Promise<ReadingSession> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/session`,
    { method: "GET", cache: "no-store" }
  );
  return parseJsonOrThrow<ReadingSession>(response);
}

export async function patchPaperSession(
  paperId: string,
  payload: SessionPatchPayload
): Promise<ReadingSession> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/session`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<ReadingSession>(response);
}

export async function resetPaperSession(
  paperId: string
): Promise<ReadingSession> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/session/reset`,
    { method: "POST" }
  );
  return parseJsonOrThrow<ReadingSession>(response);
}

async function consumeSsePost(
  url: string,
  body: Record<string, unknown>,
  onEvent: (event: SessionStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`.trim();
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (errJson?.detail) detail = errJson.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  if (!response.body) {
    throw new Error("后端流式响应体为空");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line.startsWith("data:")) continue;
      const jsonStr = line.slice(5).trim();
      if (!jsonStr) continue;
      try {
        const parsed = JSON.parse(jsonStr) as SessionStreamEvent;
        onEvent(parsed);
      } catch {
        // Ignore malformed SSE comment/fragment
      }
    }
  }

  const trailing = buffer.trim();
  if (trailing.startsWith("data:")) {
    const jsonStr = trailing.slice(5).trim();
    if (jsonStr) {
      try {
        onEvent(JSON.parse(jsonStr) as SessionStreamEvent);
      } catch {
        // ignore
      }
    }
  }
}

export async function streamSessionStart(
  paperId: string,
  options: { directStage?: 1 | 2 },
  onEvent: (event: SessionStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const baseUrl = await resolveApiBaseUrl();
  const body: Record<string, unknown> = {};
  if (options.directStage !== undefined) {
    body.direct_stage = options.directStage;
  }
  await consumeSsePost(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/session/start`,
    body,
    onEvent,
    signal
  );
}

export async function streamSessionChat(
  paperId: string,
  payload: { message: string; attached_figure_pages?: number[] },
  onEvent: (event: SessionStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const baseUrl = await resolveApiBaseUrl();
  await consumeSsePost(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/session/chat`,
    {
      message: payload.message,
      attached_figure_pages: payload.attached_figure_pages ?? [],
    },
    onEvent,
    signal
  );
}

// ---------------------------------------------------------------------------
// Milestone 5 / 5.5: Paper Deletion, Dual-Mode Storage & Structured Markdown Export
// ---------------------------------------------------------------------------

export async function deletePaper(
  paperId: string
): Promise<{ ok: boolean; deleted_paper_id: string }> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}`,
    { method: "DELETE" }
  );
  return parseJsonOrThrow<{ ok: boolean; deleted_paper_id: string }>(response);
}

export async function fetchExportSettings(): Promise<ExportSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/export`, {
    method: "GET",
    cache: "no-store",
  });
  return parseJsonOrThrow<ExportSettingsResponse>(response);
}

export async function updateExportSettings(
  payload: ExportSettingsUpdatePayload
): Promise<ExportSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/export`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ExportSettingsResponse>(response);
}

export async function pickExportFolder(
  prompt?: string
): Promise<PickFolderResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/export/pick-folder`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(prompt ? { prompt } : {}),
  });
  return parseJsonOrThrow<PickFolderResponse>(response);
}

export async function openExportFolder(
  path?: string
): Promise<OpenFolderResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/export/open-folder`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(path ? { path } : {}),
  });
  return parseJsonOrThrow<OpenFolderResponse>(response);
}

export async function generatePaperMarkdown(
  paperId: string,
  style: ExportStyle
): Promise<ExportMarkdownResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/export-markdown`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ style }),
    }
  );
  return parseJsonOrThrow<ExportMarkdownResponse>(response);
}

export async function savePaperMarkdownToLocal(
  paperId: string,
  payload: { markdown: string; export_dir?: string; filename?: string }
): Promise<ExportSaveResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/export-markdown/save`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<ExportSaveResponse>(response);
}

// ---------------------------------------------------------------------------
// Milestone 6: Pluggable High-Precision OCR Settings & Paper Reparse APIs
// ---------------------------------------------------------------------------

export async function fetchOcrSettings(): Promise<OcrSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/ocr`, {
    method: "GET",
    cache: "no-store",
  });
  return parseJsonOrThrow<OcrSettingsResponse>(response);
}

export async function createOcrEngine(
  payload: OcrEngineCreatePayload
): Promise<OcrSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/ocr/engines`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<OcrSettingsResponse>(response);
}

export async function updateOcrEngine(
  engineId: string,
  payload: OcrEngineUpdatePayload
): Promise<OcrSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/settings/ocr/engines/${encodeURIComponent(engineId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<OcrSettingsResponse>(response);
}

export async function deleteOcrEngine(
  engineId: string
): Promise<OcrSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/settings/ocr/engines/${encodeURIComponent(engineId)}`,
    { method: "DELETE" }
  );
  return parseJsonOrThrow<OcrSettingsResponse>(response);
}

export async function updateOcrRouting(
  payload: OcrRoutingConfig
): Promise<OcrSettingsResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/settings/ocr/routing`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<OcrSettingsResponse>(response);
}

export async function testOcrEngineConnection(
  payload: OcrEngineTestRequest
): Promise<OcrEngineTestResult> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/settings/ocr/engines/test`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<OcrEngineTestResult>(response);
}

export async function reparsePaper(
  paperId: string,
  engineId: string | null,
  includeDiscussion: boolean
): Promise<PaperDetail> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/papers/${encodeURIComponent(paperId)}/reparse?include_discussion=${includeDiscussion}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(engineId ? { engine_id: engineId } : {}),
    }
  );
  return parseJsonOrThrow<PaperDetail>(response);
}

export async function fetchUpdateCheck(
  force = false
): Promise<UpdateCheckResponse> {
  const baseUrl = await resolveApiBaseUrl();
  const response = await fetch(
    `${baseUrl}/api/system/update-check?force=${force ? "true" : "false"}`,
    {
      method: "GET",
      cache: "no-store",
    }
  );
  return parseJsonOrThrow<UpdateCheckResponse>(response);
}

export async function openExternalUrl(url: string): Promise<void> {
  const trimmed = url.trim();
  if (!trimmed) return;
  if (isTauriDesktop()) {
    try {
      const baseUrl = await resolveApiBaseUrl();
      const response = await fetch(`${baseUrl}/api/system/open-url`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: trimmed }),
      });
      if (response.ok) {
        return;
      }
    } catch {
      // Fall back to window.open below
    }
  }
  if (typeof window !== "undefined") {
    window.open(trimmed, "_blank", "noopener,noreferrer");
  }
}
