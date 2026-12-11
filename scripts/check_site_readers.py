"""THE EXTENSION'S SITE READERS ON THE REAL SITES, BEFORE A RELEASE (the user, 2026-12-04: "发版前实测：今天这套实测做成
脚本，每次发版跑一遍。公开网站用无头 Chrome，Gmail 用你的 Chrome" - "可以的").

A site's reader (resources/browser_extension/capture.js ADAPTERS) finds its words by the page's structure and names;
a site rebuilt, and it reads nothing - quietly. This runs the extension's own capture.js, in its test mode, on the
real pages and says of each reader whether it read what it should.

    python scripts/check_site_readers.py headless
        A fresh headless Chrome - no profile, no sign-in - on the public sites: a Bilibili video (the first on its
        front page), and a Google search (Google often answers a headless browser with its "unusual traffic" page:
        then said so, to be checked in the user's Chrome instead).

    python scripts/check_site_readers.py chrome-snippet [site]
        Writes .release_work/site_check_<site>.js (site: gmail or google): capture.js and a reading of the page it is
        run in, saying only counts - never a mail's words. Run in the user's own Chrome, in a tab already on the site
        (Gmail's inbox; a Google search), through Claude in Chrome's javascript tool; its answer says PASS or FAIL.

Needs Python's playwright (headless) and Chrome where it is usually installed. Never signs in, never opens a mail.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "personalized_agent" / "resources" / "browser_extension" / "capture.js"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

#: What each reader must have read for its site to pass - counts only.
SUMMARY = r"""
(() => {
  const said = __watermelonCapture.readNow(document, location.href) || {};
  const parts = said.parts || [];
  const summary = {
    site: said.site, adapter: said.adapter, fell_back: said.fell_back || "", titled: Boolean(said.title),
    parts: parts.length, with_who: parts.filter((one) => one.who).length, with_time: parts.filter((one) => one.at).length,
    view_characters: String(said.view || "").length,
    fields: Object.keys(said.fields || {}).filter((key) => {
      const value = (said.fields || {})[key];
      return Array.isArray(value) ? value.length : Boolean(value);
    }),
  };
  const need = {
    gmail: summary.adapter === "gmail" && summary.parts >= 5 && summary.with_who >= summary.parts * 0.8
           && summary.with_time >= summary.parts * 0.8 && summary.view_characters > 0,
    // Not what is in view: a search's first screen is often its AI overview and questions, its results below.
    google_search: summary.adapter === "google_search" && summary.parts >= 3,
    // A video: its title, uploader and description at most - never its comments (2026-12-04).
    bilibili: summary.adapter === "bilibili" && !summary.fell_back && summary.titled && summary.parts <= 1
              && summary.fields.includes("uploader") && summary.view_characters > 0,
    youtube: summary.adapter === "youtube" && !summary.fell_back && summary.titled && summary.parts <= 1
             && summary.fields.includes("uploader") && summary.view_characters > 0,
  };
  summary.verdict = summary.adapter in need && need[summary.adapter] ? "PASS" : "FAIL";
  return summary;
})()
"""


def _load_script() -> str:
    return "globalThis.__watermelonTest = true;\n" + CAPTURE.read_text(encoding="utf-8")


def headless() -> int:
    from playwright.sync_api import sync_playwright

    loaded = "() => { (0, eval)(%s); return true; }" % json.dumps(_load_script())
    summary = "() => " + SUMMARY.strip()
    failed = 0
    with tempfile.TemporaryDirectory(prefix="site-readers-") as profile, sync_playwright() as play:
        browser = play.chromium.launch_persistent_context(profile, executable_path=CHROME, headless=True,
                                                          viewport={"width": 1400, "height": 1000}, locale="zh-CN")
        page = browser.new_page()

        page.goto("https://www.bilibili.com/", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        video = page.evaluate("() => (Array.from(document.querySelectorAll('a[href*=\"/video/BV\"]'))"
                              ".map((a) => a.href)[0] || '')")
        if not video:
            print("bilibili: FAIL - no video found on its front page")
            failed += 1
        else:
            page.goto(video, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            for _ in range(8):                                   # down to its comments, loaded as they are reached
                page.mouse.wheel(0, 900)
                page.wait_for_timeout(1200)
            page.mouse.wheel(0, -900)
            page.wait_for_timeout(2000)
            page.evaluate(loaded)
            said = page.evaluate(summary)
            print("bilibili:", json.dumps(said, ensure_ascii=False))
            failed += said.get("verdict") != "PASS"

        page.goto("https://www.google.com/search?q=pear+tree+pruning&hl=en", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if "/sorry/" in page.url:
            print("google_search: NOT CHECKED - Google asked a headless browser to prove it is not a robot; "
                  "check it in Chrome (chrome-snippet google)")
        else:
            page.evaluate(loaded)
            said = page.evaluate(summary)
            print("google_search:", json.dumps(said, ensure_ascii=False))
            failed += said.get("verdict") != "PASS"
        browser.close()
    print("ALL PASSED" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


def _without_comments(script: str) -> str:
    """capture.js without its block comments and whole-line comments - half its size, to be handed to a tab."""
    import re

    script = re.sub(r"/\*[\s\S]*?\*/", "", script)
    return "\n".join(line for line in script.splitlines() if line.strip() and not line.strip().startswith("//"))


def chrome_snippet(site: str) -> int:
    out = ROOT / ".release_work" / f"site_check_{site}.js"
    out.parent.mkdir(exist_ok=True)
    out.write_text(_without_comments(_load_script()) + "\n;" + SUMMARY.strip() + "\n", encoding="utf-8")
    print(out, out.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "headless"
    if what == "headless":
        sys.exit(headless())
    if what == "chrome-snippet":
        sys.exit(chrome_snippet(sys.argv[2] if len(sys.argv) > 2 else "gmail"))
    print(__doc__)
    sys.exit(2)
