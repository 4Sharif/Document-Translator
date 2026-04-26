"""
Deck validation — centralized operating limits and fail-fast checks.
All configurable limits live here. The validate_deck() function runs every
check in order and raises an HTTPException on the first violation.
"""

import os
from fastapi import HTTPException

# ---------------------------------------------------------------------------
# Configurable limits (env vars override defaults)
# ---------------------------------------------------------------------------
MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", 25 * 1024 * 1024))
MAX_TOTAL_CHARACTERS: int = int(os.getenv("MAX_TOTAL_CHARACTERS", 150_000))
MAX_SEGMENT_COUNT: int = int(os.getenv("MAX_SEGMENT_COUNT", 2_000))
MAX_SEGMENT_LENGTH: int = int(os.getenv("MAX_SEGMENT_LENGTH", 5_000))

ALLOWED_EXTENSIONS: set[str] = {".pptx"}


def validate_file_type(filename: str | None) -> None:
    if not filename:
        raise HTTPException(400, "No filename provided.")
    ext = ("." + filename.rsplit(".", 1)[-1]).lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            400,
            f"Unsupported file type '{ext or 'none'}'. "
            f"Only {', '.join(sorted(ALLOWED_EXTENSIONS))} files are accepted.",
        )


def validate_file_size(size: int) -> None:
    limit_mb = round(MAX_UPLOAD_BYTES / (1024 * 1024), 1)
    if size > MAX_UPLOAD_BYTES:
        raise HTTPException(
            400,
            f"File is {round(size / (1024 * 1024), 1)} MB, which exceeds "
            f"the {limit_mb} MB upload limit.",
        )


def validate_extracted_text(text_map: list[dict]) -> None:
    total_chars = 0
    segment_count = len(text_map)

    if segment_count > MAX_SEGMENT_COUNT:
        raise HTTPException(
            400,
            f"Deck contains {segment_count:,} text segments, which exceeds "
            f"the limit of {MAX_SEGMENT_COUNT:,}. Reduce slide content or "
            f"split into multiple files.",
        )

    for i, entry in enumerate(text_map):
        seg_len = len(entry["text"])
        total_chars += seg_len

        if seg_len > MAX_SEGMENT_LENGTH:
            raise HTTPException(
                400,
                f"Text segment on slide {entry['slide'] + 1} is "
                f"{seg_len:,} characters, which exceeds the per-segment "
                f"limit of {MAX_SEGMENT_LENGTH:,}. Break up large text blocks.",
            )

    if total_chars > MAX_TOTAL_CHARACTERS:
        raise HTTPException(
            400,
            f"Deck contains {total_chars:,} total characters across "
            f"{segment_count:,} segments, which exceeds the limit of "
            f"{MAX_TOTAL_CHARACTERS:,}. Reduce text content or split "
            f"into multiple files.",
        )


def validate_deck(filename: str | None, file_size: int, text_map: list[dict]) -> None:
    validate_file_type(filename)
    validate_file_size(file_size)
    validate_extracted_text(text_map)
