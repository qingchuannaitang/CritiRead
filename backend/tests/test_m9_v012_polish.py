"""Offline v0.1.2 regression tests: Chinese PDF parsing, anti-spoiler, export sanitization, and onedir tar."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

import pymupdf

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas.paper import MetadataSectionInfo, PageTextItem, PaperDetail, PaperSections  # noqa: E402
from app.schemas.session import ReadingSession, SessionMessage, default_checklist_items  # noqa: E402
from app.services.db import reset_db_init_cache  # noqa: E402
from app.services.markdown_exporter import (  # noqa: E402
    _build_template_body,
    _extract_authors,
    build_yaml_frontmatter,
    sanitize_assistant_markdown_for_export,
)
from app.services.pdf_parser import parse_pdf_bytes, sanitize_paper_detail  # noqa: E402
from app.services.session_engine import _try_extract_panorama  # noqa: E402


def _make_chinese_review_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    pages_content = [
        [
            ("综述", 10),
            ("上皮-间充质转化(EMT)在胶质母细胞瘤发生与治疗中的意义", 16),
            ("夏普(Pu Xia) a,b,*", 11),
            ("a 锦州医科大学基础医学院, 中国辽宁锦州 121001", 9),
            ("摘要 上皮-间充质转化(EMT)是一种动态的细胞过程，在胶质母细胞瘤侵袭和耐药中发挥核心作用。", 10),
        ],
        [
            ("引言", 13),
            ("胶质母细胞瘤(GBM)是最具侵袭性的原发性脑肿瘤，患者中位生存期不足15个月。", 10),
            ("本文重点综述EMT调控网络及其临床转化瓶颈，探讨靶向策略。", 10),
        ],
        [
            ("结果", 13),
            ("图 1 展示GBM中EMT核心转录因子调控轴与TCGA队列预后关联。", 10),
            ("图 S4 汇总了药物敏感性数据库中的候选抑制剂。", 10),
        ],
        [
            ("局限性", 13),
            ("SENTINEL_CHINESE_LIMITATIONS_SECRET_TEXT 尽管靶向EMT具有潜力，但血脑屏障穿透率低且缺乏前瞻性随机对照证据。", 10),
        ],
        [
            ("利益冲突", 13),
            ("作者声明无利益冲突。", 10),
            ("基金资助", 13),
            ("本研究获国家自然科学基金项目资助。", 10),
            ("参考文献", 13),
            ("1. Stupp R et al. NEJM 2005.", 9),
        ],
    ]
    for lines in pages_content:
        page = doc.new_page(width=595, height=842)
        y = 72
        for txt, sz in lines:
            page.insert_text((60, y), txt, fontsize=sz, fontname="china-ss")
            y += sz * 2.2
    raw = doc.tobytes()
    doc.close()
    return raw


class V012PolishRegressionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_home = os.environ.get("HOME")
        self._old_userprofile = os.environ.get("USERPROFILE")
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")

        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_v012_test_"))
        self.fake_home = self.tmpdir / "home"
        self.fake_data = self.tmpdir / "data"
        self.fake_home.mkdir(parents=True, exist_ok=True)
        self.fake_data.mkdir(parents=True, exist_ok=True)

        os.environ["HOME"] = str(self.fake_home)
        os.environ["USERPROFILE"] = str(self.fake_home)
        os.environ["CRITIREAD_DATA_DIR"] = str(self.fake_data)
        reset_db_init_cache()

    def tearDown(self) -> None:
        reset_db_init_cache()
        for k, v in (
            ("HOME", self._old_home),
            ("USERPROFILE", self._old_userprofile),
            ("CRITIREAD_DATA_DIR", self._old_data_dir),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_chinese_pdf_sections_figures_funding_and_anti_spoiler(self) -> None:
        pdf_bytes = _make_chinese_review_pdf_bytes()
        raw = parse_pdf_bytes(
            pdf_bytes,
            "上皮-间充质转化(EMT)在胶质母细胞瘤发生与治疗中的意义.pdf",
        )
        detail = sanitize_paper_detail(raw, include_discussion=True)

        self.assertNotEqual(detail.title.strip(), "综述")
        self.assertIn("EMT", detail.title)
        self.assertTrue(detail.sections.abstract.detected)
        self.assertEqual(detail.sections.abstract.start_page, 1)
        self.assertTrue(detail.sections.introduction.detected)
        self.assertEqual(detail.sections.introduction.start_page, 2)
        self.assertTrue(detail.sections.results.detected)
        self.assertEqual(detail.sections.results.start_page, 3)
        self.assertTrue(detail.sections.discussion_conclusion.detected)
        self.assertEqual(detail.sections.discussion_conclusion.start_page, 4)
        self.assertTrue(detail.sections.references.detected)
        self.assertEqual(detail.sections.references.start_page, 5)
        self.assertIn(3, detail.figure_pages)
        self.assertEqual(detail.sections.metadata.funding_page, 5)
        self.assertEqual(detail.sections.metadata.competing_interests_page, 5)

        # Physical anti-spoiler check: 0 bytes of p.4 Limitations text when include_discussion=False
        locked = sanitize_paper_detail(raw, include_discussion=False)
        self.assertTrue(locked.sections.discussion_conclusion.redacted)
        self.assertEqual(locked.sections.discussion_conclusion.text, "")
        locked_blob = locked.model_dump_json()
        self.assertNotIn("SENTINEL_CHINESE_LIMITATIONS_SECRET_TEXT", locked_blob)

    def test_02_export_strips_proxy_thoughts_preserves_multi_row_panorama_and_authors(self) -> None:
        raw_reply = (
            "**Reviewed reading method parameters**\n\n"
            "I need to evaluate the user's methodology response carefully according to protocols."
            "### 客观事实核对\n\n用户准确指出缺少前瞻性队列与样本量论证。\n\n"
            "### 判断挑战\n\n请选择对核心结论威胁最大的单一缺陷。"
        )
        cleaned = sanitize_assistant_markdown_for_export(raw_reply)
        self.assertNotIn("Reviewed reading method parameters", cleaned)
        self.assertTrue(cleaned.startswith("### 客观事实核对"))

        # Multi-row panorama extraction & template export
        step7_r2_reply = (
            "**Thinking about panorama synthesis**\n"
            "### 本次精读能力复盘\n\n读者全程坚持先看数据再对照讨论。\n\n"
            "| 稳健部分（Robust） | 不稳健部分（Fragile） | 结论强度（Conclusion Strength） |\n"
            "| --- | --- | --- |\n"
            "| 背景图谱与通路汇编 | 缺乏系统检索策略 | **低（假设生成级）** |\n"
            "| 临床相关性补充视角 | TCGA 混杂未校正 | 低至中 |\n"
            "| 转化瓶颈披露 | 体外模型与 BBB 落差 | 仅作探索参考 |\n"
        )
        session = ReadingSession(
            paper_id="test_v012",
            current_step=7,
            sub_round=2,
            checklist=default_checklist_items(),
            final_verdict="**低（假设生成级）**——机制综述但缺乏系统检索与前瞻性临床验证。",
            created_at="2026-12-29T00:00:00+08:00",
            updated_at="2026-12-29T00:02:00+08:00",
            messages=[
                SessionMessage(
                    id="m1",
                    role="assistant",
                    content=raw_reply,
                    step=4,
                    sub_round=1,
                    mode="coach",
                    created_at="2026-12-29T00:00:00+08:00",
                ),
                SessionMessage(
                    id="m2",
                    role="assistant",
                    content=step7_r2_reply,
                    step=7,
                    sub_round=2,
                    mode="coach",
                    created_at="2026-12-29T00:01:00+08:00",
                ),
            ],
        )
        _try_extract_panorama(session, step7_r2_reply)
        self.assertIn("背景图谱与通路汇编", session.panorama.robust_parts)
        self.assertIn("转化瓶颈披露", session.panorama.robust_parts)

        paper = PaperDetail(
            paper_id="test_v012",
            filename="EMT综述.pdf",
            title="上皮-间充质转化(EMT)在胶质母细胞瘤发生与治疗中的意义",
            total_pages=5,
            sha256="a" * 64,
            created_at="2026-12-29T00:00:00+08:00",
            updated_at="2026-12-29T00:00:00+08:00",
            sections=PaperSections(
                metadata=MetadataSectionInfo(
                    text=(
                        "上皮-间充质转化(EMT)在胶质母细胞瘤发生与治疗中的意义\n"
                        "夏普(Pu Xia) a,b,*\n"
                        "121001, China.\n"
                    )
                )
            ),
            pages=[PageTextItem(page_num=1, text="page 1")],
        )
        author = _extract_authors(paper)
        self.assertEqual(author, "夏普(Pu Xia)")
        self.assertNotIn("121001", author)

        fm = build_yaml_frontmatter(paper, session, "2026-12-29")
        self.assertIn('authors: "夏普(Pu Xia)"', fm)
        self.assertNotIn("**", fm)

        body = _build_template_body(paper, session)
        self.assertIn("| 背景图谱与通路汇编 |", body)
        self.assertIn("| 临床相关性补充视角 |", body)
        self.assertIn("| 转化瓶颈披露 |", body)
        self.assertNotIn("Reviewed reading method parameters", body)

    def test_03_pack_onedir_tar_archive(self) -> None:
        script_path = PROJECT_ROOT / "scripts" / "build_sidecar.py"
        spec = importlib.util.spec_from_file_location("critiread_build_sidecar_v012", script_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        fake_onedir = self.tmpdir / "onedir"
        (fake_onedir / "_internal").mkdir(parents=True)
        (fake_onedir / "critiread-backend").write_bytes(b"#!/bin/sh\necho ok\n")
        (fake_onedir / "_internal" / "lib.so").write_bytes(b"fake-lib")

        out_tar = self.tmpdir / "sidecar-runtime.tar"
        mod.pack_onedir_tar(fake_onedir, out_tar)
        self.assertTrue(out_tar.is_file())

        with tarfile.open(out_tar, "r") as tf:
            names = set(tf.getnames())
            self.assertIn("critiread-backend", names)
            self.assertIn("_internal/lib.so", names)


if __name__ == "__main__":
    unittest.main()
