"""
LM Studio translation provider.
Sends text segments in batches using ID-keyed JSON payloads, with
automatic retry and batch-split on failure.
"""

import json
import os
import logging

import httpx

from app.translate_service import lang_name

logger = logging.getLogger(__name__)

LM_STUDIO_URL = os.getenv("LM_STUDIO_URL", "http://localhost:1234/v1")
REQUEST_TIMEOUT = float(os.getenv("LM_STUDIO_TIMEOUT", "300"))

BATCH_SIZE_LARGE = 40
BATCH_SIZE_SMALL = 80
CHAR_THRESHOLD = 20_000
MAX_RETRIES = 1


def _pick_batch_size(texts: list[str]) -> int:
    total_chars = sum(len(t) for t in texts)
    return BATCH_SIZE_LARGE if total_chars > CHAR_THRESHOLD else BATCH_SIZE_SMALL


def _build_payload(items: list[dict], source_name: str, target_name: str) -> dict:
    prompt = (
        f"Translate the following texts from {source_name} to {target_name}.\n"
        "Input is a JSON array of objects with \"id\" and \"text\" fields.\n"
        "Return ONLY a JSON array of objects with \"id\" and \"translated\" fields, "
        "in the same order. No extra text.\n\n"
        f"{json.dumps(items, ensure_ascii=False)}"
    )
    return {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a professional translator. "
                    "You output ONLY valid JSON — no markdown, no explanation."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
        "max_tokens": max(len(items) * 200, 2048),
    }


def _parse_response(raw_text: str, expected_ids: set[int]) -> dict[int, str]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    parsed = json.loads(text)
    if not isinstance(parsed, list):
        raise ValueError("Response is not a JSON array")

    result: dict[int, str] = {}
    for entry in parsed:
        if isinstance(entry, dict) and "id" in entry and "translated" in entry:
            result[entry["id"]] = str(entry["translated"])

    missing = expected_ids - result.keys()
    if missing:
        raise ValueError(f"Missing IDs in response: {missing}")

    return result


def _call_lmstudio(payload: dict) -> str:
    try:
        response = httpx.post(
            f"{LM_STUDIO_URL}/chat/completions",
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.ConnectError:
        raise RuntimeError(
            f"LM Studio server is not reachable at {LM_STUDIO_URL}. "
            "Make sure the server is running."
        )
    except httpx.TimeoutException:
        raise RuntimeError(
            f"LM Studio request timed out after {REQUEST_TIMEOUT}s."
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"LM Studio returned HTTP {response.status_code}: "
            f"{response.text[:300]}"
        )

    try:
        return response.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"LM Studio returned a malformed response: {exc}"
        )


def _translate_batch(
    items: list[dict],
    source_name: str,
    target_name: str,
) -> dict[int, str]:
    expected_ids = {item["id"] for item in items}
    payload = _build_payload(items, source_name, target_name)

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            raw = _call_lmstudio(payload)
            return _parse_response(raw, expected_ids)
        except Exception as exc:
            last_error = exc
            logger.warning("Batch attempt %d failed (%d items): %s", attempt + 1, len(items), exc)

    if len(items) <= 2:
        raise RuntimeError(
            f"LM Studio translation failed after retries for "
            f"{len(items)} segment(s): {last_error}"
        )

    mid = len(items) // 2
    left = _translate_batch(items[:mid], source_name, target_name)
    right = _translate_batch(items[mid:], source_name, target_name)
    return {**left, **right}


def translate_texts(
    texts: list[str],
    source_lang: str,
    target_lang: str,
) -> tuple[list[str], str | None]:
    """Returns (translated_texts, detected_language_code_or_None)."""
    if not texts:
        return [], None

    if source_lang == "auto":
        raise RuntimeError(
            "Auto-detect is not supported with LM Studio. "
            "Please select a source language manually."
        )

    source_name = lang_name(source_lang)
    target_name = lang_name(target_lang)

    items = [{"id": i, "text": t} for i, t in enumerate(texts)]
    batch_size = _pick_batch_size(texts)

    logger.info(
        "Translating %d segments in batches of %d (%s -> %s)",
        len(texts), batch_size, source_name, target_name,
    )

    results: dict[int, str] = {}
    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        results.update(_translate_batch(batch, source_name, target_name))

    missing = [i for i in range(len(texts)) if i not in results]
    if missing:
        raise RuntimeError(
            f"LM Studio translation incomplete: {len(missing)} of "
            f"{len(texts)} segments missing from results."
        )

    return [results[i] for i in range(len(texts))], None
