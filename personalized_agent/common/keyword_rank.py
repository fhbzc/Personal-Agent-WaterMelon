"""HOW EVERY SEARCH BY WORDS SCORES WHAT IT FINDS (the user, 2026-11-28: "关键词命中不是一般都是tf-idf之类的打分吗，但是有多个
关键词的话你看看怎么打分比较好"; "中文全部都是要切开再匹配的"; "这个对所有关键词命中的search都是生效的").

THE QUERY, IN KEYWORDS: what was asked, cut at spaces and punctuation - a run of Chinese (or Japanese, Korean) one
keyword, a Latin word another. EACH KEYWORD IN PIECES (common/words.py): a Latin word whole; a run of Chinese in its
pairs of characters side by side ("王老师" - 王老, 老师), one character alone kept as itself. A piece that says nothing
(the common words) is left out.

ONE KEYWORD'S SCORE IN ONE RECORD: its WEIGHT - how rare it is, the mean of its pieces' IDF (BM25's, ln(1 + (N - df +
0.5) / (df + 0.5))): a long keyword is not counted once for each of its pieces; times HOW OFTEN it is there, BM25's
saturation (k1 1.2, b 0.75 - more is better, soon enough), by the record's length; times HOW MUCH OF IT is there - 1
when it is there whole, else 0.8 x the share of its pieces there, and NOTHING when no more than half of them are
("王老师" is not found by "老师" alone).

THE RECORD'S SCORE: the keywords' scores added, times the share of the keywords found in it - one that has two of
three keywords is above one that has one of them many times; one keyword found is enough to be found at all.

THE MATCH ALONE (the user, 2026-11-28: "你的打分明显应该只管你打出来的matching分是多少吧"): no time, no status - the
caller filters by them. FIELDS (the user, 2026-11-28: a thing's and a state's title x2): a field's weight counts its
occurrences and its length that many times over (BM25F).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .words import words as pieces_of

#: BM25's two constants, as usual.
K1, B = 1.2, 0.75
#: A keyword there only in part: so much of what it would be whole, times the share of its pieces there.
PART = 0.8
#: The share of a keyword's pieces that must be there - MORE than this - for it to count at all.
LEAST_SHARE = 0.5
#: The words too common to find anything by (a piece of them alone), in English and Chinese.
COMMON = frozenset("""
the and for with from into its their this that his her our your you are was were has have had not but about will can
all any some one two how what when where who why which there here then than them they she him been being also just
of to in on at by or is be it as we my me do an a i
的 了 是 在 和 有 我 你 他 她 它 们 这 那 也 就 都 而 及 与 或 一个 我们 你们 他们 这个 那个 没有 什么 怎么 可以 一下
""".split())
#: Where a query is cut into keywords: spaces and punctuation of any script.
_CUT = re.compile(r"[\s,.;:!?\"'()\[\]{}<>/\\|，。；：！？、（）《》【】“”‘’「」]+")


def keywords(query: Any) -> List[str]:
    """The keywords of what was asked, once each, in order - each with at least one piece that says something."""
    out: List[str] = []
    for part in _CUT.split(str(query or "").strip()):
        part = part.strip("-_*~`")
        if part and part.casefold() not in (one.casefold() for one in out) and pieces(part):
            out.append(part)
    return out


def pieces(keyword: Any) -> List[str]:
    """A keyword's pieces, once each, the common ones left out (common/words.py: Latin words, Chinese in pairs)."""
    return [one for one in dict.fromkeys(pieces_of(str(keyword or ""))) if one not in COMMON]


def idf(df: int, n: int) -> float:
    """BM25's IDF - never below 0."""
    return math.log(1.0 + (max(0, n) - df + 0.5) / (df + 0.5)) if n > 0 else 0.0


class Record:
    """One record as it is scored: its fields' texts and their weights; its pieces counted once (`counts`, weighted),
    its weighted length, its text lowered (whole keywords are looked for in it)."""

    __slots__ = ("fields", "counts", "length", "lowered")

    def __init__(self, fields: Mapping[str, Any], weights: Optional[Mapping[str, float]] = None) -> None:
        weights = weights or {}
        self.fields = {name: str(text or "") for name, text in fields.items()}
        self.counts: Counter = Counter()
        self.length = 0.0
        lowered = []
        for name, text in self.fields.items():
            weight = float(weights.get(name, 1.0))
            found = pieces_of(text)
            for one in found:
                self.counts[one] += weight
            self.length += weight * len(found)
            lowered.append(text.casefold())
        self.lowered = "\n".join(lowered)

    def whole(self, keyword: str) -> float:
        """How often a keyword is there as written (any case), its fields' weights not counted - 0 when not."""
        return float(self.lowered.count(keyword.casefold()))


class Ranker:
    """THE SCORE OF RECORDS FOR A QUERY, with how rare each piece is over `n` records (`df(piece)` the records holding
    it) and their mean length (`mean_length`): `score(record)` and `rank(records)`."""

    def __init__(self, query: Any, df: Callable[[str], int], n: int, mean_length: float) -> None:
        self.keywords = keywords(query)
        self.n = max(1, int(n or 0))
        self.mean_length = float(mean_length or 1.0) or 1.0
        self.parts: List[Tuple[str, List[str], float]] = []
        for keyword in self.keywords:
            mine = pieces(keyword)
            weight = sum(idf(int(df(one) or 0), self.n) for one in mine) / len(mine)
            self.parts.append((keyword, mine, weight))

    @property
    def all_pieces(self) -> List[str]:
        return list(dict.fromkeys(one for _keyword, mine, _weight in self.parts for one in mine))

    def score(self, record: Record) -> Tuple[float, int]:
        """(its score, how many keywords were found in it) - (0, 0) for none."""
        if not self.parts:
            return 0.0, 0
        total, found = 0.0, 0
        norm = 1 - B + B * (record.length / self.mean_length)
        for keyword, mine, weight in self.parts:
            whole = record.whole(keyword)
            there = [one for one in mine if record.counts.get(one)]
            if whole:
                share, times = 1.0, max(whole, min(record.counts[one] for one in there) if there else whole)
            else:
                part = len(there) / len(mine)
                if part <= LEAST_SHARE:
                    continue
                share, times = PART * part, min(record.counts[one] for one in there)
            tf = times * (K1 + 1) / (times + K1 * norm)
            total += weight * tf * share
            found += 1
        if not found:
            return 0.0, 0
        return total * found / len(self.parts), found

    def rank(self, records: Iterable[Tuple[Any, Record]], every: bool = False) -> List[Tuple[float, Any]]:
        """(score, its key) of each record found, the best first; `every`: only those that have every keyword."""
        out = []
        for key, record in records:
            score, found = self.score(record)
            if score > 0 and (not every or found == len(self.parts)):
                out.append((score, key))
        out.sort(key=lambda one: -one[0])
        return out


def rank_texts(query: Any, items: Sequence[Any], fields: Callable[[Any], Mapping[str, Any]],
               weights: Optional[Mapping[str, float]] = None, every: bool = False) -> List[Tuple[float, Any]]:
    """THE SCORE OVER A LIST AT HAND (a table read whole, the things, the contacts): how rare each piece is counted
    over the list itself. (score, item) of each found, the best first."""
    records = [(item, Record(fields(item), weights)) for item in items]
    if not records:
        return []
    df: Counter = Counter()
    for _item, record in records:
        df.update(set(record.counts))
    ranker = Ranker(query, lambda one: df.get(one, 0), len(records),
                    sum(record.length for _item, record in records) / len(records))
    return ranker.rank(records, every=every)


def like_patterns(query: Any, most: int = 24) -> List[str]:
    """What a database is asked for with LIKE before the records are scored: every piece of every keyword (a record
    that holds no piece of any can score nothing) - the longest first, at most `most`."""
    found = []
    for keyword in keywords(query):
        found += pieces(keyword)
    return sorted(dict.fromkeys(found), key=len, reverse=True)[:most]


__all__ = ["keywords", "pieces", "idf", "Record", "Ranker", "rank_texts", "like_patterns", "K1", "B", "PART",
           "LEAST_SHARE", "COMMON"]
