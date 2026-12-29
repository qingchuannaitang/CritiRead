import type { ProtocolType } from "@/types/provider";

export interface ProviderPreset {
  key: string;
  label: string;
  protocol: ProtocolType;
  base_url: string;
  model: string;
  supports_vision: boolean;
  applyUrl?: string;
  applyLabel?: string;
  guideSteps?: string[];
}

export const PROTOCOL_LABELS: Record<ProtocolType, string> = {
  gemini: "Gemini 原生",
  anthropic: "Anthropic 原生",
  openai_compatible: "OpenAI 兼容",
};

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    key: "deepseek",
    label: "DeepSeek",
    protocol: "openai_compatible",
    base_url: "https://api.deepseek.com/v1",
    model: "deepseek-flash",
    supports_vision: false,
    applyUrl: "https://platform.deepseek.com/api_keys",
    applyLabel: "前往 DeepSeek 开放平台申请 API Key",
    guideSteps: [
      "打开 DeepSeek 开放平台 API Keys 页面（platform.deepseek.com/api_keys）并注册或登录账号；",
      "点击「创建 API key」，复制生成的 sk-... 密钥（离开页面后不可再次完整查看，请妥善保存）；",
      "点击「DeepSeek」预设（系统自动填入推荐模型 deepseek-flash 与官方 Base URL），粘贴密钥后点「测试连接」并保存。",
    ],
  },
  {
    key: "gemini",
    label: "Gemini",
    protocol: "gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta",
    model: "gemini-2.5-flash",
    supports_vision: true,
    applyUrl: "https://aistudio.google.com/apikey",
    applyLabel: "前往 Google AI Studio 获取 API Key",
  },
  {
    key: "claude",
    label: "Claude",
    protocol: "anthropic",
    base_url: "https://api.anthropic.com",
    model: "claude-sonnet-4-5",
    supports_vision: true,
    applyUrl: "https://console.anthropic.com/settings/keys",
    applyLabel: "前往 Anthropic Console 获取 API Key",
  },
  {
    key: "openai",
    label: "OpenAI",
    protocol: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
    supports_vision: true,
    applyUrl: "https://platform.openai.com/api-keys",
    applyLabel: "前往 OpenAI Platform 获取 API Key",
  },
  {
    key: "kimi",
    label: "Kimi",
    protocol: "openai_compatible",
    base_url: "https://api.moonshot.cn/v1",
    model: "kimi-k2-0905-preview",
    supports_vision: false,
    applyUrl: "https://platform.moonshot.cn/console/api-keys",
    applyLabel: "前往 Moonshot 开放平台获取 API Key",
  },
  {
    key: "glm",
    label: "GLM",
    protocol: "openai_compatible",
    base_url: "https://open.bigmodel.cn/api/paas/v4",
    model: "glm-4.5",
    supports_vision: false,
    applyUrl: "https://open.bigmodel.cn/usercenter/apikeys",
    applyLabel: "前往智谱开放平台获取 API Key",
  },
  {
    key: "minimax",
    label: "MiniMax",
    protocol: "openai_compatible",
    base_url: "https://api.minimaxi.com/v1",
    model: "MiniMax-M2",
    supports_vision: false,
    applyUrl:
      "https://platform.minimaxi.com/user-center/basic-information/interface-key",
    applyLabel: "前往 MiniMax 开放平台获取 API Key",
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
