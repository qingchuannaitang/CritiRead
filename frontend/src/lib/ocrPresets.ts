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
  applyUrl: string;
  applyLabel: string;
  guideSteps: string[];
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
    key: "mineru",
    label: "MinerU 云端 v4",
    provider_type: "mineru",
    api_url: "https://mineru.net/api/v4",
    model: "",
    auth_scheme: "Bearer",
    urlPlaceholder: "https://mineru.net/api/v4",
    keyLabel: "MinerU API Token",
    tip: "自动执行预签名上传、轮询解析、解压还原逐页公式/表格，并提取清晰裁剪配图。",
    applyUrl: "https://mineru.net/apiManage",
    applyLabel: "前往 MinerU 官网申请 API Token",
    guideSteps: [
      "打开 MinerU 官方 API 管理页（mineru.net/apiManage）并注册或登录账号；",
      "点击「创建 API Token / 新建密钥」，复制生成的专属 Token（官方账号通常自带每日免费解析额度）；",
      "保持默认接口地址 https://mineru.net/api/v4 与 Bearer 鉴权，粘贴 Token 后点击「测试连接」并保存。",
    ],
  },
  {
    key: "paddle_ocr",
    label: "百度飞桨 PaddleOCR",
    provider_type: "paddle_ocr",
    api_url: "https://<你的实例>.aistudio-app.com/layout-parsing",
    model: "",
    auth_scheme: "token",
    urlPlaceholder:
      "https://<instance>.aistudio-app.com/layout-parsing 或 http://localhost:8080/layout-parsing",
    keyLabel: "AI Studio Access Token",
    tip: "请替换为飞桨 AI Studio 部署页的专属 /layout-parsing 地址并填入 Access Token；本地 PaddleX 可填 http://localhost:8080/layout-parsing 并将鉴权切为「无鉴权」。",
    applyUrl: "https://aistudio.baidu.com/paddleocr/task",
    applyLabel: "前往百度飞桨星河社区获取地址与 Token",
    guideSteps: [
      "打开百度飞桨 AI Studio 文档解析页（aistudio.baidu.com/paddleocr/task）并登录百度账号；",
      "在页面「API 调用」或服务详情中同时复制你的专属 API_URL（形如 https://<实例>.aistudio-app.com/layout-parsing）与个人 Access Token（也可在个人中心 → 访问令牌查看，含每日免费额度）；",
      "将专属 /layout-parsing 地址与 Access Token 分别粘贴至下方（保持默认 token 前缀鉴权），点击「测试连接」并保存。",
    ],
  },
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
    applyUrl: "https://open.bigmodel.cn/usercenter/apikeys",
    applyLabel: "前往智谱开放平台获取 API Key",
    guideSteps: [
      "打开智谱 BigModel 开放平台 API Keys 页面（open.bigmodel.cn/usercenter/apikeys）并登录；",
      "创建或复制已有 API Key，保持默认地址与 glm-ocr 模型名，粘贴后点击「测试连接」并保存。",
    ],
  },
];
