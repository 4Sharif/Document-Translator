"""
Translation service router.
Delegates to the provider specified by the TRANSLATION_PROVIDER env var.
Valid values: azure, lmstudio  (default: azure)
Provider is resolved at runtime so .env changes take effect on restart.

Before sending text to any provider, the technical text protection layer
replaces code-like tokens with placeholders. After translation, the
originals are restored. A CS glossary pass normalizes domain terms.
"""

import os
import json
import logging
from pathlib import Path

from fastapi import HTTPException

from app.tech_protect import protect_batch, restore_batch
from app.cs_glossary import apply_glossary

logger = logging.getLogger(__name__)

_LANGUAGES_PATH = Path(__file__).resolve().parent.parent.parent / "frontend" / "shared" / "languages.json"

LANG_NAMES: dict[str, str] = {}

def _load_lang_names() -> None:
    global LANG_NAMES
    with open(_LANGUAGES_PATH) as f:
        LANG_NAMES = {e["code"]: e["name"] for e in json.load(f)}

_load_lang_names()


def lang_name(code: str) -> str:
    return LANG_NAMES.get(code, code)


VALID_PROVIDERS = {"azure", "lmstudio"}


def _call_provider(
    texts: list[str], source_lang: str, target_lang: str
) -> tuple[list[str], str | None]:
    """Returns (translated_texts, detected_language_code_or_None)."""
    provider = os.getenv("TRANSLATION_PROVIDER", "lmstudio").lower()

    if provider not in VALID_PROVIDERS:
        raise HTTPException(
            500,
            f"Server misconfiguration: TRANSLATION_PROVIDER '{provider}' "
            f"is not valid. Must be one of: {', '.join(sorted(VALID_PROVIDERS))}",
        )

    try:
        if provider == "azure":
            from app.translate_azure import translate_texts as _azure
            return _azure(texts, source_lang, target_lang)

        from app.translate_lmstudio import translate_texts as _lmstudio
        return _lmstudio(texts, source_lang, target_lang)
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(502, f"Translation provider error: {exc}")
    except Exception as exc:
        raise HTTPException(502, f"Unexpected translation provider failure: {exc}")


def translate_texts(
    texts: list[str], source_lang: str, target_lang: str
) -> tuple[list[str], str | None]:
    """Returns (translated_texts, detected_language_code_or_None)."""
    if not texts:
        return [], None

    try:
        cleaned, token_maps = protect_batch(texts)
    except Exception as exc:
        raise HTTPException(
            500, f"Text protection failed before translation: {exc}"
        )

    protected_count = sum(len(m) for m in token_maps)
    logger.info("Protected %d technical tokens across %d segments", protected_count, len(texts))

    translated, detected_lang = _call_provider(cleaned, source_lang, target_lang)

    if len(translated) != len(texts):
        raise HTTPException(
            502,
            f"Translation provider returned {len(translated)} segments "
            f"but {len(texts)} were sent. Output cannot be trusted.",
        )

    try:
        restored = restore_batch(translated, token_maps)
    except Exception as exc:
        raise HTTPException(
            500, f"Placeholder restoration failed after translation: {exc}"
        )

    result = [apply_glossary(t, target_lang) for t in restored]

    return result, detected_lang
