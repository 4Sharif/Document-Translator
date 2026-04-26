"""
Document Translator — FastAPI backend
Accepts a .pptx upload with source/target language codes,
translates slide text, and returns the rebuilt file.
"""

from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import json
import os
import time
import logging
import tempfile
import shutil

from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.pptx_pipeline import validate_pptx, extract_text, rebuild_pptx
from app.translate_service import translate_texts, lang_name
from app.preview_service import (
    create_translated_artifact_path,
    convert_pptx_to_pdf,
    register_preview_result,
    get_preview_record,
    PreviewError,
)
from app.validation import (
    validate_file_type,
    validate_file_size,
    validate_extracted_text,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Document Translator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Translate-Time",
        "X-Segments",
        "X-Provider",
        "X-Slide-Count",
        "X-Source-Lang",
        "X-Target-Lang",
        "X-Preview-Available",
        "X-Preview-Url",
        "X-Preview-Error",
        "Content-Disposition",
    ],
)

_LANGUAGES_PATH = Path(__file__).resolve().parent.parent.parent / "frontend" / "shared" / "languages.json"
_SUPPORTED_CODES: set[str] = set()


def _load_languages() -> None:
    global _SUPPORTED_CODES
    with open(_LANGUAGES_PATH) as f:
        _SUPPORTED_CODES = {entry["code"] for entry in json.load(f)}


_load_languages()


@app.post("/api/translate")
async def translate(
    file: UploadFile = File(...),
    source_lang: str = Form(...),
    target_lang: str = Form(...),
):
    validate_file_type(file.filename)

    if source_lang != "auto" and source_lang not in _SUPPORTED_CODES:
        raise HTTPException(400, f"Unsupported language code: {source_lang}")
    if target_lang not in _SUPPORTED_CODES:
        raise HTTPException(400, f"Unsupported language code: {target_lang}")

    contents = await file.read()
    validate_file_size(len(contents))

    start = time.time()

    tmp_in = Path(tempfile.mktemp(suffix=".pptx"))
    tmp_out = Path(tempfile.mktemp(suffix=".pptx"))

    try:
        tmp_in.write_bytes(contents)

        validate_pptx(tmp_in)
        text_map = extract_text(tmp_in)
        validate_extracted_text(text_map)

        originals = [entry["text"] for entry in text_map]
        translated, detected_lang = translate_texts(originals, source_lang, target_lang)

        for entry, new_text in zip(text_map, translated):
            entry["translated"] = new_text

        rebuild_pptx(tmp_in, tmp_out, text_map)

        if not tmp_out.exists() or tmp_out.stat().st_size == 0:
            raise HTTPException(
                500, "Translation completed but the output file is missing or empty."
            )

        elapsed = round(time.time() - start, 2)
        out_name = file.filename.rsplit(".", 1)[0] + f"_{target_lang}.pptx"
        slide_count = max((e["slide"] for e in text_map), default=-1) + 1
        provider = os.getenv("TRANSLATION_PROVIDER", "azure").lower()

        preview_token, stored_out = create_translated_artifact_path(file.filename, target_lang)
        shutil.move(str(tmp_out), str(stored_out))

        preview_pdf = None
        preview_error = None
        try:
            preview_pdf = convert_pptx_to_pdf(stored_out)
        except PreviewError as exc:
            preview_error = str(exc)

        register_preview_result(
            token=preview_token,
            translated_pptx=stored_out,
            preview_pdf=preview_pdf,
            preview_error=preview_error,
        )

        actual_source = detected_lang if detected_lang else source_lang
        source_display = lang_name(actual_source)
        if source_lang == "auto" and detected_lang:
            source_display = f"Detected: {source_display}"

        cleanup = BackgroundTask(_cleanup_temps, tmp_in)

        return FileResponse(
            path=str(stored_out),
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            filename=out_name,
            headers={
                "X-Translate-Time": str(elapsed),
                "X-Segments": str(len(originals)),
                "X-Provider": provider,
                "X-Slide-Count": str(slide_count),
                "X-Source-Lang": source_display,
                "X-Target-Lang": lang_name(target_lang),
                "X-Preview-Available": "true" if preview_pdf else "false",
                "X-Preview-Url": f"/api/preview/{preview_token}",
                "X-Preview-Error": preview_error or "",
            },
            background=cleanup,
        )
    except HTTPException:
        _cleanup_temps(tmp_in, tmp_out)
        raise
    except Exception as exc:
        logger.exception("Unhandled error during translation")
        _cleanup_temps(tmp_in, tmp_out)
        raise HTTPException(
            500,
            "An unexpected error occurred during translation. "
            "Please try again or contact support.",
        )


@app.get("/api/preview/{preview_token}")
async def get_preview(preview_token: str):
    record = get_preview_record(preview_token)
    if not record:
        raise HTTPException(404, "Preview not found. Please re-run translation.")

    if not record.preview_available or not record.preview_pdf:
        if record.preview_error:
            raise HTTPException(409, record.preview_error)
        raise HTTPException(409, "Preview is not available for this translated file.")

    if not record.preview_pdf.exists() or record.preview_pdf.stat().st_size == 0:
        raise HTTPException(410, "Preview file is missing. Please re-run translation.")

    inline_name = record.preview_pdf.name.replace('"', "")
    return FileResponse(
        path=str(record.preview_pdf),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{inline_name}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/pptx-info")
async def pptx_info(file: UploadFile = File(...)):
    validate_file_type(file.filename)

    contents = await file.read()
    validate_file_size(len(contents))

    tmp = Path(tempfile.mktemp(suffix=".pptx"))
    try:
        tmp.write_bytes(contents)
        from pptx import Presentation

        prs = Presentation(str(tmp))
        return {"slides": len(prs.slides)}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "Could not read .pptx file.")
    finally:
        tmp.unlink(missing_ok=True)


def _cleanup_temps(*paths: Path) -> None:
    for p in paths:
        p.unlink(missing_ok=True)
