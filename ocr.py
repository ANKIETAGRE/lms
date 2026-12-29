"""OCR service for reading handwritten notebooks, answer sheets, and printed scans.

Uses the Google Gemini API (free tier via Google AI Studio) as the primary engine
for handwritten and lined-paper scans, with optional fallback to local Tesseract.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import httpx

ROOT = Path(__file__).parent
DEFAULT_GEMINI_MODELS = (
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
)
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_TRANSCRIPT_CHARS = 16000

PROMPTS = {
    "answer_sheet": (
        "You are an exact OCR transcription engine for student exam answer sheets. "
        "Transcribe all handwritten and printed text visible in the image accurately.\n"
        "Rules:\n"
        "- Return ONLY the transcribed text, with no commentary, headings, or markdown code fences.\n"
        "- Preserve question numbers, sub-parts (a, b, 1, 2), bullet points, and line breaks.\n"
        "- Do NOT answer the questions, correct spelling/grammar, grade the work, or fill in missing steps.\n"
        "- Ignore crossed-out or scribbled-out words unless nothing else is written.\n"
        "- Write mathematical equations and symbols clearly in plain text (or standard notation like x^2, >=, sqrt()).\n"
        "- If a word or symbol is truly unreadable, write [illegible] instead of guessing."
    ),
    "notebook": (
        "You are an exact OCR transcription engine for handwritten notebook pages. "
        "Transcribe all handwritten and printed notes visible on the page accurately, including ruled/grid paper notes.\n"
        "Rules:\n"
        "- Return ONLY the transcribed text, with no commentary or markdown code fences.\n"
        "- Preserve headings, dates, numbered lists, bullet points, margin notes, and paragraph breaks.\n"
        "- Do NOT summarize, rewrite, or correct spelling/grammar.\n"
        "- Ignore crossed-out text.\n"
        "- Write formulas and symbols clearly.\n"
        "- If a word is genuinely unreadable, write [illegible] instead of guessing."
    ),
}

_discovered_model: str | None = None


class OCRError(Exception):
    """Error raised when OCR configuration or extraction fails."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def load_dotenv(env_path: Path | None = None) -> None:
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    path = env_path or (ROOT / ".env")
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def get_gemini_api_key() -> str:
    """Return configured Gemini API key from environment or local .env."""
    load_dotenv()
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def detect_mime(raw: bytes) -> str | None:
    """Detect supported image or PDF MIME type from file magic bytes."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def _clean_model_name(name: str) -> str:
    name = name.strip()
    return name[7:] if name.startswith("models/") else name


def _model_rank(name: str) -> tuple[int, tuple[int, ...], int]:
    """Rank available Gemini Flash models so newer stable Flash variants come first."""
    lower = name.lower()
    # Extract numeric version components like (3, 8) from gemini-3.8-flash.
    nums = tuple(int(part) for part in re.findall(r"\d+", lower)[:3])
    is_lite = 0 if "lite" not in lower else -1
    is_preview = -1 if any(tag in lower for tag in ("preview", "exp", "experimental")) else 0
    return (is_preview, nums, is_lite)


def _discover_flash_model(client: httpx.Client, api_key: str) -> str | None:
    """Query the Gemini models endpoint to find an active Flash model supporting generateContent."""
    try:
        resp = client.get(
            f"{GEMINI_BASE_URL}/models",
            headers={"x-goog-api-key": api_key},
        )
        if resp.status_code != 200:
            return None
        models = resp.json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return None

    candidates = []
    for item in models:
        name = _clean_model_name(item.get("name", ""))
        methods = item.get("supportedGenerationMethods") or []
        lower = name.lower()
        if (
            "generateContent" in methods
            and "flash" in lower
            and not any(bad in lower for bad in ("tts", "image", "audio", "embedding", "live"))
        ):
            candidates.append(name)

    if not candidates:
        return None
    candidates.sort(key=_model_rank, reverse=True)
    return candidates[0]


def _call_gemini_generate(
    client: httpx.Client,
    api_key: str,
    model: str,
    prompt: str,
    mime: str,
    b64_data: str,
) -> httpx.Response:
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": b64_data}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 4096,
        },
    }
    return client.post(
        f"{GEMINI_BASE_URL}/models/{model}:generateContent",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        json=payload,
    )


def _extract_gemini_error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error", {})
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
    except ValueError:
        pass
    return resp.text[:300].strip() or f"HTTP {resp.status_code}"


def extract_with_gemini(
    raw: bytes,
    mime: str | None = None,
    mode: str = "answer_sheet",
    api_key: str | None = None,
    model: str | None = None,
    timeout: float = 45.0,
) -> dict[str, str]:
    """Transcribe notebook or answer-sheet text using the Google Gemini API."""
    global _discovered_model

    key = (api_key if api_key is not None else get_gemini_api_key()).strip()
    if not key:
        raise OCRError(
            503,
            "GEMINI_API_KEY is not set. Get a free key from Google AI Studio and add it to .env or $env:GEMINI_API_KEY.",
        )

    resolved_mime = mime or detect_mime(raw)
    if not resolved_mime:
        raise OCRError(400, "Unsupported scan format. Use PNG, JPEG, WebP, or PDF.")

    prompt = PROMPTS.get(mode, PROMPTS["answer_sheet"])
    b64_data = base64.b64encode(raw).decode("ascii")

    explicit_model = (model or os.getenv("GEMINI_OCR_MODEL") or "").strip()
    if explicit_model:
        models_to_try = [_clean_model_name(explicit_model)]
    elif _discovered_model:
        models_to_try = [_discovered_model]
    else:
        models_to_try = list(DEFAULT_GEMINI_MODELS)

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = None
            used_model = models_to_try[0]
            tried: set[str] = set()

            for candidate in models_to_try:
                tried.add(candidate)
                used_model = candidate
                resp = _call_gemini_generate(client, key, candidate, prompt, resolved_mime, b64_data)
                if resp.status_code != 404:
                    break

            # If default candidates returned 404 and no explicit model was pinned, query active models.
            if resp is not None and resp.status_code == 404 and not explicit_model:
                discovered = _discover_flash_model(client, key)
                if discovered and discovered not in tried:
                    used_model = discovered
                    resp = _call_gemini_generate(client, key, discovered, prompt, resolved_mime, b64_data)
                    if resp.status_code == 200:
                        _discovered_model = discovered
            elif resp is not None and resp.status_code == 200 and not explicit_model:
                _discovered_model = used_model
    except httpx.TimeoutException as exc:
        raise OCRError(504, "Google Gemini OCR timed out. Please try again.") from exc
    except httpx.HTTPError as exc:
        raise OCRError(502, f"Could not reach Google Gemini API: {exc}") from exc

    assert resp is not None
    if resp.status_code == 429:
        raise OCRError(429, "Google Gemini free-tier rate limit reached. Wait a moment and try again.")
    if resp.status_code in (401, 403):
        raise OCRError(502, f"Google Gemini API key was rejected: {_extract_gemini_error_message(resp)}")
    if resp.status_code == 400:
        detail = _extract_gemini_error_message(resp)
        if "api key" in detail.lower():
            raise OCRError(502, f"Google Gemini API key is invalid: {detail}")
        raise OCRError(422, f"Gemini could not process this scan: {detail}")
    if resp.status_code >= 400:
        raise OCRError(502, f"Google Gemini OCR failed ({resp.status_code}): {_extract_gemini_error_message(resp)}")

    try:
        body = resp.json()
    except ValueError as exc:
        raise OCRError(502, "Google Gemini returned an invalid JSON response.") from exc

    candidates = body.get("candidates") or []
    if not candidates:
        block_reason = (body.get("promptFeedback") or {}).get("blockReason")
        if block_reason:
            raise OCRError(422, f"Scan could not be transcribed ({block_reason}). Transcribe manually.")
        return {"text": "", "provider": "gemini", "model": used_model}

    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
    return {
        "text": text[:MAX_TRANSCRIPT_CHARS],
        "provider": "gemini",
        "model": used_model,
    }


def extract_with_tesseract(raw: bytes) -> dict[str, str]:
    """Transcribe a scan locally using Tesseract OCR if installed."""
    binary = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not binary:
        raise OCRError(503, "Tesseract not installed. Set GEMINI_API_KEY in .env or install Tesseract.")
    try:
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "scan"
            p.write_bytes(raw)
            out = subprocess.run(
                [binary, str(p), "stdout", "-l", "eng", "--psm", "6"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                check=True,
            )
    except (OSError, subprocess.SubprocessError) as exc:
        raise OCRError(422, "OCR couldn’t read the scan. Transcribe manually.") from exc

    return {
        "text": out.stdout.strip()[:MAX_TRANSCRIPT_CHARS],
        "provider": "tesseract",
        "model": "tesseract",
    }


def _windows_ocr(path=None):
    script = Path(__file__).with_name("windows_ocr.ps1").read_text("utf-8-sig")
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "LMS_OCR_INPUT": str(path or "")},
        capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=30,
    ).stdout.strip()


@lru_cache(maxsize=1)
def windows_language():
    if os.name != "nt":
        return ""
    try:
        return _windows_ocr()
    except (OSError, subprocess.SubprocessError):
        return ""


def extract_with_windows(raw):
    if detect_mime(raw) not in ("image/png", "image/jpeg", "image/webp"):
        raise OCRError(400, "Windows OCR requires an image. Export the page as a PNG or JPEG.")
    if not windows_language():
        raise OCRError(503, "Windows OCR unavailable. Enter the text manually.")
    try:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scan"
            path.write_bytes(raw)
            text = _windows_ocr(path)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OCRError(422, "Windows could not read this scan. Try a smaller PNG or JPEG, or transcribe manually.") from exc
    if len(text) > MAX_TRANSCRIPT_CHARS:
        raise OCRError(422, "Transcript too long. Use a shorter scan.")
    return {"provider":"windows", "model":windows_language(), "text":text}


def extract_text(
    raw: bytes,
    mime: str | None = None,
    provider: str = "auto",
    mode: str = "answer_sheet",
) -> dict[str, str]:
    """Run OCR on raw image/PDF bytes using the requested or available provider."""
    provider = (provider or "auto").strip().lower()
    if provider == "gemini":
        return extract_with_gemini(raw, mime=mime, mode=mode)
    if provider == "tesseract":
        return extract_with_tesseract(raw)
    if provider == "windows":
        return extract_with_windows(raw)
    if provider != "auto":
        raise OCRError(400, "Unsupported OCR provider. Choose auto, gemini, tesseract or windows.")

    if get_gemini_api_key():
        return extract_with_gemini(raw, mime=mime, mode=mode)
    if os.getenv("TESSERACT_CMD") or shutil.which("tesseract"):
        return extract_with_tesseract(raw)
    if windows_language():
        return extract_with_windows(raw)
    raise OCRError(
        503,
        "No OCR engine configured. Add a free GEMINI_API_KEY from Google AI Studio to .env (or install Tesseract).",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read text from notebook photos or answer sheets using Google Gemini OCR (or local Tesseract).",
    )
    parser.add_argument("image", type=Path, help="Path to PNG, JPEG, WebP, or PDF scan")
    parser.add_argument(
        "--mode",
        choices=["answer_sheet", "notebook"],
        default="answer_sheet",
        help="Prompt preset tuned for exam answer sheets or handwritten notebooks",
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "gemini", "tesseract", "windows"],
        default="auto",
        help="OCR provider to use (default: auto, preferring Gemini when GEMINI_API_KEY is set)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output with provider/model metadata")
    args = parser.parse_args(argv)

    if not args.image.is_file():
        print(f"File not found: {args.image}", file=sys.stderr)
        return 1

    raw = args.image.read_bytes()
    try:
        result = extract_text(raw, provider=args.provider, mode=args.mode)
    except OCRError as exc:
        print(f"OCR error ({exc.status_code}): {exc.message}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
