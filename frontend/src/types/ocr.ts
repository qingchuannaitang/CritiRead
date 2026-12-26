export type OcrProviderType = "glm_ocr" | "mineru" | "paddle_ocr";
export type OcrAuthScheme = "Bearer" | "token" | "none";
export type OcrParseStrategy = "pymupdf_default" | "auto_ocr";

export interface OcrEnginePublic {
  id: string;
  name: string;
  provider_type: OcrProviderType;
  api_url: string;
  model: string;
  auth_scheme: OcrAuthScheme;
  enabled: boolean;
  extra_options: Record<string, unknown>;
  has_api_key: boolean;
  api_key_preview: string | null;
  created_at: string;
  updated_at: string;
}

export interface OcrEngineCreatePayload {
  name: string;
  provider_type: OcrProviderType;
  api_url: string;
  api_key: string;
  model?: string;
  auth_scheme: OcrAuthScheme;
  enabled?: boolean;
  extra_options?: Record<string, unknown>;
}

export interface OcrEngineUpdatePayload {
  name?: string;
  provider_type?: OcrProviderType;
  api_url?: string;
  api_key?: string;
  clear_api_key?: boolean;
  model?: string;
  auth_scheme?: OcrAuthScheme;
  enabled?: boolean;
  extra_options?: Record<string, unknown>;
}

export interface OcrRoutingConfig {
  parse_strategy: OcrParseStrategy;
  primary_engine_id: string | null;
  fallback_engine_ids: string[];
  fallback_to_pymupdf: boolean;
}

export interface OcrSettingsResponse {
  engines: OcrEnginePublic[];
  routing: OcrRoutingConfig;
}

export interface OcrEngineTestDraft {
  name?: string;
  provider_type: OcrProviderType;
  api_url: string;
  api_key?: string;
  model?: string;
  auth_scheme: OcrAuthScheme;
  enabled?: boolean;
  extra_options?: Record<string, unknown>;
}

export interface OcrEngineTestRequest {
  engine_id?: string;
  engine?: OcrEngineTestDraft;
}

export interface OcrEngineTestResult {
  ok: boolean;
  latency_ms: number | null;
  engine_id: string | null;
  provider_type: OcrProviderType | null;
  detail: string;
  error: string | null;
  status_code: number | null;
}
