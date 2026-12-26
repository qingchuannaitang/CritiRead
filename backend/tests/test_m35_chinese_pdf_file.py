"""M3.5 regression test: Chinese filename PDF upload & /file streaming with RFC 5987 + CORS."""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402


def _make_sample_pdf_bytes() -> bytes:
    with pymupdf.open() as doc:
        p1 = doc.new_page()
        p1.insert_text((72, 72), "DSE Validation Study on Clinical Outcomes", fontsize=16)
        p1.insert_text((72, 120), "Abstract", fontsize=13)
        p1.insert_text((72, 145), "This study evaluates DSE diagnostic accuracy across cohorts.", fontsize=10)
        return doc.tobytes()


class M35ChineseFilenamePdfTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_data_dir = os.environ.get("CRITIREAD_DATA_DIR")
        self.tmpdir = Path(tempfile.mkdtemp(prefix="critiread_m35_cn_"))
        os.environ["CRITIREAD_DATA_DIR"] = str(self.tmpdir)

    def tearDown(self) -> None:
        if self._old_data_dir is None:
            os.environ.pop("CRITIREAD_DATA_DIR", None)
        else:
            os.environ["CRITIREAD_DATA_DIR"] = self._old_data_dir
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_chinese_filename_upload_and_file_stream_with_cors(self) -> None:
        client = TestClient(app)
        chinese_name = "Liao 等 - 2018 - DSE测试.pdf"
        pdf_bytes = _make_sample_pdf_bytes()
        expected_sha = hashlib.sha256(pdf_bytes).hexdigest()

        up_resp = client.post(
            "/api/papers/upload",
            files={"file": (chinese_name, pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up_resp.status_code, 200, up_resp.text)
        uploaded = up_resp.json()
        paper_id = uploaded["paper_id"]
        self.assertEqual(uploaded["filename"], chinese_name)

        file_resp = client.get(
            f"/api/papers/{paper_id}/file",
            headers={"Origin": "http://localhost:3000"},
        )
        self.assertEqual(file_resp.status_code, 200, file_resp.text)
        self.assertTrue(file_resp.content.startswith(b"%PDF-"))
        self.assertEqual(hashlib.sha256(file_resp.content).hexdigest(), expected_sha)

        # Verify CORS headers
        self.assertEqual(
            file_resp.headers.get("access-control-allow-origin"),
            "http://localhost:3000",
        )
        exposed = {
            h.strip().lower()
            for h in (file_resp.headers.get("access-control-expose-headers") or "").split(",")
            if h.strip()
        }
        for required_header in (
            "content-length",
            "accept-ranges",
            "content-range",
            "content-disposition",
        ):
            self.assertIn(required_header, exposed)

        # Verify ASCII-safe inline Content-Disposition + RFC 5987 UTF-8 filename*
        content_disp = file_resp.headers.get("content-disposition") or ""
        content_disp.encode("ascii")  # must be strictly ASCII
        self.assertTrue(content_disp.startswith("inline;"))
        self.assertIn(
            f"filename*=UTF-8''{urllib.parse.quote(chinese_name, safe='')}",
            content_disp,
        )


if __name__ == "__main__":
    unittest.main()
