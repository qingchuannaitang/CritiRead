# CritiRead

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

**CritiRead** 是一款本地优先（Local-First）的科研文献批判性精读工作台。它将「三阶段 / 七步骤」批判性阅读方法论产品化，支持自带多家大模型 API Key（BYOK）、代码级物理防剧透、可插拔高精度 OCR 解析、Obsidian / 本地结构化导出以及基于 Rust (Tauri v2) 的轻量原生桌面端。

> 传统「AI 一键总结」往往让读者跳过实验设计与原始图表，直接被作者的 Discussion 牵引。CritiRead 在第 1–5 步由后端从源头物理剔除讨论区，帮助你先基于方法与原始数据形成独立判断，再到第 6–7 步解锁讨论并展开批判性对撞。

---

## 核心亮点

- **Nature 三阶段 / 七步批判性精读工作流**
  - **阶段一（定位与立论）**：`Step 1 总览概貌` → `Step 2 核心研究问题` → `Step 3 知识空白`
  - **阶段二（方法与数据）**：`Step 4 评估方法学`（5 项硬核清单 + Anti-Hedging 致命缺陷单点排序）→ `Step 5 独立结论`（多模态图表页读图）
  - **阶段三（对照与反证）**：`Step 6 对照作者结论`（标题/摘要 vs 讨论措辞落差双向评估）→ `Step 7 替代解释与终局裁决`（资助/混杂/局限审计 + 三栏全景底稿 + 一句话最终裁决）
  - 支持 **苏格拉底式「精读教练」** 与 **「AI 拆解」**（两阶段防剧透 / 完整输出）双模式。
- **代码级物理防剧透（Physical Anti-Spoiler）**
  - Step 1–5 期间，后端以 `include_discussion=false` 物理剥离 `Discussion / Conclusion`，保证发往大模型的请求体 **0 字节包含讨论正文**；左栏 PDF 连续滚动视图同步覆盖毛玻璃遮罩，推进到 Step 6 自动解锁。
- **多模型 BYOK 统一路由**
  - 原生直连 `Gemini`、`Anthropic Claude` 与 `OpenAI 兼容`（DeepSeek、Kimi、GLM、MiniMax、OpenAI 及本地兼容服务）三套协议，支持 Step 5 图表页视觉读图、SSE 流式输出与 `429/5xx`/超时自动回退链。
  - API Key 仅以 `0600` 权限脱敏保存在本机，永不上传第三方托管服务器。
- **可插拔高精度 OCR 文档解析层**
  - 默认使用本地 `PyMuPDF` 零成本极速解析并自动检测稀疏文本扫描件；可按需配置与一键重跑 **智谱 GLM-OCR**、**MinerU 云端 v4**、**百度飞桨 PaddleOCR**（含自动分页切片、配图提取与回退链），重跑后保留手动校准的章节边界并继续严守防剧透红线。
- **SQLite 多文献库、双模式导出与访达联动**
  - 本地 SQLite 持久化多篇文献进度与会话；支持「零消耗模板汇编」或「AI 提炼润色」导出含标准 YAML Frontmatter 的结构化 Markdown 精读笔记，无缝写入 **独立本地工作区（`~/Documents/CritiRead`）** 或 **Obsidian 仓库**，并支持 macOS 访达一键选目录与定位文件。
- **Rust (Tauri v2) 跨平台轻量桌面端 + Web 双栖运行**
  - 明亮克制的日光浅色极简界面，通过 GitHub Actions 自动产出 **macOS（Apple Silicon `.dmg`）** 与 **Windows（x64 `*-setup.exe`）** 双平台安装包（内置 Python Sidecar 自动分配空闲端口、隐藏 Windows 控制台与零僵尸进程退出），同时保留 `./start.sh` 浏览器开发模式。

---

## 界面预览

| 双栏精读工作台（连续滚动 PDF + 7 步教练） | 物理防剧透锁定与多模态读图 | 统一设置（多模型 BYOK / OCR / 导出） |
| :---: | :---: | :---: |
| ![工作台总览](docs/screenshots/01-workbench-overview.png) | ![防剧透与精读](docs/screenshots/02-anti-spoiler-coach.png) | ![设置面板](docs/screenshots/03-settings-byok-ocr.png) |

---

## 快速上手

### 方式一：直接下载桌面安装包（推荐，macOS & Windows 开箱即用）

前往本仓库 [GitHub Releases](https://github.com/qingchuannaitang/CritiRead/releases) 页面，按系统下载最新安装包：

- **macOS（Apple Silicon M1/M2/M3/M4）**：下载 `CritiRead_*_aarch64.dmg`，双击并将 `CritiRead.app` 拖入 `/Applications`（应用程序）。
  - **首次打开未公证应用放行说明**：由于开源发行包暂未接入 Apple Developer 付费公证，macOS Gatekeeper 首次打开时可能提示“无法验证开发者”或“已损坏”。在终端执行以下命令清除隔离属性后即可正常双击打开：
    ```bash
    xattr -cr /Applications/CritiRead.app
    ```
- **Windows（x64）**：下载并运行 `CritiRead_*_x64-setup.exe`（NSIS 安装向导，支持简体中文、单用户免管理员安装）。
  - **Windows SmartScreen 首次放行说明**：由于开源版本暂未购买商业代码签名证书，首次运行安装程序或启动软件时若出现 Windows Defender SmartScreen 保护提示，点击 **「更多信息」→「仍要运行」** 即可。
- 每个版本首次启动会自动初始化本地引擎缓存（仅首次约需数秒，此后日常启动 < 1 秒）；进入工作台后点击右上角 **「设置」** 填入任意一家大模型 API Key 即可开始精读。

#### 版本更新与覆盖安装（无需先卸载，数据自动保留）

软件检测到新版本时会在顶部提示更新并引导下载。升级时**直接覆盖安装即可，无需先删除旧版**；已导入的文献库、精读进度、API Key 与导出设置均保存在系统应用数据目录（macOS：`~/Library/Application Support/com.critiread.app/data/`；Windows：`%APPDATA%\com.critiread.app\data\`），覆盖安装不会丢失任何数据：

- **macOS**：按 `Cmd + Q` 完全退出旧版 → 打开新版 `.dmg` 并将 `CritiRead.app` 拖入 `/Applications` 选择 **「替换」** → 若首次打开提示未公证，再执行一次 `xattr -cr /Applications/CritiRead.app` 即可。
- **Windows**：退出旧版后，直接双击运行新版 `*-setup.exe` 安装向导即可自动覆盖升级。

### 方式二：本地源码一键启动（Web 模式 `./start.sh`）

- **环境要求**：Python `3.11+`（推荐 `3.12`）、Node.js `20+`

```bash
# 1. 克隆仓库
git clone https://github.com/qingchuannaitang/CritiRead.git
cd CritiRead

# 2. 初始化后端虚拟环境与依赖
cd backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt && cd ..

# 3. 安装前端依赖（postinstall 会自动同步本地 pdf.js Worker 与 CMap 字体资源）
cd frontend && npm install && cd ..

# 4. 日常一键同时启动前后端（按一次 Ctrl + C 自动优雅关闭双进程）
./start.sh
```

启动后在浏览器访问 `http://localhost:3000`（后端运行在 `http://127.0.0.1:8000`）。

### 方式三：本地桌面开发与自行构建 `.app` / `.dmg`

- **额外环境要求**：Rust 工具链（`rustc` / `cargo`，可通过 [rustup.rs](https://rustup.rs) 安装）

```bash
# 桌面开发模式（免重打 PyInstaller，直接复用 backend/.venv 与 backend/data）
npm run tauri:dev

# 一键打包独立 Python Sidecar + macOS .app / .dmg 安装包
npm run tauri:build
```

打包产物位于 `src-tauri/target/release/bundle/macos/CritiRead.app` 与 `src-tauri/target/release/bundle/dmg/`。

---

## 仓库结构与本地数据隐私

```text
CritiRead/
├── LICENSE                 # GNU AGPL-3.0 官方原文（未改动）
├── NOTICE                  # 项目版权、协议与独立开源声明
├── THIRD_PARTY_NOTICES.md  # 第三方开源组件与协议声明
├── CONTRIBUTING.md         # 贡献指南与轻量级 CLA
├── README.md
├── package.json            # 根目录桌面端快捷脚本（sidecar:build / tauri:dev / tauri:build）
├── start.sh                # Web 模式一键启动脚本（macOS / Linux）
├── docs/
│   ├── PRD.md              # 产品架构、物理防剧透数据流与全量 API 规格
│   └── screenshots/        # 界面截图目录
├── .github/workflows/
│   └── release.yml         # GitHub Actions macOS + Windows 双平台自动构建与发版流水线
├── scripts/
│   ├── build_sidecar.py    # 跨平台 PyInstaller 独立后端 Sidecar 打包与冒烟脚本
│   └── build_sidecar.sh    # macOS/Linux 兼容薄包装脚本
├── backend/                # Python FastAPI + Uvicorn + PyMuPDF + SQLite + httpx
├── frontend/               # Next.js (App Router, TypeScript, Static Export) + Tailwind CSS
└── src-tauri/              # Rust (Tauri v2) 桌面端外壳与 Sidecar 生命周期管理
```

- **本地数据存储位置**：Web 开发模式存于 `backend/data/`（已被 `.gitignore` 严格忽略）；桌面端独立安装包运行时自动存于系统应用数据目录（macOS：`~/Library/Application Support/com.critiread.app/data/`；Windows：`%APPDATA%\com.critiread.app\data\`）。所有论文 PDF、数据库与 API Key 均仅存本机，零遥测、零隐式云端上传。

---

## 免责声明与许可证 (License)

- **独立项目免责声明**：CritiRead 的七步精读流程设计灵感源自学术界公开的批判性文献阅读教学框架（如 *Nature* Career Column 等关于科学文献批判性阅读的方法论文章）。本项目为**独立开发的第三方开源软件**，与 **Springer Nature** 及其旗下任何期刊、品牌或机构**无任何官方关联、授权或背书关系**。AI 输出仅作批判性辅助，最终学术判断由读者本人独立负责。
- **许可证（License）**：

  Copyright (C) 2026 王鸿涛 (qingchuannaitang)。本项目以 **GNU AGPL-3.0-only**（GNU Affero 通用公共许可证 第 3 版）发布，见 [`LICENSE`](./LICENSE)（标准 AGPL-3.0 全文，未改动）与 [`NOTICE`](./NOTICE)；第三方开源组件声明见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。个人与科研学习可自由免费使用与修改；二次分发或部署为网络服务须遵循 AGPL-3.0 同等开源条款，严禁闭源换皮商用。

  贡献代码前请阅读并同意 [`CONTRIBUTING.md`](./CONTRIBUTING.md) 中的贡献者许可协议（CLA）。
