"""THE CHATS SEARCHED, AND THE CHAT WINDOW'S LIST (chat-navigation.js, api/routes.py; the user, 2026-12-06: "chat要有search
的功能" - "chat panel每个chat session现在没有move to new topic这个选项了" - "chat panel里这个resize也没有对齐中线").
Everything here is made up."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import ROOT, TemporaryAgent
from test_side_two_views import _chrome

from personalized_agent.api.routes import build_routes

WEB = ROOT / "personalized_agent" / "api" / "web"


def _asked(**said):
    return SimpleNamespace(get=lambda name, default=None: said.get(name, default), body=said, query={})


class SearchRouteTests(unittest.TestCase):
    def test_each_chat_found_once_with_its_newest_message_and_how_many(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        harbour = app.conversations.create(made_by="chat")
        garden = app.conversations.create(made_by="chat")
        stamp = iter(f"2026-12-01T09:{n:02d}:00+00:00" for n in range(60))
        said = {}
        for conversation, role, words in [(harbour, "user", "When is the TIDE high?"),
                                          (harbour, "assistant", "The tide is high at noon."),
                                          (garden, "user", "Water the beans"),
                                          (garden, "assistant", "Low tide words here too")]:
            one = app.conversations.add_message(conversation, role, words)
            app.db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (next(stamp), one["id"]))
            said[words] = one["id"]
        hits = build_routes(app)[("GET", "/api/conversations/search")](_asked(q="tide"))["hits"]
        by = {one["conversation_id"]: one for one in hits}
        self.assertEqual(set(by), {harbour, garden})
        self.assertEqual((by[harbour]["id"], by[harbour]["count"]), (said["The tide is high at noon."], 2), "the newest")
        self.assertEqual((by[harbour]["before"], by[harbour]["found"], by[harbour]["after"]),
                         ("The ", "tide", " is high at noon."))
        self.assertEqual(build_routes(app)[("GET", "/api/conversations/search")](_asked(q="  "))["hits"], [])

    def test_only_the_chats_own_listed_and_found(self) -> None:
        """The user, 2026-12-15: "你主chat里的conversation和chat打开的要分开" - "chat里只认chat创建的会话": the side panel's
        chat, its notifications, a reply to one of their messages, a card's - none listed or found among the chats; a
        new chat's first message, or its "New chat", makes one of the chat's."""
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        side, notes, chat = app.side_conversation(), app.notes_conversation(), app.conversations.create(made_by="chat")
        reply = app.conversations.create(title="Reply to one message")
        card = app.conversations.create(title="Bring the ferry tickets")
        told = app.conversations.add_message(notes, "assistant", "The ferry leaves at the tide")
        app.conversations.set_metadata(told["id"], {"thread": reply})
        for conversation in (side, reply, chat, card):
            app.conversations.add_message(conversation, "user", "When is the tide?")
        routes = build_routes(app)
        listed = {one["id"] for one in routes[("GET", "/api/conversations")](_asked())["conversations"]}
        self.assertIn(chat, listed)
        self.assertFalse(listed & {side, notes, reply, card}, "made elsewhere: not chats")
        found = {one["conversation_id"] for one in routes[("GET", "/api/conversations/search")](_asked(q="tide"))["hits"]}
        self.assertEqual(found, {chat})
        made = routes[("POST", "/api/conversations")](_asked())["id"]
        self.assertEqual(app.conversations.conversation(made)["made_by"], "chat", "its New chat")


def _pop(stub: str, budget: int = 4000) -> dict:
    page = (WEB / "chat_pop.html").read_text(encoding="utf-8")
    page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css))"',
                  lambda m: f'{m.group(1)}="{(WEB / m.group(2)).as_uri()}"', page)
    page = page.replace("<head>", "<head><script>" + stub + "</script>", 1)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "pop.html"
        path.write_text(page, encoding="utf-8")
        done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                               "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                               f"--virtual-time-budget={budget}", "--window-size=760,620", "--dump-dom", path.as_uri()],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
    assert found, done.stdout[-600:]
    return json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))


CONVERSATIONS = {"conversations": [
    {"id": "c1", "title": "Harbour survey", "updated_at": "2026-12-01T09:00:00Z", "project_id": None, "pinned_at": None},
    {"id": "c2", "title": "Bean garden", "updated_at": "2026-12-01T08:00:00Z", "project_id": None, "pinned_at": None},
    {"id": "c3", "title": "Ferry times", "updated_at": "2026-12-01T07:00:00Z", "project_id": None, "pinned_at": None}]}
HITS = {"hits": [{"conversation_id": "c2", "id": "m22", "role": "assistant", "created_at": "2026-12-01T08:00:00Z",
                  "count": 3, "before": "Water at ", "found": "tide", "after": " time"}]}
OPENED = {"conversation_id": "c2", "messages": [
    {"id": f"m{n}", "role": "assistant" if n % 2 else "user", "content": f"line {n}" + (" tide" if n == 22 else ""),
     "created_at": "2026-12-01T08:00:00Z", "metadata": {}} for n in range(30)], "followups": []}
FETCH = ("const CV=" + json.dumps(CONVERSATIONS) + ";const HITS=" + json.dumps(HITS) + ";const OPENED="
         + json.dumps(OPENED) + ";window.ASKED=[];"
         "window.fetch=async(u)=>{u=String(u);window.ASKED.push(u);const b=u.includes('/api/conversations/search')?(u.includes('q=tide')?HITS:{hits:[]}):"
         "u.includes('/api/conversations')?CV:u.includes('/api/conversation?')?OPENED:{conversation_id:null,messages:[],"
         "followups:[],topics:[]};return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
         "window.EventSource=function(){return{addEventListener(){},close(){}}};")


@unittest.skipUnless(_chrome(), "no Chrome or Edge here")
class ChatWindowListTests(unittest.TestCase):
    def test_searched_by_title_and_by_what_was_said_the_message_opened_there(self) -> None:
        out = _pop(FETCH + (
            "const rows=()=>[...document.querySelectorAll('.chat-history [data-conversation]')].map(b=>b.dataset.conversation);"
            "setTimeout(()=>{const S=document.querySelector('[data-chat-search]');window.R={all:rows()};"
            "S.value='tide';S.dispatchEvent(new Event('input'));"
            "setTimeout(()=>{window.R.found=rows();const H=document.querySelector('.chat-search-hit');"
            "window.R.hit=H&&H.textContent;window.R.mark=H&&H.querySelector('mark').textContent;H.click();"
            "setTimeout(()=>{const box=document.querySelector('#chat-log [data-said=\"m22\"]');"
            "window.R.flashed=!!(box&&box.classList.contains('chat-found'));"
            "S.value='ferry';S.dispatchEvent(new Event('input'));"
            "setTimeout(()=>{window.R.title=rows();S.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));"
            "setTimeout(()=>{window.R.back=rows();window.R.asked=window.ASKED.filter(u=>u.includes('search')).length;"
            "document.title=JSON.stringify(window.R);},400);},400);},400);},400);},1200);"))
        self.assertEqual(out["all"], ["c1", "c2", "c3"])
        self.assertEqual(out["found"], ["c2"], "only the chat the words were said in")
        self.assertEqual((out["hit"], out["mark"]), ("Water at tide time +2", "tide"))
        self.assertTrue(out["flashed"], "opened at the message found, shown")
        self.assertEqual(out["title"], ["c3"], "by its title too")
        self.assertEqual(out["back"], ["c1", "c2", "c3"], "Escape: all again")

    def test_no_topics_in_the_one_lists_menu(self) -> None:
        # the user, 2026-12-06: "move to a new topic删掉"
        out = _pop(FETCH + (
            "setTimeout(()=>{document.querySelector('.chat-nav-line .chat-nav-more').click();"
            "const items=[...document.querySelectorAll('.chat-nav-menu [role=menuitem]')];"
            "document.title=JSON.stringify({items:items.map(b=>b.textContent)});},1200);"))
        self.assertEqual(out["items"], ["Pin", "Rename", "Delete"])

    def test_its_width_line_on_the_lists_own_edge(self) -> None:
        out = _pop(FETCH + (
            "setTimeout(()=>{const s=document.querySelector('.chat-sidebar').getBoundingClientRect();"
            "const g=document.querySelector('.chat-sidebar-grip').getBoundingClientRect();"
            "const a=parseFloat(getComputedStyle(document.querySelector('.chat-sidebar-grip'),'::after').left);"
            "document.title=JSON.stringify({edge:s.right-0.5,line:g.left+a+1,left:g.left,right:g.right});},1200);"))
        self.assertLessEqual(abs(out["line"] - out["edge"]), 1, "the line on the list's edge")
        self.assertGreaterEqual(min(out["edge"] - out["left"], out["right"] - out["edge"]), 5, "room on both sides")


if __name__ == "__main__":
    unittest.main()
