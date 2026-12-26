# CritiRead 产品需求文档（PRD）

## 1. 产品定位与核心设计原则

**CritiRead** 是一款本地优先（Local-First）的科研文献批判性精读软件。针对传统「AI 一键总结」容易导致读者跳过证据审视、直接被作者结论牵引的问题，CritiRead 将**「Nature 七步批判性精读法（3 阶段 / 7 步骤）」**转化为可控的精读工作流，并以**自带多家大模型 API Key（BYOK）**作为底层推理大脑。

### 核心设计原则
- **强制先证据、后结论（后端物理防剧透）**：第 1–5 步由后端物理剥离 `Discussion`（含 `Conclusion`），避免前端隐藏泄露或 AI 提前剧透。
- **苏格拉底式精读教练**：在当前步骤允许的证据边界内通过追问与证据定位辅助独立批判，绝不替读者抢答。
- **本地优先与 BYOK 零隐式计费**：数据全存本地 `backend/data/`；上传、解析与空闲期零隐式外部调用，仅显式测通或对话时请求外部 API。
- **视觉规范（浅色极简风）**：日光白与极浅冷灰分层、温润深炭灰文字与柔和 tonal 胶囊；**禁止深蓝或紫色渐变**。

---

## 2. Nature 三阶段 / 七步骤批判性精读模型

| 阶段 | 步骤 | 核心任务 | Discussion 可见性 |
| --- | --- | --- | --- |
| **阶段一：定位与立论** | **Step 1 总览概貌** | 扫描摘要与图表，将宽泛设计校准为证据层级清晰的混合设计组合 | 物理剔除（锁定） |
| | **Step 2 核心研究问题** | 强制聚焦引言末段，一句话提炼可检验研究问题（区分 Topic） | 物理剔除（锁定） |
| | **Step 3 知识空白** | 拆解已知/缺失/重要性，记录引言空白与实验范围落差（写入 `thread_notes`） | 物理剔除（锁定） |
| **阶段二：方法与数据** | **Step 4 评估方法学** | 两轮制：R1 核查 5 项硬核清单（有/无+原文位置）；R2 强制单点排序最大缺陷 | 物理剔除（锁定） |
| | **Step 5 独立结论** | 硬闸门防剧透：跳过 Discussion，结合 Results 与勾选图表页（多模态读图）下独立结论 | 物理剔除（锁定） |
| **阶段三：对照与反证** | **Step 6 对照作者结论** | 解锁 Discussion；引用原文对比 Step 5 结论、标题/摘要 vs 讨论落差，双向评估夸大与克制 | 正式解锁 |
| | **Step 7 替代解释与终局裁决** | 两轮制：R1 唱反调核查资助/混杂/局限；R2 能力复盘+三栏全景底稿+一句话最终裁决 | 完整开放 |

---

## 3. 系统整体架构与物理防剧透数据流

技术栈采用前后端分离 Monorepo：前端为 **Next.js (App Router, TypeScript) + Tailwind CSS + lucide-react**（默认 `http://localhost:3000`），后端为 **Python FastAPI + Uvicorn + PyMuPDF (`fitz`) + httpx + Pydantic**（默认 `http://localhost:8000`）。

```mermaid
flowchart LR
    U["用户浏览器 (Next.js :3000)"] -->|"1. 上传 PDF / 读取步骤载荷"| API["FastAPI 后端 (:8000)"]
    API -->|"2. SHA-256 键控解析与分区"| FITZ["PyMuPDF 解析与物理涂抹引擎"]
    FITZ -->|"原文+完整结构(仅后端私有)"| STORE[("backend/data/ 本地存储")]
    FITZ -->|"生成 redacted_step1_5.pdf"| STORE
    API -->|"3. 状态门控 Gate (step <= 5)"| FILTER["物理防剧透裁剪器"]
    FILTER -->|"剔除 Discussion JSON & 涂抹版 PDF"| U
    FILTER -->|"仅注入 Abstract~Results 切片"| PROMPT["精读教练 Prompt 组装器"]
    PROMPT -->|"BYOK httpx 异步路由"| LLM["用户自带大模型 API"]
    API -->|"4. Step 5 冻结提交 -> step >= 6"| UNLOCK["解锁完整全文 & Discussion 对撞"]
    UNLOCK --> U
```

### 第 1–5 步后端物理剔除 Discussion 的防剧透原则（核心红线）
1. **拒绝前端假隐藏**：严禁在 `current_step <= 5` 时将 Discussion 正文下发给浏览器或大模型，防止检索泄露或 AI 间接剧透。
2. **入库与防剧透隔离**：上传 PDF 计算 `SHA-256` 并将解析结果存本地 SQLite；`include_discussion=false` 时后端物理清空 `discussion_conclusion` 及对应讨论页文本，OCR 重跑后依然严格守恒 0 字节泄露。
3. **门控解锁（Step 5 → Step 6）**：推进至 Step 6 后前后端同步解锁 Discussion，对照第 5 步独立结论开展批判性对撞。

---

## 4. 里程碑演进总览

| 里程碑 | 名称 | 核心交付物 | 验收标准 |
| --- | --- | --- | --- |
| **M1** | 骨架联通 | `.gitignore`、`README.md`、`PRD.md`、`/api/health` + CORS、浅色欢迎壳 | 前后端独立启动，健康检查与 CORS 通过 |
| **M2** | PDF 解析与防剧透双栏 | PyMuPDF 章节切分、`?include_discussion=false` 物理剥离、双栏阅读器 | Step 1–5 物理不含 Discussion；Step 6 解锁 |
| **M3 / M3.5** | 多模型 BYOK 与视觉重塑 | `providers.json`（`0600`）、3 协议多模态/SSE/回退、中文 PDF 修复与浅色 UI | 明文 Key 不回显；空闲零计费调用 |
| **M4** | 7 步状态机与精读引擎 | 7 步状态机、代码级防剧透、Step 5 读图、连续滚动阅读器与交互台 | Step 1–5 0 字节发 Discussion；Step 6 对撞 |
| **M5 / M5.5** | SQLite、导出与访达联动 | `critiread.db`、结构化 Markdown 导出、独立/Obsidian 双模式与访达定位 | 导出结构完整、防覆盖落盘、越界 403 |
| **M6** | 高精度 OCR 解析层 | GLM-OCR / MinerU v4 / PaddleOCR 适配器、回退链、扫描件提醒与无损重跑 | 重跑保留校准页码且严守 0 字节防剧透 |
| **M7** | Tauri v2 桌面外壳 | `sidecar_entry.py`、PyInstaller 打包、静态前端导出、Rust 外壳 `.app`/`.dmg` | 动态空闲端口、零僵尸退出、保留 `./start.sh` |

---

## 5. 前后端接口约定（REST API 规划）

统一基础路径 `/api`，JSON 编码 UTF-8，错误响应统一结构 `{"detail": "..."}`。

### M1（本轮已实现）
- `GET /api/health`
  - 响应 `200 OK`：`{"status": "ok", "service": "critiread-backend"}`
  - CORS：允许 `http://localhost:3000`（及 `http://127.0.0.1:3000`）跨域访问。

### M2（PDF 解析与防剧透双栏 — 已实现）
- `POST /api/papers/upload`：Multipart 上传 PDF，计算 `sha256`、使用 `pymupdf` 提取标题/总页数/逐页文本、识别 7 大区块（`metadata` 含资助/利益声明、`abstract`、`introduction` 含末段页码、`methods`、`results`、`discussion_conclusion`、`references`）与 `figure_pages`。
- `GET /api/papers` / `GET /api/papers/{paper_id}?include_discussion=true|false`：查询本地文献列表与单篇结构化解析结果；当 `include_discussion=false` 时后端物理抹除 `discussion_conclusion` 及对应讨论页正文。
- `PATCH /api/papers/{paper_id}/sections`：支持用户手动校准各章节起止页码（重点含 `discussion_conclusion` 防剧透起始页）并重算持久化。
- `GET /api/papers/{paper_id}/file`：返回原始 PDF 文件流供前端 `pdfjs-dist`（本地 `public/pdf.worker.min.mjs`）渲染。
- `GET /api/papers/{paper_id}/page/{page_num}/image`：按 2x（144 DPI）实时渲染指定页为 PNG 并以内容哈希键控本地缓存，供图表页抽屉预览及后续多模态读图使用。

### M3（多模型 BYOK 路由 — 已实现）
- 持久化至 `backend/data/providers.json`（`0600` 权限）；`llm_router.py` 基于 `httpx.AsyncClient` 原生适配 `gemini`、`anthropic`、`openai_compatible`（含多模态读图、SSE 与 `<think>` 过滤），遇 `429`/`5xx`/超时自动按回退链降级。
- `GET / POST / PUT / DELETE /api/settings/providers`：脱敏管理供应商（绝不回显明文 Key；留空编辑保留原密钥）。
- `PUT /api/settings/routing` & `POST /api/settings/providers/test`：配置主对话/读图/回退路由，支持已存 ID 或临时表单显式 ping 测通。

### M4（7 步状态机与双模式精读引擎 — 已实现）
- 持久化至 `backend/data/papers/{paper_id}/session.json`；严格执行代码级防剧透：`coach` `step <= 5` 或 `direct (two_stage)` Stage 1 强制经 `include_discussion=false` 物理剥离 `discussion_conclusion`（0 字节发送给模型，同步过滤讨论区图片页与 `step >= 6` 历史）。
- `GET /api/papers/{paper_id}/session` / `PATCH /api/papers/{paper_id}/session`：获取或更新模式（`coach`/`direct`）、`direct_style`（`two_stage`/`full`）、当前步骤/子轮次、Step 4/7 核查清单与一句话最终裁决。
- `POST /api/papers/{paper_id}/session/start`（SSE）：流式生成当前步骤开场提问，或生成 AI 拆解 Stage 1 / 完整 7 步报告。
- `POST /api/papers/{paper_id}/session/chat`（SSE）：支持附带 `attached_figure_pages`（Step 5 自动经 `vision_provider` 传 2x PNG），首尾事件返回 `provider_id`、`used_fallback` 及下一步建议。
- `POST /api/papers/{paper_id}/session/reset`：重置当前文献会话。

### M5 / M5.5（SQLite 多文献库、双模式存储与 Markdown 导出 — 已实现）
- 持久化至 `backend/data/critiread.db`（`papers`/`sessions` 外键级联），自动迁移旧版 `parsed.json` 与 `session.json`；`DELETE /api/papers/{paper_id}` 防路径穿越级联清理。
- `GET / PUT /api/settings/export`：双模式产物配置（`standalone` 默认 `~/Documents/CritiRead/{notes,cards,figures}`；`obsidian` 仓库 + 归档子目录 + `.obsidian` 检测），兼容旧版 `export_settings.json`。
- `POST /api/settings/export/pick-folder` & `/open-folder`：macOS `osascript` 原生选目录与 `open`/`open -R` 访达定位（严格白名单校验，越界返回 403）。
- `POST /api/papers/{paper_id}/export-markdown`（`/save`）：支持 `template`/`ai_polish` 生成含 YAML Frontmatter 与 3 阶段 7 步结构的笔记并原子防覆盖落盘。

### M6（可插拔高精度 OCR 文档解析层 — 已实现）
- `backend/data/ocr_settings.json`（`0600` 权限，Key 脱敏存储与留空保留）；保留 PyMuPDF 为默认零成本基线，自动检测稀疏文本扫描件（`needs_ocr`）。
- 原生 `httpx` 三协议适配器：`glm_ocr`（智谱 `layout_parsing` + ≤20 页自动切片）、`mineru`（云端 v4 预签名无鉴权 PUT + 轮询 + ZIP 还原逐页 Markdown 与配图提取）、`paddle_ocr`（`Authorization: token` + `fileType` 0/1 + ≤20 页自动切片）；遇 `429`/`5xx`/超时自动回退备用引擎及 PyMuPDF。
- `GET /api/settings/ocr`、`POST/PUT/DELETE /api/settings/ocr/engines`、`PUT /api/settings/ocr/routing`、`POST /api/settings/ocr/engines/test`、`POST /api/papers/{paper_id}/reparse`（重跑保留用户手动校准页码边界，Step 1–5 严守 0 字节 Discussion 防剧透）。

### M7（Tauri v2 桌面端外壳与 Sidecar — 已实现）
- 后端 CORS 放行 `tauri://localhost`、`http(s)://tauri.localhost` 与 `CRITIREAD_EXTRA_ORIGINS`；新增 `sidecar_entry.py` 与 `scripts/build_sidecar.sh`（PyInstaller 单文件 Sidecar）。
- 前端启用 `output: "export"` 产出 `frontend/out/`，经 `invoke("get_backend_info")` 动态发现本地端口并适配 macOS Overlay 标题栏。
- Rust 外壳（`src-tauri/`）负责动态空闲端口、开发/生产数据目录路由、进程组零僵尸退出与 macOS 原生菜单，保留 `./start.sh` Web 开发模式。
