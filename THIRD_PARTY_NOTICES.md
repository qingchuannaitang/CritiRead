# Third-Party Open Source Notices

CritiRead builds upon the following third-party open-source software components. Each component remains subject to its respective copyright and license terms.

## Core Dependencies

| Component | Layer | License | Project / Upstream |
| --- | --- | --- | --- |
| **PyMuPDF (`pymupdf`)** | Backend PDF parsing & rendering | **GNU AGPL-3.0** (or commercial license from Artifex) | https://github.com/pymupdf/PyMuPDF |
| **FastAPI** | Backend web framework | **MIT** | https://github.com/fastapi/fastapi |
| **Starlette** | ASGI framework (FastAPI core) | **BSD-3-Clause** | https://github.com/encode/starlette |
| **Uvicorn** | ASGI server | **BSD-3-Clause** | https://github.com/encode/uvicorn |
| **Pydantic** | Data validation & schemas | **MIT** | https://github.com/pydantic/pydantic |
| **HTTPX** | Async HTTP/SSE client | **BSD-3-Clause** | https://github.com/encode/httpx |
| **python-multipart** | Multipart upload parsing | **Apache-2.0** | https://github.com/Kludex/python-multipart |
| **PyInstaller** *(build-time)* | Standalone Sidecar bundler | **GPL-2.0-or-later (with Bootloader Exception)** | https://github.com/pyinstaller/pyinstaller |
| **Next.js** | Frontend application framework | **MIT** | https://github.com/vercel/next.js |
| **React / React DOM** | Frontend UI library | **MIT** | https://github.com/facebook/react |
| **Tailwind CSS** | Utility CSS framework | **MIT** | https://github.com/tailwindlabs/tailwindcss |
| **PDF.js (`pdfjs-dist`)** | In-app PDF canvas renderer | **Apache-2.0** | https://github.com/mozilla/pdf.js |
| **lucide-react** | Minimalist icon set | **ISC** | https://github.com/lucide-icons/lucide |
| **react-markdown & remark-gfm** | Markdown & GFM table rendering | **MIT** | https://github.com/remarkjs/react-markdown |
| **Tauri v2 (`tauri`, `@tauri-apps/api`, `@tauri-apps/cli`)** | Cross-platform desktop shell | **MIT OR Apache-2.0** | https://github.com/tauri-apps/tauri |
| **Serde / serde_json** | Rust serialization | **MIT OR Apache-2.0** | https://github.com/serde-rs/serde |
| **libc** *(Unix target)* | Rust Unix FFI bindings | **MIT OR Apache-2.0** | https://github.com/rust-lang/libc |

## Licensing Compatibility Note

Because CritiRead integrates **PyMuPDF** under its open-source **GNU AGPL-3.0** license, CritiRead as a whole is distributed under **GNU AGPL-3.0 (`AGPL-3.0-only`)**. See [LICENSE](LICENSE) for full terms.
