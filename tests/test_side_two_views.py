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

    def test_one_chat_and_the_notifications_behind_the_watermelon(self) -> None:
        """The user, 2026-12-06: "你把notification和instruction panel取消，就留一个chat" - no tabs; the notifications in a
        log of their own; typed words always the chat's. 2026-12-13: "我现在要把notification panel去掉 ... 右下角变成一个
        西瓜的logo ... 我点击西瓜logo, 会弹出现在的notification channel" - no pull-down: the watermelon opens them."""
        web = ROOT / "personalized_agent" / "api" / "web"
        html = (web / "notes.html").read_text(encoding="utf-8")
        self.assertNotIn("data-side-view", html)
        self.assertNotIn("side-help-log", html)
        self.assertIn('id="side-notes-log"', html)
        self.assertIn('id="side-notes-logo"', html)
        self.assertIn('<img src="/api/avatar/icon.png?size=80"', html)
        self.assertTrue((web / "watermelon-logo.png").is_file(), "the watermelon's own, when the face cannot be had")
        # what pops and the history stand outside the box's form: their cards have forms of their own
        self.assertLess(html.index('id="side-notes-history"'), html.index('<form id="side-compose"'))
        js = (web / "notes.js").read_text(encoding="utf-8")
        self.assertNotIn("sideViewShow", js)
        for gone in ("side-notes-handle", "side-notes-auto", "side-notes-grip", "side-notes-slot", "pa.sideNotesOpen",
                     "pa.sideNotesHeight"):
            self.assertNotIn(gone, js)
        self.assertIn("return SIDE_NOTES_LOG && sideViewOfLine(line) === \"notes\" ? SIDE_NOTES_LOG : SIDE_LOG;", js)
        self.assertIn("conversation_id: (inNotes ? sideChat.notesId : sideChat.id) || null", js)
        self.assertIn('api.get("/api/side/conversation?view=notes")', js)
        self.assertIn("if (sideNotesDrop.open) sideNotesLoad();", js, "drawn when opened, not at the start")
        self.assertIn('if (logo) logo.onclick = () => sideNotesOpen(!sideNotesDrop.open, "the user");', js)
        # NO HEAD OF ITS OWN (the user, 2026-12-18: "我说的整个notifications 都不要"): no title, no x
        for gone in ("side-notes-history-head", "side-notes-history-close"):
            self.assertNotIn(gone, html + js)
        css = (web / "styles.css").read_text(encoding="utf-8")
        self.assertNotIn(".side-notes-drop", css)
        self.assertNotIn(".side-views", css)
        # the panel's rule that hides the rest of the page lets them through
        self.assertEqual(css.count(":not(#side-notes-anchor)"), 2)
        # IT WEARS THE AVATAR CHOSEN (the user, 2026-12-13: "你这个logo形象要根据你选择的avatar来"), drawn again when
        # another is chosen
        face = js[js.index("function sideLogoFace()"):js.index("if (SIDE_LOG) {", js.index("function sideLogoFace()"))]
        self.assertIn('document.querySelector("#side-notes-logo img")', face)
        self.assertIn("picture.src = `${SIDE_LOGO_FACE}&v=${Date.now()}`;", face, "a new one asked for when chosen")
        self.assertIn('const SIDE_LOGO_FACE = "/api/avatar/icon.png?size=80";', js)
        self.assertIn('line.addEventListener("character", () => sideAgentFace());', js)
        self.assertIn("sideLogoFace();", js[js.index("async function sideAgentFace()"):js.index("function sideLogoFace()")])
        # THE CHOSEN FACE FROM THE START (the user, 2026-12-20: "每次打开的时候都会先加载初始的西瓜样子，再跳到现在的"): the
        # page's own picture is it, not the watermelon's own replaced once asked; the watermelon's own only on an error
        self.assertIn('<img src="/api/avatar/icon.png?size=80" alt="" draggable="false">', html)
        self.assertNotIn('<img src="/watermelon-logo.png"', html)
        self.assertIn('picture.addEventListener("error", plain);', face)

    def test_another_avatar_chosen_the_panel_is_told(self) -> None:
        seq = self.app.side_events.last
        self.app.bus.publish("character.changed", {"name": "harbour_cat"})
        self.assertIn("character", [kind for _seq, kind, _data in self.app.side_events.after(seq, 2.0)])



def _chrome():
    from test_panels import _javascript_engine
    kind, engine = _javascript_engine()
    return engine if kind == "chrome" else None


def _drawn(stub: str, budget: int = 6000) -> dict:
    """The side panel's page drawn in headless Chrome with `stub` first in its head (fetch and the stream stood in for);
    what the stub put in the page's title, read back."""
    import json
    import re
    import subprocess
    import tempfile
    from pathlib import Path
    web = ROOT / "personalized_agent" / "api" / "web"
    page = (web / "notes.html").read_text(encoding="utf-8")
    page = re.sub(r'(src|href)="/?([a-zA-Z][^":]*\.(?:js|css|png))"',
                  lambda m: f'{m.group(1)}="{(web / m.group(2)).as_uri()}"', page)
    page = page.replace("<head>", "<head>" + stub, 1)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "side.html"
        path.write_text(page, encoding="utf-8")
        done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                               "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                               f"--virtual-time-budget={budget}", "--window-size=440,900", "--dump-dom", path.as_uri()],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
    assert found is not None, done.stdout[-600:]
    return json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))


@unittest.skipUnless(_chrome(), "no browser here to draw in")
class TheNotificationsFromTheWatermelonTests(unittest.TestCase):

    def test_shut_at_the_start_and_the_chats_history_the_chats(self) -> None:
        """The user, 2026-12-03: "为什么chat刚打开是这样的，没有历史消息" - the chat's history is the chat's whatever was
        left open before; the notifications' history shut as the panel is drawn (an old pull-down's "open" kept in
        localStorage counts for nothing), opened by the watermelon."""
        import json
        said = {"conversation_id": "conv_side", "followups": [], "earlier": False, "from": "",
                "messages": [
                    {"id": "m1", "role": "user", "content": "When is the reading group?",
                     "created_at": "2026-12-01T10:00:00+00:00", "metadata": {"origin": "user"}},
                    {"id": "m2", "role": "assistant", "content": "Thursday at four.",
                     "created_at": "2026-12-01T10:00:05+00:00", "metadata": {"origin": "user"}}]}
        notes = {"conversation_id": "conv_notes", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": "n1", "role": "assistant", "content": "(Sent to the user as a notification: Summaries) Ferry at nine",
             "created_at": "2026-12-01T09:00:00+00:00",
             "metadata": {"origin": "notification", "notification_id": "note_1", "title": "Ferry at nine"}}]}
        stub = ("<script>localStorage.setItem('pa.sideNotesOpen','1');const SAID=" + json.dumps(said) + ";"
                "const NOTES=" + json.dumps(notes) + ";"
                "window.fetch=async(u)=>{u=String(u);const b=!u.includes('/api/side/conversation')?{}"
                ":u.includes('view=notes')?NOTES:SAID;return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "let first='';setTimeout(()=>{first=document.getElementById('side-notes-logo').getAttribute('aria-expanded');"
                "document.getElementById('side-notes-logo').click();},2000);"
                "setTimeout(()=>{const L=document.getElementById('side-chat-log');"
                "const N=document.getElementById('side-notes-log');"
                "const lines=[...L.querySelectorAll(':scope > [data-who]')];"
                "document.title=JSON.stringify({first,asNotes:lines.filter(n=>n.dataset.view==='notes').length,"
                "notes:[...N.querySelectorAll(':scope > .side-note')].filter(n=>n.offsetParent).length,"
                "open:document.getElementById('side-notes-logo').getAttribute('aria-expanded'),"
                "shown:lines.filter(n=>n.offsetParent).map(n=>n.textContent.replace(/\\s+/g,' ').trim())});},3500);"
                "</script>")
        out = _drawn(stub)
        self.assertEqual(out["first"], "false", "shut as the panel is drawn")
        self.assertEqual(out["asNotes"], 0, "the chat's lines are the chat's")
        self.assertEqual(out["open"], "true", "opened by the watermelon")
        self.assertEqual(out["notes"], 1, "the notification's card in its own log, shown")
        self.assertEqual(len(out["shown"]), 2)
        self.assertIn("When is the reading group?", out["shown"][0])
        self.assertIn("Thursday at four.", out["shown"][1])

    def test_opened_at_their_end_and_kept_there_as_they_grow(self) -> None:
        # The user, 2026-12-06: "notifications自动展开的时候，没有自动跳到最下面，应该是要跳到最下面的".
        import json
        notes = {"conversation_id": "conv_notes", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": f"n{n}", "role": "assistant", "content": f"(Sent to the user as a notification: Summaries) Ferry {n}",
             "created_at": f"2026-12-01T09:{n:02d}:00+00:00",
             "metadata": {"origin": "notification", "notification_id": f"note_{n}", "title": f"Ferry {n}"}}
            for n in range(30)]}
        said = {"conversation_id": "conv_side", "followups": [], "earlier": False, "from": "", "messages": []}
        stub = ("<script>const SAID=" + json.dumps(said) + ";"
                "const NOTES=" + json.dumps(notes) + ";"
                "window.fetch=async(u)=>{u=String(u);const b=!u.includes('/api/side/conversation')?{}"
                ":u.includes('view=notes')?NOTES:SAID;return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                # opened from the watermelon, then a card's picture drawn after it opened: taller (headless Chrome's
                # clock runs ahead of its timers - the growth a moment after, within the time it is followed)
                "setTimeout(()=>{document.getElementById('side-notes-logo').click();setTimeout(()=>{const N=document.getElementById('side-notes-log');"
                "const c=N.lastElementChild;const g=document.createElement('div');g.style.height='300px';c.appendChild(g);},100);},1500);"
                "setTimeout(()=>{const B=document.getElementById('side-notes-body');"
                "document.title=JSON.stringify({open:document.getElementById('side-notes-logo').getAttribute('aria-expanded'),"
                "gap:Math.round(B.scrollHeight-B.scrollTop-B.clientHeight),tall:B.scrollHeight>B.clientHeight});},3200);"
                "</script>")
        out = _drawn(stub)
        self.assertEqual(out["open"], "true")
        self.assertTrue(out["tall"], "more than fits: a scroll to make")
        self.assertLessEqual(out["gap"], 4, "at the end, the card grown since followed")

    def test_a_view_over_the_whole_chat_which_never_moves_the_watermelon_lit_and_shut_again(self) -> None:
        # The user, 2026-12-06: "应该正常是把之前chat挡住，而不是直接把chat的内容下移"; 2026-12-13: "弹出的notification panel
        # 是覆盖整个的（就和切换view一样)。点击之后logo有底色，代表已经切换了view".
        import json
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        stub = ("<script>const E=" + json.dumps(empty) + ";"
                "window.fetch=async(u)=>new Response(JSON.stringify(String(u).includes('/api/side/conversation')?E:{}),"
                "{headers:{'content-type':'application/json'}});"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{const L=document.getElementById('side-chat-log');const a=L.getBoundingClientRect();"
                "const S=document.querySelector('#notes-page .notes-scroll').getBoundingClientRect();"
                "const W=document.getElementById('side-notes-logo');const bg0=getComputedStyle(W).backgroundColor;W.click();"
                "const b=L.getBoundingClientRect();const bg1=getComputedStyle(W).backgroundColor;"
                "const D=document.getElementById('side-notes-history').getBoundingClientRect();const w=W.getBoundingClientRect();"
                "const onTop=document.elementFromPoint(w.left+w.width/2,w.top+w.height/2);"
                "const logoOnTop=Boolean(onTop&&onTop.closest('#side-notes-logo'));"
                "W.click();"
                "const shut=document.getElementById('side-notes-history').hidden;const bg2=getComputedStyle(W).backgroundColor;W.click();"
                "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));"
                "document.title=JSON.stringify({top:[a.top,b.top],height:[a.height,b.height],view:[D.top,D.bottom,D.left,D.right],"
                "chat:[S.top,S.bottom,S.left,S.right],logoOnTop,lit:bg1!==bg0,back:bg2===bg0,shut,"
                "esc:document.getElementById('side-notes-history').hidden});},1500);</script>")
        out = _drawn(stub, 4000)
        self.assertEqual(out["top"][0], out["top"][1], "the chat stays where it was")
        self.assertEqual(out["height"][0], out["height"][1], "and as tall")
        for got, chat in zip(out["view"], out["chat"]):
            self.assertLessEqual(abs(got - chat), 1, "the whole of the chat's place, as a view")
        self.assertTrue(out["logoOnTop"], "the watermelon over it, to be pressed")
        self.assertTrue(out["lit"], "lit while its view shows")
        self.assertTrue(out["back"], "not lit once back to the chat")
        self.assertTrue(out["shut"], "the watermelon pressed again shuts it")
        self.assertTrue(out["esc"], "Esc too")

    def test_chat_about_this_in_the_history_keeps_it_shown_till_something_is_sent(self) -> None:
        # The user, 2026-12-13: "chat about this选中之后，先不要切回主屏幕，只有发送了才切回主屏幕".
        import json
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        notes = {"conversation_id": "conv_notes", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": "n1", "role": "assistant", "content": "(Sent to the user as a notification: Summaries) Ferry at nine",
             "created_at": "2026-12-01T09:00:00+00:00",
             "metadata": {"origin": "notification", "notification_id": "note_1", "title": "Ferry at nine"}}]}
        stub = ("<script>const E=" + json.dumps(empty) + ";const NOTES=" + json.dumps(notes) + ";"
                "window.fetch=async(u)=>{u=String(u);const b=!u.includes('/api/side/conversation')?{}"
                ":u.includes('view=notes')?NOTES:E;return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{document.getElementById('side-notes-logo').click();},1200);"
                "setTimeout(()=>{const H=document.getElementById('side-notes-history');"
                "H.querySelector('.side-chat-about').click();"
                "setTimeout(()=>{const kept=!H.hidden;const chip=document.getElementById('side-replying').hidden?'':"
                "document.querySelector('#side-replying .side-replying-title').textContent;"
                "sideSend('Move it to ten');"
                "setTimeout(()=>{document.title=JSON.stringify({kept,chip,sent:H.hidden,"
                "lit:document.getElementById('side-notes-logo').getAttribute('aria-expanded')});},300);},200);},2200);"
                "</script>")
        out = _drawn(stub)
        self.assertTrue(out["kept"], "still shown once Chat about this is pressed")
        self.assertIn("Ferry at nine", out["chip"], "the reference over the box")
        self.assertTrue(out["sent"], "back to the chat once sent")
        self.assertEqual(out["lit"], "false")

    def _popping(self, idle: int, then: str, kind: str = "headsup", name: str = "Heads up") -> dict:
        """A notification comes after the first load (the list asked again, as the stream's "notes" makes it), then
        `then` runs at once, and what pops is looked at in its first second and again after its minute."""
        import json
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        old = {"id": "note_old", "title": "Waiting from before", "said": "Waiting from before", "at": "2026-12-01T08:00:00+00:00"}
        new = {"id": "note_new", "title": "The ferry moved", "at": "2026-12-01T09:00:00+00:00",
               "said": "The nine o'clock ferry leaves at ten today.\nQuick replies: Got it | Not needed",
               "url": "https://example.org/ferry"}
        stub = ("<script>localStorage.removeItem('pa.sidePopUnread');const E=" + json.dumps(empty) + ";"
                "const OLD=" + json.dumps(old) + ";const NEW=" + json.dumps(new) + ";let rows=[OLD];"
                "document.hasFocus=()=>false;"
                "window.fetch=async(u)=>{u=String(u);let b={};"
                "if(u.includes('/api/side/conversation'))b=E;"
                "else if(u.includes('/api/notifications/waiting_list'))b={sections:[{name:" + json.dumps(name) + ","
                "kind:" + json.dumps(kind) + ",rows}]};"
                "else if(u.includes('/api/side/idle'))b={idle:" + str(int(idle)) + "};"
                "return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "const look=()=>{const P=document.querySelector('#side-chat-log > .side-pop');"
                "return P?{note:P.dataset.note,left:P.querySelector('.side-pop-left').textContent,"
                "words:P.querySelector('.notes-text')?P.querySelector('.notes-text').textContent:'',"
                "about:Boolean(P.querySelector('.side-chat-about')),quick:P.querySelectorAll('.side-quick-reply,.notes-quick button').length,"
                "last:document.getElementById('side-chat-log').lastElementChild===P}:null;};"
                "let first=null,during=null;"
                "setTimeout(()=>{first=look();rows=[OLD,NEW];loadNotes(true);"
                "setTimeout(()=>{during=look();" + then + "},1200);},2000);"
                "setTimeout(()=>{const C=document.getElementById('side-notes-logo-count');"
                "document.title=JSON.stringify({first,during,after:look(),count:C.hidden?0:Number(C.textContent),"
                "kept:Number(localStorage.getItem('pa.sidePopUnread')||0),"
                "chip:document.getElementById('side-replying').hidden?'':document.querySelector('#side-replying .side-replying-title').textContent,"
                "inLog:Boolean(document.querySelector('#side-notes-log [data-note=\"note_new\"]'))});},70000);"
                "</script>")
        return _drawn(stub, 80000)

    def test_one_that_comes_pops_for_a_minute_with_its_countdown_and_only_its_words(self) -> None:
        # The user, 2026-12-13: "有notification的时候从logo里弹出来 ... 只持续 ... 1分钟吧，要有倒计时显示还有多久消失";
        # "就内容，和add to collection, 或者chat about this (add to collection只对recommended content有)".
        out = self._popping(5, "")
        self.assertIsNone(out["first"], "those there at the first load do not pop")
        self.assertEqual(out["during"]["note"], "note_new")
        # said what it counts (the user, 2026-12-14: "取消时间要更明确的说倒计时是什么意思")
        self.assertIn(out["during"]["left"], ("Closes in 0:59", "Closes in 0:58"), "its countdown")
        self.assertIn("leaves at ten today", out["during"]["words"])
        self.assertNotIn("Quick replies", out["during"]["words"])
        self.assertTrue(out["during"]["about"], "Chat about this")
        self.assertEqual(out["during"]["quick"], 0, "no quick replies")
        # a message at the chat's end, taken back when its time is up (the user, 2026-12-14: "弹出来不要是一个panel, 而是chat
        # 里的一个内容（只是时间到了会撤回)")
        self.assertTrue(out["during"]["last"], "the chat's last message while it shows")
        self.assertIsNone(out["after"], "gone after its minute")
        self.assertTrue(out["inLog"], "its card in the history as ever")
        self.assertEqual(out["count"], 0, "at the computer: not counted")

    def test_popped_while_away_it_is_counted_on_the_watermelon_till_the_history_is_opened(self) -> None:
        # The user, 2026-12-13: "不在电脑前的时候弹出的内容，加入未读（logo显示几个未读)。然后每次展开历史记录之后未读数字清零".
        out = self._popping(600, "")
        self.assertIsNone(out["after"])
        self.assertEqual((out["count"], out["kept"]), (1, 1), "one missed")

    def test_the_history_opened_sets_the_number_back_and_takes_what_pops(self) -> None:
        out = self._popping(600, "document.getElementById('side-notes-logo').click();")
        self.assertIsNone(out["after"], "what popped goes as the history opens")
        self.assertEqual((out["count"], out["kept"]), (0, 0), "opened: 0")

    def test_chat_about_this_on_it_puts_it_over_the_box_and_it_goes(self) -> None:
        out = self._popping(600, "document.querySelector('#side-chat-log > .side-pop .side-chat-about').click();")
        self.assertIsNone(out["after"])
        self.assertIn("The ferry moved", out["chip"], "the reference over the chat's box")
        self.assertEqual(out["count"], 0, "pressed: seen")

    def test_popped_below_what_is_read_it_waits_and_the_foot_says_so(self) -> None:
        # The user, 2026-12-14: one added below a chat scrolled up went unseen and was taken back - "看不见时，chat 底部出一个
        # 小提示 ... 倒计时只在它真的出现在屏幕上时才走 ... 没出现在屏幕上就撤回的话，西瓜的未读数加一".
        import json
        said = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": f"m{n}", "role": "user" if n % 2 else "assistant", "content": f"Line {n} about the abcitem plan.",
             "created_at": f"2026-12-01T08:{n:02d}:00+00:00"} for n in range(40)]}
        new = {"id": "note_new", "title": "A page on ferries", "at": "2026-12-01T09:00:00+00:00",
               "said": "A page on ferries.", "url": "https://example.org/ferry"}
        stub = ("<script>localStorage.removeItem('pa.sidePopUnread');const S=" + json.dumps(said) + ";"
                "const NEW=" + json.dumps(new) + ";let rows=[];document.hasFocus=()=>true;"
                "window.fetch=async(u)=>{u=String(u);let b={};"
                "if(u.includes('/api/side/conversation'))b=S;"
                "else if(u.includes('/api/notifications/waiting_list'))b={sections:[{name:'Recommended content',"
                "kind:'recommendations',rows}]};"
                "else if(u.includes('/api/side/idle'))b={idle:5};"
                "return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "const look=()=>{const P=document.querySelector('#side-chat-log > .side-pop');"
                "const C=document.getElementById('side-pop-below');"
                "return {pop:Boolean(P),left:P?P.querySelector('.side-pop-left').textContent:'',"
                "chip:C&&!C.hidden?C.textContent:''};};"
                "let held=null,later=null;"
                "setTimeout(()=>{const B=document.querySelector('#notes-page .notes-scroll');B.scrollTop=0;"
                "rows=[NEW];loadNotes(true);"
                "setTimeout(()=>{held=look();setTimeout(()=>{later=look();"
                "document.getElementById('side-pop-below').click();},5000);},1200);},2000);"
                "setTimeout(()=>{document.title=JSON.stringify({held,later,shown:look()});},11500);"
                "</script>")
        out = _drawn(stub, 14000)
        self.assertTrue(out["held"]["pop"], "it popped, below")
        self.assertEqual(out["held"]["chip"], "↓ A new recommendation", "the chat's foot says so")
        self.assertEqual(out["later"]["left"], "Closes in 1:00", "out of view, its minute waits")
        self.assertTrue(out["later"]["pop"], "never taken back unseen")
        self.assertEqual(out["shown"]["chip"], "", "pressed: brought into view")
        self.assertNotEqual(out["shown"]["left"], "Closes in 1:00", "on the screen, its minute runs")

    def test_a_step_up_from_a_tall_pop_is_not_pulled_back(self) -> None:
        # The user, 2026-12-15: a pop taller than the screen "不能上翻（会被强制拉下来)" - the history's card, written a word
        # at a time behind the watermelon, took the chat to its end with each word while it stood within 120 px of it.
        import json
        chat = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": [
            {"id": f"m{n}", "role": "user" if n % 2 else "assistant", "content": f"Line {n} of the ferry rota.",
             "created_at": "2026-12-01T10:00:00+00:00", "metadata": {"origin": "user"}} for n in range(10)]}
        old = {"id": "note_old", "title": "Waiting from before", "said": "Waiting from before",
               "at": "2026-12-01T08:00:00+00:00"}
        tall = {"id": "note_tall", "title": "The ferry moved", "at": "2026-12-01T09:00:00+00:00",
                "said": "\n".join(f"Ferry note {n}: the nine o'clock boat leaves at ten." for n in range(40))}
        stub = ("<script>localStorage.removeItem('pa.sidePopUnread');const E=" + json.dumps(chat) + ";"
                "const OLD=" + json.dumps(old) + ";const TALL=" + json.dumps(tall) + ";let rows=[OLD];"
                "document.hasFocus=()=>true;"
                "window.fetch=async(u)=>{u=String(u);let b={};"
                "if(u.includes('/api/side/conversation'))b=E;"
                "else if(u.includes('/api/notifications/waiting_list'))b={sections:[{name:'Heads up',kind:'headsup',rows}]};"
                "else if(u.includes('/api/side/idle'))b={idle:0};"
                "return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "const S=()=>document.querySelector('#notes-page .notes-scroll');"
                "const far=()=>Math.round(S().scrollHeight-S().scrollTop-S().clientHeight);"
                "const out={};"
                "setTimeout(()=>{rows=[OLD,TALL];loadNotes(true);},1500);"
                "setTimeout(()=>{out.pop=Boolean(document.querySelector('#side-chat-log > .side-pop'));out.atStart=far();"
                "S().dispatchEvent(new WheelEvent('wheel',{deltaY:-20,bubbles:true}));S().scrollTop-=20;},3000);"
                "setTimeout(()=>{out.stepped=far();const d=document.createElement('div');d.style.height='30px';"
                "document.getElementById('side-chat-log').appendChild(d);},3300);"
                "setTimeout(()=>{out.grown=far();document.title=JSON.stringify(out);},3700);"
                "</script>")
        out = _drawn(stub, 6000)
        self.assertTrue(out["pop"])
        self.assertEqual(out["atStart"], 0, "it came at the chat's end")
        self.assertEqual(out["stepped"], 20, "a step up, not taken back while the history's card is written")
        self.assertGreaterEqual(out["grown"], 50, "and what grows under it (30 px, the chat's gap besides) leaves the "
                                                  "view where it was read")

    def test_a_report_pops_once_its_summary_and_see_details_finds_its_card(self) -> None:
        # The user, 2026-12-14: "为什么倒计时结束了还有这个"; "每个item 我怎么才能看详情".
        import json
        empty = {"conversation_id": "conv", "followups": [], "earlier": False, "from": "", "messages": []}
        summary = {"id": "note_sum", "title": "Your day", "at": "2026-12-01T09:00:00+00:00",
                   "structured": {"headline": "Two wait for you.", "parts": [{"label": "Waiting for you", "points": [
                       {"head": "Ferry form", "text": "needs your name"}]}]},
                   "daily_report": {"issue": "rep_1", "link_only": True}}
        report = {"id": "note_rep", "title": "Your report: 1 waiting for you", "said": "Your report: 1 waiting for you",
                  "at": "2026-12-01T09:00:01+00:00", "daily_report": {"issue": "rep_1", "sections": [
                      {"key": "waits", "title": "Waiting for you", "items": [{"title": "Ferry form", "text": "Its whole text"}]}]}}
        told = [{"id": f"m{n}", "role": "assistant", "content": "(Sent to the user as a notification: Summaries) " + one["title"],
                 "created_at": one["at"], "metadata": {"origin": "notification", "notification_id": one["id"],
                                                       "title": one["title"], "daily_report": one["daily_report"]}}
                for n, one in enumerate((summary, report))]
        notes = dict(empty, conversation_id="conv_notes", messages=told)
        stub = ("<script>const E=" + json.dumps(empty) + ";const NOTES=" + json.dumps(notes) + ";"
                "const SUM=" + json.dumps(summary) + ";const REP=" + json.dumps(report) + ";let rows=[];"
                "window.fetch=async(u)=>{u=String(u);let b={};"
                "if(u.includes('/api/side/conversation'))b=u.includes('view=notes')?NOTES:E;"
                "else if(u.includes('/api/notifications/waiting_list'))b={sections:[{name:'Summaries',kind:'summaries',rows}]};"
                "return new Response(JSON.stringify(b),{headers:{'content-type':'application/json'}})};"
                "window.EventSource=function(){return{addEventListener(){},close(){}}};"
                "setTimeout(()=>{rows=[SUM,REP];loadNotes(true);"
                "setTimeout(()=>{const pops=[...document.querySelectorAll('#side-chat-log > .side-pop')].map((p)=>p.dataset.note);"
                "const D=document.querySelector('#side-chat-log > .side-pop .side-pop-details');const details=D?D.textContent:'';"
                "if(D)D.click();"
                "setTimeout(()=>{const at=document.querySelector('#side-notes-body [data-report-load=\"rep_1\"]');"
                "document.title=JSON.stringify({pops,details,open:!document.getElementById('side-notes-history').hidden,"
                "found:Boolean(at&&at.closest('.side-msg.side-report-found'))});},700);},1200);},2000);</script>")
        out = _drawn(stub, 9000)
        self.assertEqual(out["pops"], ["note_sum"], "the summary pops, the report's own card does not")
        self.assertEqual(out["details"], "See details")
        self.assertTrue(out["open"], "the notifications shown")
        self.assertTrue(out["found"], "at the report's card")

class ThePictureAboutToBeSentTests(unittest.TestCase):

    def test_pressed_it_is_seen_larger(self) -> None:
        """The user, 2026-11-30: "这里的图片，允许我点击上传的图片，他会放大给我看详细"."""
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = js.index("function sideFilesDraw(")
        drawn = js[start:js.index("async function sideAttach(", start)]
        self.assertIn("small.onclick = () => sideLarger(`/api/chat/file?id=${encodeURIComponent(one.id)}`);", drawn)


if __name__ == "__main__":
    unittest.main()
