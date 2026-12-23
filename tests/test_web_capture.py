"""WHAT THE BROWSER EXTENSION READS ON THE WEB, KEPT FOR THE AGENT AT ONCE (the user, 2026-11-23: "浏览器extension做更
aggresively的content retrieval，比如你那些gmail的信息，gpt.com/claude.com的信息都得保留"; "extension会实时把信息传给app";
"这个信息要作为initial activity input给heartbeat的"; "包括要支持在线填报之类的"; "Multi-page Next: 可以的").

The sites' readers and the main-text reading run in node on saved, made-up pages (tests/web_capture_dom.js - no
browser is started); the privacy limits; duplicates dropped and only what changed sent; the captures forwarded to a
made-up application at once, queued while it is off; the 30-day summary; the records reaching the activity signals;
a form read, Next pressed and the final submit never. Everything here is made up."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.heartbeat.activity import web_records
from personalized_agent.platform_layer import browser_extension as extension
from personalized_agent.platform_layer import native_host, web_forms

TESTS = Path(__file__).resolve().parent
WEB = TESTS.parents[0] / "personalized_agent" / "resources" / "browser_extension"
HAS_SOURCE = (WEB / "capture.js").is_file()
SOURCES = "the extension's sources are in the private repository alone"
NODE = shutil.which("node")

GMAIL = """<html><head><title>Inbox - ada@example.org - Mail</title></head><body><div role="main">
<h2 class="hP" data-thread-perm-id="thread-f:1001">Harbour survey dates</h2>
<div class="adn"><span class="gD" email="bo@example.net" name="Bo Lantern">Bo Lantern</span>
<span class="g3" title="Mon, Nov 3, 9:12 AM">Nov 3</span>
<div class="a3s"><p>Hi Ada,</p><p>Can we move the survey to Thursday? My card 4111 1111 1111 1111 is not for you.</p></div>
<span class="aV3">plan.pdf</span></div>
<div class="adn"><span class="gD" email="ada@example.org">Ada Quill</span><span class="g3" title="Mon, Nov 3, 10:01 AM">Nov 3</span>
<div class="a3s"><p>Thursday works.</p></div></div>
<div contenteditable="true" role="textbox">a reply being written, never sent</div>
</div></body></html>"""

GMAIL_LIST = """<html><head><title>Inbox (2) - ada@example.org - Mail</title></head><body><div role="main"><table>
<tr class="zA zE"><td><span class="yP" email="bo@example.net" name="Bo Lantern">Bo</span></td>
<td><span class="bog">Harbour survey dates</span><span class="y2"> - Can we move it to Thursday?</span></td>
<td class="xW"><span title="Mon, Nov 3, 9:12 AM">Nov 3</span></td></tr>
<tr class="zA yO"><td><span class="zF" email="office@example.net" name="Ferry Office">Ferry Office</span>
<span class="yP" email="ada@example.org" name="Ada Quill">me</span></td>
<td><span class="bog">Timetable for March</span><span class="y2"> – The spring times are out.</span></td>
<td class="xW"><span title="Sun, Nov 2, 4:00 PM">Nov 2</span></td></tr>
</table></div></body></html>"""

# OTHER MAIL SITES' LISTS (2026-12-05): QQ Mail's sender with e= and n=, NetEase's a title "Name <address>",
# Outlook's a title with the address - each row a mail; made up, as everything here.
QQ_LIST = """<html><head><title>QQ Mail - Inbox</title></head><body><div id="list">
<table class="i M"><tr><td><nobr><span e="lists@neighbours.example.net" n="Your Orchard neighbours">Your Orchard neighbours</span></nobr></td>
<td><u class="tt">My parcel came to your door</u><span> - Can I come and get it?</span></td></tr></table>
<table class="i M unread"><tr><td><span e="bo@example.net" n="Bo Lantern">Bo Lantern</span></td>
<td><u class="tt">Harbour survey dates</u></td></tr></table>
</div></body></html>"""

QQ_OPENED = """<html><head><title>QQ Mail - Harbour survey dates</title></head><body><div id="read">
<table><tr><td>From: <span e="bo@example.net" n="Bo Lantern">Bo Lantern</span></td></tr></table>
<article><h1>Harbour survey dates</h1><p>The survey boat is booked for the first week of March, and the crew is told.</p>
<p>We will meet at the north pier at seven, before the tide turns, and count the moorings from there.</p></article>
</div></body></html>"""

NETEASE_LIST = """<html><head><title>NetEase Mail</title></head><body><div class="list">
<div sign="letter"><span class="nui-user" title="Ferry Office &lt;office@example.net&gt;">Ferry Office</span>
<div>Timetable for March</div><div>The spring times are out.</div></div>
<div sign="letter"><span class="nui-user" title="Bo Lantern &lt;bo@example.net&gt;">Bo Lantern</span>
<div>Harbour survey dates</div></div>
</div></body></html>"""

OUTLOOK_LIST = """<html><head><title>Mail - Outlook</title></head><body><div role="listbox">
<div role="option" data-convid="c1"><span title="bo@example.net">Bo Lantern</span><span>Harbour survey dates</span></div>
<div role="option" data-convid="c2"><span title="ada@example.org">Ada Quill</span><span>Thursday works</span></div>
</div></body></html>"""

GOOGLE = """<html><head><title>orchard ferry times - Google Search</title></head><body>
<a href="#main">Skip to main content</a><div id="search"><div id="rso">
<div id="m-x-content"><div data-subtree="aimc"><div>AI Mode Conversation</div><div>You said: orchard ferry times</div>
<div role="heading" aria-level="2">AI Overview</div><div>Ferries leave the north pier every hour [Highlight start]from six in the morning[Highlight end].</div></div></div>
<div class="MjjYud"><a href="https://ferry.example.org/times"><h3>Ferry times - Orchard Island</h3></a>
<div class="VwiC3b">Boats leave every hour.</div></div>
<div class="MjjYud"><a href="https://visit.example.net/"><h3>Orchard Island visitors</h3></a>
<div class="VwiC3b">Where to stay.</div></div>
<div class="related-question-pair" data-q="When is the last ferry?" data-lk="a1"><span>When is the last ferry?</span>
<span>An error has occurred. Please try again later.</span></div>
<div class="related-question-pair" data-q="Can bikes go on the ferry?" data-lk="a2"><span>Can bikes go on the ferry?</span>
<div>Bikes ride free on every crossing, and there is a rack on the lower deck for twelve of them at a time.</div></div>
</div></div><main><p>A maps page's own words, long enough to be its main text and nothing more than that, said here
so that the main-text reading has something of its own to find on a page that is not a search at all.</p></main>
</body></html>"""

BILIBILI = """<html><head><title>Pruning pear trees in winter_哔哩哔哩_bilibili</title></head><body>
<div class="bili-header">大会员 消息 动态 收藏 历史</div>
<div class="video-info"><h1 class="video-title">Pruning pear trees in winter</h1></div>
<div class="up-info"><a class="up-name">Orchard Keeper</a></div>
<div class="player">17:26 / 28:15 弹幕礼仪 发送</div>
<div class="desc-info-text">How and when to cut back old wood.</div>
<div class="tag-panel"><a class="tag-link">gardening</a></div>
<bili-comments><template shadowrootmode="open"><div id="feed">
<bili-comment-thread-renderer><template shadowrootmode="open">
<bili-comment-renderer><template shadowrootmode="open"><div id="body">
<bili-comment-user-info><template shadowrootmode="open"><div id="user-name"><a>Plum Fan</a></div></template></bili-comment-user-info>
<bili-rich-text><template shadowrootmode="open"><p id="contents"><span>Thank you, this helped my two trees.</span></p></template></bili-rich-text>
</div></template></bili-comment-renderer>
<bili-comment-replies-renderer><template shadowrootmode="open">
<bili-comment-reply-renderer><template shadowrootmode="open">
<bili-comment-user-info><template shadowrootmode="open"><div id="user-name"><a>Quince Reader</a></div></template></bili-comment-user-info>
<bili-rich-text><template shadowrootmode="open"><p id="contents"><span>Which saw do you use?</span></p></template></bili-rich-text>
</template></bili-comment-reply-renderer>
</template></bili-comment-replies-renderer>
</template></bili-comment-thread-renderer>
</div></template></bili-comments>
<div class="reply-item"><span class="user-name">Old Layout</span><span class="reply-content">Still the older list.</span></div>
<div class="recommend-list"><p>Recommended next: grafting apples</p></div>
</body></html>"""

CHATGPT = """<html><head><title>Tide tables</title></head><body><main>
<div data-message-author-role="user"><div class="whitespace-pre-wrap">When is high tide at the harbour?</div></div>
<div data-message-author-role="assistant"><div class="markdown"><p>High tide is at 14:20.</p></div></div>
%s
</main><form><textarea>a question not yet sent</textarea></form></body></html>"""

CLAUDE = """<html><head><title>Garden plan - Claude</title></head><body>
<div data-testid="user-message"><p>Plan a herb garden.</p></div>
<div data-is-streaming="%s"><div class="font-claude-message"><p>Start with basil and thyme.</p></div></div>
</body></html>"""

GEMINI = """<html><head><title>Gemini</title></head><body>
<user-query><div class="query-text">Name three seabirds.</div></user-query>
<model-response><message-content><p>Gull, tern and puffin.</p></message-content></model-response>
</body></html>"""

ARTICLE = """<html><head><title>The quiet harbour - Notes</title></head><body>
<nav><a href="/">Home</a> <a href="/about">About</a></nav>
<article><h1>The quiet harbour</h1><p>Boats rest here in the winter, out of the wind.</p>
<p>The survey counted forty moorings.</p>
<p>Sign in code: 482913 was sent to you.</p></article>
<form><label>Search <input value="my own words"></label><input type="password" value="hunter2"></form>
<footer>Copyright</footer></body></html>"""

FORM = """<html><head><title>Membership</title></head><body><form>
<div>Page 2 of 3</div>
<label for="name">Full name</label><input id="name" required>
<label for="pw">Password</label><input id="pw" type="password" value="hunter2">
<label for="size">Shirt size</label><select id="size"><option>Small</option><option>Large</option></select>
<fieldset><legend>Will you volunteer?</legend><label><input type="radio" name="v" value="y"> Yes</label>
<label><input type="radio" name="v" value="n"> No</label></fieldset>
<label><input type="checkbox" id="news"> Newsletter</label>
<button type="button" id="back">Back</button>
<button type="submit" id="next">Next</button>
<button type="submit" id="send">Submit</button>
<div role="button" id="pay">Continue to payment</div>
</form></body></html>"""


# GOOGLE DOCS (the user, 2026-11-24): its words on a canvas - nothing of them in the page; its title box an input.
GDOCS = """<html><head><title>Harbour survey plan - Google Docs</title></head><body>
<div id="docs-chrome"><input class="docs-title-input" value="Harbour survey plan typed"></div>
<div class="navigation-widget"><div class="navigation-item navigation-item-level-0"><div class="navigation-item-content">Moorings</div></div>
<div class="navigation-item navigation-item-level-1"><div class="navigation-item-content">Winter counts</div></div></div>
<div class="kix-appview-editor"><div class="kix-page"><canvas class="kix-canvas-tile-content"></canvas></div></div>
<iframe class="docs-texteventtarget-iframe"></iframe>
<div contenteditable="true" role="textbox">a sentence being typed</div>
</body></html>"""

# OVERLEAF (the user, 2026-11-24: "NOT the editor's typed text"): its editor a contenteditable; the PDF's text layer.
OVERLEAF = """<html><head><title>Tide paper - Online LaTeX Editor Overleaf</title></head><body>
<nav><span class="ide-redesign-toolbar-project-name">Tide paper</span></nav>
<ul role="tree"><li role="treeitem" aria-label="chapters" aria-expanded="true"><div class="entity">chapters</div>
<ul role="group"><li role="treeitem" aria-label="intro.tex" aria-selected="true"><div class="entity">intro.tex</div></li>
<li role="treeitem" aria-label="methods.tex" aria-selected="false"><div class="entity">methods.tex</div></li></ul></li>
<li role="treeitem" aria-label="main.tex" aria-selected="false"><div class="entity">main.tex</div></li></ul>
<ul role="tree" class="outline-item-list"><li class="outline-item" role="treeitem" aria-label="Introduction">
<div class="outline-item-row"><button class="outline-item-link">Introduction</button></div>
<ul role="group"><li class="outline-item" role="treeitem" aria-label="Tides at the harbour">
<button class="outline-item-link">Tides at the harbour</button></li></ul></li></ul>
<div class="cm-editor"><div class="cm-content" contenteditable="true" role="textbox">
<div class="cm-line">\\section{Introduction} a draft sentence still being typed</div></div></div>
<div class="pdfjs-viewer pdfjs-viewer-outer"><div class="pdfjs-viewer-inner" role="tabpanel"><div class="pdfViewer">
<div class="page" data-page-number="1"><canvas></canvas><div class="textLayer"><span>1 Introduction</span><br role="presentation">
<span>The harbour has two tides a day.</span></div></div>
<div class="page" data-page-number="2"><canvas></canvas><div class="textLayer"><span>Forty moorings were counted.</span></div></div>
</div></div></div></body></html>"""


def run_in_node(script: str, page: str, url: str, what: str):
    with tempfile.TemporaryDirectory(prefix="web-capture-") as work:
        path = Path(work) / "page.html"
        path.write_text(page, encoding="utf-8")
        done = subprocess.run([NODE, str(TESTS / "web_capture_dom.js"), str(WEB / script), str(path), url, what],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout or "null")


def read(page: str, url: str):
    return run_in_node("capture.js", page, url, "__watermelonCapture.readNow(document, location.href)")


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class TheSitesReadersTests(unittest.TestCase):

    def test_a_gmail_thread_whole_senders_times_attachments_never_a_box_nor_a_card(self) -> None:
        said = read(GMAIL, "https://mail.google.com/mail/u/0/#inbox/FMfcgzQ")
        self.assertEqual((said["kind"], said["adapter"], said["key"]), ("mail", "gmail", "thread-f:1001"))
        self.assertEqual(said["fields"]["subject"], "Harbour survey dates")
        self.assertEqual(said["fields"]["senders"], ["Bo Lantern <bo@example.net>", "Ada Quill <ada@example.org>"])
        self.assertEqual(said["fields"]["attachments"], ["plan.pdf"])
        self.assertEqual([one["at"] for one in said["parts"]], ["Mon, Nov 3, 9:12 AM", "Mon, Nov 3, 10:01 AM"])
        self.assertIn("move the survey to Thursday", said["parts"][0]["text"])
        whole = json.dumps(said)
        self.assertNotIn("4111", whole, "a card number cut out")
        self.assertNotIn("never sent", whole, "a box's words never read")

    def test_a_gmail_list_each_row_its_senders_subject_opening_and_time(self) -> None:
        # 0.0.14 (the user, 2026-12-04: "浏览器extension难道不能读 Gmail 收件箱列表" - "当然").
        said = read(GMAIL_LIST, "https://mail.google.com/mail/u/0/#inbox")
        self.assertEqual((said["kind"], said["adapter"], said["key"], said["fields"]["list"]),
                         ("page", "gmail", "list:inbox", "inbox"))
        self.assertEqual([one["text"] for one in said["parts"]],
                         ["[unread] Bo Lantern - Harbour survey dates - Can we move it to Thursday?",
                          "Ferry Office, Ada Quill - Timetable for March - The spring times are out."])
        self.assertEqual(said["parts"][0]["at"], "Mon, Nov 3, 9:12 AM")
        self.assertEqual(said["fell_back"], "")
        # WHO, WITH THE ADDRESS (the user, 2026-12-05: "扩展多读发件地址"): in `who`, the row's words as before.
        self.assertEqual([one["who"] for one in said["parts"]],
                         ["Bo Lantern <bo@example.net>", "Ferry Office <office@example.net>, Ada Quill <ada@example.org>"])

    def test_other_mail_sites_lists_each_row_a_mail_with_its_senders_address(self) -> None:
        # The user, 2026-12-05: "不只是gmail, 常见的qq邮箱，outlook, 163邮箱之类也是一样的".
        qq = read(QQ_LIST, "https://mail.qq.com/cgi-bin/frame_html")
        self.assertEqual((qq["adapter"], qq["kind"], qq["key"]), ("qqmail", "page", "list:frame_html"))
        self.assertEqual([one["text"] for one in qq["parts"]],
                         ["Your Orchard neighbours - My parcel came to your door - Can I come and get it?",
                          "[unread] Bo Lantern - Harbour survey dates"])
        self.assertEqual(qq["parts"][0]["who"], "Your Orchard neighbours <lists@neighbours.example.net>")
        netease = read(NETEASE_LIST, "https://mail.163.com/js6/main.jsp#inbox")
        self.assertEqual((netease["adapter"], netease["key"]), ("mail163", "list:inbox"))
        self.assertEqual(netease["parts"][0]["text"], "Ferry Office - Timetable for March The spring times are out.")
        self.assertEqual(netease["parts"][0]["who"], "Ferry Office <office@example.net>")
        outlook = read(OUTLOOK_LIST, "https://outlook.live.com/mail/0/")
        self.assertEqual((outlook["adapter"], outlook["kind"]), ("outlook", "page"))
        self.assertEqual([one["who"] for one in outlook["parts"]],
                         ["Bo Lantern <bo@example.net>", "Ada Quill <ada@example.org>"])
        self.assertEqual(outlook["parts"][1]["text"], "Ada Quill - Thursday works")

    def test_a_mail_sites_page_with_no_list_is_its_main_text_and_no_miss_of_the_reader(self) -> None:
        # One row with an address is likelier an opened mail's heading; most of a mail site's pages are mails.
        opened = read(QQ_OPENED, "https://mail.qq.com/cgi-bin/readmail")
        self.assertEqual((opened["adapter"], opened["fell_back"]), ("generic", ""))
        self.assertIn("survey boat is booked", json.dumps(opened["parts"]))

    def test_google_results_each_title_address_and_words_under_it(self) -> None:
        said = read(GOOGLE, "https://www.google.com/search?q=orchard+ferry+times")
        self.assertEqual((said["kind"], said["adapter"], said["key"], said["fields"]["searched"]),
                         ("page", "google_search", "search:orchard ferry times", "orchard ferry times"))
        # Its AI overview and its questions too (the user, 2026-12-04: "让扩展读").
        self.assertEqual([one["text"] for one in said["parts"]],
                         ["AI Overview:\nFerries leave the north pier every hour from six in the morning.",
                          "Ferry times - Orchard Island - https://ferry.example.org/times\nBoats leave every hour.",
                          "Orchard Island visitors - https://visit.example.net/\nWhere to stay.",
                          "Question: When is the last ferry?",
                          "Question: Can bikes go on the ferry?\nBikes ride free on every crossing, and there is a rack "
                          "on the lower deck for twelve of them at a time."])
        self.assertNotIn("Skip to main content", json.dumps(said))
        self.assertIn("Ferries leave the north pier", said["view"])

    def test_an_ai_overview_found_by_its_heading_when_its_marks_change(self) -> None:
        page = GOOGLE.replace('id="m-x-content"', 'id="x1"').replace('data-subtree="aimc"', 'data-x="1"').replace(
            ">AI Overview<", ">AI 概览<").replace("every hour [", "every hour, all year round, in fair weather and in "
                                                 "foul; the boats keep their times and their crews know every rock "
                                                 "of the strait by heart, as the guide to the island says of them [")
        said = read(page, "https://www.google.com/search?q=orchard+ferry+times")
        self.assertTrue(said["parts"][0]["text"].startswith("AI Overview:\nFerries leave the north pier every hour, all"))
        self.assertNotIn("You said", said["parts"][0]["text"])

    def test_a_folded_ai_overview_is_what_it_shows_till_it_is_opened(self) -> None:
        # The user, 2026-12-04: "只记 AI 概览默认展开的那一段，或者你点开了才记全文".
        folded = ("<html><head><title>pears - Google Search</title></head><body><div id='rso'>"
                  "<div id='m-x-content'><div data-subtree='aimc'>"
                  "<div data-top='100'>Prune pears in late winter.</div>"
                  "<div data-top='300'>Cut back to an outward bud.</div>"
                  "<div data-top='700'>Thin the fruit in early summer.</div>"
                  "<div data-top='2400'>Feed them in spring.</div></div>"
                  "<div role='button' aria-expanded='%s' data-top='500'>Show more</div></div>"
                  "<div class='MjjYud' data-top='2600'><a href='https://pears.example.org/'><h3>Pear care</h3></a></div>"
                  "</div></body></html>")
        texts = lambda said: [one["text"] for one in said["parts"]]
        shut = read(folded % "false", "https://www.google.com/search?q=pears")
        self.assertEqual(texts(shut)[:3], ["AI Overview:\nPrune pears in late winter.", "Cut back to an outward bud.",
                                           "Pear care - https://pears.example.org/"])
        # Opened: what is on the screen of it (the user, 2026-12-04: "只记屏幕上的") - not what is below.
        opened = read(folded % "true", "https://www.google.com/search?q=pears")
        self.assertIn("Thin the fruit in early summer.", texts(opened))
        self.assertNotIn("Feed them in spring.", json.dumps(opened))

    def test_an_ai_overview_is_kept_as_far_as_it_was_scrolled(self) -> None:
        page = ("<html><head><title>pears - Google Search</title></head><body><div id='rso'>"
                "<div data-subtree='aimc'><div data-top='100'>Prune pears in late winter.</div>"
                "<div class='later' data-top='2400'>Feed them in spring.</div></div></div></body></html>")
        scrolled = ("(() => { const c = __watermelonCapture; const first = c.readNow(document, location.href);"
                    " document.querySelector('.later').setAttribute('data-top', '300');"
                    " document.querySelector('[data-subtree]').children[0].setAttribute('data-top', '-900');"
                    " return [first, c.readNow(document, location.href)]; })()")
        before, after = run_in_node("capture.js", page, "https://www.google.com/search?q=pears", scrolled)
        self.assertEqual([one["text"] for one in before["parts"]], ["AI Overview:\nPrune pears in late winter."])
        self.assertEqual([one["text"] for one in after["parts"]], ["AI Overview:\nPrune pears in late winter.",
                                                                   "Feed them in spring."], "what was seen stays")

    def test_another_google_page_is_its_main_text_and_says_nothing_of_it(self) -> None:
        said = read(GOOGLE, "https://www.google.com/maps")
        self.assertEqual((said["adapter"], said["fell_back"]), ("generic", ""))

    def test_a_bilibili_video_is_its_title_uploader_description_and_tags_alone(self) -> None:
        # The user, 2026-12-04: "视频网站给个title差不多了" - the uploader and description kept ("这个可以留"); never its
        # comments, its danmaku, its bars or what is recommended beside it.
        shadows = ("(() => { for (const t of document.querySelectorAll('template')) { const host = t.parentNode;"
                   " host.childNodes.splice(host.childNodes.indexOf(t), 1); host.shadowRoot = t; }"
                   " return __watermelonCapture.readNow(document, location.href); })()")
        said = run_in_node("capture.js", BILIBILI, "https://www.bilibili.com/video/BV1orchard11/", shadows)
        self.assertEqual((said["kind"], said["adapter"], said["key"], said["title"], said["fell_back"]),
                         ("page", "bilibili", "bilibili:BV1orchard11", "Pruning pear trees in winter", ""))
        self.assertEqual(said["fields"], {"uploader": "Orchard Keeper", "tags": ["gardening"]})
        self.assertEqual([(one.get("who"), one["text"]) for one in said["parts"]],
                         [("Orchard Keeper", "How and when to cut back old wood.")])
        self.assertEqual(said["view"], "Pruning pear trees in winter\nby Orchard Keeper\n"
                                       "How and when to cut back old wood.\nTags: gardening")
        self.assertTrue(said["covered"])
        self.assertNotIn("no_picture", said, "a video's page: the screenshot's rule as before")
        whole = json.dumps(said, ensure_ascii=False)
        for left_out in ("大会员", "动态", "弹幕礼仪", "17:26", "Recommended next", "Plum Fan", "Which saw", "Old Layout"):
            self.assertNotIn(left_out, whole)

    def test_a_long_description_is_what_shows_till_it_is_opened(self) -> None:
        words = "Cut back to an outward bud. " * 20
        page = ("<html><head><title>Pears_哔哩哔哩_bilibili</title></head><body><h1 class='video-title'>Pears</h1>"
                "<div class='video-desc-container'><div class='desc-info-text'>" + words + "</div>"
                "<div class='toggle-btn'><span>%s</span></div></div></body></html>")
        shut = read(page % "展开更多", "https://www.bilibili.com/video/BV1pears00001/")["parts"][0]["text"]
        self.assertLessEqual(len(shut), 205)
        self.assertTrue(shut.endswith(" …"))
        opened = read(page % "收起", "https://www.bilibili.com/video/BV1pears00001/")["parts"][0]["text"]
        self.assertEqual(opened, words.strip())

    def test_a_youtube_video_its_snippet_till_opened(self) -> None:
        page = ("<html><head><title>Grafting apples - YouTube</title></head><body><ytd-app>"
                "<ytd-watch-metadata><div id='title'><h1><yt-formatted-string>Grafting apples</yt-formatted-string></h1></div>"
                "<div id='owner'><ytd-channel-name id='channel-name'><a href='/@orchard'>Orchard Keeper</a></ytd-channel-name></div>"
                "<div id='description'><ytd-text-inline-expander %s>"
                "<div id='snippet'><span id='attributed-snippet-text'>Whip and tongue grafts, step by step.</span></div>"
                "<div id='expanded'>Whip and tongue grafts, step by step. Tools: a knife and tape. Chapters follow.</div>"
                "</ytd-text-inline-expander></div></ytd-watch-metadata>"
                "<div id='comments'><p>Great video, first!</p></div>"
                "<div id='related'><p>Up next: pruning plums</p></div></ytd-app></body></html>")
        shut = read(page % "", "https://www.youtube.com/watch?v=Graft001")
        self.assertEqual((shut["adapter"], shut["key"], shut["title"], shut["fields"]["uploader"]),
                         ("youtube", "youtube:Graft001", "Grafting apples", "Orchard Keeper"))
        self.assertEqual([one["text"] for one in shut["parts"]], ["Whip and tongue grafts, step by step."])
        opened = read(page % "is-expanded", "https://www.youtube.com/watch?v=Graft001")
        self.assertEqual([one["text"] for one in opened["parts"]],
                         ["Whip and tongue grafts, step by step. Tools: a knife and tape. Chapters follow."])
        for left_out in ("first!", "Up next"):
            self.assertNotIn(left_out, json.dumps(opened))

    def test_a_video_its_reader_finds_nothing_of_is_its_title_a_miss_said(self) -> None:
        page = ("<html><head><title>修剪梨树的三个步骤 - 抖音</title></head><body>"
                "<div class='player'>00:12 / 01:03</div><div class='comments'><p>好厉害</p></div></body></html>")
        said = read(page, "https://www.douyin.com/video/7600000000000000001")
        self.assertEqual((said["adapter"], said["fell_back"], said["title"], said["parts"], said["view"]),
                         ("douyin", "douyin", "修剪梨树的三个步骤", [], "修剪梨树的三个步骤"))
        self.assertTrue(said["covered"])
        self.assertNotIn("好厉害", json.dumps(said, ensure_ascii=False))

    def test_a_video_sites_home_and_feeds_are_their_title_alone(self) -> None:
        # The user, 2026-12-04: "平台首页不读细节" - and no picture of them.
        page = ("<html><head><title>Home</title></head><body><main><h3>Recommended: grafting apples</h3>"
                "<p>" + "Many recommended videos here. " * 20 + "</p></main></body></html>")
        for url, adapter in (("https://www.bilibili.com/", "bilibili"), ("https://www.bilibili.com/v/knowledge/", "bilibili"),
                             ("https://www.youtube.com/", "youtube"), ("https://www.youtube.com/feed/trending", "youtube"),
                             ("https://www.douyin.com/jingxuan", "douyin"), ("https://www.xiaohongshu.com/explore", "xiaohongshu"),
                             ("https://www.kuaishou.com/new-reco", "kuaishou")):
            said = read(page, url)
            self.assertEqual((said["adapter"], said["parts"], said["view"], said["feed"], said["no_picture"],
                              said["covered"], said["title"]), (adapter, [], "", True, True, True, "Home"), url)
        # Another of their pages - one the user searched - read as before.
        self.assertEqual(read(page, "https://www.youtube.com/results?search_query=pears")["adapter"], "generic")

    def test_social_homes_and_shops_fronts_are_their_address_alone(self) -> None:
        # The user, 2026-12-04: "包括什么facebook 首页，instgram首页，包括电商平台首页，都存一个网址就行".
        page = ("<html><head><title>Front</title></head><body><main><h3>For you: orchard tools</h3>"
                "<p>" + "Pushed at you, many words. " * 20 + "</p></main></body></html>")
        for url in ("https://www.facebook.com/", "https://www.facebook.com/home.php", "https://www.instagram.com/",
                    "https://www.instagram.com/explore/", "https://x.com/home", "https://www.reddit.com/",
                    "https://www.linkedin.com/feed/", "https://www.zhihu.com/", "https://www.amazon.com/",
                    "https://www.amazon.co.uk/", "https://www.taobao.com/", "https://www.jd.com/",
                    "https://www.ebay.com/", "https://www.temu.com/"):
            said = read(page, url)
            self.assertEqual((said["adapter"], said["parts"], said["view"], said["no_picture"], said["feed"]),
                             ("feeds", [], "", True, True), url)
        self.assertNotEqual(read(page, "https://www.facebook.com/")["key"], read(page, "https://www.amazon.com/")["key"])
        # What the user went to on them: read as any page is.
        for url in ("https://www.amazon.com/dp/B0ORCHARD1", "https://www.facebook.com/groups/orchard/posts/1",
                    "https://www.instagram.com/p/Orchard1/", "https://item.taobao.com/item.htm?id=1"):
            self.assertEqual(read(page, url)["adapter"], "generic", url)

    def test_a_post_acted_on_in_a_feed_is_kept_the_rest_not(self) -> None:
        # The user, 2026-12-04: "我觉得这些首页可以不是，但是点开的帖子，或者交互的帖子要留吧".
        page = ("<html><head><title>Home / X</title></head><body><main>"
                "<article data-testid='tweet'><p>The harbour ferry now leaves at nine.</p><div role='button' class='like'>12</div></article>"
                "<article data-testid='tweet'><p>Pushed at you: buy orchard tools.</p><div role='button'>3</div></article>"
                "</main></body></html>")
        acted = ("(() => { const c = __watermelonCapture;"
                 " c.noteInteraction(document.querySelector('.like'));"
                 " c.noteInteraction(document.querySelector('main p'));"   # a click on no control: nothing
                 " return c.readNow(document, location.href); })()")
        said = run_in_node("capture.js", page, "https://x.com/home", acted)
        self.assertEqual([one["text"] for one in said["parts"]], ["The harbour ferry now leaves at nine."])
        self.assertNotIn("orchard tools", json.dumps(said))
        self.assertEqual((said["adapter"], said["feed"], said["view"]), ("feeds", True, ""))

    def test_a_page_said_by_its_title_alone_is_said_again_now_and_then(self) -> None:
        page = "<html><head><title>Home</title></head><body><p>Feed</p></body></html>"
        again = ("(() => { const c = __watermelonCapture; const delta = c.Sender(); const now = Date.now;"
                 " const record = () => c.readNow(document, location.href);"
                 " const first = delta(record()); const soon = delta(record());"
                 " Date.now = () => now() + 11 * 60000; const later = delta(record()); Date.now = now;"
                 " return [Boolean(first), Boolean(soon), Boolean(later)]; })()")
        self.assertEqual(run_in_node("capture.js", page, "https://www.youtube.com/", again), [True, False, True])

    def test_found_by_structure_when_the_sites_class_names_change(self) -> None:
        # "认结构多于认名字...同一样东西准备两三种找法": rows, mail addresses, a link's heading, a clamped line.
        mails = read(GMAIL_LIST.replace("zA zE", "r1").replace("zA yO", "r2").replace('class="yP"', 'class="n1"')
                     .replace('class="zF"', 'class="n2"').replace("<table>", '<table role="grid">')
                     .replace("<tr ", '<tr role="row" ').replace('class="xW"', 'role="gridcell"')
                     .replace('class="bog"', 'class="s1"').replace("<td><span class=\"s1\"", '<td class="xT"><span class="s1"'),
                     "https://mail.google.com/mail/u/0/#inbox")
        self.assertEqual(mails["adapter"], "gmail")
        self.assertTrue(mails["parts"][0]["text"].startswith("Bo Lantern - Harbour survey dates"))
        self.assertEqual(mails["parts"][0]["at"], "Mon, Nov 3, 9:12 AM")
        found = read(GOOGLE.replace('class="MjjYud"', 'class="r9"').replace('class="VwiC3b"',
                                                                            'style="-webkit-line-clamp:2"'),
                     "https://www.google.com/search?q=orchard+ferry+times")
        self.assertEqual(found["parts"][1]["text"], "Ferry times - Orchard Island - https://ferry.example.org/times"
                                                    "\nBoats leave every hour.")

    def test_a_hidden_block_is_never_a_pages_main_part(self) -> None:
        # A real Bilibili page, 2026-12-04: its player's hidden "network error" steps were taken for its main part.
        page = ("<html><head><title>Notes</title></head><body>"
                "<div class='error-steps' style='display:none'><p>" + "Check the network cable. " * 12 + "</p>"
                "<p>" + "Restart the router. " * 12 + "</p></div>"
                "<div class='notes'><p>" + "The pear trees were pruned in the second week. " * 4 + "</p></div></body></html>")
        said = read(page, "https://notes.example.org/pears")
        self.assertIn("pear trees were pruned", said["view"])
        self.assertNotIn("router", json.dumps(said))

    def test_ai_chats_both_sides_and_held_while_an_answer_is_written(self) -> None:
        said = read(CHATGPT % "", "https://chatgpt.com/c/abc-123")
        self.assertEqual((said["kind"], said["key"], said["adapter"]), ("ai_chat", "abc-123", "chatgpt"))
        self.assertEqual([one["role"] for one in said["parts"]], ["user", "assistant"])
        self.assertIn("14:20", said["parts"][1]["text"])
        self.assertFalse(said["busy"])
        self.assertNotIn("not yet sent", json.dumps(said))
        busy = read(CHATGPT % '<button data-testid="stop-button">Stop</button>', "https://chatgpt.com/c/abc-123")
        self.assertTrue(busy["busy"], "sent once the answer has finished")
        claude = read(CLAUDE % "false", "https://claude.ai/chat/9f1e")
        self.assertEqual([(one["role"], one["text"]) for one in claude["parts"]],
                         [("user", "Plan a herb garden."), ("assistant", "Start with basil and thyme.")],
                         "an answer's holder and its words read once")
        self.assertEqual(claude["key"], "9f1e")
        self.assertTrue(read(CLAUDE % "true", "https://claude.ai/chat/9f1e")["busy"])
        gemini = read(GEMINI, "https://gemini.google.com/app/77aa")
        self.assertEqual([one["role"] for one in gemini["parts"]], ["user", "assistant"])
        self.assertEqual(gemini["fields"]["assistant"], "Gemini")

    def test_a_reader_that_finds_nothing_gives_way_to_the_main_text_and_says_so(self) -> None:
        said = read(ARTICLE, "https://mail.google.com/mail/u/0/#settings")
        self.assertEqual((said["adapter"], said["fell_back"], said["kind"]), ("generic", "gmail", "page"))

    def test_the_main_text_of_any_other_page_never_its_boxes_nor_its_codes(self) -> None:
        said = read(ARTICLE, "https://notes.example/harbour")
        texts = [one["text"] for one in said["parts"]]
        self.assertIn("The quiet harbour", texts)
        self.assertIn("The survey counted forty moorings.", texts)
        whole = json.dumps(said)
        for never in ("Home", "Copyright", "my own words", "hunter2", "482913"):
            self.assertNotIn(never, whole, never)


# GITHUB, PAGE BY PAGE (2026-12-14) - made-up pages built as the site builds its own: its class names hashed, its
# lasting attributes (data-testid, aria-label, data-file-path, a list's data-listview-component) kept.
GH = "https://github.com/ada-quill/tide-tables"
GH_HOME = """<html><head><title>ada-quill/tide-tables: Tide tables for the north pier</title></head><body><main>
<div class="sidebar__x1"><h2 class="heading__x2">About</h2><p class="description__x3">Tide tables for the north pier</p>
<a href="/topics/tides">tides</a><a href="/topics/harbour">harbour</a></div>
<article class="markdown-body"><h1>Tide tables</h1><p>Two tides a day, counted at the north pier.</p></article>
</main></body></html>"""
GH_RUNS = """<html><head><title>Actions - ada-quill/tide-tables</title></head><body><main>
<ul role="list" data-listview-component="items-list">
<li class="listItem__a1" aria-label="failed: Run 12 of Tests."><a href="/ada-quill/tide-tables/actions/runs/901">Tests</a>
<span>#12: Pull request</span><span>main</span><relative-time datetime="2026-03-02T09:00:00Z">Mar 2</relative-time></li>
<li class="listItem__a1" aria-label="completed successfully: Run 11 of Tests."><a href="/ada-quill/tide-tables/actions/runs/900">Tests</a>
<span>#11: Scheduled</span></li>
</ul></main></body></html>"""
GH_RUN = """<html><head><title>Tests - ada-quill/tide-tables</title></head><body><main>
<h1 class="PageHeader-title">Tests #12</h1>
<div><span class="mb-1 d-block text-small color-fg-muted">Triggered via</span><span>pull request</span></div>
<div><span class="mb-1 d-block text-small color-fg-muted">Status</span><span class="h4">Failure</span></div>
<div><span class="mb-1 d-block text-small color-fg-muted">Total duration</span><span>2m 4s</span></div>
<streaming-graph-job class="WorkflowJob"><svg aria-label="failed: "></svg><span>build / unit tests</span> <span>1m 50s</span></streaming-graph-job>
<streaming-graph-job class="WorkflowJob"><svg aria-label="completed successfully: "></svg><span>lint</span></streaming-graph-job>
<table><tr><td><annotation-message><div>build / unit tests</div><div class="annotation--contracted">Process completed with exit code 1.</div></annotation-message></td></tr></table>
</main></body></html>"""
GH_JOB = """<html><head><title>unit tests - ada-quill/tide-tables</title></head><body><main>
<check-step data-name="Set up job" data-conclusion="success"><summary class="CheckStep-header">Set up job</summary></check-step>
<check-step data-name="Run the tests" data-conclusion="failure"><summary class="CheckStep-header">Run the tests</summary>
<div class="CheckStep-line"><span class="js-check-line-content">collected 40 items</span></div>
<div class="CheckStep-line"><span class="js-check-line-content">FAILED test_tides.py::test_two_a_day</span></div>
</check-step></main></body></html>"""
GH_CODE = """<html><head><title>tide-tables/tides.py at main</title></head><body><main>
<div data-testid="breadcrumbs-filename">tides.py</div>
<textarea id="read-only-cursor-text-area" data-testid="read-only-cursor-text-area" aria-readonly="true">def tides_a_day():
    return 2
</textarea>
<div class="react-file-line">def tides_a_day():</div>
</main></body></html>"""
GH_FOLDER = """<html><head><title>tide-tables/charts at main</title></head><body><main>
<table aria-labelledby="folders-and-files"><tbody>
<tr class="Box_3__x9" id="folder-row-0"><td><a href="/ada-quill/tide-tables/tree/main">..</a></td></tr>
<tr class="react-directory-row" id="folder-row-1"><td><a aria-label="north, (Directory)" href="/ada-quill/tide-tables/tree/main/charts/north">north</a></td>
<td><a href="/ada-quill/tide-tables/commit/abc1234def">Add the spring charts</a></td><td><relative-time datetime="2026-03-01T10:00:00Z">Mar 1</relative-time></td></tr>
<tr class="react-directory-row" id="folder-row-2"><td><a aria-label="moorings.csv, (File)" href="/ada-quill/tide-tables/blob/main/charts/moorings.csv">moorings.csv</a></td>
<td><a href="/ada-quill/tide-tables/commit/def5678abc">Count forty moorings</a></td></tr>
</tbody></table></main></body></html>"""
GH_COMMITS = """<html><head><title>Commits - ada-quill/tide-tables</title></head><body><main><ul>
<li data-testid="commit-row-item"><h4><a href="/ada-quill/tide-tables/commit/abc1234def5678">Add the spring charts</a></h4>
<a data-testid="author-link" href="/ada-quill">ada-quill</a><span>authored</span><relative-time datetime="2026-03-01T10:00:00Z">Mar 1</relative-time></li>
<li data-testid="commit-row-item"><h4><a href="/ada-quill/tide-tables/commit/def5678abc1234">Count forty moorings</a></h4>
<span>bo-lantern authored</span></li>
</ul></main></body></html>"""
GH_COMMIT = """<html><head><title>Count forty moorings - ada-quill/tide-tables</title></head><body><main>
<div class="commitMessageContainer__q1">Count forty moorings</div>
<h3><a href="#diff-1">tides.py</a></h3>
<table aria-label="Diff for: tides.py"><tr>
<td class="diff-text-cell left-side-diff-cell" style="background-color: var(--diffBlob-deletionLine-bgColor)">-    return 1</td>
<td class="diff-text-cell right-side-diff-cell" style="background-color: var(--diffBlob-additionLine-bgColor)">+    return 2</td>
</tr><tr><td class="diff-text-cell left-side-diff-cell">def tides_a_day():</td></tr></table>
</main></body></html>"""
GH_PR_FILES = """<html><head><title>Two tides a day - Pull Request #7</title></head><body><main>
<copilot-diff-entry data-file-path="charts/moorings.csv"><table><tr>
<td class="blob-code blob-code-addition"><span class="blob-code-inner">north,40</span></td></tr></table></copilot-diff-entry>
<copilot-diff-entry data-file-path="charts/old.csv"></copilot-diff-entry>
</main></body></html>"""
GH_RELEASES = """<html><head><title>Releases - ada-quill/tide-tables</title></head><body><main>
<section><h2>On this page</h2></section>
<section><h2>Spring tables 1.2</h2><relative-time datetime="2026-03-03T08:00:00Z">Mar 3</relative-time>
<div class="markdown-body"><p>The spring tables, with the north pier.</p></div></section>
</main></body></html>"""
GH_ISSUE = """<html><head><title>Two tides a day - Issue #5</title></head><body><main>
<bdi class="js-issue-title">Two tides a day</bdi>
<div class="timeline-comment"><a class="author" href="/bo-lantern">bo-lantern</a><relative-time datetime="2026-03-01T08:00:00Z">Mar 1</relative-time>
<div class="js-comment-body"><p>The table says one tide a day.</p></div></div>
</main></body></html>"""


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class GitHubPagesTests(unittest.TestCase):
    """The user, 2026-12-14: "为什么不是extension做更好的github专用读法，支持不同页面" - "做"; "读法管不到的页面类型也不应该计入
    失败次数" - a run of Actions read as nothing had been a miss, five in a row while a release was watched."""

    def texts(self, said):
        return [one["text"] for one in said["parts"]]

    def test_a_repositorys_home_is_its_about_its_topics_and_its_readme(self) -> None:
        said = read(GH_HOME, GH)
        self.assertEqual((said["adapter"], said["fell_back"], said["kind"], said["fields"]["page"]),
                         ("github", "", "doc", "home"))
        self.assertEqual(said["fields"]["repository"], "ada-quill/tide-tables")
        self.assertEqual(self.texts(said)[0], "Tide tables for the north pier\nTopics: tides, harbour")
        self.assertIn("counted at the north pier", self.texts(said)[1])

    def test_runs_each_a_line_its_status_said(self) -> None:
        said = read(GH_RUNS, GH + "/actions")
        self.assertEqual((said["adapter"], said["fields"]["page"], said["key"]), ("github", "runs", ""))
        self.assertEqual(len(said["parts"]), 2)
        self.assertTrue(self.texts(said)[0].startswith("failed: Run 12 of Tests. - Tests"))
        self.assertEqual(said["parts"][0]["at"], "2026-03-02T09:00:00Z")

    def test_a_run_its_start_status_jobs_and_annotations(self) -> None:
        said = read(GH_RUN, GH + "/actions/runs/901")
        self.assertEqual((said["adapter"], said["fell_back"], said["fields"]["page"]), ("github", "", "run"))
        self.assertEqual(said["key"], "ada-quill/tide-tables/actions/runs/901")
        facts, jobs, note = self.texts(said)
        self.assertEqual(facts, "Triggered via pull request\nStatus Failure\nTotal duration 2m 4s")
        self.assertIn("failed: build / unit tests 1m 50s", jobs)
        self.assertIn("completed successfully: lint", jobs)
        self.assertIn("Process completed with exit code 1.", note)

    def test_a_job_its_steps_and_a_failed_steps_last_lines(self) -> None:
        said = read(GH_JOB, GH + "/actions/runs/901/job/77")
        self.assertEqual(said["fields"]["page"], "job")
        self.assertEqual(self.texts(said), ["Step: Set up job - success", "Step: Run the tests - failure\n"
                                            "collected 40 items\nFAILED test_tides.py::test_two_a_day"])

    def test_a_file_is_its_whole_text_from_the_read_only_area(self) -> None:
        said = read(GH_CODE, GH + "/blob/main/tides.py")
        self.assertEqual((said["fields"]["page"], said["fields"]["ref"], said["fields"]["path"]),
                         ("code", "main", "tides.py"))
        self.assertEqual(self.texts(said), ["def tides_a_day():\n    return 2"])

    def test_a_folder_each_entry_with_its_last_commit(self) -> None:
        said = read(GH_FOLDER, GH + "/tree/main/charts")
        self.assertEqual((said["fields"]["page"], said["fields"]["path"]), ("folder", "charts"))
        self.assertEqual(self.texts(said), ["north/ - Add the spring charts", "moorings.csv - Count forty moorings"])
        self.assertEqual(said["parts"][0]["at"], "2026-03-01T10:00:00Z")

    def test_commits_each_its_short_id_title_who_and_when(self) -> None:
        said = read(GH_COMMITS, GH + "/commits/main")
        self.assertEqual(self.texts(said), ["abc1234 Add the spring charts", "def5678 Count forty moorings"])
        self.assertEqual([one["who"] for one in said["parts"]], ["ada-quill", "bo-lantern"])

    def test_a_commits_changes_its_message_then_each_file_line_by_line(self) -> None:
        said = read(GH_COMMIT, GH + "/commit/def5678abc1234")
        self.assertEqual(said["fields"]["page"], "changes")
        self.assertEqual(self.texts(said), ["Count forty moorings", "tides.py (+1 -1)\n- return 1\n+ return 2"])

    def test_a_pull_requests_files_as_drawn_before_one_not_drawn_by_its_name(self) -> None:
        said = read(GH_PR_FILES, GH + "/pull/7/files")
        self.assertEqual((said["fields"]["page"], said["key"]), ("changes", "ada-quill/tide-tables/pull/7/files"))
        self.assertEqual(self.texts(said), ["charts/moorings.csv (+1 -0)\n+ north,40", "charts/old.csv"])

    def test_releases_each_its_name_when_and_notes(self) -> None:
        said = read(GH_RELEASES, GH + "/releases")
        self.assertEqual((said["kind"], said["fields"]["page"]), ("doc", "releases"))
        self.assertEqual(self.texts(said), ["Spring tables 1.2\nThe spring tables, with the north pier."])
        self.assertEqual(said["parts"][0]["at"], "2026-03-03T08:00:00Z")

    def test_an_issue_is_its_discussion_as_before(self) -> None:
        said = read(GH_ISSUE, GH + "/issues/5")
        self.assertEqual((said["kind"], said["key"], said["title"], said["fields"]),
                         ("discussion", "ada-quill/tide-tables/issues/5", "Two tides a day", {"site": "GitHub"}))
        self.assertEqual([(one["who"], one["text"]) for one in said["parts"]],
                         [("bo-lantern", "The table says one tide a day.")])

    def test_a_page_of_no_reading_is_its_main_text_and_no_miss(self) -> None:
        page = "<html><head><title>Settings</title></head><body><main><p>Your profile and its picture.</p></main></body></html>"
        for url in ("https://github.com/settings/profile", GH + "/settings", GH + "/pull/7/checks",
                    "https://github.com/ada-quill"):
            said = read(page, url)
            self.assertEqual((said["adapter"], said["fell_back"]), ("generic", ""), url)

    def test_a_list_read_empty_is_no_miss_but_a_run_read_empty_is(self) -> None:
        empty = "<html><head><title>Issues</title></head><body><main><p>No results matched your search.</p></main></body></html>"
        for url in (GH + "/issues", GH + "/pulls", GH + "/actions"):
            self.assertEqual(read(empty, url)["fell_back"], "", url)
        self.assertEqual(read(empty, GH + "/actions/runs/901")["fell_back"], "github")
        self.assertEqual(read(empty, GH + "/blob/main/tides.py")["fell_back"], "github")


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class GoogleDocsAndOverleafTests(unittest.TestCase):
    """The user, 2026-11-24: Google Docs "draws its text on a canvas - read it another way that works without the
    user's editing being touched"; Overleaf: "read the project's name, the file open, and the compiled PDF preview's
    text / the outline, NOT the editor's typed text"."""

    DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit"

    def test_a_google_doc_its_name_and_outline_and_its_words_asked_of_its_download(self) -> None:
        said = read(GDOCS, self.DOC)
        self.assertEqual((said["kind"], said["adapter"], said["key"]),
                         ("doc", "gdocs", "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"))
        self.assertEqual(said["title"], "Harbour survey plan", "the tab's title, never its title box")
        self.assertEqual(said["fields"]["outline"], ["Moorings", "  Winter counts"])
        self.assertEqual(said["parts"], [], "no words of it in the page: none read from it")
        self.assertEqual(said["export"], said["key"], "its words asked of its own download")
        whole = json.dumps(said)
        for never in ("typed", "being typed"):
            self.assertNotIn(never, whole, never)
        # Its download's words: a part a paragraph, scrubbed; refused: its name and outline alone, and said so.
        what = ("(() => { const c = __watermelonCapture; const r = c.readNow(document, location.href);"
                " const got = c.withDocText(r, {text: '\\ufeffMoorings\\r\\n\\r\\nForty were counted.\\r\\n"
                "Card 4111 1111 1111 1111 on file.\\r\\n'});"
                " const off = c.withDocText(r, {error: 'its download is turned off, or not signed in'});"
                " return {got, off}; })()")
        both = run_in_node("capture.js", GDOCS, self.DOC, what)
        self.assertEqual([one["text"] for one in both["got"]["parts"]],
                         ["Moorings", "Forty were counted.", "Card [hidden] on file."])
        self.assertEqual(both["got"]["fields"]["text_from"], "the document's plain-text download")
        self.assertNotIn("export", both["got"], "nothing of the asking sent on")
        self.assertEqual(both["off"]["parts"], [])
        self.assertIn("name and outline only", both["off"]["fields"]["text_from"])
        self.assertEqual(both["off"]["fields"]["outline"], ["Moorings", "  Winter counts"])

    def test_which_addresses_are_a_google_doc_and_a_long_one_kept_in_a_records_parts(self) -> None:
        what = ("(() => { const c = __watermelonCapture; return {"
                " ids: ['https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit#heading=h.x',"
                "  'https://docs.google.com/document/u/1/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit',"
                "  'https://docs.google.com/document/d/e/2PACX-1vQabc/pub',"
                "  'https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit',"
                "  'https://docs.google.com.example/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit']"
                "  .map(c.gdocId),"
                " long: c.docParts(Array.from({length: 1000}, (_, n) => 'Line ' + n).join('\\n')) }; })()")
        said = run_in_node("capture.js", GDOCS, self.DOC, what)
        self.assertEqual(said["ids"], ["1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"] * 2 + ["", "", ""])
        self.assertLessEqual(len(said["long"]), 400)
        joined = "\n".join(one["text"] for one in said["long"])
        self.assertIn("Line 0\n", joined)
        self.assertTrue(joined.endswith("Line 999"), "nothing of it lost")
        # A sheet is no document: its own page's text, said so.
        sheet = read(GDOCS, "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit")
        self.assertNotEqual(sheet and sheet.get("adapter"), "gdocs")

    def test_overleaf_its_project_file_outline_and_pdf_never_its_editor(self) -> None:
        said = read(OVERLEAF, "https://www.overleaf.com/project/0123456789abcdef01234567")
        self.assertEqual((said["kind"], said["adapter"], said["key"], said["title"]),
                         ("doc", "overleaf", "0123456789abcdef01234567", "Tide paper"))
        self.assertEqual(said["fields"]["file"], "chapters/intro.tex")
        self.assertEqual(said["fields"]["project"], "Tide paper")
        self.assertEqual(said["fields"]["outline"], ["Introduction", "  Tides at the harbour"])
        self.assertEqual([(one["role"], one["text"]) for one in said["parts"]],
                         [("pdf page 1", "1 Introduction\n\nThe harbour has two tides a day."),
                          ("pdf page 2", "Forty moorings were counted.")])
        self.assertNotIn("still being typed", json.dumps(said), "the editor never read")
        # Not compiled yet: its name, file and outline alone - kept, not the page's menus.
        bare = OVERLEAF[:OVERLEAF.index('<div class="pdfjs-viewer')] + "</body></html>"
        alone = read(bare, "https://www.overleaf.com/project/0123456789abcdef01234567")
        self.assertEqual((alone["adapter"], alone["parts"], alone["fields"]["file"]),
                         ("overleaf", [], "chapters/intro.tex"))
        self.assertNotIn("still being typed", json.dumps(alone))
        # The projects' list: no project - its main text, as any page.
        self.assertEqual(read(ARTICLE, "https://www.overleaf.com/project")["adapter"], "generic")

    def test_a_file_opened_is_sent_though_no_part_is_new_and_private_is_never_read(self) -> None:
        what = ("(() => { const c = __watermelonCapture, send = c.Sender();"
                " const first = send(c.readNow(document, location.href));"
                " const again = send(c.readNow(document, location.href));"
                " document.querySelector('[aria-label=\"intro.tex\"]').setAttribute('aria-selected', 'false');"
                " document.querySelector('[aria-label=\"main.tex\"]').setAttribute('aria-selected', 'true');"
                " const moved = send(c.readNow(document, location.href));"
                " return {first: first.parts.length, again, file: moved.fields.file, parts: moved.parts.length}; })()")
        said = run_in_node("capture.js", OVERLEAF, "https://www.overleaf.com/project/0123456789abcdef01234567", what)
        self.assertEqual((said["first"], said["again"], said["file"], said["parts"]), (2, None, "main.tex", 0))
        for page, url in ((GDOCS, self.DOC), (OVERLEAF, "https://www.overleaf.com/project/0123456789abcdef01234567")):
            private = page.replace("<head>", '<head><meta name="agent-private-mode" content="on">')
            self.assertEqual(read(private, url), {"never": True}, url)

    def test_the_download_asked_only_for_the_tabs_own_document_never_while_private(self) -> None:
        code = (WEB / "background.js").read_text("utf-8")
        start = code.index("function docAddress(")
        helper = code[start:code.index("\n}\n", start) + 2]
        what = (helper + "; JSON.stringify(["
                "docAddress('https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit',"
                " '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789'),"
                "docAddress('https://docs.google.com/document/u/2/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit',"
                " '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789'),"
                "docAddress('https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit',"
                " '1ZzZzZzZzZzZzZzZzZzZzZzZzZzZz'),"
                "docAddress('https://notes.example/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/',"
                " '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789')])")
        done = subprocess.run([NODE, "-p", what], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/export?format=txt",
            "https://docs.google.com/document/u/2/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/export?format=txt",
            "", ""])
        body = code[code.index("async function docText("):code.index("ext.runtime.onMessage.addListener")]
        self.assertLess(body.index("if (agentPrivate) return { private: true }"), body.index("fetch("),
                        "nothing asked while the agent is private")
        handler = code[code.index('message.type === "doc-text"'):]
        self.assertIn("!sender.tab.incognito", handler[:200], "never from a private window")
        self.assertEqual(code.count("fetch("), 1, "its one request of its own")
        capture = (WEB / "capture.js").read_text("utf-8")
        look = capture[capture.index("function look()"):capture.index("function lookDoc(")]
        self.assertLess(look.index("pausedUntil"), look.index("lookDoc(record)"), "private: nothing asked")
        self.assertGreaterEqual(tuple(int(one) for one in extension.EXTENSION_VERSION.split(".")), (0, 0, 10))


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class NeverReadInThePageTests(unittest.TestCase):

    def test_finance_sites_and_their_pages_and_a_sites_private_mode(self) -> None:
        for url in ("https://www.chase.com/accounts", "https://secure.paypal.com/x", "https://ebank.harbour.example/",
                    "https://www.schwab.com/"):
            self.assertEqual(read(ARTICLE, url), {"never": True}, url)
        banked = ARTICLE.replace("<title>The quiet harbour - Notes</title>", "<title>Online Banking - Harbour</title>")
        self.assertEqual(read(banked, "https://harbour.example/"), {"never": True}, "the page's own sign")
        card = ARTICLE.replace("</form>", '<input autocomplete="cc-number"></form>')
        self.assertEqual(read(card, "https://shop.example/"), {"never": True}, "a box for a card")
        private = ARTICLE.replace("<head>", '<head><meta name="agent-private-mode" content="on">')
        self.assertEqual(read(private, "https://notes.example/"), {"never": True})

    def test_only_what_changed_is_sent(self) -> None:
        what = ("(() => { const send = __watermelonCapture.Sender();"
                " const first = send(__watermelonCapture.readNow(document, location.href));"
                " const again = send(__watermelonCapture.readNow(document, location.href));"
                " document.querySelectorAll('.a3s p')[2].textContent = 'Thursday works, at nine.';"
                " const changed = send(__watermelonCapture.readNow(document, location.href));"
                " return {first: first.parts.length, again, changed: changed.parts.map((p) => p.text)}; })()")
        said = run_in_node("capture.js", GMAIL, "https://mail.google.com/mail/u/0/#inbox/x", what)
        self.assertEqual(said["first"], 2)
        self.assertIsNone(said["again"], "nothing new: nothing sent")
        self.assertEqual(said["changed"], ["Thursday works, at nine."], "only the part that changed")

    def test_its_words_never_a_card_an_id_or_a_code(self) -> None:
        said = run_in_node("capture.js", ARTICLE, "https://notes.example/", "__watermelonCapture.scrub("
                           "'card 4111-1111-1111-1111, id 11010519491231002X, ssn 123-45-6789, verification code: "
                           "A1B2C3, order 1234567890123')")
        for never in ("4111", "11010519491231002X", "123-45-6789", "A1B2C3"):
            self.assertNotIn(never, said)
        self.assertIn("1234567890123", said, "a number that is no card is kept")


SCROLLED = """<!doctype html><html><head><meta charset="utf-8"><title>Ferry times - Harbour notes</title></head><body><main>
<h1>Ferry times</h1>
<p>The ferry leaves the harbour at nine on weekdays and at ten on Sundays.</p>
<p data-top="2400">The winter timetable starts in November, with two boats a day.</p>
<div contenteditable="true">a note still being typed</div>
<p hidden>A menu that is not drawn.</p>
</main></body></html>"""


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(NODE, "no node here to run the extension's readers in")
class WhatIsInViewInThePageTests(unittest.TestCase):
    """0.0.13 (the user, 2026-12-02: "extension读可见内容是不是更准"): with each capture the text on the screen."""

    def test_the_text_in_view_never_what_is_scrolled_away_a_box_or_what_is_not_drawn(self) -> None:
        said = read(SCROLLED, "https://harbour.example/ferry")
        self.assertIn("The ferry leaves the harbour at nine", said["view"])
        self.assertNotIn("winter timetable", said["view"], "scrolled away")
        self.assertNotIn("still being typed", said["view"], "a box is never read")
        self.assertNotIn("not drawn", said["view"])
        self.assertIn("winter timetable", json.dumps(said["parts"]), "the whole page still what is kept")

    def test_scrolled_what_is_in_view_sent_again_though_no_part_is_new(self) -> None:
        what = ("(() => { const send = __watermelonCapture.Sender();"
                " const first = send(__watermelonCapture.readNow(document, location.href));"
                " const again = send(__watermelonCapture.readNow(document, location.href));"
                " document.querySelector('h1').setAttribute('data-top', '-900');"
                " document.querySelectorAll('p')[0].setAttribute('data-top', '-800');"
                " document.querySelectorAll('p')[1].setAttribute('data-top', '200');"
                " const scrolled = send(__watermelonCapture.readNow(document, location.href));"
                " return {first: first.parts.length, again, view: scrolled.view, parts: scrolled.parts.length}; })()")
        said = run_in_node("capture.js", SCROLLED, "https://harbour.example/ferry", what)
        self.assertGreater(said["first"], 0)
        self.assertIsNone(said["again"], "nothing new, nothing moved: nothing sent")
        self.assertIn("winter timetable", said["view"])
        self.assertNotIn("leaves the harbour", said["view"])
        self.assertEqual(said["parts"], 0, "no part is new - sent for what is in view")


class WhatIsInViewKeptTests(unittest.TestCase):
    """The agent's side: what is new of what is in view goes on as activity; the window left to the extension."""

    def setUp(self) -> None:
        from personalized_agent.common import web_covered
        from personalized_agent.data_manage.storage.database import Database
        from personalized_agent.data_manage.storage.raw_store import RawStore
        self.dir = Path(tempfile.mkdtemp(prefix="web-view-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "agent.db")
        self.addCleanup(self.db.close)
        web_covered.forget()
        self.addCleanup(web_covered.forget)
        self.app = SimpleNamespace(db=self.db, config=None, data_dir=self.dir, listener=None,
                                   raw_store=RawStore(self.db))

    def page(self, view: str, parts=("The ferry leaves at nine.", "The winter timetable starts in November.")):
        return {"url": "https://harbour.example/ferry", "title": "Ferry times", "kind": "page", "browser": "Firefox",
                "parts": [{"text": one} for one in parts], "view": view}

    def contents(self):
        return [one.data["content"] for one in reversed(self.app.raw_store.recent_events(
            limit=10, event_type="browser.capture"))]

    def test_a_page_goes_on_as_what_was_new_in_view_and_the_whole_is_kept(self) -> None:
        web_records.take_from_app(self.app, self.page("Ferry times\nThe ferry leaves at nine."))
        web_records.take_from_app(self.app, self.page("The ferry leaves at nine.\nThe winter timetable starts "
                                                      "in November."))
        web_records.take_from_app(self.app, self.page("The ferry leaves at nine."))
        self.assertEqual(self.contents(), ["Ferry times\nThe ferry leaves at nine.",
                                           "The winter timetable starts in November."],
                         "only what was new in view; seen again, nothing")
        events = self.app.raw_store.recent_events(limit=1, event_type="browser.capture")
        self.assertTrue(events[0].data["in_view"])
        kept = web_records.recent(self.db)[0]
        self.assertIn("winter timetable", [one for one in web_records.recent(self.db) if one["url"] == kept["url"]][0]["text"])

    def thread(self, view: str, parts=()):
        return {**self.page(view), "kind": "mail", "key": "thread-f:7", "title": "Harbour survey dates",
                "url": "https://mail.google.com/mail/u/0/#inbox/y", "parts": list(parts)}

    MAILS = ({"text": "The survey boat is booked for the first week of March.", "who": "Bo Lantern"},
             {"text": "Can we move it to Thursday? The tide tables are better then.", "who": "Ada Quill"},
             {"text": "Thursday works. I will tell the crew tonight.", "who": "Bo Lantern"})

    def test_a_thread_opened_goes_on_as_the_mails_in_view_each_whole(self) -> None:
        # The user, 2026-12-02: "第一次打开时只记视野里的那几条，之后新来的邮件或回复整条记".
        web_records.take_from_app(self.app, self.thread(
            "Ada Quill\nCan we move it to Thursday? The tide tables are better then.\nBo Lantern\nThursday works.",
            self.MAILS))
        self.assertEqual(self.contents(), ["[Ada Quill] Can we move it to Thursday? The tide tables are better then."
                                           "\n\n[Bo Lantern] Thursday works. I will tell the crew tonight."])
        events = self.app.raw_store.recent_events(limit=1, event_type="browser.capture")
        self.assertTrue(events[0].data["in_view"])
        # Kept whole all the same - the first mail too, for what reads the record.
        kept = web_records.recent(self.db)[0]
        self.assertIn("first week of March", [one for one in web_records.recent(self.db) if one["url"] == kept["url"]][0]["text"])

    def test_and_a_mail_scrolled_to_later_goes_on_then(self) -> None:
        web_records.take_from_app(self.app, self.thread("Thursday works. I will tell the crew tonight.", self.MAILS))
        # Scrolled up: the extension sends no part again (each once), only what is in view now.
        web_records.take_from_app(self.app, self.thread("Bo Lantern\nThe survey boat is booked for the first week "
                                                        "of March."))
        self.assertEqual(self.contents(), ["[Bo Lantern] Thursday works. I will tell the crew tonight.",
                                           "[Bo Lantern] The survey boat is booked for the first week of March."])

    def test_an_older_extension_without_a_view_still_gives_the_new_mails(self) -> None:
        older = self.thread("", self.MAILS[1:2])
        older.pop("view")
        web_records.take_from_app(self.app, older)
        self.assertEqual(self.contents(), ["[Ada Quill] Can we move it to Thursday? The tide tables are better then."])

    def inbox(self, view: str, rows=()):
        return {**self.page(view), "kind": "page", "key": "list:inbox", "title": "Inbox (2) - Mail",
                "url": "https://mail.google.com/mail/u/0/#inbox", "fields": {"list": "inbox"}, "parts": list(rows)}

    ROWS = ({"text": "[unread] Your Orchard neighbours - My parcel came to your door - Can I come and get it?",
             "who": "Your Orchard neighbours <lists@neighbours.example.net>", "at": "Sat, Dec 5, 2:53 PM"},
            {"text": "Your Orchard neighbours - Lost cat near the pier - A grey cat was seen by the boats.",
             "who": "Your Orchard neighbours <lists@neighbours.example.net>", "at": "Fri, Dec 4, 2:39 PM"})

    def test_a_mail_list_goes_on_row_by_row_its_sender_never_left_out(self) -> None:
        # The user, 2026-12-05: a neighbourhood list's post went on as its words alone - its sender's name, on
        # another row before, left out as seen - and was taken for a mail to them.
        web_records.take_from_app(self.app, self.inbox(
            "Your Orchard neighbours\nLost cat near the pier\n- A grey cat was seen by the boats.\n2:39 PM",
            self.ROWS[1:]))
        web_records.take_from_app(self.app, self.inbox(
            "Your Orchard neighbours\nMy parcel came to your door\n- Can I come and get it?\n2:53 PM\n"
            "Your Orchard neighbours\nLost cat near the pier\n- A grey cat was seen by the boats.\n2:39 PM", self.ROWS))
        self.assertEqual(self.contents(), [
            "[Your Orchard neighbours <lists@neighbours.example.net> Fri, Dec 4, 2:39 PM] Your Orchard neighbours - "
            "Lost cat near the pier - A grey cat was seen by the boats.",
            "[Your Orchard neighbours <lists@neighbours.example.net> Sat, Dec 5, 2:53 PM] [unread] Your Orchard "
            "neighbours - My parcel came to your door - Can I come and get it?"])

    def test_a_row_read_since_is_the_same_mail_and_a_row_below_waits_till_it_is_seen(self) -> None:
        web_records.take_from_app(self.app, self.inbox("My parcel came to your door\n- Can I come and get it?",
                                                       self.ROWS))
        read_now = {**self.ROWS[0], "text": self.ROWS[0]["text"][len("[unread] "):]}
        web_records.take_from_app(self.app, self.inbox("My parcel came to your door\nCan I come and get it?",
                                                       [read_now]))
        self.assertEqual(len(self.contents()), 1, "read since: the same mail, not again")
        web_records.take_from_app(self.app, self.inbox("Lost cat near the pier\n- A grey cat was seen by the boats."))
        self.assertEqual(len(self.contents()), 2)
        self.assertIn("Lost cat near the pier", self.contents()[1])

    def test_rows_kept_before_as_they_were_are_not_sent_again(self) -> None:
        # A list kept before this (its rows' fingerprints with "[unread] " in them): nothing of it again.
        web_records.ready(self.db)
        with self.db.write() as conn:
            conn.execute("INSERT INTO web_records (id, key, site, url, kind, title, fields, text, prints, first_at, "
                         "last_at, summarised) VALUES ('web_old', 'page:mail.google.com:list:inbox', "
                         "'mail.google.com', 'https://mail.google.com/mail/u/0/#inbox', 'page', 'Inbox', '{}', '', ?, "
                         "'2026-12-04T00:00:00+00:00', '2026-12-04T00:00:00+00:00', 0)",
                         (json.dumps([web_records.fingerprint(self.ROWS[0]["text"])]),))
        read_now = {**self.ROWS[0], "text": self.ROWS[0]["text"][len("[unread] "):]}
        web_records.take_from_app(self.app, self.inbox("My parcel came to your door", [read_now, self.ROWS[0]]))
        self.assertEqual(self.contents(), [])

    def test_the_window_of_a_page_read_in_view_keeps_its_title_alone(self) -> None:
        from personalized_agent.common import web_covered
        from personalized_agent.listener.providers.screen import ScreenProvider

        class Config:
            def get(self_inner, key, default=None):
                return default

            def lines(self_inner, key):
                return []
        provider = ScreenProvider(Config(), SimpleNamespace(name="test", activity=None))
        sent = []
        provider._emit = sent.append
        reading = SimpleNamespace(handle=5, application="firefox.exe", title="Ferry times \u2014 Mozilla Firefox",
                                  text="Back Forward Reload\nThe ferry leaves at nine on weekdays.", how="document",
                                  milliseconds=1.0, capture_scope="", pid=0)
        self.assertFalse(web_covered.covers(reading.title))
        web_records.take_from_app(self.app, self.page("The ferry leaves at nine."))
        self.assertTrue(web_covered.covers(reading.title))
        provider._take(reading)
        provider.flush_what_is_gathered()
        self.assertEqual(sent, [], "its words come from the extension")
        older = {**self.page(""), "url": "https://harbour.example/old", "title": "Old page"}
        del older["view"]
        web_records.take_from_app(self.app, older)
        self.assertFalse(web_covered.covers("Old page - Mozilla Firefox"), "an older extension: the screen as before")

    def test_a_page_left_unread_counts_the_extensions_words_for_its_picture(self) -> None:
        # The user, 2026-12-04: "扩展认领的页面，把扩展报来的'屏幕上显示的内容'的字数当成这页的字数" - "这个就行":
        # its window not read, the screenshot told how much of it is text all the same.
        from personalized_agent.listener.providers import screenshot
        from personalized_agent.listener.providers.screen import ScreenProvider

        class Config:
            def get(self_inner, key, default=None):
                return default

            def lines(self_inner, key):
                return []
        provider = ScreenProvider(Config(), SimpleNamespace(name="test", activity=None))
        provider._emit = lambda event: None
        page = self.page("The ferry leaves at nine.")
        web_records.take_from_app(self.app, page)
        title = f"{page['title']} — Mozilla Firefox"
        provider._take(SimpleNamespace(handle=5, application="firefox.exe", title=title, text="", how="extension",
                                       milliseconds=0.0, capture_scope="", pid=0))
        self.assertEqual(screenshot.text_of("firefox.exe", title), len(page["view"]))


class TheAgentKeepsItTests(unittest.TestCase):

    def setUp(self) -> None:
        from personalized_agent.data_manage.storage.database import Database
        self.dir = Path(tempfile.mkdtemp(prefix="web-records-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "agent.db")
        self.addCleanup(self.db.close)

    def capture(self, **more):
        return {"url": "https://mail.google.com/mail/u/0/#inbox/x", "title": "Harbour survey dates", "kind": "mail",
                "key": "thread-f:1001", "fields": {"subject": "Harbour survey dates"},
                "parts": [{"text": "Can we move it to Thursday?", "who": "Bo Lantern", "at": "Nov 3"}], **more}

    def test_never_kept_a_private_window_private_mode_a_private_address_a_finance_site(self) -> None:
        self.assertEqual(web_records.refused_here(self.capture(incognito=True)), "a private window")
        self.assertEqual(web_records.refused_here(self.capture(), settings={"listener_private_mode": True}), "",
                         "private mode keeps its title and address (title_only)")
        self.assertEqual(web_records.refused_here(self.capture(), settings={"listener_enabled": False}),
                         "recording is off")
        self.assertEqual(web_records.refused_here({"url": "https://www.paypal.com/myaccount", "title": "x"}),
                         "a bank, payment or brokerage site")
        self.assertEqual(web_records.refused_here({"url": "https://harbour.example/", "title": "Online Banking"}),
                         "a bank, payment or brokerage site")
        self.assertEqual(web_records.refused_here({"url": "https://x.example/", "title": "[Private] Notes"}),
                         "the site asks for private mode")
        (extension.folder(self.dir)).mkdir(parents=True)
        (extension.folder(self.dir) / "private_addresses.json").write_text('["https://diary.example/me"]', "utf-8")
        self.assertEqual(web_records.refused_here({"url": "https://diary.example/me/3", "title": "Diary"}, self.dir),
                         "one of the user's private addresses")
        self.assertEqual(web_records.refused_here(self.capture(), self.dir), "")
        # Refused: nothing kept, and nothing kept before of that address either.
        web_records.take(self.db, {"url": "https://diary.example/me/3", "title": "Diary", "parts": ["mine"]})
        said = web_records.take(self.db, {"url": "https://diary.example/me/3", "title": "Diary", "parts": ["mine"]},
                                data_dir=self.dir)
        self.assertFalse(said["kept"])
        self.assertEqual(web_records.recent(self.db), [], "what was kept before, let go of")

    def test_passwords_and_cards_never_kept_and_duplicates_dropped(self) -> None:
        first = web_records.take(self.db, self.capture(parts=[
            {"text": "Can we move it to Thursday? password: hunter22 card 4111 1111 1111 1111", "who": "Bo"}]))
        self.assertTrue(first["kept"])
        kept = web_records.recent(self.db)[0]
        for never in ("hunter22", "4111"):
            self.assertNotIn(never, kept["text"])
        again = web_records.take(self.db, self.capture(parts=[
            {"text": "Can  we move it to Thursday? PASSWORD: hunter22 card 4111 1111 1111 1111", "who": "Bo"}]))
        self.assertEqual(again["why"], "nothing new", "the same part twice is kept once")
        more = web_records.take(self.db, self.capture(parts=[{"text": "Thursday works.", "who": "Ada"}]))
        self.assertEqual(more["new"], "[Ada] Thursday works.", "only what is new goes on")
        self.assertEqual(len(web_records.recent(self.db)), 1, "one record a thread")
        self.assertIn("Thursday works.", web_records.recent(self.db)[0]["text"])
        self.assertEqual(web_records.find(self.db, "survey Thursday")[0]["id"], first["id"], "found by its words")
        self.assertEqual(web_records.forget(self.db, keys=[first["key"]]), 1)
        self.assertEqual(web_records.recent(self.db), [])

    def test_private_mode_keeps_its_title_and_address_alone(self) -> None:
        """The user, 2026-11-23: "private mode (只记录title/网址，不记录具体内容，extension获得的信息也discard)"."""
        from personalized_agent.data_manage.storage.raw_store import RawStore

        class Private:
            def get(self, key, default=None):
                return {"listener_private_mode": True}.get(key, default)

            def lines(self, _key):
                return []
        app = SimpleNamespace(db=self.db, config=Private(), data_dir=self.dir, listener=None,
                              raw_store=RawStore(self.db))
        said = web_records.take_from_app(app, self.capture(fields={"subject": "Harbour survey dates",
                                                                   "senders": ["Bo Lantern"]}))
        self.assertTrue(said["kept"] and said["private"], "the extension told")
        kept = web_records.recent(self.db)[0]
        self.assertEqual((kept["title"], kept["url"]), ("Harbour survey dates", self.capture()["url"]))
        self.assertEqual((kept["text"], kept["fields"]), ("", {}), "no content, no adapter's fields")
        self.assertTrue(kept["summarised"], "nothing to sum up later")
        for event in app.raw_store.recent_events(limit=5, event_type="browser.capture"):
            self.assertEqual(event.data["content"], "", "nothing of its words as activity")
            self.assertNotIn("Thursday", json.dumps(event.data))
        self.assertNotIn("Thursday", json.dumps(web_records.recent(self.db)))
        # Seen again while private: still nothing of it; out of private mode its words are kept again.
        web_records.take_from_app(app, self.capture())
        self.assertEqual(web_records.recent(self.db)[0]["text"], "")
        self.assertEqual(web_records.summarise_due(self.db, None, days=-1)["summarised"], 0)

    def test_the_records_reach_the_activity_and_the_signals(self) -> None:
        from personalized_agent.data_manage.storage.raw_store import RawStore
        from personalized_agent.heartbeat.activity.signals import SIGNALS, Signals
        app = SimpleNamespace(db=self.db, config=None, data_dir=self.dir, listener=None, raw_store=RawStore(self.db))
        said = web_records.take_from_app(app, self.capture(browser="Google Chrome"))
        self.assertTrue(said["kept"])
        events = app.raw_store.recent_events(limit=5, event_type="browser.capture")
        self.assertEqual(len(events), 1, "beside the windows and the screens, for the state heartbeat to read")
        self.assertIn("Thursday", events[0].data["content"])
        self.assertEqual(events[0].data["kind"], "mail")
        self.assertEqual(events[0].application, "Google Chrome")
        now = web_records.recent(self.db)[0]
        signals = Signals._web_now(SimpleNamespace(db=self.db), datetime.now(timezone.utc))
        self.assertEqual((signals["web_site"], signals["web_kind"], signals["web_title"]),
                         ("mail.google.com", "mail", now["title"]))
        self.assertGreaterEqual(signals["web_minutes_ago"], 0)
        for name in ("web_site", "web_kind", "web_title", "web_minutes_ago"):
            self.assertIn(name, SIGNALS)
        heartbeat = (TESTS.parents[0] / "personalized_agent" / "heartbeat" / "core" / "heartbeat.py").read_text("utf-8")
        self.assertIn("browser.capture - what the browser extension read", heartbeat,
                      "the state heartbeat is told what such an event is")
        # Deleted from the popup: its activity too.
        web_records.forget(self.db, url=self.capture()["url"], keys=[said["key"]])
        self.assertEqual(app.raw_store.recent_events(limit=5, event_type="browser.capture"), [])

    def test_after_thirty_days_a_summary_in_place_of_the_original(self) -> None:
        from personalized_agent.common.modules import module_of
        from personalized_agent.models.base import ModelResponse
        from personalized_agent.models.usage_budget import tier_of
        web_records.take(self.db, self.capture())
        web_records.take(self.db, {"url": "https://notes.example/a", "title": "A short page", "parts": ["tiny"]})
        web_records.take(self.db, {"url": "https://notes.example/new", "title": "New", "parts": ["fresh " * 200]})
        old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
        self.db.execute("UPDATE web_records SET last_at = ? WHERE url != 'https://notes.example/new'", (old,))
        asked = []

        class Models:
            def invoke(self, request, role="primary"):
                asked.append(request)
                items = json.loads(request.messages[0]["content"])["items"]
                return ModelResponse(text=json.dumps({"items": [{"n": one["n"], "summary": "Bo asked to move the "
                                                                 "survey to Thursday."} for one in items]}))
        done = web_records.summarise_due(self.db, Models())
        self.assertEqual(done, {"summarised": 1, "titles_only": 1, "calls": 1})
        self.assertEqual(asked[0].task, web_records.TASK)
        self.assertEqual(module_of(web_records.TASK), "agent_heartbeat", "the activity input's: the agent heartbeat's")
        self.assertEqual(tier_of(web_records.TASK), "background")
        rows = {one["title"]: one for one in web_records.recent(self.db)}
        self.assertEqual(rows["Harbour survey dates"]["text"], "Bo asked to move the survey to Thursday.")
        self.assertTrue(rows["Harbour survey dates"]["summarised"])
        self.assertEqual(rows["A short page"]["text"], "", "not worth a summary: its title alone")
        self.assertFalse(rows["New"]["summarised"], "the new left whole")
        self.assertEqual(web_records.summarise_due(self.db, Models())["calls"], 0, "summed up once")


class _FakeApp(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        _FakeApp.seen.append((self.path, self.headers.get("X-PA-Key"), body))
        said = json.dumps({"kept": True, "key": "mail:mail.google.com:thread-f:1001"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

    def log_message(self, *_args):
        pass


class AtOnceToTheAppTests(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="web-host-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        _FakeApp.seen = []

    def test_forwarded_at_once_and_queued_while_the_app_is_off_then_drained(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        link = native_host.AppLink(f"http://127.0.0.1:{server.server_address[1]}", "k" * 43)
        capture = {"url": "https://mail.google.com/mail/u/0/#inbox/x", "title": "Survey", "kind": "mail",
                   "key": "thread-f:1001", "parts": [{"text": "Thursday?"}]}
        said = native_host.answer({"type": "capture", "capture": capture}, self.dir, link=link)
        self.assertEqual((said["sent"], said["key"]), ("app", "mail:mail.google.com:thread-f:1001"))
        self.assertEqual(_FakeApp.seen[0][:2], ("/api/web/capture", "k" * 43), "with the installation's key")
        self.assertEqual(_FakeApp.seen[0][2]["capture"]["parts"], [{"text": "Thursday?"}])
        self.assertEqual(web_records.queued(self.dir), [], "no file between")
        # The app off: queued on disk.
        server.shutdown()
        server.server_close()
        off = native_host.AppLink(f"http://127.0.0.1:{server.server_address[1]}", "k" * 43)
        self.assertEqual(native_host.answer({"type": "capture", "capture": capture}, self.dir, link=off)["sent"],
                         "queued")
        self.assertEqual(native_host.answer({"type": "capture", "capture": dict(capture, url="https://chase.com/")},
                                            self.dir, link=off)["sent"], "", "never queued what is never kept")
        self.assertEqual(len(web_records.queued(self.dir)), 1)
        taken = []
        self.assertEqual(web_records.drain(self.dir, taken.append), 1)
        self.assertEqual(taken[0]["title"], "Survey")
        self.assertEqual(web_records.queued(self.dir), [], "drained at the start")

    def test_private_mode_at_the_host_title_and_address_alone_queued_and_the_extension_told(self) -> None:
        """The user, 2026-11-23: "private mode (只记录title/网址，不记录具体内容，extension获得的信息也discard)"."""
        (self.dir / "settings").mkdir()
        (self.dir / "settings" / "settings.json").write_text('{"listener_private_mode": true}', encoding="utf-8")
        capture = {"url": "https://chatgpt.com/c/abc", "title": "Tide tables", "kind": "ai_chat", "key": "abc",
                   "fields": {"assistant": "ChatGPT"}, "parts": [{"role": "user", "text": "When is high tide?"}]}
        said = native_host.answer({"type": "capture", "capture": capture}, self.dir)
        self.assertEqual((said["sent"], said["private"]), ("queued", True))
        queued = json.loads(web_records.queued(self.dir)[0].read_text("utf-8"))
        self.assertEqual((queued["url"], queued["title"], queued["parts"], queued["fields"]),
                         (capture["url"], "Tide tables", [], {}), "its words discarded before the disk")
        self.assertNotIn("high tide", json.dumps(queued))
        self.assertTrue(native_host.answer({"type": "ping"}, self.dir)["private"], "the extension told")
        # Forwarded while private: only title and address reach the app.
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        link = native_host.AppLink(f"http://127.0.0.1:{server.server_address[1]}", "k" * 43)
        said = native_host.answer({"type": "capture", "capture": capture}, self.dir, link=link)
        self.assertTrue(said["private"])
        self.assertEqual(_FakeApp.seen[-1][2]["capture"]["parts"], [])
        self.assertNotIn("high tide", json.dumps(_FakeApp.seen))

    @unittest.skipUnless(HAS_SOURCE, SOURCES)
    def test_private_mode_in_the_extension_its_words_never_leave_the_browser(self) -> None:
        background = (WEB / "background.js").read_text("utf-8")
        at = background.index("if (agentPrivate) {")
        self.assertIn("parts: [], fields: {}, private: true", background[at:at + 400])
        self.assertLess(at, background.index('onLine({ type: "capture", capture })'), "stripped before it is sent")
        capture = (WEB / "capture.js").read_text("utf-8")
        self.assertIn("if (Date.now() < pausedUntil)", capture, "the page reads nothing while private")

    def test_the_host_reaches_the_app_by_its_settings_and_its_key(self) -> None:
        paths = SimpleNamespace(settings_file=self.dir / "settings.json", credentials_dir=self.dir / "credentials")
        self.assertIsNone(native_host.AppLink.from_paths(paths), "never started: nothing to reach")
        (self.dir / "credentials").mkdir()
        (self.dir / "credentials" / "api_access.key").write_text("s" * 43, encoding="ascii")
        (self.dir / "settings.json").write_text('{"api_port": 8799}', encoding="utf-8")
        link = native_host.AppLink.from_paths(paths)
        self.assertEqual((link.base, link.key), ("http://127.0.0.1:8799", "s" * 43))

    def test_the_route_takes_a_capture(self) -> None:
        from support import TemporaryAgent
        from test_handed_ways import _Ask
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        try:
            routes = build_routes(agent.app)
            capture = {"url": "https://notes.example/harbour", "title": "Harbour", "parts": ["Forty moorings."]}
            # The listener's own switches hold too: browser monitoring off, nothing kept.
            agent.app.config.set("listener_browser_enabled", False)
            self.assertEqual(routes[("POST", "/api/web/capture")](_Ask(capture=capture))["why"],
                             "left out by the privacy settings")
            agent.app.config.set("listener_enabled", True)
            agent.app.config.set("listener_browser_enabled", True)
            said = routes[("POST", "/api/web/capture")](_Ask(capture=capture))
            self.assertTrue(said["kept"], said)
        finally:
            agent.cleanup()


@unittest.skipUnless(HAS_SOURCE, SOURCES)
class FormsTests(unittest.TestCase):

    @unittest.skipUnless(NODE, "no node here")
    def test_next_is_pressed_and_the_final_submit_never(self) -> None:
        what = ("(() => { const f = __watermelonFill; const next = f.nextButton(document);"
                " const send = document.getElementById('send'), pay = document.getElementById('pay');"
                " const pressedSend = f.pressNext(send), pressedPay = f.pressNext(pay);"
                " const pressedNext = f.pressNext(next);"
                " return {next: next && next.id, pressedSend, pressedPay, pressedNext,"
                " pressed: document.pressed.map(([el, type]) => el.id + ':' + type)}; })()")
        said = run_in_node("fill.js", FORM, "https://forms.example/join", what)
        self.assertEqual(said["next"], "next")
        self.assertFalse(said["pressedSend"], "the final submit never")
        self.assertFalse(said["pressedPay"], "nor a Continue that pays")
        self.assertTrue(said["pressedNext"])
        self.assertEqual(said["pressed"], ["next:mousedown", "next:mouseup", "next:click"], "Next alone pressed")
        last = FORM.replace('<button type="submit" id="next">Next</button>', "")
        said = run_in_node("fill.js", last, "https://forms.example/join",
                           "({next: __watermelonFill.nextButton(document), last: __watermelonFill.finalHere(document)})")
        self.assertEqual(said, {"next": None, "last": True}, "the last page: its submit the user's")

    @unittest.skipUnless(NODE, "no node here")
    def test_the_form_read_for_the_agent_never_a_secret(self) -> None:
        said = run_in_node("fill.js", FORM, "https://forms.example/join", "__watermelonFill.readForm(document)")
        by = {one["label"]: one for one in said["fields"]}
        self.assertTrue(by["full name"]["required"])
        self.assertEqual(by["shirt size"]["options"], ["Small", "Large"])
        self.assertEqual(by["will you volunteer?"]["type"], "radio")
        self.assertIn("never", by["password"])
        self.assertNotIn("hunter2", json.dumps(said))
        self.assertEqual(said["page"], {"n": 2, "of": 3})
        self.assertTrue(said["next"])

    def test_the_final_words_are_looked_for_first_in_the_source(self) -> None:
        code = (WEB / "fill.js").read_text("utf-8")
        start = code.index("function pressNext(el)")
        presser = code[start:code.index("\n  }\n", start)]
        self.assertLess(presser.index("FINAL.test"), presser.index("dispatchEvent"))
        final = code[code.index("const FINAL = "):code.index("\n", code.index("const FINAL = "))]
        for word in ("submit", "send", "pay", "delete", "提交", "发送", "支付", "删除"):
            self.assertIn(word, final, word)

    def test_the_chats_ask_reaches_the_page_through_the_line_and_its_answer_back(self) -> None:
        with tempfile.TemporaryDirectory(prefix="web-asks-") as work:
            ident = web_forms.ask(work, "form-fill", {"parts": [{"field": "Full name", "text": "Ada Quill"}],
                                                      "next": True})
            taken = web_forms.take_ask(work)
            self.assertEqual((taken["id"], taken["what"]), (ident, "form-fill"))
            self.assertIsNone(web_forms.take_ask(work), "taken by one line alone")
            self.assertTrue(native_host.answer({"type": "ask-done", "id": ident,
                                                "answer": {"pages": [{"filled": 1}]}}, Path(work))["ok"])
            self.assertEqual(web_forms.wait(work, ident, 1.0), {"pages": [{"filled": 1}]})
            self.assertIsNone(web_forms.wait(work, web_forms.ask(work, "form-read"), 0.3), "no browser: no answer")

    def test_a_file_the_user_named_is_handed_over_never_a_private_one(self) -> None:
        from personalized_agent.agent import web_tools
        with tempfile.TemporaryDirectory(prefix="web-files-") as work:
            cv = Path(work) / "cv.pdf"
            cv.write_bytes(b"%PDF-1.4 made up")
            said = web_tools._files([{"field": "Resume", "path": str(cv)}], None)
            self.assertEqual(said[0]["name"], "cv.pdf")
            self.assertEqual(base64.b64decode(said[0]["data"]), b"%PDF-1.4 made up")
            with mock.patch("personalized_agent.common.privacy_folders.is_private", return_value=True):
                self.assertIn("privacy folders", web_tools._files([{"field": "Resume", "path": str(cv)}], None)["error"])
            self.assertIn("no such file", web_tools._files([{"field": "x", "path": str(cv) + ".gone"}], None)["error"])


class EveryScriptParsesTests(unittest.TestCase):

    def test_node_check(self) -> None:
        for path in sorted(WEB.glob("*.js")) + [TESTS / "web_capture_dom.js"]:
            done = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, f"{path.name}: {done.stderr}")
        self.assertIn("capture.js", extension.FILES)
        self.assertNotIn("visible.js", extension.FILES)


class ASitesReaderThatStoppedTests(unittest.TestCase):
    """The user, 2026-12-04: "某个站的读法以前读得到，连续多次读不到，就在日志里记下，并在报告里提一句" - "可以的"."""

    def setUp(self) -> None:
        from personalized_agent.data_manage.storage.database import Database
        self.dir = Path(tempfile.mkdtemp(prefix="site-readers-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "agent.db")
        self.addCleanup(self.db.close)

    def said(self):
        from personalized_agent.agent import reports
        return [one["title"] for one in reports.did_since(self.db)]

    def test_warned_once_after_it_read_then_read_nothing_five_pages_running(self) -> None:
        read = {"adapter": "bilibili", "fell_back": ""}
        missed = {"adapter": "bilibili", "fell_back": "bilibili", "covered": True}
        self.assertIsNone(web_records.reader_heard(self.db, read))
        warned = [web_records.reader_heard(self.db, missed) for _ in range(web_records.MISSES_TO_WARN + 3)]
        self.assertEqual(warned.count("bilibili"), 1)
        self.assertEqual(warned[web_records.MISSES_TO_WARN - 1], "bilibili")
        self.assertEqual(self.said(), ["The browser extension's Bilibili reader may no longer work"])
        # It reads again: counted afresh, warned of again only after five more misses.
        web_records.reader_heard(self.db, read)
        self.assertEqual([web_records.reader_heard(self.db, missed) for _ in range(4)], [None] * 4)

    def test_never_warned_of_a_reader_that_never_read(self) -> None:
        missed = {"adapter": "generic", "fell_back": "gmail"}
        self.assertEqual({web_records.reader_heard(self.db, missed) for _ in range(9)}, {None})
        self.assertEqual(self.said(), [])

    def test_a_feed_is_counted_for_no_reader(self) -> None:
        feed = {"adapter": "youtube", "fell_back": "", "feed": True}
        self.assertIsNone(web_records.reader_heard(self.db, feed))
        self.assertIsNone(self.db.query_one("SELECT value FROM kv WHERE key = ?", (web_records.READERS_KEY,)))

    def test_a_video_said_by_its_title_leaves_its_window_and_a_feed_has_no_picture(self) -> None:
        # The user, 2026-12-04: "B 站视频页不让读屏读文字"; "平台首页不读细节".
        from personalized_agent.common import web_covered
        web_covered.forget()
        self.addCleanup(web_covered.forget)
        app = SimpleNamespace(db=self.db, listener=None, config=None, data_dir=self.dir)
        video = {"url": "https://www.douyin.com/video/7600000000000000001", "title": "Pruning three pear trees",
                 "kind": "page", "key": "douyin:7600000000000000001", "parts": [], "adapter": "douyin",
                 "fell_back": "douyin", "view": "Pruning three pear trees", "covered": True}
        self.assertTrue(web_records.take_from_app(app, video)["kept"])
        window = "Pruning three pear trees - Google Chrome"
        self.assertTrue(web_covered.covers(window))
        self.assertFalse(web_covered.no_picture(window))
        feed = {"url": "https://www.youtube.com/", "title": "YouTube home page", "kind": "page", "key": "feed:/",
                "parts": [], "adapter": "youtube", "fell_back": "", "view": "", "covered": True, "no_picture": True,
                "feed": True}
        web_records.take_from_app(app, feed)
        self.assertTrue(web_covered.covers("YouTube home page - Google Chrome"))
        self.assertTrue(web_covered.no_picture("YouTube home page - Google Chrome"))


if __name__ == "__main__":
    unittest.main()
