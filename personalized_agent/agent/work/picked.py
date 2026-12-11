"""WHAT WAS RIGHT-CLICKED (the user, 2026-11-01: "在任何一个网页，程序，我可以直接
右键，delegate work - context就是这个打开的网址或者文件本身加其它related, 或者选中一行
字，context就是这个网址，尤其是这个字"; "对全平台，全工具支持").

Every "Delegate work" on a right-click - in a web page (the browser
extension), in an editor (VS Code and Cursor, Sublime Text, JetBrains), in
Office, in macOS's Services menu, in a file manager - handed over the same
thing, PICKED: what was clicked, and where.

    kind   page | selection | link | image | file | folder
    where  browser | vscode | sublime | jetbrains | office | services | files
    app    the program, as it names itself ("Google Chrome", "Cursor")
    url    the page's address - a web page, or the document's
    title  the page's or the window's title
    text   THE SELECTED TEXT - what the work is about above all
    around the words around it - its paragraph, its lines
    page   the page's or the file's own words, read this far
    link   a link right-clicked, and its words (link_text)
    src    a picture's address
    file   a file - the one open, or right-clicked - and `line`, where

NOTHING IS HANDED OVER SO ANY MORE (the user, 2026-11-23: "全部在chat里说就行", then "Remove them
all"): every right-click's Delegate work is gone, and work is started in the chat. What is left is
`told` - a piece of work made from a right-click before still tells its plan and its run what was
clicked, first.

Nothing here is read from anywhere: only what the program handed over then.
"""

from __future__ import annotations

from typing import Any, Dict, List

KIND_WORDS = {"page": "the page", "selection": "selected text", "link": "a link",
              "image": "a picture", "file": "the file", "folder": "the folder"}


def told(one: Dict[str, Any]) -> List[str]:
    """What the plan and the run are told of it, first: what was
    right-clicked, where - and that the selected text is what it is about."""
    if not one:
        return []
    lines = [f"WHAT THE USER RIGHT-CLICKED: {KIND_WORDS.get(one.get('kind'), 'it')}"
             + (f", in {one['app']}" if one.get("app") else "")]
    if one.get("title"):
        lines.append(f"  its page or window: {one['title']}")
    if one.get("url"):
        lines.append(f"  its address: {one['url']}")
    if one.get("file"):
        lines.append(f"  the file: {one['file']}" + (f", line {one['line']}"
                                                      if one.get("line") else ""))
    if one.get("link"):
        lines.append(f"  the link: {one['link']}" + (f" ({one['link_text']})"
                                                      if one.get("link_text") else ""))
    if one.get("src"):
        lines.append(f"  the picture: {one['src']}")
    if one.get("text"):
        lines += ["  THE SELECTED TEXT - what the work is about above all; the page or the "
                  "file is its context:", "    " + one["text"].replace("\n", "\n    ")]
    if one.get("around"):
        lines += ["  the words around it:", "    " + one["around"].replace("\n", "\n    ")]
    return lines


__all__ = ["told", "KIND_WORDS"]
