"""A function of a page's script cut out of it whole, for a test to run alone (the Overview's to-do card, whose tests
this file held, went: the user, 2026-12-22, "删掉")."""

from __future__ import annotations


def _function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    return source[start:source.index("\n}\n", start) + 3]
