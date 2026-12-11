"""HOW EVERY SEARCH BY WORDS SCORES (common/keyword_rank.py; the user, 2026-11-28: "关键词命中不是一般都是tf-idf之类的打分吗，
但是有多个关键词的话你看看怎么打分比较好"; "中文全部都是要切开再匹配的"). Everything here is made up."""
from __future__ import annotations

import unittest

from personalized_agent.common import keyword_rank as kr


def _ranked(query, texts, weights=None, every=False):
    return [one["t"] for _score, one in kr.rank_texts(query, [{"t": t} for t in texts],
                                                      lambda one: {"text": one["t"]}, weights, every=every)]


class TheKeywordsTests(unittest.TestCase):

    def test_cut_at_spaces_and_punctuation_chinese_in_pairs(self) -> None:
        self.assertEqual(kr.keywords("王老师 推荐信，申请; grant report"), ["王老师", "推荐信", "申请", "grant", "report"])
        self.assertEqual(kr.pieces("王老师"), ["王老", "老师"])
        self.assertEqual(kr.pieces("Recommendation"), ["recommendation"])
        self.assertEqual(kr.keywords("the and 的"), [], "the common words alone say nothing")


class TheScoreTests(unittest.TestCase):
    FILLER = ["今天去买菜", "开会讨论预算", "写周报", "整理照片", "看电影", "跑步", "读论文", "回邮件"]

    def test_more_keywords_found_is_higher_than_one_many_times(self) -> None:
        found = _ranked("王老师 推荐信", ["推荐信 推荐信 推荐信 推荐信 推荐信", "给王老师写推荐信", *self.FILLER])
        self.assertEqual(found[0], "给王老师写推荐信")

    def test_no_more_than_half_of_a_keyword_finds_nothing(self) -> None:
        self.assertEqual(_ranked("王老师", ["李老师推荐的书", *self.FILLER]), [], "老师 alone is not 王老师")
        self.assertEqual(_ranked("推荐信件", ["推荐一下这封信件", "信件", *self.FILLER]), ["推荐一下这封信件"])

    def test_whole_above_in_part(self) -> None:
        found = _ranked("推荐信件", ["推荐一下这封信件", "这是推荐信件", *self.FILLER])
        self.assertEqual(found[0], "这是推荐信件")

    def test_a_rare_keyword_weighs_more(self) -> None:
        texts = ["申请材料", "申请表", "申请截止", "推荐信", *self.FILLER]
        found = kr.rank_texts("申请 推荐信", [{"t": t} for t in texts], lambda one: {"text": one["t"]})
        self.assertEqual(found[0][1]["t"], "推荐信", "推荐信 is rarer than 申请")

    def test_the_title_counts_twice(self) -> None:
        items = [{"title": "课程安排", "body": "顺便提一下推荐信"}, {"title": "推荐信", "body": "课程安排"},
                 *[{"title": one, "body": ""} for one in self.FILLER]]
        found = kr.rank_texts("推荐信", items, lambda one: dict(one), {"title": 2.0})
        self.assertEqual(found[0][1]["title"], "推荐信")

    def test_every_keyword_when_asked(self) -> None:
        self.assertEqual(_ranked("王老师 推荐信", ["给王老师写推荐信", "推荐信模板", *self.FILLER], every=True),
                         ["给王老师写推荐信"])


if __name__ == "__main__":
    unittest.main()
