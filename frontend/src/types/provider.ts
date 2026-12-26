export type ProtocolType = "gemini" | "anthropic" | "openai_compatible";

export interface ProviderPublic {
  id: string;
  name: string;
  protocol: ProtocolType;
  base_url: string;
  model: string;
  supports_vision: boolean;
  enabled: boolean;
  has_api_key: boolean;
  api_key_preview: string | null;
  created_at: string;
  updated_at: string;
}

export interface RoutingConfig {
  chat_provider_id: string | null;
  vision_provider_id: string | null;
  fallback_provider_ids: string[];
}

export interface SettingsResponse {
  providers: ProviderPublic[];
  routing: RoutingConfig;
}

export interface ProviderCreatePayload {
  name: string;
  protocol: ProtocolType;
  base_url: string;
  api_key: string;
  model: string;
  supports_vision: boolean;
  enabled: boolean;
}

export interface ProviderUpdatePayload {
  name?: string;
  protocol?: ProtocolType;
  base_url?: string;
  api_key?: string;
  clear_api_key?: boolean;
  model?: string;
  supports_vision?: boolean;
  enabled?: boolean;
}

export interface ProviderTestDraft {
  name?: string;
  protocol: ProtocolType;
  base_url: string;
  api_key?: string;
  model: string;
  supports_vision?: boolean;
  enabled?: boolean;
}

export interface ProviderTestRequest {
  provider_id?: string | null;
  provider?: ProviderTestDraft | null;
}

export interface ProviderTestResult {
  ok: boolean;
  latency_ms: number | null;
  provider_id: string | null;
  model: string;
  reply: string;
  error: string | null;
  status_code: number | null;
}
