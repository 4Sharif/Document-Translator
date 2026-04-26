"""
Preview service for translated decks.

Responsibilities:
- Persist translated PPTX artifacts for the current backend session.
- Convert translated PPTX files to PDF using LibreOffice headless mode.
- Provide safe lookup for preview files by opaque token.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


class PreviewError(Exception):
    """Base preview exception with a user-safe error message."""


class PreviewUnavailableError(PreviewError):
    """Raised when preview conversion cannot run on this machine."""


class PreviewConversionError(PreviewError):
    """Raised when LibreOffice conversion fails for a specific file."""


@dataclass
class PreviewRecord:
    translated_pptx: Path
    preview_pdf: Path | None
    preview_available: bool
    preview_error: str | None
    created_at: float


_ARTIFACT_ROOT = Path(tempfile.gettempdir()) / "doc_translator_preview_artifacts"
_RETENTION_SECONDS = 6 * 60 * 60

_records: dict[str, PreviewRecord] = {}
_lock = threading.Lock()


LIBREOFFICE_PATHS = (
    "soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def _safe_stem(name: str) -> str:
    stem = Path(name).stem or "translated"
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", stem)
    return cleaned[:80] or "translated"


def _ensure_root() -> Path:
    _ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    return _ARTIFACT_ROOT


def _resolve_soffice() -> str | None:
    for candidate in LIBREOFFICE_PATHS:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
        if Path(candidate).exists():
            return candidate
    return None


def _cleanup_expired_locked(now: float) -> None:
    expired_tokens = [
        token
        for token, record in _records.items()
        if now - record.created_at > _RETENTION_SECONDS
    ]

    for token in expired_tokens:
        record = _records.pop(token, None)
        if not record:
            continue
        for path in (record.translated_pptx, record.preview_pdf):
            if path:
                path.unlink(missing_ok=True)
        job_dir = _ARTIFACT_ROOT / token
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)


def create_translated_artifact_path(original_name: str, target_lang: str) -> tuple[str, Path]:
    """Create a unique token and destination path for translated PPTX output."""
    token = uuid.uuid4().hex
    root = _ensure_root()
    job_dir = root / token
    job_dir.mkdir(parents=True, exist_ok=True)

    safe_name = f"{_safe_stem(original_name)}_{target_lang}.pptx"
    return token, job_dir / safe_name


def convert_pptx_to_pdf(pptx_path: Path) -> Path:
    """Convert translated PPTX to PDF using LibreOffice headless mode."""
    soffice = _resolve_soffice()
    if not soffice:
        raise PreviewUnavailableError(
            "Preview unavailable: LibreOffice is not installed on this system."
        )

    cmd = [
        soffice,
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        str(pptx_path.parent),
        str(pptx_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PreviewConversionError(
            "Preview conversion timed out while generating PDF."
        ) from exc
    except Exception as exc:
        raise PreviewConversionError(
            f"Preview conversion failed to start: {exc}"
        ) from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or proc.stdout or "").strip()
        detail = f" {stderr}" if stderr else ""
        raise PreviewConversionError(
            "Preview conversion failed in LibreOffice." + detail
        )

    pdf_path = pptx_path.with_suffix(".pdf")
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise PreviewConversionError(
            "Preview conversion completed but no PDF file was produced."
        )

    return pdf_path


def register_preview_result(
    token: str,
    translated_pptx: Path,
    preview_pdf: Path | None,
    preview_error: str | None,
) -> None:
    """Register preview metadata in session memory."""
    now = time.time()
    with _lock:
        _cleanup_expired_locked(now)
        _records[token] = PreviewRecord(
            translated_pptx=translated_pptx,
            preview_pdf=preview_pdf,
            preview_available=preview_pdf is not None,
            preview_error=preview_error,
            created_at=now,
        )


def get_preview_record(token: str) -> PreviewRecord | None:
    now = time.time()
    with _lock:
        _cleanup_expired_locked(now)
        return _records.get(token)
