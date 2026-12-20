"""Tests for file parsing, multimodal image payloads, and /api/analyze/upload."""

import base64
import io
import json
import os
import zipfile

import httpx
import pytest
from pypdf import PdfWriter

os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from core import llm_client  # noqa: E402
from core.file_parser import extract_docx_text, extract_pdf_text, parse_uploaded_files  # noqa: E402
from core.llm_client import LLMClient, LLMConfig  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def _make_minimal_docx(paragraphs):
    body_xml = "".join(
        f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()


def test_parse_txt_and_md_files():
    parsed = parse_uploaded_files([
        ("notes.txt", b"Students can enroll in courses."),
        ("spec.md", b"# Course Portal\nInstructors grade assignments."),
    ])
    assert parsed.file_names == ["notes.txt", "spec.md"]
    assert "Students can enroll in courses." in parsed.extracted_text
    assert "Instructors grade assignments." in parsed.extracted_text
    assert parsed.uploaded_architecture is None
    assert not parsed.images


def test_parse_docx_file():
    raw = _make_minimal_docx(["E-Commerce Store", "Users browse catalog and pay with Stripe."])
    text = extract_docx_text(raw)
    assert "E-Commerce Store" in text
    assert "Stripe" in text

    with pytest.raises(ValueError):
        extract_docx_text(b"not-a-zip")


def test_parse_pdf_file():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    pdf_bytes = buf.getvalue()
    assert extract_pdf_text(pdf_bytes) == ""

    parsed = parse_uploaded_files([("blank.pdf", pdf_bytes)])
    assert any("no extractable text" in w for w in parsed.warnings)

    with pytest.raises(ValueError):
        extract_pdf_text(b"not-a-pdf")


def test_upload_architecture_json_evaluated_directly():
    student_arch = {
        "nodes": [
            {
                "id": "svc_alpha",
                "name": "AlphaService",
                "type": "service",
                "responsibilities": ["Fetch alpha items"],
                "methods_or_hooks": ["getAlpha"],
                "shared_state": [],
            },
            {
                "id": "svc_beta",
                "name": "BetaService",
                "type": "service",
                "responsibilities": ["Fetch beta items"],
                "methods_or_hooks": ["getBeta"],
                "shared_state": [],
            },
        ],
        "edges": [
            {"source": "svc_alpha", "target": "svc_beta", "relation": "imports"},
            {"source": "svc_beta", "target": "svc_alpha", "relation": "imports"},
        ],
    }
    res = client.post(
        "/api/analyze/upload",
        data={"requirements_text": ""},
        files=[("files", ("my_arch.json", json.dumps(student_arch).encode("utf-8"), "application/json"))],
        headers={"X-LLM-Provider": "mock"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["uploaded_files"] == ["my_arch.json"]
    node_ids = [n["id"] for n in body["architecture"]["nodes"]]
    assert node_ids == ["svc_alpha", "svc_beta"]
    assert body["report"]["cycle_count"] == 1
    assert body["mentor_message"]["focus_smell"] == "cyclic_dependency"


def test_upload_requirements_txt_and_notes():
    res = client.post(
        "/api/analyze/upload",
        data={"requirements_text": "We need fast mobile performance and authentication."},
        files=[("files", ("reqs.txt", b"Customers browse catalog, add items to cart and checkout.", "text/plain"))],
        headers={"X-LLM-Provider": "mock"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["uploaded_files"] == ["reqs.txt"]
    assert len(body["architecture"]["nodes"]) >= 5
    assert "Catalog" in body["requirements"]["logical_components"]


def test_upload_image_attaches_inline_data_and_warns_in_mock(monkeypatch):
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    res = client.post(
        "/api/analyze/upload",
        data={"requirements_text": "Here is my diagram."},
        files=[("files", ("diagram.png", png_bytes, "image/png"))],
        headers={"X-LLM-Provider": "mock"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["uploaded_files"] == ["diagram.png"]
    assert any("mock mode" in w.lower() for w in body["report"]["warnings"])

    captured = {}

    def fake_post(url, **kwargs):
        captured["json"] = kwargs["json"]
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(llm_client.httpx, "post", fake_post)
    gclient = LLMClient(
        LLMConfig("gemini", "gemini-4-hydrogen", "test-key", "https://generativelanguage.googleapis.com/v1beta", 0.2, 5)
    )
    b64 = base64.b64encode(png_bytes).decode("ascii")
    assert gclient.complete_json("sys", "describe", images=[("image/png", b64)]) == {"ok": True}
    parts = captured["json"]["contents"][0]["parts"]
    assert any(p.get("inlineData", {}).get("mimeType") == "image/png" and p["inlineData"]["data"] == b64 for p in parts)


def test_upload_validation_errors():
    empty = client.post("/api/analyze/upload", data={"requirements_text": "   "})
    assert empty.status_code == 400

    bad_ext = client.post(
        "/api/analyze/upload",
        data={"requirements_text": ""},
        files=[("files", ("malware.exe", b"MZ", "application/octet-stream"))],
    )
    assert bad_ext.status_code == 400

    too_many = [("files", (f"f{i}.txt", b"hello world", "text/plain")) for i in range(6)]
    over_limit = client.post("/api/analyze/upload", data={"requirements_text": ""}, files=too_many)
    assert over_limit.status_code == 400
