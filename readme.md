# Document Translator

Document Translator is a web app that translates `.pptx` presentations while preserving slide structure and formatting as much as possible.

## Current Capabilities

- Upload and translate PowerPoint files (`.pptx` only)
- Single-file and multi-file translation (up to 5 files per run in UI)
- Batch processing with per-file success/failure handling
- Download translated `.pptx` outputs
- In-app PDF preview modal for translated decks (when backend preview conversion is available)
- Layout preservation is best-effort

## Current Limitations

- No PDF upload-to-translation pipeline yet
- No OCR/scanned document support
- Batch preview is per file (no merged batch preview)
- PDF preview depends on server-side conversion; translation/download should still work if preview fails
- `auto` source-language detection works with Azure mode, but not with LM Studio mode

## Tech Stack

- Frontend: static HTML/CSS/JS (`frontend/`)
- Backend: FastAPI (`backend/app/`)
- Translation providers:
  - Azure Translator
  - LM Studio (local/server-hosted model endpoint)
- Preview conversion: LibreOffice headless (server-side)

## Project Structure

```text
CapstoneProject/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── pptx_pipeline.py
│   │   ├── translate_service.py
│   │   ├── translate_azure.py
│   │   ├── translate_lmstudio.py
│   │   ├── preview_service.py
│   │   └── validation.py
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   ├── js/app.js
│   ├── js/i18n.js
│   └── shared/languages.json
```

## Dependencies

Backend Python packages (`backend/requirements.txt`):

- `fastapi`
- `uvicorn[standard]`
- `python-multipart`
- `python-pptx`
- `httpx`
- `python-dotenv`

Other runtime dependencies:

- LibreOffice (required on the backend host for PDF preview generation)
- Browser internet access for CDN-loaded JSZip in the frontend

Notes:

- End users do not need LibreOffice installed.
- Developers running preview locally do need LibreOffice available on the backend machine.

## Run Locally

1. Start backend:

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

2. Start frontend (static server):

```bash
cd frontend
python3 -m http.server 5173
```

3. Open:

- `http://127.0.0.1:5173`

## API Endpoints (Backend)

- `POST /api/pptx-info`  
  Returns slide count for a `.pptx` file.
- `POST /api/translate`  
  Returns translated `.pptx` and preview-related metadata in response headers.
- `GET /api/preview/{preview_token}`  
  Streams generated PDF preview (if available).