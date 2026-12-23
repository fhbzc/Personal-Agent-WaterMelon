"""THE WORDS A TEXT IS FOUND BY: written the same way for what is kept and
for what is asked - a lesson card's words (heartbeat/experience/lesson_cards.py),
and the words a file's name is looked for by in Play (agent/playworld.py
`names_in`). Once the local index's; kept here when it was taken out (the
user, 2026-11-22: "remove it").

Latin letters and digits, lowercase, in words of two characters or more.
Chinese, Japanese and Korean, which put no space between words, in pairs
of characters side by side ("bigrams"): a word of two or more characters
is then found by the pairs it is made of - a pair alone in a longer run is
a word as often as not - without a dictionary of the language or a model.
A character standing alone is kept as itself.

`words_of` and `COMMON_WORDS` are another, older way, kept from the lessons' retrieval when it was
deleted (2026-12-21) for the chat's look-back (agent/core/memory_tools.py) and the related lines
(heartbeat/core/related.py): Latin words of three letters or more, and the pairs of Chinese,
Japanese or Korean characters - a set, not in order.
"""

from __future__ import annotations

import re
from typing import List, Set

#: The scripts written without spaces between words: CJK ideographs (and
#: their extensions), Hiragana, Katakana, Hangul.
_RANGES = ((0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
           (0xAC00, 0xD7AF), (0x1100, 0x11FF), (0x3130, 0x318F))
_CJK = "".join(f"{chr(low)}-{chr(high)}" for low, high in _RANGES)
_PIECES = re.compile(f"[{_CJK}]+|[a-z0-9_]+", re.IGNORECASE)
_SPACELESS = re.compile(f"[{_CJK}]")
#: Words longer than this are not words: hashes, encoded data.
MOST_LETTERS = 40


def words(text: str) -> List[str]:
    """Every word of a text, in order, as it is kept and asked."""
    out: List[str] = []
    for piece in _PIECES.findall(str(text or "")):
        if _SPACELESS.match(piece):
            if len(piece) == 1:
                out.append(piece)
            else:
                out.extend(piece[at:at + 2] for at in range(len(piece) - 1))
            continue
        piece = piece.lower()
        if 2 <= len(piece) <= MOST_LETTERS:
            out.append(piece)
    return out


#: Words too common to say two texts are alike.
COMMON_WORDS = frozenset(
    "the and for with that this when what while from about into user users agent they them "
    "their was were are has have had not you your its who which then than been being one ones "
    "any all".split())


def words_of(text: str) -> Set[str]:
    """A text's words in any language: Latin words of three letters or more,
    and pairs of Chinese, Japanese or Korean characters."""
    text = str(text or "").lower()
    found = set(re.findall(r"[a-z\u00c0-\u024f\u0400-\u04ff]{3,}", text))
    for run in re.findall(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+", text):
        found.update(run[i:i + 2] for i in range(max(1, len(run) - 1)))
    return found


__all__ = ["words", "MOST_LETTERS", "words_of", "COMMON_WORDS"]

