import type { OcrAuthScheme, OcrProviderType } from "@/types/ocr";

export interface OcrPreset {
  key: OcrProviderType;
  label: string;
  provider_type: OcrProviderType;
  api_url: string;
  model: string;
  auth_scheme: OcrAuthScheme;
  urlPlaceholder: string;
  keyLabel: string;
  tip: string;
}

export const OCR_PROVIDER_LABELS: Record<OcrProviderType, string> = {
  glm_ocr: "GLM-OCR (智谱)",
  mineru: "MinerU 云端 v4",
  paddle_ocr: "百度飞桨 PaddleOCR",
};

export const OCR_AUTH_LABELS: Record<OcrAuthScheme, string> = {
  Bearer: "Bearer Token",
  token: "token 前缀（飞桨默认）",
  none: "无鉴权（本地自托管）",
};

export const OCR_PRESETS: OcrPreset[] = [
  {
    key: "glm_ocr",
    label: "GLM-OCR (智谱)",
    provider_type: "glm_ocr",
    api_url: "https://open.bigmodel.cn/api/paas/v4/layout_parsing",
    model: "glm-ocr",
    auth_scheme: "Bearer",
    urlPlaceholder: "https://open.bigmodel.cn/api/paas/v4/layout_parsing",
    keyLabel: "智谱 BigModel API Key",
    tip: "原生对接智谱 layout_parsing；超过 20 页的长论文自动按 ≤20 页切片并按页序无损拼接。",
  },
  {
    key: "mineru",
    label: "MinerU 云端 v4",
    provider_type: "mineru",
    api_url: "https://mineru.net/api/v4",
    model: "",
    auth_scheme: "Bearer",
    urlPlaceholder: "https://mineru.net/api/v4",
    keyLabel: "MinerU API Token",
    tip: "自动执行预签名上传、轮询解析、解压还原逐页公式/表格，并提取清晰裁剪配图。",
  },
  {
    key: "paddle_ocr",
    label: "百度飞桨 PaddleOCR",
    provider_type: "paddle_ocr",
    api_url: "https://<你的实例>.aistudio-app.com/layout-parsing",
    model: "",
    auth_scheme: "token",
    urlPlaceholder: "https://<instance>.aistudio-app.com/layout-parsing 或 http://localhost:8080/layout-parsing",
    keyLabel: "AI Studio Access Token",
    tip: "请替换为飞桨 AI Studio 部署页的专属 /layout-parsing 地址并填入 Access Token；本地 PaddleX 可填 http://localhost:8080/layout-parsing 并将鉴权切为「无鉴权」。",
  },
];
