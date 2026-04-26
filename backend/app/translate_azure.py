"""
Azure Translator provider.
Translates text segments via the Azure Cognitive Services Translator REST API.
Requires AZURE_TRANSLATOR_KEY, AZURE_TRANSLATOR_ENDPOINT, and AZURE_TRANSLATOR_REGION.

When source_lang is "auto", the 'from' parameter is omitted so Azure
auto-detects the source language. The detected language code is returned
alongside the translated texts.
"""

import os
import uuid
import logging

import httpx

logger = logging.getLogger(__name__)

BATCH_SIZE = 50
REQUEST_TIMEOUT = 30.0


def _get_config() -> tuple[str, str, str]:
    key = os.getenv("AZURE_TRANSLATOR_KEY", "")
    endpoint = os.getenv("AZURE_TRANSLATOR_ENDPOINT", "").rstrip("/")
    region = os.getenv("AZURE_TRANSLATOR_REGION", "")

    missing = []
    if not key:
        missing.append("AZURE_TRANSLATOR_KEY")
    if not endpoint:
        missing.append("AZURE_TRANSLATOR_ENDPOINT")
    if not region:
        missing.append("AZURE_TRANSLATOR_REGION")
    if missing:
        raise RuntimeError(
            f"Azure Translator config incomplete — set the following "
            f"environment variables: {', '.join(missing)}"
        )

    return key, endpoint, region


def _translate_batch(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    key: str,
    endpoint: str,
    region: str,
) -> tuple[list[str], str | None]:
    """Translate a batch. Returns (translated_texts, detected_lang_code_or_None)."""
    url = f"{endpoint}/translate"
    headers = {
        "Ocp-Apim-Subscription-Key": key,
        "Ocp-Apim-Subscription-Region": region,
        "Content-Type": "application/json",
        "X-ClientTraceId": str(uuid.uuid4()),
    }
    params: dict[str, str] = {
        "api-version": "3.0",
        "to": target_lang,
        "textType": "html",
    }
    if source_lang != "auto":
        params["from"] = source_lang

    body = [{"Text": t} for t in texts]

    try:
        response = httpx.post(
            url, headers=headers, params=params, json=body, timeout=REQUEST_TIMEOUT
        )
    except httpx.ConnectError:
        raise RuntimeError(
            f"Cannot reach Azure Translator endpoint at {endpoint}. "
            "Check network connectivity and endpoint URL."
        )
    except httpx.TimeoutException:
        raise RuntimeError(
            f"Azure Translator request timed out after {REQUEST_TIMEOUT}s."
        )

    if response.status_code != 200:
        detail = response.text[:300] if response.text else "(empty body)"
        raise RuntimeError(
            f"Azure Translator returned HTTP {response.status_code}: {detail}"
        )

    try:
        data = response.json()
    except Exception:
        raise RuntimeError(
            "Azure Translator returned a non-JSON response."
        )

    detected: str | None = None
    if source_lang == "auto" and data:
        try:
            detected = data[0]["detectedLanguage"]["language"]
        except (KeyError, IndexError, TypeError):
            pass

    try:
        translated = [item["translations"][0]["text"] for item in data]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"Azure Translator returned an unexpected response structure: {exc}"
        )

    return translated, detected


def translate_texts(
    texts: list[str], source_lang: str, target_lang: str
) -> tuple[list[str], str | None]:
    """Returns (translated_texts, detected_language_code_or_None)."""
    if not texts:
        return [], None

    key, endpoint, region = _get_config()

    results: list[str] = []
    detected_lang: str | None = None

    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        translated, detected = _translate_batch(
            batch, source_lang, target_lang, key, endpoint, region
        )
        results.extend(translated)
        if detected and detected_lang is None:
            detected_lang = detected

    if len(results) != len(texts):
        raise RuntimeError(
            f"Azure translation count mismatch: sent {len(texts)} segments, "
            f"got {len(results)} back."
        )

    logger.info("Azure translated %d segments (%s -> %s)", len(texts), source_lang, target_lang)
    return results, detected_lang
