"""
Technical text protection layer for translation.
Detects code-like tokens, programming keywords, operators, and identifiers
in source text and replaces them with numbered placeholders before translation.
After translation, restores the original tokens in place of the placeholders.

Placeholder format: <TPROT0/>, <TPROT1/>, etc.
Uses self-closing XML-style tags that Azure Translator treats as inline markup
and passes through untouched. The tag name "TPROT" (Technical PROTection) is
unlikely to collide with real content.
"""

import re
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

PLACEHOLDER_TAG = "TPROT"
_PH_RE = re.compile(rf"<{PLACEHOLDER_TAG}(\d+)\s*/>")
_ARTIFACT_RE = re.compile(
    rf"<\s*/??\s*{PLACEHOLDER_TAG}\s*\d*\s*/??\s*>|"
    r"\u00ab\s*\d+\s*\u00bb|"
    r"\u201c\s*\d+\s*\u201d|"
    r"\u2018\s*\d+\s*\u2019|"
    r"\u2039\s*\d+\s*\u203a|"
    r"\u00ab\d*\u00bb?|"
    r"\u2014\d+\u00bb"
)


@dataclass
class ProtectionResult:
    cleaned: str
    tokens: dict[int, str] = field(default_factory=dict)


C_KEYWORDS = {
    "if", "else", "switch", "case", "default", "while", "for", "do",
    "break", "continue", "return", "goto",
    "int", "char", "float", "double", "void", "long", "short", "unsigned", "signed",
    "struct", "typedef", "extern", "const", "static", "volatile", "register",
    "sizeof", "enum", "union", "auto", "inline",
}

COMMON_IDENTIFIERS = {
    "printf", "scanf", "main", "argc", "argv", "malloc", "calloc", "realloc",
    "free", "strlen", "strcpy", "strcmp", "strcat", "memcpy", "memset",
    "fopen", "fclose", "fread", "fwrite", "fprintf", "fscanf", "fgets",
    "fputs", "fseek", "ftell", "rewind", "feof", "fflush",
    "open", "close", "read", "write", "lseek", "dup", "dup2", "pipe",
    "fork", "exec", "execl", "execv", "execvp", "wait", "waitpid", "exit",
    "getpid", "getppid", "getenv", "setenv", "NULL", "EOF", "stdin",
    "stdout", "stderr", "STDIN_FILENO", "STDOUT_FILENO", "STDERR_FILENO",
    "O_RDONLY", "O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND",
    "true", "false", "bool", "size_t", "ssize_t", "pid_t",
}

_PROTECTED_WORDS = C_KEYWORDS | COMMON_IDENTIFIERS

_KEYWORD_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(w) for w in
    sorted(_PROTECTED_WORDS, key=len, reverse=True)) + r")\b"
)

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("backtick", re.compile(r"`[^`]+`")),
    ("header", re.compile(r"\b\w+\.h\b")),
    ("operator", re.compile(
        r"==|!=|<=|>=|&&|\|\||"
        r"\+\+|--|->|<<|>>|"
        r"\\0|\\n|\\t|\\r|\\\\"
    )),
    ("format_spec", re.compile(r"%[-+0 #]*\d*\.?\d*[diouxXeEfFgGaAcspn%]")),
    ("code_fragment", re.compile(r"[{};()\[\]]{2,}")),
    ("snake_id", re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")),
    ("camel_id", re.compile(r"\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b")),
    ("const_id", re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")),
    ("quoted_code", re.compile(r'"[^"]*[{};=<>!&|+\-*/\\][^"]*"')),
]


def _make_placeholder(index: int) -> str:
    return f"<{PLACEHOLDER_TAG}{index}/>"


def _spans_overlap(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    for s, e in spans:
        if start < e and end > s:
            return True
    return False


def protect_text(text: str) -> ProtectionResult:
    if not text or not text.strip():
        return ProtectionResult(cleaned=text)

    tokens: dict[int, str] = {}
    counter = 0
    replacements: list[tuple[int, int, str, str]] = []
    used_spans: list[tuple[int, int]] = []

    for _name, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.start(), match.end()
            if _spans_overlap(used_spans, start, end):
                continue
            raw = match.group(0)
            ph = _make_placeholder(counter)
            replacements.append((start, end, raw, ph))
            tokens[counter] = raw
            used_spans.append((start, end))
            counter += 1

    for match in _KEYWORD_PATTERN.finditer(text):
        start, end = match.start(), match.end()
        if _spans_overlap(used_spans, start, end):
            continue
        raw = match.group(0)
        ph = _make_placeholder(counter)
        replacements.append((start, end, raw, ph))
        tokens[counter] = raw
        used_spans.append((start, end))
        counter += 1

    replacements.sort(key=lambda r: r[0], reverse=True)
    protected = text
    for start, end, _raw, ph in replacements:
        protected = protected[:start] + ph + protected[end:]

    return ProtectionResult(cleaned=protected, tokens=tokens)


def _cleanup_artifacts(text: str) -> str:
    return _ARTIFACT_RE.sub("", text)


def restore_text(translated: str, tokens: dict[int, str]) -> str:
    if not tokens:
        return _cleanup_artifacts(translated)

    restored = translated

    def _replace_match(m: re.Match) -> str:
        idx = int(m.group(1))
        if idx in tokens:
            return tokens[idx]
        return m.group(0)

    restored = _PH_RE.sub(_replace_match, restored)

    unrestored = set(tokens.keys()) - {
        int(m.group(1)) for m in _PH_RE.finditer(translated) if int(m.group(1)) in tokens
    }

    if unrestored:
        restored = _cleanup_artifacts(restored)
        logger.warning(
            "Placeholders not found in translated text (restored via cleanup): %s",
            {idx: tokens[idx] for idx in unrestored},
        )

    remaining = _ARTIFACT_RE.search(restored)
    if remaining:
        restored = _cleanup_artifacts(restored)

    return restored


def protect_batch(texts: list[str]) -> tuple[list[str], list[dict[int, str]]]:
    cleaned: list[str] = []
    all_tokens: list[dict[int, str]] = []

    for text in texts:
        result = protect_text(text)
        cleaned.append(result.cleaned)
        all_tokens.append(result.tokens)

    return cleaned, all_tokens


def restore_batch(
    translated: list[str], all_tokens: list[dict[int, str]]
) -> list[str]:
    if len(translated) != len(all_tokens):
        raise ValueError(
            f"Segment count mismatch during restoration: "
            f"{len(translated)} translated vs {len(all_tokens)} token maps"
        )

    return [restore_text(t, tokens) for t, tokens in zip(translated, all_tokens)]
