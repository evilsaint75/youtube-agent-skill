"""Local lexical consistency checks between planned narration and Whisper SRT captions.

This is a transcript comparison, not semantic understanding or proof that audio
matches the words. It requires an already-produced local SRT and operator review.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?", re.IGNORECASE)
_TIMING = re.compile(
    r"^\d{2,}:\d{2}:\d{2},\d{3}\s*-->\s*"
    r"\d{2,}:\d{2}:\d{2},\d{3}(?:\s+.*)?$"
)


class CaptionVerificationError(ValueError):
    """Invalid reference narration or subtitle transcript."""


def _tokens(value: str) -> list[str]:
    return [token.casefold() for token in _TOKEN.findall(value)]


def _srt_text(path: str | Path) -> str:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise CaptionVerificationError("Subtitle transcript file does not exist")
    try:
        raw = source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise CaptionVerificationError("Subtitle transcript is not readable UTF-8 text") from exc
    captions: list[str] = []
    for block in re.split(r"\r?\n\s*\r?\n", raw.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None or not _TIMING.fullmatch(lines[timing_index]):
            raise CaptionVerificationError("Subtitle transcript contains an invalid timing line")
        captions.extend(lines[timing_index + 1 :])
    return " ".join(captions)


def _edit_distance(left: list[str], right: list[str]) -> int:
    """Compute token-level Levenshtein distance with linear auxiliary memory."""
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for row, left_token in enumerate(left, start=1):
        current = [row]
        for column, right_token in enumerate(right, start=1):
            current.append(min(
                current[-1] + 1,
                previous[column] + 1,
                previous[column - 1] + (left_token != right_token),
            ))
        previous = current
    return previous[-1]


def verify_caption_transcript(
    narration_text: str,
    subtitle_path: str | Path,
    *,
    max_word_error_rate: float = 0.25,
) -> dict[str, Any]:
    """Compare supplied narration with SRT words using word error rate (WER).

    WER is edit distance divided by reference word count and can exceed 1.0
    when the hypothesis contains many insertions. This is a lexical signal only.
    """
    if not isinstance(narration_text, str):
        raise CaptionVerificationError("Narration reference must be text")
    if (
        isinstance(max_word_error_rate, bool)
        or not isinstance(max_word_error_rate, (int, float))
        or not 0.0 <= max_word_error_rate <= 1.0
    ):
        raise CaptionVerificationError("max_word_error_rate must be between 0 and 1")
    reference = _tokens(narration_text)
    hypothesis = _tokens(_srt_text(subtitle_path))
    if not reference:
        raise CaptionVerificationError("Narration reference contains no words")
    if not hypothesis:
        raise CaptionVerificationError("Subtitle transcript contains no words")
    if len(reference) > 20000 or len(hypothesis) > 20000:
        raise CaptionVerificationError("Transcript exceeds the 20,000-word verification limit")
    distance = _edit_distance(reference, hypothesis)
    wer = distance / len(reference)
    return {
        "passed": wer <= max_word_error_rate,
        "reference_word_count": len(reference),
        "caption_word_count": len(hypothesis),
        "edit_distance": distance,
        "word_error_rate": round(wer, 4),
        "maximum_word_error_rate": float(max_word_error_rate),
        "method": "casefolded_token_levenshtein",
        "semantic_verification": False,
        "operator_review_required": True,
    }
