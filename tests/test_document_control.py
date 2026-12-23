"""A WORD OR WPS DOCUMENT EDITED ON THE USER'S SCREEN (agent/document_control.py, platform_layer/office_docs.py; the user,
2026-11-29: "比如我在本地edit docx, 他也应该可以edit"; "我两个都可以"; "所有模型的操作都是在焦点屏幕上完成的，而且打字要一个个
出来"). Read and pointed at by the writer's own object model - a stand-in here; no Word or WPS is touched."""
from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import document_control as dc
from personalized_agent.agent import screen_control as sc
from personalized_agent.platform_layer import office_docs as od

PARAGRAPHS = ["Harbour report", "The pier closes in March.", "Ferry times change in April.", "Signed, the harbour office"]


class _Range:
    def __init__(self, doc, start, end):
        self.doc, self.Start, self.End = doc, start, end

    @property
    def Text(self):
        return self.doc.body[self.Start:self.End]

    @property
    def Duplicate(self):
        return _Range(self.doc, self.Start, self.End)

    @property
    def Find(self):
        rng = self

        class Finder:
            def ClearFormatting(self):
                pass

            def Execute(self, FindText="", **_):
                at = rng.doc.body.find(FindText, rng.Start, rng.End)
                if at < 0:
                    return False
                rng.Start, rng.End = at, at + len(FindText)
                return True
        return Finder()

    def Collapse(self, where):
        if where == od.COLLAPSE_START:
            self.End = self.Start
        else:
            self.Start = self.End

    def Select(self):
        self.doc.selected = (self.Start, self.End)


class _Doc:
    def __init__(self, name="Report.docx", path="C:/made/up/Report.docx"):
        self.Name, self.FullName, self.Saved, self.TrackRevisions = name, path, True, False
        self.body = "\r".join(PARAGRAPHS) + "\r"
        self.selected = None
        self.ActiveWindow = SimpleNamespace(Caption=name, Activate=lambda: None)

    @property
    def Content(self):
        return _Range(self, 0, len(self.body))

    def Range(self, start, end):
        return _Range(self, start, end)

    def Paragraphs(self, n):
        starts = [0]
        for one in PARAGRAPHS:
            starts.append(starts[-1] + len(one) + 1)
        return SimpleNamespace(Range=_Range(self, starts[n - 1], starts[n]))

    def Activate(self):
        pass


class _App:
    def __init__(self, doc):
        self.ActiveDocument, self.Documents = doc, SimpleNamespace(Count=1)
        self.ActiveWindow = doc.ActiveWindow
        self.Selection = SimpleNamespace(Text="The pier")
        self.activated = 0

    def Activate(self):
        self.activated += 1


def _running(apps):
    return lambda prog_id: apps.get(prog_id)


def _control(title="Report.docx - Word"):
    told = []
    return SimpleNamespace(on=True, config=SimpleNamespace(get=lambda key, default=None: default),
                           read_front=lambda: {"title": title}, said=told.append), told


@mock.patch.object(sys, "platform", "win32")
@mock.patch.object(sc, "SAY_PAUSE", 0)
@mock.patch.object(sc, "AFTER_PAUSE", 0)
@mock.patch.object(sc, "AFTER_CHANGE", 0)
@mock.patch.object(sc, "CLICK_SETTLE", 0)
@mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: "")
class TheDocumentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = _Doc()
        self.app = _App(self.doc)
        # The stand-in's paragraphs: callable, with a count, as Word's are.
        doc = self.doc

        class Paragraphs:
            Count = len(PARAGRAPHS)

            def __call__(self, n):
                return _Doc.Paragraphs(doc, n)
        self.doc.Paragraphs = Paragraphs()
        patcher = mock.patch.object(od, "_running", _running({"Word.Application": self.app}))
        patcher.start()
        self.addCleanup(patcher.stop)
        # Where comtypes is not (a Mac): a stand-in, as Word is - the documents are the stand-in's.
        try:
            import comtypes.client  # noqa: F401
        except ImportError:
            import types
            stand_in = mock.patch.dict(sys.modules, {"comtypes": types.ModuleType("comtypes"),
                                                     "comtypes.client": types.ModuleType("comtypes.client")})
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def test_read_by_paragraphs_never_without_the_screen(self) -> None:
        control, _told = _control()
        said = dc.read(control, {})
        self.assertEqual((said["writer"], said["name"], said["paragraphs"], said["saved"], said["track_changes"]),
                         ("Word", "Report.docx", 4, True, False))
        self.assertIn("¶2: The pier closes in March.", said["text"])
        self.assertEqual(said["selected"], "The pier")
        with mock.patch.object(dc, "READ_MOST", 60):
            part = dc.read(control, {"from_paragraph": 2})
        self.assertTrue(part["text"].startswith("¶2:"))
        self.assertIn("from_paragraph", part["more"])
        control.on = False
        self.assertIn("you do not have the screen", dc.read(control, {})["error"])

    def test_not_in_a_private_folder(self) -> None:
        control, _told = _control()
        with mock.patch("personalized_agent.common.privacy_folders.is_private", lambda path, config=None: True):
            self.assertIn("private folders", dc.read(control, {})["error"])
            self.assertIn("private folders", dc.select(control, {"say": "x", "paragraph": 2})["error"])
        self.assertIsNone(self.doc.selected, "nothing selected there")

    def test_a_place_selected_in_its_window_said_first(self) -> None:
        control, told = _control()
        self.assertIn("say first", dc.select(control, {"paragraph": 2})["error"])
        said = dc.select(control, {"say": "Selecting the pier's line.", "paragraph": 2})
        self.assertEqual(told, ["Selecting the pier's line."])
        self.assertEqual(said["selected"], "The pier closes in March.", "the words, not the paragraph's end")
        self.assertTrue(said["in_front"])
        self.assertIn("type with screen_act", said["next"])
        self.assertGreater(self.app.activated, 0, "its window brought to the front")
        said = dc.select(control, {"say": "x", "paragraph": 3, "find": "April"})
        self.assertEqual(said["selected"], "April")
        start = self.doc.body.index("April")
        self.assertEqual(self.doc.selected, (start, start + 5))
        dc.select(control, {"say": "x", "paragraph": 3, "at": "end"})
        end = self.doc.body.index("April.") + len("April.")
        self.assertEqual(self.doc.selected, (end, end), "the caret before the paragraph's end")
        dc.select(control, {"say": "x", "find": "Signed", "at": "start"})
        self.assertEqual(self.doc.selected, (self.doc.body.index("Signed"),) * 2)
        self.assertIn("not in paragraph 1", dc.select(control, {"say": "x", "paragraph": 1, "find": "April"})["error"])
        self.assertIn("no paragraph 9", dc.select(control, {"say": "x", "paragraph": 9})["error"])

    def test_wps_when_word_is_not_open_and_its_window_not_in_front_said(self) -> None:
        wps_doc = _Doc("Ferry.docx", "C:/made/up/Ferry.docx")
        wps = _App(wps_doc)
        with mock.patch.object(od, "_running", _running({"KWPS.Application": wps})):
            said = dc.read(_control("Ferry.docx - WPS Office")[0], {})
            self.assertEqual((said["writer"], said["name"]), ("WPS", "Ferry.docx"))
        with mock.patch.object(od, "_running", _running({})):
            self.assertIn("no document is open in Word or WPS", dc.read(_control()[0], {})["error"])
        control, _told = _control("Some other window")
        self.assertIn("click into it first", dc.select(control, {"say": "x", "paragraph": 1})["next"])


class WhereItSitsTests(unittest.TestCase):
    def test_in_the_chat_alone_and_in_the_rules(self) -> None:
        from personalized_agent.agent.core.agent_core import CHAT_ONLY_TOOLS
        for name in ("document_read", "document_select", "screen_ask"):
            self.assertIn(name, CHAT_ONLY_TOOLS)
        self.assertIn("document_select selects the place in its window", sc.RULES)
        self.assertIn("letter by letter", sc.RULES)
        added = {}
        dc.add_tools(SimpleNamespace(add=lambda spec, run: added.__setitem__(spec.name, spec)), _control()[0])
        self.assertEqual(set(added), {"document_read", "document_select"})
        self.assertIn("never pasted", added["document_select"].description)


if __name__ == "__main__":
    unittest.main()
