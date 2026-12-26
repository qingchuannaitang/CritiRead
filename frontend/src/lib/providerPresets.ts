import type { ProtocolType } from "@/types/provider";

export interface ProviderPreset {
  key: string;
  label: string;
  protocol: ProtocolType;
  base_url: string;
  model: string;
  supports_vision: boolean;
}

export const PROTOCOL_LABELS: Record<ProtocolType, string> = {
  gemini: "Gemini 原生",
  anthropic: "Anthropic 原生",
  openai_compatible: "OpenAI 兼容",
};

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    key: "gemini",
    label: "Gemini",
    protocol: "gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta",
    model: "gemini-2.5-flash",
    supports_vision: true,
  },
  {
    key: "claude",
    label: "Claude",
    protocol: "anthropic",
    base_url: "https://api.anthropic.com",
    model: "claude-sonnet-4-5",
    supports_vision: true,
  },
  {
    key: "openai",
    label: "OpenAI",
    protocol: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
    supports_vision: true,
  },
  {
    key: "deepseek",
    label: "DeepSeek",
    protocol: "openai_compatible",
    base_url: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    supports_vision: false,
  },
  {
    key: "kimi",
    label: "Kimi",
    protocol: "openai_compatible",
    base_url: "https://api.moonshot.cn/v1",
    model: "kimi-k2-0905-preview",
    supports_vision: false,
  },
  {
    key: "glm",
    label: "GLM",
    protocol: "openai_compatible",
    base_url: "https://open.bigmodel.cn/api/paas/v4",
    model: "glm-4.5",
    supports_vision: false,
  },
  {
    key: "minimax",
    label: "MiniMax",
    protocol: "openai_compatible",
    base_url: "https://api.minimaxi.com/v1",
    model: "MiniMax-M2",
    supports_vision: false,
  },
  {
    key: "custom_openai",
    label: "自定义 OpenAI 兼容",
    protocol: "openai_compatible",
    base_url: "http://localhost:11434/v1",
    model: "",
    supports_vision: false,
  },
];
