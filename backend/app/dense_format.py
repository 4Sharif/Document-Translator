"""
Dense-slide formatting fallback.
When translated text grows significantly relative to the original, this module
applies conservative font-size reduction so text is more likely to stay within
its original text box. Only triggers when a growth-ratio heuristic indicates
overflow risk. All tunable thresholds live at the top of this file.
"""

from pptx.util import Pt

# ---------------------------------------------------------------------------
# Tunable constants — adjust these to taste
# ---------------------------------------------------------------------------
GROWTH_RATIO_THRESHOLD = 1.4      # trigger fallback when translated/original >= this
SHRINK_STEP_PT = 1.0              # reduce font size by this many points per step
MAX_SHRINK_STEPS = 4              # cap total reduction steps
MIN_FONT_PT = 8.0                 # never shrink below this size
DEFAULT_FONT_PT = 18.0            # assumed original size when the run has no explicit font


def _growth_ratio(original: str, translated: str) -> float:
    orig_len = len(original)
    if orig_len == 0:
        return 1.0
    return len(translated) / orig_len


def _shrink_steps_needed(ratio: float) -> int:
    if ratio < GROWTH_RATIO_THRESHOLD:
        return 0
    extra = ratio - GROWTH_RATIO_THRESHOLD
    steps = int(extra / 0.15) + 1
    return min(steps, MAX_SHRINK_STEPS)


def compute_font_size(original_text: str, translated_text: str, current_pt: float | None) -> float | None:
    """
    Return adjusted font size in points, or None if no change is needed.
    ``current_pt`` is the run's existing font size (may be None when inherited).
    """
    ratio = _growth_ratio(original_text, translated_text)
    steps = _shrink_steps_needed(ratio)

    if steps == 0:
        return None

    base = current_pt if current_pt else DEFAULT_FONT_PT
    target = base - (steps * SHRINK_STEP_PT)
    target = max(target, MIN_FONT_PT)

    if target >= base:
        return None

    return target


def apply_fallback(run, original_text: str, translated_text: str) -> None:
    """
    Set the run's text to the translated version, then shrink the font size
    only if the heuristic says the text grew enough to risk overflow.
    Preserves all other run-level formatting (bold, italic, color, font name).
    """
    run.text = translated_text

    current_pt = run.font.size.pt if run.font.size else None
    new_pt = compute_font_size(original_text, translated_text, current_pt)

    if new_pt is not None:
        run.font.size = Pt(new_pt)
