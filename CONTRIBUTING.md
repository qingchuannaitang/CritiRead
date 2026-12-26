# 参与贡献（Contributing to CritiRead）

欢迎提交 Bug 报告、功能建议与 Pull Request！在开始贡献前，请先阅读以下开发规范与轻量级贡献者许可协议（CLA）。

---

## 一、开发与本地自测规范

1. **Fork 与分支**：从 `main` 分支切出语义化功能/修复分支（如 `feat/xxx`、`fix/xxx`），保持单次 PR 聚焦单一主题。
2. **核心防剧透红线**：任何涉及文献解析、OCR 重跑、会话引擎或前端阅读器的改动，必须严格维持 **Step 1–5 期间后端 0 字节发送 `Discussion / Conclusion` 给大模型** 的物理防剧透约束。
3. **提交前本地校验**：
   ```bash
   # 后端全量离线单测
   cd backend && ./.venv/bin/python -B -m unittest discover -s tests -v

   # 前端类型检查与构建
   cd frontend && npm run typecheck && npm run build

   # Rust 桌面壳编译检查（如修改了 src-tauri/）
   cargo check --manifest-path src-tauri/Cargo.toml
   ```
4. **严禁提交敏感或大体积文件**：请勿提交 `backend/data/`、`.env`、真实 API Key、个人 PDF、数据库文件（`*.db`）或打包产物（`*.dmg`、`*.exe`）。

---

## 二、提交 Issue 与 Pull Request

- **提 Issue**：请尽量附带操作系统（macOS / Windows / Linux）、运行方式（安装包版本号或源码启动）、复现步骤与报错日志（提交前请先脱敏移除个人 API Key 与私密论文内容）。
- **提 PR**：请在描述中简述改动动机、影响范围以及本地测试验证结果；涉及 UI 改动建议附前后对比截图。

---

## 三、轻量级贡献者许可协议（Contributor License Agreement / CLA）

为确保本项目能够长期保持清晰的版权归属与合规演进（包括未来可能进行的许可证版本升级或双协议授权），本项目采用无需额外纸质签署的轻量级 CLA：

> **向本仓库提交 Pull Request、Patch 或其他代码/文档贡献，即表示您确认并同意以下条款：**
>
> 1. **原创与授权保证**：您的贡献内容为您本人原创作品，或您已合法取得完整权利将其提交至本项目；据您所知，该贡献不侵犯任何第三方的知识产权或保密义务。
> 2. **开源与再许可授权**：在保留您作为贡献者的署名权的前提下，您授予本项目维护者 **王鸿涛（qingchuannaitang）** 一项**永久的、全球范围的、非独占的、免费的、免版税的、不可撤销的**著作权与专利许可，允许其复制、修改、公开展示、分发、再许可您的贡献，并授权维护者在 **GNU AGPL-3.0-only** 之外，根据项目发展需要对该贡献变更开源协议或进行双重许可（Dual-Licensing）。
> 3. **按“现状”提供**：除上述明确声明外，您的贡献按“现状（AS IS）”提供，不附带任何明示或默示的担保。

如果您不同意上述 CLA 条款，请勿向本仓库提交 Pull Request。感谢您对 CritiRead 开源社区的支持！
