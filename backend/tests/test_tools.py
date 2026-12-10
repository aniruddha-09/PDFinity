import shutil
import subprocess
import zipfile
import io

from tests.pdfutil import page_count, page_rotation, page_text, pdf_bytes, png_bytes

MOCK_SUMMARY = "## Overview\nMOCK_SUMMARY_ALPHA_9f3c is the only acceptable summary."


def _pdf_file(name: str, pages: list[str]):
    return (name, pdf_bytes(pages), "application/pdf")


def _completed(response):
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed", body
    assert body["progress"] == 100
    assert body["error_message"] in (None, "")
    return body


def _completed_download(client, response):
    body = _completed(response)
    assert body["output_url"]
    downloaded = client.get(body["output_url"])
    assert downloaded.status_code == 200, downloaded.text
    return body, downloaded.content


def test_merge_concatenates_pages_in_order(client):
    response = client.post(
        "/api/tools/merge",
        files=[
            ("files", _pdf_file("a.pdf", ["PAGE-ALPHA"])),
            ("files", _pdf_file("b.pdf", ["PAGE-BETA"])),
        ],
    )
    body, downloaded = _completed_download(client, response)
    assert body["operation"] == "merge"
    assert downloaded.startswith(b"%PDF")
    assert page_count(downloaded) == 2
    assert "PAGE-ALPHA" in page_text(downloaded, 0)
    assert "PAGE-BETA" in page_text(downloaded, 1)
    info = client.get(f"/api/files/{body['output_file_id']}")
    assert info.json()["original_filename"] == "merged.pdf"


def test_merge_without_files_is_rejected(client):
    response = client.post("/api/tools/merge")
    assert response.status_code == 422


def test_split_range_returns_one_pdf_and_default_split_returns_a_zip(client):
    ranged = client.post(
        "/api/tools/split",
        files={"file": _pdf_file("doc.pdf", ["one", "two", "three"])},
        data={"ranges": "1-1"},
    )
    body, downloaded = _completed_download(client, ranged)
    assert body["options"]["ranges"] == ["1-1"]
    assert page_count(downloaded) == 1
    assert "one" in page_text(downloaded)

    zipped = client.post(
        "/api/tools/split",
        files={"file": _pdf_file("doc.pdf", ["one", "two"])},
    )
    body, payload = _completed_download(client, zipped)
    assert payload.startswith(b"PK")
    meta = client.get(f"/api/files/{body['output_file_id']}")
    assert meta.json()["mime_type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = sorted(archive.namelist())
        assert names == ["part1.pdf", "part2.pdf"]
        assert "one" in page_text(archive.read("part1.pdf"))
        assert "two" in page_text(archive.read("part2.pdf"))


def test_split_invalid_range_fails_the_job(client):
    response = client.post(
        "/api/tools/split",
        files={"file": _pdf_file("doc.pdf", ["only"])},
        data={"ranges": "abc"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_message"]
    assert body["output_file_id"] is None


def test_compress_returns_a_pdf_and_stats(client):
    response = client.post(
        "/api/tools/compress",
        files={"file": _pdf_file("doc.pdf", ["compress me"])},
        data={"quality": "low"},
    )
    body, downloaded = _completed_download(client, response)
    assert downloaded.startswith(b"%PDF")
    stats = body["options"]["stats"]
    assert stats["quality"] == "low"
    assert stats["original_size"] > 0
    assert stats["compressed_size"] > 0
    assert stats["reduction_percent"] >= 0


def test_rotate_changes_page_rotation(client):
    response = client.post(
        "/api/tools/rotate",
        files={"file": _pdf_file("doc.pdf", ["upright"])},
        data={"angle": "90", "pages": "all"},
    )
    body, downloaded = _completed_download(client, response)
    assert body["operation"] == "rotate"
    assert page_rotation(downloaded) == 90
    assert "upright" in page_text(downloaded)
    meta = client.get(f"/api/files/{body['output_file_id']}")
    assert meta.json()["original_filename"] == "rotated.pdf"


def test_rotate_rejects_an_invalid_angle_and_a_corrupt_pdf(client):
    bad_angle = client.post(
        "/api/tools/rotate",
        files={"file": _pdf_file("doc.pdf", ["upright"])},
        data={"angle": "45"},
    )
    assert bad_angle.status_code == 201, bad_angle.text
    angle_body = bad_angle.json()
    assert angle_body["status"] == "failed"
    assert "Angle" in angle_body["error_message"]

    corrupt = client.post(
        "/api/tools/rotate",
        files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
        data={"angle": "90"},
    )
    assert corrupt.status_code == 201, corrupt.text
    corrupt_body = corrupt.json()
    assert corrupt_body["status"] == "failed"
    assert corrupt_body["error_message"]
    assert corrupt_body["output_file_id"] is None


def test_organize_reorders_pages_and_rejects_bad_json(client):
    response = client.post(
        "/api/tools/organize",
        files={"file": _pdf_file("doc.pdf", ["FIRST", "SECOND", "THIRD"])},
        data={"page_order": "[3, 1]"},
    )
    _, downloaded = _completed_download(client, response)
    assert page_count(downloaded) == 2
    assert "THIRD" in page_text(downloaded, 0)
    assert "FIRST" in page_text(downloaded, 1)

    invalid = client.post(
        "/api/tools/organize",
        files={"file": _pdf_file("doc.pdf", ["FIRST"])},
        data={"page_order": "not-json"},
    )
    assert invalid.status_code == 422
    assert "page_order" in invalid.json()["detail"]


def test_watermark_and_page_numbers_are_embedded(client):
    watermarked = client.post(
        "/api/tools/watermark",
        files={"file": _pdf_file("doc.pdf", ["body copy"])},
        data={"text": "SDET-MARK", "font_size": "24", "opacity": "1", "angle": "0"},
    )
    _, watermark_pdf = _completed_download(client, watermarked)
    assert "SDET-MARK" in page_text(watermark_pdf)
    assert "body copy" in page_text(watermark_pdf)

    numbered = client.post(
        "/api/tools/page-numbers",
        files={"file": _pdf_file("doc.pdf", ["body copy"])},
        data={"start_number": "42", "position": "bottom-center"},
    )
    _, numbered_pdf = _completed_download(client, numbered)
    assert "42" in page_text(numbered_pdf)


def test_images_to_pdf_and_pdf_to_images(client):
    images = client.post(
        "/api/tools/images-to-pdf",
        files=[
            ("files", ("red.png", png_bytes((200, 0, 0)), "image/png")),
            ("files", ("blue.png", png_bytes((0, 0, 200)), "image/png")),
        ],
    )
    _, image_pdf = _completed_download(client, images)
    assert image_pdf.startswith(b"%PDF")
    assert page_count(image_pdf) == 2

    rendered = client.post(
        "/api/tools/pdf-to-images",
        files={"file": _pdf_file("doc.pdf", ["picture me"])},
        data={"format": "png"},
    )
    body, download = _completed_download(client, rendered)
    assert download.startswith(b"\x89PNG")
    meta = client.get(f"/api/files/{body['output_file_id']}")
    assert meta.json()["mime_type"] == "image/png"


def test_summarize_uses_mocked_openai_and_falls_back_when_it_fails(client, monkeypatch):
    calls = []

    def fake_chat(messages, **kwargs):
        calls.append(messages)
        return MOCK_SUMMARY

    monkeypatch.setattr("app.services.summarize_service.chat_complete", fake_chat)
    response = client.post(
        "/api/tools/summarize",
        files={"file": _pdf_file("doc.pdf", ["The zebra treaty of 1842 remains unsigned."])},
    )
    body = _completed(response)
    # Summarize stores the text result on the job; there is no output file.
    assert body["output_file_id"] is None
    result = body["options"]["result"]
    assert result["summary"] == MOCK_SUMMARY
    assert "MOCK_SUMMARY_ALPHA_9f3c" in result["summary"]
    assert result["page_count"] == 1
    assert result["word_count"] > 0
    assert calls
    sent = " ".join(message["content"] for message in calls[-1])
    assert "zebra treaty" in sent

    def explode(messages, **kwargs):
        calls.append(messages)
        raise RuntimeError("insufficient_quota: billing hard limit")

    monkeypatch.setattr("app.services.summarize_service.chat_complete", explode)
    fallback = client.post(
        "/api/tools/summarize",
        files={"file": _pdf_file("doc.pdf", ["The zebra treaty of 1842 remains unsigned."])},
    )
    assert fallback.status_code == 201, fallback.text
    fallback_body = fallback.json()
    assert fallback_body["status"] == "completed", fallback_body
    summary = fallback_body["options"]["result"]["summary"]
    assert "MOCK_SUMMARY_ALPHA_9f3c" not in summary
    assert "zebra treaty" in summary
    assert "Offline" in summary


def test_summarize_blank_pdf_fails(client, monkeypatch):
    def should_not_run(messages, **kwargs):
        raise AssertionError("OpenAI must not be called when the PDF has no text")

    monkeypatch.setattr("app.services.summarize_service.chat_complete", should_not_run)
    response = client.post(
        "/api/tools/summarize",
        files={"file": _pdf_file("blank.pdf", [" "])},
    )
    # A whitespace-only page has no extractable text after strip().
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "failed"
    assert "No readable text" in body["error_message"]


def test_ocr_records_the_ocrmypdf_command_and_failure(client, monkeypatch):
    captured = {}

    def fake_which(name):
        if name == "ocrmypdf":
            return "/usr/bin/ocrmypdf"
        return shutil.which(name)

    def fake_run(cmd, capture_output, text, timeout):
        captured["cmd"] = list(cmd)
        captured["timeout"] = timeout
        shutil.copyfile(cmd[-2], cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("app.services.ocr_service.shutil.which", fake_which)
    monkeypatch.setattr("app.services.ocr_service.subprocess.run", fake_run)

    response = client.post(
        "/api/tools/ocr",
        files={"file": _pdf_file("scan.pdf", ["already text"])},
    )
    _, downloaded = _completed_download(client, response)
    assert downloaded.startswith(b"%PDF")
    assert captured["cmd"][0] == "ocrmypdf"
    assert "--skip-text" in captured["cmd"]
    assert captured["cmd"][-1].endswith("_ocr.pdf")
    assert captured["timeout"] == 600

    def fail_run(cmd, capture_output, text, timeout):
        return subprocess.CompletedProcess(cmd, 3, stdout="", stderr="tesseract exploded")

    monkeypatch.setattr("app.services.ocr_service.subprocess.run", fail_run)
    failed = client.post(
        "/api/tools/ocr",
        files={"file": _pdf_file("scan.pdf", ["already text"])},
    )
    assert failed.status_code == 201, failed.text
    body = failed.json()
    assert body["status"] == "failed"
    assert "tesseract exploded" in body["error_message"]
