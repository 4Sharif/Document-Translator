# Document Translator

Document Translator is a web application designed to translate PowerPoint presentations (`.pptx`) across different languages while preserving slide structure, formatting, and visual layout. It supports both cloud translation APIs and local LLM backends with automated server-side preview generation.

## Features

- **Format Preservation**: Extracts and translates text runs while maintaining slide hierarchy, shape positions, and styling.
- **Batch Processing**: Upload and process up to 5 `.pptx` decks simultaneously with individual file progress and error reporting.
- **Dual Translation Backends**: Switch between cloud-based Azure Translator and offline/local models via LM Studio.
- **In-App PDF Preview**: Headless LibreOffice conversion pipeline generates instant in-browser slide previews before downloading.
- **Direct Export**: Download translated presentations directly with target-language localized naming.

## Architecture & System Design

### Translation & Rendering Pipeline

1. **Extraction**: `python-pptx` parses the `.pptx` XML tree to extract text segments while cataloging shape indices and run metadata.
2. **Translation Dispatch**: Segments are batched and routed to the configured provider (`Azure Translator` or `LM Studio`).
3. **Reconstruction**: Translated text runs are re-injected into a cloned copy of the original XML structure to preserve non-text attributes.
4. **Async Preview Generation**: LibreOffice converts the translated output to PDF in a headless background worker, generating a tokenized stream for the frontend viewer.

### Project Structure

```text
Document-Translator/
├── backend/
│   ├── app/
│   │   ├── cs_glossary.py        # Technical terminology preservation
│   │   ├── dense_format.py       # Layout and spacing adjustments
│   │   ├── main.py               # FastAPI application and route handlers
│   │   ├── pptx_pipeline.py      # Presentation parsing and reconstruction
│   │   ├── preview_service.py    # Headless LibreOffice PDF conversion
│   │   ├── tech_protect.py       # Code/syntax protection filters
│   │   ├── translate_azure.py    # Azure Cognitive Services client
│   │   ├── translate_lmstudio.py # Local LLM OpenAI-compatible client
│   │   ├── translate_service.py  # Unified translation interface
│   │   └── validation.py         # File type, size, and payload validation
│   ├── .env                      # Environment configuration
│   └── requirements.txt          # Python dependencies
└── frontend/
    ├── css/
    │   └── styles.css            # Application styling
    ├── images/                   # UI assets and diagrams
    ├── js/
    │   ├── app.js                # UI state and upload orchestration
    │   └── i18n.js               # Frontend localization
    ├── shared/
    │   └── languages.json        # Supported language definitions
    └── index.html                # Single-page interface
```

## Tech Stack

- **Backend**: FastAPI, Uvicorn, Python 3.9+
- **Document Processing**: `python-pptx`, LibreOffice (Headless CLI)
- **Translation Services**: Azure Cognitive Services Translator, LM Studio (Local OpenAI-compatible API)
- **Frontend**: HTML5, CSS3, JavaScript

## API

The FastAPI backend exposes the following REST endpoints:

- `POST /api/pptx-info`  
  Inspects an uploaded `.pptx` file and returns slide count and structural metadata.
- `POST /api/translate`  
  Processes and translates presentation files; returns the reconstructed `.pptx` file along with translation performance metrics (`X-Translate-Time`, `X-Segments`, `X-Slide-Count`, `X-Preview-Available`) in response headers.
- `GET /api/preview/{preview_token}`  
  Streams generated PDF previews inline for browser rendering.

## Current Limitations

- **Presentation Scope**: Supports PowerPoint (`.pptx`) only; no support for Word documents, raw PDFs, or OCR on scanned slide images.
- **Preview Isolation**: PDF previews are generated on a per-file basis rather than merged batch previews.
- **Server Dependencies**: PDF preview generation requires LibreOffice installed on the host environment; translation and export remain functional even if preview generation fails.
- **Language Detection**: Automatic source-language detection (`auto`) is supported in Azure mode, but requires an explicit source language in LM Studio mode.

## Getting Started

### Prerequisites

- Python 3.9+
- LibreOffice (required on backend host for PDF preview generation)
- Azure Translator API credentials or a local LM Studio instance

### Installation

1. Clone the repository:

```bash
git clone https://github.com/yourusername/Document-Translator.git
cd Document-Translator
```

2. Set up the backend virtual environment:

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

3. Configure environment variables in `backend/.env`:

```env
TRANSLATION_PROVIDER=azure # or lmstudio

# Azure Translator
AZURE_TRANSLATOR_KEY=your_key_here
AZURE_TRANSLATOR_ENDPOINT=https://api.cognitive.microsofttranslator.com/
AZURE_TRANSLATOR_REGION=eastus

# LM Studio
LM_STUDIO_URL=http://localhost:1234/v1
LM_STUDIO_TIMEOUT=300
```

### Running

1. Start the FastAPI backend:

```bash
cd backend
source venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

2. Start the frontend static server:

```bash
cd frontend
python3 -m http.server 5173
```

3. Access the web interface at `http://127.0.0.1:5173`.
