"""
PPTX pipeline — validate, extract text with positional mapping, and
rebuild the presentation with translated text while preserving layout.
Applies a dense-slide formatting fallback when translated text grows
significantly, reducing font size conservatively to preserve layout.
"""

from pathlib import Path

from pptx import Presentation
from fastapi import HTTPException

from app.dense_format import apply_fallback


def validate_pptx(path: Path) -> None:
    try:
        Presentation(str(path))
    except Exception:
        raise HTTPException(400, "Uploaded file is not a valid .pptx.")


def extract_text(path: Path) -> list[dict]:
    """
    Walk every slide/shape/paragraph/run and return a flat list of entries:
      { slide: int, shape: int, para: int, run: int, text: str }
    Only includes runs that contain non-whitespace text.
    """
    try:
        prs = Presentation(str(path))
    except Exception:
        raise HTTPException(
            500, "Failed to open the .pptx for text extraction."
        )

    text_map: list[dict] = []

    for s_idx, slide in enumerate(prs.slides):
        for sh_idx, shape in enumerate(slide.shapes):
            if not shape.has_text_frame:
                continue
            for p_idx, para in enumerate(shape.text_frame.paragraphs):
                for r_idx, run in enumerate(para.runs):
                    if run.text.strip():
                        text_map.append({
                            "slide": s_idx,
                            "shape": sh_idx,
                            "para": p_idx,
                            "run": r_idx,
                            "text": run.text,
                        })

    return text_map


def rebuild_pptx(src: Path, dst: Path, text_map: list[dict]) -> None:
    """
    Open the original PPTX, overwrite each run's text with the translated
    version from text_map, and save to dst. Formatting is inherited from
    the original run so fonts/colors/sizes stay intact.
    """
    try:
        prs = Presentation(str(src))
    except Exception:
        raise HTTPException(
            500, "Failed to reopen the .pptx for rebuilding."
        )

    for entry in text_map:
        try:
            slide = prs.slides[entry["slide"]]
            shape = slide.shapes[entry["shape"]]
            para = shape.text_frame.paragraphs[entry["para"]]
            run = para.runs[entry["run"]]
            apply_fallback(run, entry["text"], entry["translated"])
        except (IndexError, KeyError) as exc:
            raise HTTPException(
                500,
                f"Rebuild failed: could not place translated text on "
                f"slide {entry.get('slide', '?') + 1}: {exc}",
            )

    try:
        prs.save(str(dst))
    except Exception as exc:
        raise HTTPException(
            500, f"Failed to save the translated .pptx: {exc}"
        )
