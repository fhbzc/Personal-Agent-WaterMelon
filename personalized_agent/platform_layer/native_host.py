"""THE BROWSER EXTENSION'S WAY IN: native messaging (platform_layer/
browser_extension.py).

The browser starts this program (`--native-host`, through the launcher the
extension's install wrote) and writes to its standard input; it reads the
answer from its standard output. Each message is its length - four bytes,
in this computer's order - then that much JSON.

    {"type": "ping"}                       -> {"ok": true, "version": ...}
    {"type": "here", "browser": "Brave", "version"?} -> {"ok": true}   (its version from 0.0.12)
    {"type": "visible", "title", "text"}   -> {"ok": true}
    {"type": "fill-ask", "url": ...}       -> {"ok": true, "order"?: {"id", "parts": [...]}}
    {"type": "fill-done", "id": ...}       -> {"ok": true}
    {"type": "side-docked"}                -> {"ok": true, "docked": bool}
    {"type": "capture", "capture": {...}}  -> {"ok": true, "sent": "app" | "queued" | "", "key"?}
    {"type": "tab-front", "url", "title", "browser"} -> {"ok": true, "sent": "app" | ""}
    {"type": "web-kept", "url", "keys"}    -> {"ok": true, "records": [...]}
    {"type": "web-forget", "url", "keys"}  -> {"ok": true, "gone": n}
    {"type": "ask-done", "id", "answer"}   -> {"ok": true}
    and, unasked, while the line is open:  {"push": "form-read" | "form-fill" | "text-edit", "id", "order"?}
    {"type": "take-ask"}                   -> {"ok": true, "ask"?: {"push", "id", "order"}}   (Safari's: no line open)

SAFARI'S MESSAGES COME ANOTHER WAY (platform_layer/safari_extension.py): each through the application its extension
comes in, to the agent's own API (POST /api/extension/message), answered here as the others' are. Nothing can come up
to it unasked: it asks for the chat's ask of the page itself ("take-ask").

WHAT IS READ ON THE WEB, TO THE APPLICATION AT ONCE (the user, 2026-11-23: "extension会实时把信息传给app"): the
extension keeps this line open and sends each capture as it is made (capture.js); each is handed on to the running
application over its own local API (POST /api/web/capture, with the installation's key - `AppLink`) - no file, no
poll between. The application off, it is queued on disk (heartbeat/activity/web_records.py `enqueue`), drained at
its next start. What is never kept is not queued either (`refused_here`: a private window, private mode, a private
address, a site's private-mode signal, a bank, payment or brokerage site).

A FORM, FROM THE CHAT (the user, 2026-11-23): the chat's agent asks for the form in front, or for it to be filled
(platform_layer/web_forms.py leaves an ask in the extension's folder); this line, while open, hands it to the
extension unasked (`push`) and keeps its answer for the agent.

"VISIBLE" (0.0.3 to 0.0.8) is taken as a capture of a page's main text - an older extension's.

HERE: the extension is in that browser - for the agent's Settings
(browser_extension.mark_seen).

"DELEGATE" IS A MESSAGE NO MORE (the user, 2026-11-23: "现在没有delegate work 这个按钮了，
extension里这部分也要删除。全部在chat里说就行"): an older extension's right-click is
answered that work is now said in the chat (DELEGATE_GONE), and nothing is kept or opened.

"LEARN" IS A MESSAGE NO MORE (the user, 2026-11-22: the learning takes nothing handed
over): an older extension's is answered as not the agent's.

EVERY WATERMELON ON THIS COMPUTER (the user, 2026-12-23: "为什么不是所有personal agent都可以共用extension" - "可以都送",
"都存吧，每个打开都可以收到"): the browser starts one installation's program, which answers for all of them
(installs.py lists them). A capture and the tab in front go to each - each running one at once, each that is off into
its own queue - by each one's own settings; each is told the extension is in the browser; a form's order, the chat's
asks of the page are looked for in each, an ask's answer given back to the one that asked; the extension pauses
(private) only when every one is in private mode, and a page's full screen goes beside the side panel when one is
pinned. Safari's messages, answered by the running agent (safari_extension.py), are handed on the same way.

Only what the extension sends is read; nothing else is listened to.
"""

from __future__ import annotations

import json
import logging
import struct
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: A message larger than this is not one of the extension's.
MOST_BYTES = 4 * 1024 * 1024


def read_message(stream: BinaryIO) -> Optional[Dict[str, Any]]:
    """One message, or None at the end of the input."""
    head = stream.read(4)
    if len(head) < 4:
        return None
    size = struct.unpack("=I", head)[0]
    if size > MOST_BYTES:
        raise ValueError("a message too large")
    body = stream.read(size)
    if len(body) < size:
        return None
    said = json.loads(body.decode("utf-8"))
    return said if isinstance(said, dict) else {}


def write_message(stream: BinaryIO, said: Dict[str, Any]) -> None:
    body = json.dumps(said, ensure_ascii=False).encode("utf-8")
    stream.write(struct.pack("=I", len(body)) + body)
    stream.flush()


#: What an older extension's Delegate work is answered (the user, 2026-11-23): said on its help page.
DELEGATE_GONE = ("Delegate work is gone from the right-click menu: say what you want done in the "
                 "agent's chat")


class AppLink:
    """THE RUNNING APPLICATION, ASKED OVER ITS OWN LOCAL API (api/access.py): its port from the settings file, the
    installation's key from the protected state - this host is the agent's own program, started by the browser, so
    it may read both. `post` -> (answered, its JSON): not answered when the application is not running."""

    TIMEOUT_SECONDS = 4.0

    def __init__(self, base: str, key: str, port: Optional[int] = None) -> None:
        self.base, self.key, self.port = base.rstrip("/"), key, port

    @classmethod
    def from_paths(cls, paths: Any) -> Optional["AppLink"]:
        from ..api.access import key_file_for
        try:
            try:
                values = json.loads(Path(paths.settings_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                values = {}
            values = values if isinstance(values, dict) else {}
            key = key_file_for(Path(paths.credentials_dir)).read_text(encoding="ascii").strip()
            port = int(values.get("api_port") or 8756)
            host = str(values.get("api_host") or "127.0.0.1")
        except Exception:                            # never started, or no such place: nothing to reach
            return None
        host = "127.0.0.1" if host in ("0.0.0.0", "") else host
        return cls(f"http://{host}:{port}", key, port) if key else None

    @classmethod
    def for_data_dir(cls, data_dir: Any) -> Optional["AppLink"]:
        """Another installation's, by its data folder alone (installs.py) - its settings and key are where they are
        in every installation (common/paths.py)."""
        data_dir = Path(data_dir)
        return cls.from_paths(SimpleNamespace(settings_file=data_dir / "settings" / "settings.json",
                                              credentials_dir=data_dir / "credentials"))

    def post(self, path: str, body: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
        import urllib.error
        import urllib.request
        request = urllib.request.Request(self.base + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json", "X-PA-Key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=self.TIMEOUT_SECONDS) as response:
                said = json.loads(response.read().decode("utf-8") or "{}")
                return True, said if isinstance(said, dict) else {}
        except urllib.error.HTTPError as exc:       # answered, and refused: not queued
            try:
                said = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                said = {}
            return True, {"error": str((said or {}).get("error") or exc.code)}
        except (OSError, ValueError):               # not running (refused, timed out)
            return False, {}


def _settings(data_dir: Path) -> Dict[str, Any]:
    try:
        said = json.loads((Path(data_dir) / "settings" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def forward_capture(capture: Dict[str, Any], data_dir: Path, link: Optional[AppLink]) -> Dict[str, Any]:
    """ONE CAPTURE, ON TO THE APPLICATION AT ONCE - or queued while it is off; never kept at all when it is of what
    is never read (web_records.refused_here)."""
    from ..heartbeat.activity import web_records
    settings = _settings(data_dir)
    why = web_records.refused_here(capture, data_dir, settings)
    if why:
        return {"sent": "", "why": why}
    # PRIVATE MODE (the user, 2026-11-23: "只记录title/网址，不记录具体内容，extension获得的信息也discard"): its title and
    # address alone go on, or into the queue - the rest discarded here; the extension told, to read no page meanwhile.
    private = web_records.private_now(settings)
    if private:
        capture = web_records.title_only(capture)
    mark = {"private": True} if private else {}
    if link is not None:
        reached, said = link.post("/api/web/capture", {"capture": capture})
        if reached:
            return {"sent": "app", **{key: said[key] for key in ("kept", "why", "key", "error", "private")
                                      if key in said}, **mark}
    return {"sent": "queued" if web_records.enqueue(data_dir, capture) else "", **mark}


def forward_front(message: Dict[str, Any], data_dir: Path, link: Optional[AppLink]) -> Dict[str, Any]:
    """THE TAB IN FRONT (0.0.11; the user, 2026-11-29: "有extension的输入就用这个"): its address and title, on to the
    running application - never kept while it is off (it is of the moment), never of what is never kept (a private
    window, a bank, the user's private addresses: web_records.refused_here). Private mode keeps titles and addresses."""
    from ..heartbeat.activity import web_records
    settings = _settings(data_dir)
    front = {"url": str(message.get("url") or "")[:2000], "title": str(message.get("title") or "")[:300],
             "browser": str(message.get("browser") or "")[:40], "incognito": bool(message.get("incognito"))}
    mark = {"private": bool(web_records.private_now(settings))}        # the extension told, as by a ping
    why = web_records.refused_here(front, data_dir, settings)
    if why:
        return {"sent": "", "why": why, **mark}
    if link is not None:
        reached, said = link.post("/api/web/front", {"front": front})
        if reached:
            return {"sent": "app" if said.get("kept") else "", **mark}
    return {"sent": "", **mark}


def others(data_dir: Path) -> List[Path]:
    """The other installations on this computer (installs.py) - none when they cannot be known."""
    try:
        from .installs import others as listed
        return listed(data_dir)
    except Exception:
        log.debug("the other installations could not be known", exc_info=True)
        return []


def joined(saids: List[Dict[str, Any]]) -> Dict[str, Any]:
    """WHAT EACH INSTALLATION SAID OF ONE CAPTURE OR TAB, AS ONE (this one's first): an application's that kept it, else
    one that took it, else one that queued it, else this one's; private only when every one is in private mode."""
    if len(saids) == 1:
        return saids[0]
    first = (next((one for one in saids if one.get("sent") == "app" and one.get("kept") is not False), None)
             or next((one for one in saids if one.get("sent") == "app"), None)
             or next((one for one in saids if one.get("sent") == "queued"), None) or saids[0])
    said = {key: value for key, value in first.items() if key != "private"}
    if any("private" in one for one in saids):
        said["private"] = all(one.get("private") for one in saids)
    return said


#: Which installation each ask the extension was handed came from: its answer given back there (`ask-done`).
ASKED: Dict[str, Path] = {}


def take_any_ask(data_dir: Path) -> Optional[Dict[str, Any]]:
    """The oldest ask of this installation, else of another's - noted where it came from."""
    from .web_forms import take_ask
    for where in [Path(data_dir)] + others(data_dir):
        ask = take_ask(where)
        if ask:
            if len(ASKED) > 200:
                ASKED.clear()
            ASKED[str(ask["id"])] = where
            return ask
    return None


def _docked(data_dir: Path) -> Dict[str, Any]:
    # WHETHER THE SIDE PANEL IS PINNED AND SHOWN - its strip of the screen held (dock.py keeps a note of it while
    # it is, and takes it away when it is given back): a page's full screen goes beside it (fullscreen.js).
    # Off in Settings > Display (extension_fullscreen, the user 2026-12-01): never "docked" - the browser's own.
    if _settings(data_dir).get("extension_fullscreen", True) is False:
        return {"ok": True, "docked": False}
    note = Path(data_dir) / "side_panel_dock.json"
    if not note.exists():
        return {"ok": True, "docked": False}
    # ON A MAC, THE ROOM BESIDE IT (ui/desktop.py _mac_pinned_note): the browser's window made that size at once.
    try:
        room = json.loads(note.read_text(encoding="utf-8")).get("room")
    except (OSError, ValueError, AttributeError):
        room = None
    ok = isinstance(room, list) and len(room) == 4 and all(isinstance(one, int) for one in room)
    return {"ok": True, "docked": True, **({"room": room} if ok else {})}


def answer(message: Dict[str, Any], data_dir: Path, caller: str = "",
           link: Optional[AppLink] = None) -> Dict[str, Any]:
    """What one message is answered - for every installation on this computer (`others`). `link`: this one's running
    application (`AppLink`), where it may be reached."""
    kind = str(message.get("type") or "")
    if kind == "ping":
        from ..version import __version__
        from ..heartbeat.activity.web_records import private_now
        # Whether the agent is in private mode - every one of them: the extension then reads no page (background.js).
        private = all(private_now(_settings(where)) for where in [Path(data_dir)] + others(data_dir))
        return {"ok": True, "version": __version__, "private": private}
    if kind == "here":
        from .browser_extension import from_store, mark_seen
        for where in [Path(data_dir)] + others(data_dir):
            mark_seen(where, str(message.get("browser") or ""),
                      store=from_store(caller, str(message.get("install") or "")),
                      version=str(message.get("version") or ""))
        return {"ok": True}
    if kind == "fill-ask":
        # A PAGE JUST OPENED: the boxes an agent left it to fill, if one left any (fill.js).
        from .browser_extension import take_fill_order
        order = None
        for where in [Path(data_dir)] + others(data_dir):
            order = take_fill_order(where, str(message.get("url") or ""), keep=True)
            if order:
                break
        return {"ok": True, **({"order": order} if order else {})}
    if kind == "fill-carry":
        # A FORM'S NEXT PAGE, A NEW PAGE (fill.js, Next pressed from the chat): what is left of it, an order for the
        # page that opens next on that site - Next pressed there too, never its final submit.
        from .browser_extension import leave_fill_order
        parts = [{"field": str(one.get("field") or ""), "text": str(one.get("text") or ""),
                  "unsure": bool(one.get("unsure"))} for one in (message.get("parts") or []) if isinstance(one, dict)]
        return {"ok": bool(parts and leave_fill_order(data_dir, str(message.get("url") or ""), parts, next_pages=True))}
    if kind == "fill-done":
        # IT FILLED BOXES OF IT: the order let go of. Until then it stays, for the form after a sign-in.
        from .browser_extension import finish_fill_order
        return {"ok": any(finish_fill_order(where, str(message.get("id") or ""))
                          for where in [Path(data_dir)] + others(data_dir))}
    if kind == "side-docked":
        # Pinned in one of them: beside it.
        saids = [_docked(where) for where in [Path(data_dir)] + others(data_dir)]
        return next((one for one in saids if one.get("docked")), saids[0])
    if kind == "visible":
        # AN OLDER EXTENSION'S "what can be seen" (0.0.3-0.0.8): a capture of the page's main text.
        message = {"type": "capture", "capture": {
            "url": str(message.get("url") or ""), "title": str(message.get("title") or ""), "kind": "page",
            "adapter": "visible", "parts": [str(message.get("text") or "")[:6000]]}}
        kind = "capture"
    if kind == "capture":
        capture = message.get("capture") if isinstance(message.get("capture"), dict) else {}
        saids = [forward_capture(capture, data_dir, link)]
        saids += [forward_capture(capture, where, AppLink.for_data_dir(where)) for where in others(data_dir)]
        return {"ok": True, **joined(saids)}
    if kind == "tab-front":
        saids = [forward_front(message, data_dir, link)]
        saids += [forward_front(message, where, AppLink.for_data_dir(where)) for where in others(data_dir)]
        return {"ok": True, **joined(saids)}
    if kind == "take-ask":
        # SAFARI'S WAY TO THE CHAT'S ASKS (no line kept open to hand one down unasked - `_hand_asks`): asked for.
        ask = take_any_ask(data_dir)
        return {"ok": True, **({"ask": {"push": ask["what"], "id": ask["id"], "order": ask.get("order") or {}}}
                               if ask else {})}
    if kind == "ask-done":
        from .web_forms import answered
        ident = str(message.get("id") or "")
        return {"ok": answered(ASKED.pop(ident, Path(data_dir)), ident, message.get("answer"))}
    if kind == "delegate":
        return {"ok": False, "error": DELEGATE_GONE}
    return {"ok": False, "error": f"not a message of the agent's: {kind or '(none)'}"}


def streams() -> Tuple[BinaryIO, BinaryIO]:
    """The standard input and output, as bytes - also for a program with no
    console (pythonw, the installed app), whose sys.stdin is None though the
    browser gave it both."""
    stdin = getattr(sys.stdin, "buffer", None)
    stdout = getattr(sys.stdout, "buffer", None)
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        import os
        if stdin is None or stdout is None:
            kernel = ctypes.windll.kernel32
            kernel.GetStdHandle.restype = ctypes.c_void_p
            handles = (kernel.GetStdHandle(-10), kernel.GetStdHandle(-11))
            stdin = os.fdopen(msvcrt.open_osfhandle(handles[0], os.O_RDONLY | os.O_BINARY),
                              "rb", buffering=0)
            stdout = os.fdopen(msvcrt.open_osfhandle(handles[1], os.O_BINARY), "wb")
        else:
            msvcrt.setmode(stdin.fileno(), os.O_BINARY)
            msvcrt.setmode(stdout.fileno(), os.O_BINARY)
    return stdin, stdout  # type: ignore[return-value]


#: How often an open line looks for what the chat's agent asks of the page in front (web_forms.py).
ASKS_EVERY_SECONDS = 1.0


def _hand_asks(data_dir: Path, outbound: BinaryIO, lock: Any, stop: Any) -> None:
    """While the line is open: each ask an agent left - any installation's (`take_any_ask`) - handed to the extension
    unasked (`push`), taken by one browser's line only."""
    while not stop.wait(ASKS_EVERY_SECONDS):
        try:
            ask = take_any_ask(data_dir)
        except Exception:
            log.debug("the agent's asks could not be looked at", exc_info=True)
            continue
        if ask:
            with lock:
                write_message(outbound, {"push": ask["what"], "id": ask["id"], "order": ask.get("order") or {}})


def serve(data_dir: Path, inbound: Optional[BinaryIO] = None,
          outbound: Optional[BinaryIO] = None, caller: str = "", link: Optional[AppLink] = None,
          hand_asks: bool = False) -> int:
    """Answer the browser's messages until it closes the input. `link`: the running application, for the captures;
    `hand_asks`: the chat's asks of the page handed on while the line is open (the browser's own line)."""
    import threading
    if inbound is None or outbound is None:
        inbound, outbound = streams()
    lock, stop = threading.Lock(), threading.Event()
    if hand_asks:
        threading.Thread(target=_hand_asks, args=(data_dir, outbound, lock, stop), name="extension-asks",
                         daemon=True).start()
    try:
        while True:
            try:
                message = read_message(inbound)
            except (ValueError, UnicodeDecodeError) as exc:
                with lock:
                    write_message(outbound, {"ok": False, "error": str(exc)[:200]})
                return 1
            if message is None:
                return 0
            try:
                said = answer(message, data_dir, caller, link)
            except Exception as exc:                 # said back, not left hanging
                log.exception("the browser's message could not be answered")
                said = {"ok": False, "error": str(exc)[:200]}
            with lock:
                write_message(outbound, said)
    finally:
        stop.set()


__all__ = ["serve", "answer", "read_message", "write_message", "MOST_BYTES", "DELEGATE_GONE", "AppLink",
           "forward_capture", "others", "joined"]
