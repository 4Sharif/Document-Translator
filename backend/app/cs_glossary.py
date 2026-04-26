"""
CS glossary for lecture translation normalization.
Maps English CS terms to preferred translations per target language.
Kept intentionally small — only terms that translators commonly butcher
or that lose meaning without the English original alongside.
"""

GLOSSARY: dict[str, dict[str, str]] = {
    "es": {
        "dangling else": "dangling else",
        "file descriptor": "file descriptor",
        "file descriptors": "file descriptors",
        "segmentation fault": "segmentation fault",
        "buffer overflow": "buffer overflow",
        "null pointer": "null pointer",
        "race condition": "race condition",
        "deadlock": "deadlock",
        "stack overflow": "stack overflow",
        "hash table": "tabla hash",
        "linked list": "lista enlazada",
    },
}


def apply_glossary(text: str, target_lang: str) -> str:
    """
    Post-translation pass that normalizes high-value CS terms.
    Only replaces terms that have a glossary entry for the target language.
    Case-insensitive matching on the English source term.
    """
    lang_glossary = GLOSSARY.get(target_lang)
    if not lang_glossary:
        return text

    result = text
    for english_term, preferred in sorted(
        lang_glossary.items(), key=lambda kv: len(kv[0]), reverse=True
    ):
        lower = result.lower()
        idx = lower.find(english_term.lower())
        while idx != -1:
            result = result[:idx] + preferred + result[idx + len(english_term):]
            lower = result.lower()
            idx = lower.find(english_term.lower(), idx + len(preferred))

    return result
