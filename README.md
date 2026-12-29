# LMS | AI-powered learning workspace

A runnable implementation of the résumé project: teacher and student portals, PDF study tools, course assignments, and teacher-reviewed answer sheets. This is a local prototype, not a copy of the original deployment.

## Start on Windows (VS Code / PowerShell)

1. Extract `LMS.zip` and open the extracted `LMS` folder in VS Code.
2. Open **Terminal → New Terminal**. Run:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe setup_lms.py demo
   .\.venv\Scripts\python.exe -m uvicorn app:app
   ```

3. Open <http://127.0.0.1:8000>. Sign in as `student@demo.local` or `teacher@demo.local`. Both demo passwords are `LocalDemo2026!`. Stop the server with Ctrl+C.

On macOS/Linux, use `python3 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. The demo works without a cloud API key. The FastAPI API reference is at <http://127.0.0.1:8000/docs>; browser mutations require the `X-LMS-Client: 1` header.

## Five-minute demo

1. **Student:** Open **Machine Learning Basics**. Under **Model Generalization · Notes**, click **Study PDF**. Ask “What is overfitting?” and inspect PDF page 1. Try Summary and Study Guide.
2. **Student:** Submit an assignment answer. Type a response or upload `samples/answer-sheet.png`.
3. **Teacher:** In a private/incognito window or after signing out, open the same course → **Review submissions**. For a scan, use **Read scan with OCR** if an OCR provider is available, or enter the transcription manually. Compare the scan with the text before you proceed.
4. **Teacher:** Choose **Check against rubric**, inspect the matching passages, then **Use as editable draft** if appropriate. Edit marks and feedback, click **Publish feedback** and confirm. The score is always set by the teacher.
5. **Student:** Reopen the course. The published score and feedback appear on the assignment. A teacher can also create a second course and use its join code on the student account.

## Turn on optional local models

Without Ollama the app retrieves keyword passages, produces a short extractive overview or simple study guide, and offers a rubric checklist for teacher feedback. The offline search returns excerpts, not a generated answer.

To enable LLM answers, summaries, guides and feedback drafts, install and run [Ollama](https://ollama.com/), then run these before starting Uvicorn in the same PowerShell window:

```powershell
ollama pull qwen2.5:3b
$env:LMS_OLLAMA_MODEL = "qwen2.5:3b"
```

To also enable hybrid search (keyword + semantic retrieval):

```powershell
ollama pull embeddinggemma
$env:LMS_EMBED_MODEL = "embeddinggemma"
```

The first query on a document embeds its chunks; the app keeps a small in-memory cache. For documents over 160 chunks, and if the embedding service fails, it uses keyword retrieval. The similarity cutoff is heuristic. The LLM sees short excerpts and page numbers, not the whole document; summaries are of selected excerpts, not an exhaustive page-by-page review. Always check evidence and model-written feedback. Live Ollama quality was not verified in this build.

## Turn on OCR (Google Gemini free tier or local Tesseract)

### Option A: Google Gemini Vision (Recommended for handwritten notebooks & answer sheets)

1. Create a free API key in [Google AI Studio](https://aistudio.google.com/apikey) (no credit card required for the free rate-limited tier).
2. Copy `.env.example` to `.env` in the `LMS` folder and paste your key:

   ```dotenv
   GEMINI_API_KEY=your_google_ai_studio_key
   ```

   *(Or set `$env:GEMINI_API_KEY = "your_key"` in PowerShell before starting Uvicorn.)*

You can also run OCR directly from the command line on any notebook photo or answer sheet:

```powershell
python ocr.py samples/answer-sheet.png
python ocr.py path/to/notebook.jpg --mode notebook
```

### Option B: Local Tesseract fallback (Printed text, offline)

Install Tesseract with its English language data. If it isn’t on PATH, set the variable below to the real executable path before starting Uvicorn:

```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
```

OCR supports PNG, JPEG, WebP (and PDF in the standalone quick OCR & CLI), up to 8 MiB. Always review transcriptions manually before publishing grades. PDF study materials must have selectable text; OCR scanned study PDFs separately first. PDFs are limited to 8 MiB and 60 pages.

## How the code works

| File | Responsibility |
|---|---|
| `app.py` | FastAPI routes, role and course access, SQLite, PDF extraction, retrieval and review |
| `ocr.py` | Google Gemini OCR for notebooks/answer sheets, local Tesseract fallback, and CLI tool |
| `static/index.html`, `static/style.css`, `static/app.js` | Browser dashboard and API calls |
| `setup_lms.py` | Seed a fictional demo course or create a local account |
| `tests/test_lms.py` | Access boundaries, course join, PDF retrieval, assignment flow, OCR, simulated model calls |

**Study flow:** browser → FastAPI → course-access check → chunk the selected PDF by page → rank matches → return page excerpts; with Ollama enabled, generate a response from those excerpts.  
**Review flow:** student submits text/scan → SQLite → teacher verifies OCR → optional feedback draft → teacher publishes → score and feedback visible to that student.

This build uses **FastAPI, SQLite and HTML/CSS/JS** with optional **Ollama and Tesseract**. It does not use the résumé's Groq, MongoDB, LangChain or ChromaDB stack. There are no measured time-saving claims in this build. It is not deployed and has no integration with Wix or TrustLens.

### Local accounts and data

To use non-demo accounts, start with a separate database (set `LMS_DB` before invoking setup and Uvicorn), and add accounts with `python setup_lms.py user teacher teacher@example.com "Teacher Name"` and `python setup_lms.py user student student@example.com "Student Name"`, using the virtual environment Python. Without `LMS_DB`, the database is `data/lms.sqlite3`. Do not expose the demo server or upload real student data. Public use needs deployment hardening, account management and rate limits, secure storage/retention, and HTTPS with `LMS_SECURE_COOKIE=1`.

### Tests

Install Pillow for the OCR test fixture, then run:

```powershell
.\.venv\Scripts\python.exe -m pip install Pillow
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The OCR test expects Tesseract and a DejaVu Sans font; it skips when either is unavailable. Model integration tests are simulated and do not download models.


## Local assessment workflow

Use the teacher and student links on the home page to sign up or log in. Teachers create courses and share the join code. Post a question with up to 20 short, equally weighted rubric criteria, one per line. Students can submit once per assignment with text, a PNG, JPEG or WebP image up to 8 MiB, or both.

For images, review the original and correct the OCR before checking. Auto mode prefers configured Gemini (cloud), then Tesseract, then Windows OCR via windows_ocr.ps1 using an installed recognition language. For private local processing leave GEMINI_API_KEY unset. Printed text is the tested use case. Save private transcript retains corrections for an unpublished submission.

Check against rubric uses the existing NumPy and tokenizers packages with the local sentence-transformers/all-MiniLM-L6-v2 snapshot. To select it explicitly, point LMS_MINILM_DIR at the folder containing model.safetensors and tokenizer.json. No model downloads occur. Set OPENBLAS_NUM_THREADS=1 for short sequences. Missing resources leave manual review available.

rubric_ai.py runs the encoder locally. It compares individual and adjacent passages to criteria, preferring matching key terms. Cosine similarity below 0.28 earns zero, below 0.50 earns one and higher values earn two provisional points. Heuristic caps flag weak question matches, copied instructions, negation and missing named validation methods. The normalized score and feedback are advisory. They can miss contradictions, subject-specific errors or valid paraphrases. Numerical weights in rubric prose are not interpreted. The checker accepts up to 100 short answer lines with at most 256 tokens per passage. Publishing requires a teacher decision. Public deployment would also require teacher identity verification, since this local demo allows self-registration.
