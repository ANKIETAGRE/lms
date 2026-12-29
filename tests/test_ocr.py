import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

import ocr


PNG_HEADER = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_HEADER = b"\xff\xd8\xff\xe0" + b"\x00" * 16
WEBP_HEADER = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 8


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        if self._payload is None:
            raise ValueError("No JSON")
        return self._payload


class GeminiOCRTests(unittest.TestCase):
    def setUp(self):
        ocr._discovered_model = None

    def test_detect_mime(self):
        self.assertEqual(ocr.detect_mime(PNG_HEADER), "image/png")
        self.assertEqual(ocr.detect_mime(JPEG_HEADER), "image/jpeg")
        self.assertEqual(ocr.detect_mime(WEBP_HEADER), "image/webp")
        self.assertEqual(ocr.detect_mime(b"%PDF-1.4\n"), "application/pdf")
        self.assertIsNone(ocr.detect_mime(b"plain text"))

    def test_load_dotenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text('GEMINI_API_KEY="test-key-123"\n# comment\n', encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                ocr.load_dotenv(env_file)
                self.assertEqual(os.environ.get("GEMINI_API_KEY"), "test-key-123")

    def test_missing_key_raises_503(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(ocr, "load_dotenv"):
            with self.assertRaises(ocr.OCRError) as ctx:
                ocr.extract_with_gemini(PNG_HEADER, api_key="")
        self.assertEqual(ctx.exception.status_code, 503)

    def test_gemini_notebook_transcription_and_payload(self):
        captured = {}

        def fake_post(self_client, url, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return _FakeResponse(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "1. Overfitting happens when a model memorizes noise."}
                                ]
                            }
                        }
                    ]
                },
            )

        with patch.object(httpx.Client, "post", fake_post):
            res = ocr.extract_with_gemini(
                PNG_HEADER,
                mode="notebook",
                api_key="AIzaFakeKey",
                model="gemini-3.8-flash",
            )

        self.assertEqual(res["provider"], "gemini")
        self.assertEqual(res["model"], "gemini-3.8-flash")
        self.assertIn("Overfitting", res["text"])
        self.assertEqual(captured["headers"]["x-goog-api-key"], "AIzaFakeKey")
        self.assertEqual(captured["json"]["generationConfig"]["temperature"], 0.0)
        parts = captured["json"]["contents"][0]["parts"]
        self.assertIn("notebook", parts[0]["text"].lower())
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/png")

    def test_gemini_404_discovers_active_flash_model(self):
        calls = []

        def fake_post(self_client, url, headers=None, json=None):
            calls.append(url)
            if "gemini-3.9-flash" in url:
                return _FakeResponse(
                    200,
                    {"candidates": [{"content": {"parts": [{"text": "Q1: Validation split"}]}}]},
                )
            return _FakeResponse(404, {"error": {"message": "Model not found"}})

        def fake_get(self_client, url, headers=None):
            return _FakeResponse(
                200,
                {
                    "models": [
                        {
                            "name": "models/gemini-3.9-flash",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-3.9-flash-tts",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                },
            )

        with patch.dict(os.environ, {}, clear=True), patch.object(httpx.Client, "post", fake_post), patch.object(
            httpx.Client, "get", fake_get
        ):
            res = ocr.extract_with_gemini(PNG_HEADER, api_key="AIzaFakeKey")

        self.assertEqual(res["model"], "gemini-3.9-flash")
        self.assertEqual(res["text"], "Q1: Validation split")
        self.assertTrue(any("gemini-3.9-flash" in c for c in calls))

    def test_gemini_rate_limit_raises_429(self):
        def fake_post(self_client, url, headers=None, json=None):
            return _FakeResponse(429, {"error": {"message": "Quota exceeded"}})

        with patch.object(httpx.Client, "post", fake_post):
            with self.assertRaises(ocr.OCRError) as ctx:
                ocr.extract_with_gemini(PNG_HEADER, api_key="AIzaFakeKey", model="gemini-3.8-flash")
        self.assertEqual(ctx.exception.status_code, 429)

    def test_cli_outputs_extracted_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "sheet.jpg"
            img.write_bytes(JPEG_HEADER)
            with patch.object(
                ocr,
                "extract_text",
                return_value={"text": "Answer: Cross-validation", "provider": "gemini", "model": "gemini-3.8-flash"},
            ):
                exit_code = ocr.main([str(img), "--mode", "answer_sheet"])
        self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()
