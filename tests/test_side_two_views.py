"""TWO VIEWS IN THE SIDE PANEL - THE CHAT AND THE NOTIFICATIONS (the user, 2026-11-30: "agent给你的提示(什么summary什么的)
和你chat上的东西分开。用两个view, 可以切换（两个地方都可以聊，当前焦点是哪个就在那里聊)"; "聊天派出的工作的消息 - 聊天视图";
"你让agent自己理解，就相当于是一个个msg, 然后有user回答"; "拆开吧" - "改")."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

import support  # noqa: F401
from support import ROOT, TemporaryAgent


class TheTwoConversationsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_notification_is_said_in_the_notifications_own(self) -> None:
        side, notes = self.app.side_conversation(), self.app.notes_conversation()
        self.assertNotEqual(side, notes)
        self.app._side_said_notification({"id": "n_1", "title": "Harbour summary", "message": "Three ferries today",
                                          "metadata": {"reason": "you read the timetable"}})
        said = self.app.conversations.messages(notes, limit=None)
        self.assertEqual([(one["metadata"] or {}).get("notification_id") for one in said], ["n_1"])
        self.assertEqual([one for one in self.app.conversations.messages(side, limit=None)
                          if (one.get("metadata") or {}).get("origin") == "notification"], [])

    def test_the_report_pops_a_summary_linking_it_does_not(self) -> None:
        # The user, 2026-12-04, of a "Your report - Your day" popup: "这里是个bug".
        popped = []
        self.app.show_report_popup = popped.append
        self.app._side_said_notification({"id": "n_2", "title": "Your day", "message": "The tide report shipped",
                                          "metadata": {"summary": True,
                                                       "daily_report": {"issue": "r_1", "link_only": True}}})
        self.assertEqual(popped, [])
        self.app._side_said_notification({"id": "n_3", "title": "Your report: 2 to know", "message": "",
                                          "metadata": {"summary": True, "daily_report": {"issue": "r_1", "sections": [
                                              {"title": "For you to know", "items": [{"id": "a"}, {"id": "b"}]}]}}})
        self.assertEqual([(one["issue"], one["title"], one["lines"]) for one in popped],
                         [("r_1", "Your report: 2 to know", ["For you to know: 2"])])

    def test_the_history_before_split_once(self) -> None:
        self.app.config.set("side_notes_split", "", internal=True)
        side = self.app.side_conversation()
        add = self.app.conversations.add_message
        kept = [add(side, "user", "When is the ferry?", metadata={"origin": "user"}),
                add(side, "assistant", "At nine.")]
        moved = [add(side, "assistant", "(Sent to the user as a notification: Summaries) ...",
                     metadata={"origin": "notification", "notification_id": "n_2"}),
                 add(side, "user", "Too long - shorter next time", metadata={"origin": "user",
                                                                           "about": {"kind": "card", "note": "n_2"}}),
                 add(side, "assistant", "Noted: shorter summaries.")]
        kept.append(add(side, "user", "And the tide?", metadata={"origin": "user"}))
        kept.append(add(side, "assistant", "High at noon."))
        self.app.config.set("side_notes_conversation_id", "", internal=True)
        notes = self.app.notes_conversation()
        self.assertEqual([one["id"] for one in self.app.conversations.messages(notes, limit=None)],
                         [one["id"] for one in moved], "the notifications' and what was said of their cards")
        self.assertEqual([one["id"] for one in self.app.conversations.messages(side, limit=None)],
                         [one["id"] for one in kept], "the chat's own stays")
        self.assertEqual(self.app._notes_split(notes), 0, "once")

    def test_each_view_read_its_own(self) -> None:
        from personalized_agent.api.routes import build_routes
        notes = self.app.notes_conversation()
        self.app.conversations.add_message(notes, "assistant", "A heads-up", metadata={"origin": "notification",
                                                                                       "notification_id": "n_3"})
        routes = build_routes(self.app)
        ask = lambda view: routes[("GET", "/api/side/conversation")](SimpleNamespace(
            get=lambda key, default=None: {"view": view}.get(key, default)))
        self.assertEqual(ask("notes")["conversation_id"], notes)
        chat = ask("")
        self.assertEqual(chat["conversation_id"], self.app.side_conversation())
        self.assertEqual(chat["notes_conversation_id"], notes, "known at once, its history drawn when shown")
        from personalized_agent.api.routes import SIDE_NOTES_MOST
        self.assertEqual(SIDE_NOTES_MOST, 20, "the notifications' heavy cards, so many at a time")

    def test_learned_there_as_of_what_made_them(self) -> None:
        from personalized_agent.app import NOTES_WHERE
        digest = self.app.chat_digest
        self.assertEqual(digest.more(), [self.app.notes_conversation()])
        self.assertEqual(digest.where(self.app.notes_conversation()), NOTES_WHERE)
        self.assertEqual(digest.where(self.app.side_conversation()), "")
        self.assertIn("never main_chat", NOTES_WHERE)

    def test_one_chat_and_the_notifications_pulled_down_above_it(self) -> None:
        """The user, 2026-12-06: "你把notification和instruction panel取消，就留一个chat。然后是这样，notification作为
        sidepanel上一个下拉框" - no tabs; the notifications in a log of their own, pulled down, put up, opening by
        themselves (which can be turned off); typed words always the chat's."""
        web = ROOT / "personalized_agent" / "api" / "web"
        html = (web / "notes.html").read_text(encoding="utf-8")
        self.assertNotIn("data-side-view", html)
        self.assertNotIn("side-help-log", html)
        self.assertIn('id="side-notes-log"', html)
        js = (web / "notes.js").read_text(encoding="utf-8")
        self.assertNotIn("sideViewShow", js)
        self.assertIn('id="side-notes-handle"', js)
        self.assertIn('id="side-notes-auto"', js)
        self.assertIn("return SIDE_NOTES_LOG && sideViewOfLine(line) === \"notes\" ? SIDE_NOTES_LOG : SIDE_LOG;", js)
        self.assertIn("conversation_id: (inNotes ? sideChat.notesId : sideChat.id) || null", js)
        self.assertIn('api.get("/api/side/conversation?view=notes")', js)
        self.assertIn("if (sideNotesDrop.open) sideNotesLoad();", js, "drawn when pulled down, not at the start")
        self.assertIn('localStorage.getItem("pa.sideNotesAuto") !== "0"', js, "opening by itself, on at first")
        css = (web / "styles.css").read_text(encoding="utf-8")
        # over the chat, never pushing it down (the user, 2026-12-06: "应该正常是把之前chat挡住")
        self.assertIn(".side-notes-drop.open { position: absolute; top: 0; left: 0; right: 0; height: var(--side-notes-open-h", css)
        self.assertIn(".side-notes-slot.open { height: var(--side-notes-closed-h, 34px); }", css)
        self.assertNotIn(".side-views", css)



def _chrome():
    from test_panels import _javascript_engine
    kind, engine = _javascript_engine()
    return engine if kind == "chrome" else None


@unittest.skipUnless(_chrome(), "no browser here to draw in")
class TheChatsHistoryWhicheverViewWasLeftTests(unittest.TestCase):

    def test_left_pulled_down_the_chat_still_shows_its_history(self) -> None:
        """The user, 2026-12-03: "为什么chat刚打开是这样的，没有历史消息" - the panel left on Notifications (kept in
        localStorage), the application started again: the chat's history was drawn as the notifications' lines, hidden.
        Since 2026-12-06 the notifications are pulled down over the chat: left so, the chat's history is still the
        chat's, shown under them, and their cards in their own log."""
        import json
        import re
        import subprocess
        import tempfile
        from pathlib import Path
        web = ROOT / "personalized_agent" / "api" / "web"
        said = {"conversation_id": "conv_side", "followups": [], "earlier": False, "from": "",
                "messages": [
                    {"id": "m1", "role": "user", "content": "When is the reading group?",
                     "created_at": "2026-12-01T10:00:00+00:00", "metadata": {"origin": "user"}},
                    {"id": "m2", "role": "assistant", "content": "Thursday at four.",
                     "created_at": "2026-12-01T10:00:05+00:00", "metadata": {"origin": "user"}}]}
        page = (web / "notes.html").read_text(encoding="utf-8")
        page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css))"',
                      lambda m: f'{m.group(1)}="{(web / m.group(2)).as_uri()}"', page)
        notes = {"conversation_id": "conv_notes", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": "n1", "role": "assistant", "content": "(Sent to the user as a notification: Summaries) Ferry at nine",
             "created_at": "2026-12-01T09:00:00+00:00",
             "metadata": {"origin": "notification", "notification_id": "note_1", "title": "Ferry at nine"}}]}
        stub = ("<script>localStorage.setItem('pa.sideNotesOpen','1');const SAID=" + json.dumps(said) + ";"
                "const NOTES=" + json.dumps(notes) + ";"
                "window.fetch=async(u)=>{u=String(u);const b=!u.includes('/api/side/conversation')?{}"
                ":u.includes('view=notes')?NOTES:SAID;return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{const L=document.getElementById('side-chat-log');"
                "const N=document.getElementById('side-notes-log');"
                "const lines=[...L.querySelectorAll(':scope > [data-who]')];"
                "document.title=JSON.stringify({asNotes:lines.filter(n=>n.dataset.view==='notes').length,"
                "notes:[...N.querySelectorAll(':scope > .side-note')].filter(n=>n.offsetParent).length,"
                "open:document.getElementById('side-notes-handle').getAttribute('aria-expanded'),"
                "shown:lines.filter(n=>n.offsetParent).map(n=>n.textContent.replace(/\s+/g,' ').trim())});},3000);"
                "</script>")
        page = page.replace("<head>", "<head>" + stub, 1)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "side.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=6000", "--window-size=440,900", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        out = json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertEqual(out["asNotes"], 0, "the chat's lines are the chat's")
        self.assertEqual(out["open"], "true", "left pulled down, pulled down again")
        self.assertEqual(out["notes"], 1, "the notification's card in its own log, shown")
        self.assertEqual(len(out["shown"]), 2)
        self.assertIn("When is the reading group?", out["shown"][0])
        self.assertIn("Thursday at four.", out["shown"][1])

    def test_pulled_down_by_itself_at_their_end_and_kept_there_as_they_grow(self) -> None:
        # The user, 2026-12-06: "notifications自动展开的时候，没有自动跳到最下面，应该是要跳到最下面的".
        import json
        import re
        import subprocess
        import tempfile
        from pathlib import Path
        if not _chrome():
            self.skipTest("no Chrome or Edge here")
        web = ROOT / "personalized_agent" / "api" / "web"
        page = (web / "notes.html").read_text(encoding="utf-8")
        page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css))"',
                      lambda m: f'{m.group(1)}="{(web / m.group(2)).as_uri()}"', page)
        notes = {"conversation_id": "conv_notes", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": f"n{n}", "role": "assistant", "content": f"(Sent to the user as a notification: Summaries) Ferry {n}",
             "created_at": f"2026-12-01T09:{n:02d}:00+00:00",
             "metadata": {"origin": "notification", "notification_id": f"note_{n}", "title": f"Ferry {n}"}}
            for n in range(30)]}
        said = {"conversation_id": "conv_side", "followups": [], "earlier": False, "from": "", "messages": []}
        stub = ("<script>localStorage.setItem('pa.sideNotesOpen','0');const SAID=" + json.dumps(said) + ";"
                "const NOTES=" + json.dumps(notes) + ";"
                "window.fetch=async(u)=>{u=String(u);const b=!u.includes('/api/side/conversation')?{}"
                ":u.includes('view=notes')?NOTES:SAID;return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                # pulled down by itself, then a card's picture drawn after it opened: taller (headless Chrome's clock
                # runs ahead of its timers - the growth a moment after, within the time it is followed)
                "setTimeout(()=>{sideAutoTurn();setTimeout(()=>{const N=document.getElementById('side-notes-log');"
                "const c=N.lastElementChild;const g=document.createElement('div');g.style.height='300px';c.appendChild(g);},100);},1500);"
                "setTimeout(()=>{const B=document.getElementById('side-notes-body');"
                "document.title=JSON.stringify({open:document.getElementById('side-notes-handle').getAttribute('aria-expanded'),"
                "gap:Math.round(B.scrollHeight-B.scrollTop-B.clientHeight),tall:B.scrollHeight>B.clientHeight});},3200);"
                "</script>")
        page = page.replace("<head>", "<head>" + stub, 1)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "side.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=6000", "--window-size=440,900", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        out = json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        self.assertEqual(out["open"], "true")
        self.assertTrue(out["tall"], "more than fits: a scroll to make")
        self.assertLessEqual(out["gap"], 4, "at the end, the card grown since followed")

    def test_pulled_down_over_the_chat_which_never_moves(self) -> None:
        # The user, 2026-12-06: "notification expand的时候，应该正常是把之前chat挡住，而不是直接把chat的内容下移".
        import json
        import re
        import subprocess
        import tempfile
        from pathlib import Path
        if not _chrome():
            self.skipTest("no Chrome or Edge here")
        web = ROOT / "personalized_agent" / "api" / "web"
        page = (web / "notes.html").read_text(encoding="utf-8")
        page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css))"',
                      lambda m: f'{m.group(1)}="{(web / m.group(2)).as_uri()}"', page)
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        stub = ("<script>localStorage.setItem('pa.sideNotesOpen','0');localStorage.removeItem('pa.sideNotesHeight');"
                "const E=" + json.dumps(empty) + ";"
                "window.fetch=async(u)=>new Response(JSON.stringify(String(u).includes('/api/side/conversation')?E:{}),"
                "{headers:{'content-type':'application/json'}});"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{const L=document.getElementById('side-chat-log');const a=L.getBoundingClientRect();"
                "sideNotesOpen(true);const b=L.getBoundingClientRect();"
                "const D=document.getElementById('side-notes-drop').getBoundingClientRect();"
                "document.title=JSON.stringify({top:[a.top,b.top],height:[a.height,b.height],dropBottom:D.bottom,"
                "dropTall:D.height});},1500);</script>")
        page = page.replace("<head>", "<head>" + stub, 1)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "side.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=4000", "--window-size=440,900", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        out = json.loads(found.group(1).replace("&quot;", '"'))
        self.assertEqual(out["top"][0], out["top"][1], "the chat stays where it was")
        self.assertEqual(out["height"][0], out["height"][1], "and as tall")
        self.assertGreater(out["dropTall"], 200, "the notifications over it")
        self.assertGreater(out["dropBottom"], out["top"][1] + 100, "down over the chat")

    def test_how_far_they_come_down_dragged_and_kept(self) -> None:
        # The user, 2026-12-06: "这个notifications 下拉到哪里，鼠标是可以resize的".
        import json
        import re
        import subprocess
        import tempfile
        from pathlib import Path
        web = ROOT / "personalized_agent" / "api" / "web"
        page = (web / "notes.html").read_text(encoding="utf-8")
        page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css))"',
                      lambda m: f'{m.group(1)}="{(web / m.group(2)).as_uri()}"', page)
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        drag = ("const G=document.getElementById('side-notes-grip');const D=document.getElementById('side-notes-drop');"
                "const r=G.getBoundingClientRect();const y=r.top+4;const at=(k,yy)=>G.dispatchEvent(new PointerEvent(k,"
                "{bubbles:true,cancelable:true,button:0,pointerId:1,clientX:200,clientY:yy}));")
        stub = ("<script>localStorage.setItem('pa.sideNotesOpen','1');localStorage.removeItem('pa.sideNotesHeight');"
                "const E=" + json.dumps(empty) + ";"
                "window.fetch=async(u)=>new Response(JSON.stringify(String(u).includes('/api/side/conversation')?E:{}),"
                "{headers:{'content-type':'application/json'}});"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{" + drag + "const before=D.offsetHeight;at('pointerdown',y);at('pointermove',y-150);"
                "at('pointerup',y-150);const after=D.offsetHeight;const kept=localStorage.getItem('pa.sideNotesHeight');"
                "at('pointerdown',y-150);at('pointermove',y-5000);at('pointerup',y-5000);const least=D.offsetHeight;"
                "const B=D.querySelector('.side-notes-bar');const h=D.offsetHeight;"
                "B.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0,pointerId:2,clientY:y-150}));"
                "B.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,button:0,pointerId:2,clientY:y+100}));"
                "B.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,button:0,pointerId:2,clientY:y+100}));"
                "const barMoved=D.offsetHeight!==h;"
                "G.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}));"
                "document.title=JSON.stringify({before,after,kept:Number(kept),least,back:D.offsetHeight,barMoved});},1500);"
                "</script>")
        page = page.replace("<head>", "<head>" + stub, 1)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "side.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=4000", "--window-size=440,900", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        out = json.loads(found.group(1).replace("&quot;", '"'))
        self.assertLess(abs(out["after"] - (out["before"] - 150)), 3, "followed the pointer up")
        self.assertEqual(out["kept"], out["after"], "kept for next time")
        self.assertEqual(out["least"], 120, "never smaller than its least")
        self.assertLessEqual(abs(out["back"] - out["before"]), 2, "a double click: back to its share")
        self.assertFalse(out["barMoved"], "only the line at its foot sizes it, never the bar")


class ThePictureAboutToBeSentTests(unittest.TestCase):

    def test_pressed_it_is_seen_larger(self) -> None:
        """The user, 2026-11-30: "这里的图片，允许我点击上传的图片，他会放大给我看详细"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = js.index("function sideFilesDraw(")
        drawn = js[start:js.index("async function sideAttach(", start)]
        self.assertIn("small.onclick = () => sideLarger(`/api/chat/file?id=${encodeURIComponent(one.id)}`);", drawn)


if __name__ == "__main__":
    unittest.main()
