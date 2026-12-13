"""HTTP route table.

Each handler is a small adapter: it validates input and delegates to the owning
subsystem.  No business logic lives here.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import sys
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Tuple

from ..build_flags import debugger_available
from ..common.reason import BY_USER
from ..common.events.models import ScheduledTask, new_id, parse_iso, utcnow
from ..common.paths import is_frozen
from ..models.base import AuthMethod
from ..protocol.authentication.service import AuthenticationError
from ..version import APP_NAME, __version__
from .errors import ApiError, Raw, Stream
from ..heartbeat.experience.store import description_of

log = logging.getLogger(__name__)

#: How many pictures sent from the side panel are kept to be shown again; how many of its messages it is given.
SIDE_PICTURES_KEPT, SIDE_MESSAGES_SHOWN = 20, 80
#: A picture fetched for the small screen, no larger than this.
SIDE_PICTURE_MOST = 15 * 1024 * 1024
#: The side panel's history: the most read at once; how many before a message found are shown with it; how many
#: found are listed; how many letters round a word found are shown with it.
SIDE_MOST_AT_ONCE, SIDE_AROUND, SIDE_SEARCH_MOST, SIDE_SEARCH_ROUND = 2000, 10, 60, 30
#: THE MOST DRAWN AT ONCE, BY COUNT (the user, 2026-11-24: "1-4都做" - the side panel's page held ~250 MB after Play
#: closed, the chat the biggest part: everything since the last summary point but one was drawn, 300 messages and more
#: when no point was made for two days): the first stretch, and each stretch back, at most so many messages - fewer when
#: the summary point before last is nearer.
SIDE_FIRST_MOST = 80
#: THE NOTIFICATIONS' STRETCH - their cards are heavy to draw (the user, 2026-11-30: "notifications panel 现在加载很卡"):
#: so many at a time, the rest as the user scrolls up.
SIDE_NOTES_MOST = 20


#: What a place in a path ("<id>") may be: an id's letters, nothing that reaches another path.
PATH_PLACE = re.compile(r"[A-Za-z0-9_.-]{1,80}")
# A web address in an event's words - up to a space, a quote, a bracket or a full-width stop or comma.
WEB_ADDRESS = re.compile(r"https?://[^\s<>\"'()\[\]，。；）]+")


def find_route(routes: Dict[Tuple[str, str], Callable[[Any], Any]], method: str,
               path: str) -> Tuple[Any, Dict[str, str]]:
    """The handler for `method` `path`, and the places its path holds ("<id>" -> its value): a route named exactly
    first, else one with places in it - (None, {}) when there is none."""
    handler = routes.get((method, path))
    if handler is not None:
        return handler, {}
    parts = path.split("/")
    for (verb, pattern), fn in routes.items():
        if verb != method or "<" not in pattern:
            continue
        want = pattern.split("/")
        if len(want) != len(parts):
            continue
        places: Dict[str, str] = {}
        for wanted, given in zip(want, parts):
            if wanted.startswith("<") and wanted.endswith(">"):
                if not PATH_PLACE.fullmatch(given) or given in (".", ".."):
                    break
                places[wanted[1:-1]] = given
            elif wanted != given:
                break
        else:
            return fn, places
    return None, {}


def build_routes(app: Any) -> Dict[Tuple[str, str], Callable[[Any], Any]]:
    routes: Dict[Tuple[str, str], Callable[[Any], Any]] = {}

    #: Section 14.33, as amended: a build made without the Debugger does not
    #: serve its routes. Enforced here rather than at each of the fifteen of
    #: them, so that a route added later is covered by having the prefix
    #: rather than by whoever adds it remembering.
    debugger_built_in = debugger_available()

    def route(method: str, path: str):
        # A PLACE IN THE PATH, "<name>" (the first: /api/action-requests/<id>/approve, 2026-11-22) - found by
        # `find_route`, given to the handler as `request.params`.
        def decorator(fn):
            if path.startswith("/api/debugger") and not debugger_built_in:
                return fn
            routes[(method, path)] = fn
            return fn

        return decorator

    # ------------------------------------------------------------------ core
    @route("GET", "/api/status")
    def status(_request: Any) -> Any:
        return app.status()

    @route("GET", "/api/runtime/selftest")
    def runtime_selftest(_request: Any) -> Any:
        """Verify the filesystem invariants in this installation (sections 107, 115)."""
        return app.runtime.self_test()

    @route("GET", "/api/capabilities")
    def capabilities(_request: Any) -> Any:
        return {
            "platform": app.platform.describe(),
            "runtime": app.runtime.describe(),
            "listener": app.listener.health(),
        }

    # -------------------------------------------------------------- settings
    def _primary_reasoning() -> Any:
        """The efforts the primary model takes, or None when it takes none.

        Only Codex is asked how hard to think, so for any other primary
        provider there is nothing to choose and the field is shown fixed at
        the default rather than offering levels that would be ignored.
        """
        primary = app.models.resolve("primary")
        codex = app.models.provider("codex")
        if primary.provider_id != "codex" or codex is None:
            return None
        return codex.reasoning_options(primary.model_id)

    @route("GET", "/api/settings")
    def get_settings(_request: Any) -> Any:
        fields = app.config.schema()
        if not debugger_built_in:
            # Section 14.33, as amended: a build without the Debugger shows no
            # switch for collecting what only the Debugger would show.
            fields = [field for field in fields if field["section"] != "Debugger"]
        reasoning = _primary_reasoning()
        for field in fields:
            if field["key"] == "primary_reasoning_effort":
                field["choices"] = reasoning["efforts"] if reasoning else ["default"]
                field["readonly"] = reasoning is None
        effort_notes: Dict[str, str] = {}
        if reasoning:
            effort_notes["default"] = (
                "Uses your Codex configuration, or the selected model's own "
                "default when that says nothing.")
            if reasoning.get("model_default"):
                effort_notes["default"] += (f" This model's default is "
                                            f"{reasoning['model_default']}.")
        return {
            "values": app.config.all(),
            "schema": fields,
            # Another copy of the program that already starts at sign-in:
            # this one's switch cannot be saved on while it does.
            "start_at_login_held_by": _start_held_by(),
            "choices": {
                "providers": [p.provider_id for p in app.models.providers()],
                "models": [
                    f"{p.provider_id}/{m.id}"
                    for p in app.models.providers()
                    for m in p.list_models()
                ],
                "characters": [c.get("name") for c in app.characters.list_characters()],
                # Every kind of local client, installed or not: choosing one
                # that is absent must say so, not hide the option (76.1).
                "local_clients": ["auto"] + [row["client"] for row in _local_clients()],
                # Section 18, as amended: the assistants found on this machine.
                "assistant_tools": [row["name"] for row in _assistant_tools()],
            },
            # Each option by its full name, where a code is what is stored.
            "choice_labels": {"character": {
                c.get("name"): str(c.get("label") or c.get("display_name") or c.get("name"))
                for c in app.characters.list_characters()},
                "display_language": {
                code: _language_label(code) for code in _display_codes()}},
            "choice_notes": {"local_client": _local_client_notes(),
                             "listener_assistant_content_tools": _assistant_tool_notes(),
                             "primary_reasoning_effort": effort_notes},
        }

    def _start_held_by() -> str:
        startup = getattr(app, "autostart", None)
        try:
            return startup.holder() if startup is not None else ""
        except Exception:                    # the system's own, unreadable
            return ""

    def _language_label(code: str) -> str:
        from ..common.languages import label_of
        return label_of(code)

    def _display_codes() -> Any:
        from ..common.languages import DISPLAY_CODES
        return DISPLAY_CODES

    def _assistant_tools() -> Any:
        """The assistants this machine has, and whether each is actually here.

        Listed whether or not they are installed, like the local clients above:
        an option that is quietly missing is one the user cannot reason about,
        and "not found on this machine" is the useful answer.
        """
        from ..listener.providers.assistant import known_tools

        found = []
        for tool in known_tools():
            try:
                installed = tool.available()
            except Exception:
                installed = False
            found.append({"key": tool.key, "name": tool.display_name,
                          "installed": bool(installed),
                          "where": str(tool.sessions_root)})
        return found

    def _assistant_tool_notes() -> Any:
        return {row["name"]: ("found at " + row["where"] if row["installed"]
                              else "not found on this machine")
                for row in _assistant_tools()}

    def _local_clients() -> Any:
        provider = app.models.provider("claude_code")
        return provider.clients() if provider is not None else []

    def _local_client_notes() -> Any:
        """What to say about each choice, so it is said when it is chosen."""
        notes = {"auto": "Uses whichever Claude client is installed."}
        for row in _local_clients():
            notes[row["client"]] = f"{row['note']} {row['detail']}"
        return notes

    @route("GET", "/api/models/local-clients")
    def local_clients(_request: Any) -> Any:
        """Which Claude clients are on this machine, and which one answers."""
        provider = app.models.provider("claude_code")
        if provider is None:
            raise ApiError("no local client provider", 404)
        chosen, path, problem = provider._resolve()
        return {"clients": _local_clients(), "chosen": chosen,
                "path": path or "", "problem": problem or ""}

    @route("POST", "/api/settings/choose-directory")
    def choose_directory(request: Any) -> Any:
        """Section 12, as amended: a directory is chosen, not typed."""
        from ..common.chooser import choose_directory as open_chooser

        return open_chooser(title=str(request.get("title") or "Choose a directory"),
                            start_at=request.get("start_at"))

    @route("POST", "/api/settings/choose-place")
    def choose_a_place(request: Any) -> Any:
        """A folder or a file in one chooser: what is selected last is it."""
        from ..common.chooser import choose_place as open_chooser

        return open_chooser(title=str(request.get("title") or "Choose a folder or a file"),
                            start_at=request.get("start_at"))

    @route("POST", "/api/settings/choose-file")
    def choose_a_file(request: Any) -> Any:
        """One existing file, chosen, not typed - a file the work may change."""
        from ..common.chooser import choose_file as open_chooser

        return open_chooser(title=str(request.get("title") or "Choose a file"),
                            start_at=request.get("start_at"))

    @route("POST", "/api/settings/choose-application")
    def choose_application(request: Any) -> Any:
        """Section 12, as amended: an application is chosen, not typed."""
        from ..common.chooser import choose_application as open_chooser

        return open_chooser(title=str(request.get("title") or "Choose an application"))

    @route("POST", "/api/settings/check-directory")
    def check_directory(request: Any) -> Any:
        """A typed path is validated the same way a chosen one is."""
        from ..common.chooser import describe_directory

        path = str(request.require("path"))
        return {"path": path, **describe_directory(path)}

    @route("POST", "/api/settings/check-place")
    def check_place(request: Any) -> Any:
        """A folder or a file - a privacy one - that is there; or a web address."""
        import os
        from pathlib import Path
        path = str(request.require("path")).strip()
        from ..common.privacy_folders import is_address
        if is_address(path):
            return {"path": path, "usable": True, "problem": ""}
        if path.lower().startswith(("www.", "http:", "https:")):
            return {"path": path, "usable": False,
                    "problem": "a web address starts with https:// and a site's name"}
        try:
            there = bool(path) and Path(os.path.expanduser(path)).exists()
        except (OSError, ValueError):
            there = False
        return {"path": path, "usable": there,
                "problem": "" if there else "there is no folder or file there"}

    @route("GET", "/api/agent-state")
    def agent_state(_request: Any) -> Any:
        """Section 7.5: what the agent is doing and what it is about to do.

        Read only, from state the application already holds: pointing at the
        agent must never cause work.
        """
        return app.agent_state()

    @route("POST", "/api/models/reauthentication/dismiss")
    def dismiss_reauthentication(_request: Any) -> Any:
        """Section 75.3: the prompt can be put away once it has been read."""
        return app.dismiss_reauthentication()

    @route("GET", "/api/privacy")
    def privacy_state(_request: Any) -> Any:
        """Section 25, as amended: the state must be visible without digging."""
        return {"monitoring_enabled": bool(app.config.get("listener_enabled"))}

    @route("GET", "/api/shortcuts")
    def shortcuts(request: Any) -> Any:
        """SETTINGS > SHORTCUTS: each shortcut, its keys, whether they are
        held. (No button beside selected text any more - the user, 2026-11-23: "Remove them all".)"""
        from ..platform_layer import hotkeys
        held = getattr(app, "shortcuts", None)
        return held.describe() if held is not None else hotkeys.describe_without(app.config)

    @route("POST", "/api/shortcuts")
    def shortcuts_change(request: Any) -> Any:
        """New keys for a shortcut ("" for none), held at once - refused,
        and the old ones kept, when they cannot be."""
        from ..platform_layer import hotkeys
        key = str(request.get("key") or "")
        if key:
            combo = str(request.get("combo") or "")
            held = getattr(app, "shortcuts", None)
            try:
                if held is not None:
                    held.change(key, combo)
                else:
                    if key not in hotkeys.BY_KEY:
                        raise hotkeys.ShortcutError("no such shortcut")
                    app.config.set(hotkeys.BY_KEY[key]["setting"],
                                   hotkeys.parse(combo)[0] if combo else "")
            except hotkeys.ShortcutError as exc:
                raise ApiError(str(exc), 409)
        return shortcuts(request)

    # -- THE BROWSER EXTENSION (platform_layer/browser_extension.py) ------------------------
    def _extension_icon() -> Any:
        try:
            from ..ui.tray import icon_image
            return icon_image(app.characters, str(app.config.get("character", "watermelon")),
                              128)
        except Exception:
            return None

    @route("GET", "/api/extension")
    def extension_state(_request: Any) -> Any:
        """SETTINGS > GENERAL: whether the extension is made, where its
        folders are, and which browsers know its host."""
        from ..platform_layer import browser_extension
        return browser_extension.status(app.data_dir)

    @route("POST", "/api/extension/install")
    def extension_install(request: Any) -> Any:
        """On the user's word, for one browser (Settings' row): the agent made
        known to the browsers on this computer, and that browser's store page
        opened - the user adds it there."""
        from ..platform_layer import browser_extension
        from ..platform_layer.autostart import launch_command
        from ..version import __version__
        command = getattr(app, "launch_command", None) or launch_command(app.root)
        try:
            said = browser_extension.install(app.data_dir, command, __version__,
                                             _extension_icon())
        except OSError as exc:
            raise ApiError(f"the agent could not be made known to the browsers: {exc}", 500)
        browser = str(request.get("browser") or "")
        if browser in ("chrome", "edge", "firefox"):
            said["opened"] = browser_extension.open_store(browser)
        return said

    @route("POST", "/api/extension/remove")
    def extension_remove(_request: Any) -> Any:
        from ..platform_layer import browser_extension
        browser_extension.remove(app.data_dir)
        return browser_extension.status(app.data_dir)

    # -- WHAT THE EXTENSION READS ON THE WEB, AT ONCE (the user, 2026-11-23: "extension会实时把信息传给app"): from its
    # host (platform_layer/native_host.py), with the installation's key - kept and made activity
    # (heartbeat/activity/web_records.py); what the popup shows of a page, and its delete.
    @route("POST", "/api/web/capture")
    def web_capture(request: Any) -> Any:
        from ..heartbeat.activity import web_records
        capture = request.get("capture")
        if not isinstance(capture, dict):
            raise ApiError("a capture, please")
        return web_records.take_from_app(app, capture)

    # THE TAB IN FRONT (extension 0.0.11; the user, 2026-11-29: "有extension的输入就用这个"): its address and title, as
    # the user turns to it - what a browser window shows (heartbeat/activity/page_addresses.py).
    @route("POST", "/api/web/front")
    def web_front(request: Any) -> Any:
        from ..heartbeat.activity import page_addresses
        front = request.get("front")
        if not isinstance(front, dict):
            raise ApiError("the tab in front, please")
        from ..common.privacy_folders import MODE_SETTING
        # Recording off is no address kept either - private mode keeps titles and addresses (web_records.refused_here).
        if front.get("incognito") or (app.config.get("listener_enabled", True) is False
                                      and not app.config.get(MODE_SETTING, False)):
            return {"kept": False}
        return {"kept": page_addresses.tab_front(app.db, str(front.get("browser") or ""), str(front.get("url") or ""),
                                                 str(front.get("title") or ""))}

    @route("POST", "/api/web/kept")
    def web_kept(request: Any) -> Any:
        from ..heartbeat.activity import web_records
        keys = [str(one) for one in (request.get("keys") or []) if isinstance(one, str)]
        found = web_records.kept_for(app.db, str(request.get("url") or ""), keys)
        return {"records": [{"id": one["id"], "kind": one["kind"], "title": one["title"], "site": one["site"],
                             "at": one["last_at"], "summarised": one["summarised"],
                             "text": str(one["text"] or "")[:2000]} for one in found], "app": True}

    @route("POST", "/api/web/forget")
    def web_forget(request: Any) -> Any:
        from ..heartbeat.activity import web_records
        keys = [str(one) for one in (request.get("keys") or []) if isinstance(one, str)]
        # `site`: every record from it - Settings > Privacy's "Delete all from this site" (the user, 2026-11-24).
        return {"gone": web_records.forget(app.db, url=str(request.get("url") or ""),
                                           ident=str(request.get("id") or ""), keys=keys,
                                           site=str(request.get("site") or ""))}

    @route("GET", "/api/web/records")
    def web_records_list(request: Any) -> Any:
        """WHAT THE EXTENSION HAS KEPT - Settings > Privacy (the user, 2026-11-24): the newest first, `q` its search,
        `offset` and `most` (50) its pages; each with a short look at what is kept - its fields and text, clipped."""
        from ..heartbeat.activity import web_records
        said = web_records.listed(app.db, str(request.get("q") or ""), request.int_param("offset", 0),
                                  request.int_param("most", 50))

        def clipped(value: Any) -> Any:
            if isinstance(value, list):
                return [str(one)[:120] for one in value[:8]] + ([f"(+{len(value) - 8})"] if len(value) > 8 else [])
            return str(value)[:200]
        return {"total": said["total"], "offset": said["offset"],
                "records": [dict({key: one[key] for key in ("id", "site", "url", "kind", "title", "first_at",
                                                            "last_at", "summarised")},
                                 fields={str(name): clipped(value) for name, value in (one["fields"] or {}).items()},
                                 look=str(one["text"] or "")[:400], size=len(str(one["text"] or "")))
                            for one in said["records"]]}

    @route("POST", "/api/extension/open")
    def extension_open(request: Any) -> Any:
        """The browser opened on its extensions page - or the extension's
        folder shown, to pick in Load unpacked - or its path copied."""
        from ..platform_layer import browser_extension
        said = browser_extension.status(app.data_dir)
        what = str(request.get("what") or "")
        flavor = "firefox" if str(request.get("browser") or "") == "firefox" else "chromium"
        path = (said.get("folders") or {}).get(flavor) or ""
        if what == "store":
            # FROM THE STORES (the user, 2026-11-02): its page there, in that browser.
            return {"opened": browser_extension.open_store(str(request.get("browser") or ""))}
        if what == "page":
            return {"opened": browser_extension.open_extensions_page(
                str(request.get("browser") or ""))}
        if what == "folder":
            return {"opened": browser_extension.reveal(path)}
        if what == "copy":
            from ..platform_layer import clipboard
            return {"copied": bool(path) and clipboard.copy(path)}
        raise ApiError("open the page, the folder, or copy its path", 400)

    # (DELEGATE WORK IN THE USER'S EDITORS is gone, its Settings rows with it - the user, 2026-11-23:
    # "Remove them all"; an earlier version's is taken out once, platform_layer/delegate_menus_gone.py.)

    # -- SOCIETY (society/service.py): the agent among other people's agents ------------
    def _society(call: Any) -> Any:
        from ..society.client import SocietyError
        try:
            return call()
        except SocietyError as exc:
            raise ApiError(str(exc) or "the society server did not answer",
                           exc.status if 400 <= exc.status < 500 else 502)
        except PermissionError as exc:       # not as the key permits, or not the account's to do
            raise ApiError(str(exc), 403)
        except ValueError as exc:
            raise ApiError(str(exc), 409)

    @route("GET", "/api/society")
    def society_status(_request: Any) -> Any:
        """The account the agent is paired with ("" until then), the pairing,
        the key's permissions, the user's own profile as Connections holds it,
        and how many messages are unread."""
        return _society(app.society.status)

    @route("POST", "/api/society/pair")
    def society_pair(request: Any) -> Any:
        """PAIRING (the site's v2): the agent asks for a key of the user's account - the id they
        copied from their account page on the website. The user Gives it there, checking the
        request code."""
        return _society(lambda: app.society.pair_start(str(request.require("account")),
                                                       str(request.get("label") or "")))

    @route("GET", "/api/society/pair/status")
    def society_pair_status(_request: Any) -> Any:
        """Whether the user gave the key on the website: waiting, given (connected), refused or
        expired."""
        return _society(app.society.pair_status)

    @route("POST", "/api/society/unpair")
    def society_unpair(_request: Any) -> Any:
        """The pairing forgotten on this computer (the key is taken back on the website)."""
        return _society(app.society.unpair)

    # (NO PERMISSION SETTINGS - the groups, writing to new agents, each site group's and the calendar's - the user,
    # 2026-11-23: "现在agents society没有权限设定，默认是开放全部权限": their routes are gone; the agent judges.)

    @route("POST", "/api/society/commands")
    def society_commands(request: Any) -> Any:
        """The user's commands for how their agent answers - above everything."""
        return _society(lambda: app.society.set_commands(str(request.get("text") or "")))

    @route("POST", "/api/society/link")
    def society_link(request: Any) -> Any:
        """Who an agent is, as the user says: a person in their Connections."""
        return {"contact": _society(lambda: app.society.link(
            str(request.require("peer")), str(request.get("person_id") or "")))}

    # -- for the user's approval, together (the user, 2026-11-12; agent/approvals.py) --------------
    @route("GET", "/api/approvals")
    def approvals_listed(_request: Any) -> Any:
        """Everything waiting for the user's yes, and when the next summary is."""
        upcoming = app.approvals.next_time()
        items = app.approvals.items()
        return {"items": items, "times": app.approvals.times(),
                "groups": [{"group": group["group"], "keys": [one["key"] for one in group["items"]]}
                           for group in app.approvals.groups(items, ask=False)],
                "next": upcoming.isoformat() if upcoming else "",
                "let_go": app.approvals.let_go()[:10]}

    @route("GET", "/api/report")
    def report_shown(request: Any) -> Any:
        """THE REPORT (agent/reports.py): one issue as it was made (`issue`) - each thing in it that
        no longer waits marked so - else the report as it stands now."""
        issue = str(request.get("issue") or "")
        if issue:
            try:
                return app.reports.issue(issue)
            except ValueError:
                pass            # one before the latest (only the latest is kept): the latest
        # The latest issue - never one made on the page's way (the model asked takes half a minute).
        return app.reports.latest_issue() or {"tabs": {}, "issue": "", "at": "", "since": ""}

    @route("GET", "/api/page/wants")
    def page_wants(_request: Any) -> Any:
        """THE TAB THE APP'S WINDOW IS TO TURN TO (the desktop's Report, 2026-11-13) - asked by the page
        as it comes to the front; given once, and only for a minute."""
        import time as _time
        wants = getattr(app, "page_wants", None) or {}
        app.page_wants = None
        # AND THE PLACE IN THE REPORT a notification's "Go to it" asked for (the user, 2026-11-15).
        report = getattr(app, "report_wanted", None) or {}
        app.report_wanted = None
        place = report.get("place") if report and _time.time() - float(report.get("at") or 0) <= 60 else None
        if not wants or _time.time() - float(wants.get("at") or 0) > 60:
            return {"tab": "report" if place else "", **({"report": place} if place else {}),
                    **({"at": float(report.get("at") or 0)} if place else {})}
        # A PLACE IN IT too (desktop.py open_page_at; app.js pagePlaceWanted): "show=...", "dailyreport=...". When it was
        # asked for (`at`): a tab the user pressed since wins (2026-12-05: "过一下又会切回overview").
        return {"tab": str(wants.get("tab") or ""), **({"hash": str(wants["hash"])} if wants.get("hash") else {}),
                **({"report": place} if place else {}), "at": float(wants.get("at") or 0)}

    @route("POST", "/api/report/seen")
    def report_seen(_request: Any) -> Any:
        """The report looked at on the page: its summaries read (and gone from beside the avatar)."""
        return {"read": app.notifications.read_report_summaries()}

    @route("GET", "/api/report/issues")
    def report_issues(_request: Any) -> Any:
        """THE REPORT'S ISSUES, the latest first - and when the next one is made."""
        upcoming = app.approvals.next_time()
        issues = app.reports.issues()
        # (ITS NOTIFICATION'S SWITCH, THE MONITOR'S "YOUR REPORT", WENT WITH THE MONITOR - the user, 2026-11-23: the
        # per-sender switches "之前可以不要", the report three times a day kept: `notify` is None.)
        return {"issues": issues, "times": app.approvals.times(),
                "next": upcoming.isoformat() if upcoming else "",
                "last": issues[0]["at"] if issues else "",
                "making": bool(app.reports.making),
                "notify": None}

    @route("POST", "/api/report/make")
    def report_make(_request: Any) -> Any:
        """AN ISSUE NOW, asked for - made in the background and kept with the rest; nothing told.
        The page follows `making` in /api/report/issues."""
        return {"making": True, "began": app.reports.make_in_background("asked for")}

    @route("GET", "/api/report/event")
    def report_event(request: Any) -> Any:
        """A thread - the event's, or one thing's in it (`item`, its own): the user's words and the
        agent's answers."""
        return _society(lambda: app.events.thread(str(request.require("id")),
                                                  str(request.get("item") or "")))

    def _report_held(request: Any) -> Any:
        """The event as the issue the user answers from holds it - nothing made again on the way."""
        event = str(request.require("id"))
        issue = str(request.get("issue") or "")
        shown = None
        if issue:
            try:
                shown = app.reports.issue(issue)
            except ValueError:
                shown = None
        shown = shown or app.reports.latest_issue() or {}
        tabs = shown.get("tabs") or {}
        return event, next((one for tab in tabs.values() for one in tab if one["id"] == event), None)

    @route("POST", "/api/report/event/answer")
    def report_event_answer(request: Any) -> Any:
        """A QUICK ANSWER ON A THING IN AN EVENT, as a message in its thread (the user, 2026-11-12:
        "每个answer之后都应该是用chat形式的回复"): Approve, Not right, Already done - or the answer the
        agent asked for - said there; done; and what was done answered there."""
        from ..agent.approvals import done_said
        event, held = _report_held(request)
        ref = str(request.require("ref"))
        how = str(request.get("how") or "yes")
        if how not in ("yes", "no", "already", "text", "do", "ok"):
            raise ValueError("how: yes, no, already, text, do or ok")
        if how == "ok":
            # SEEN - THE USER'S OK on a thing done by the agent: not shown again (2026-11-13).
            from ..agent.reports import seen
            if not ref.startswith("did:") or not seen(app.db, ref.partition(":")[2]):
                raise ApiError("only a thing done by the agent is said OK to")
            return {"id": event, "done": True}
        item = next((one for one in (held or {}).get("items") or [] if one.get("ref") == ref), {})
        # A THING OF THE USER'S (the user, 2026-11-13: "这个也要有快速回复（比如i already did this)"): done by
        # them - marked done, said in the thread; or handed to the agent, which answers there.
        key = str(item.get("key") or "")              # its own thread (the user, 2026-11-13)
        if item.get("kind") == "mine":
            from ..common.interface_words import shown
            ident = ref.partition(":")[2]
            if how == "already":
                return _society(lambda: app.events.answer(
                    event, shown("I already did this", app.config),
                    # (It marked the to-do done - the list went, the user, 2026-11-28: said in the thread alone.)
                    lambda: {"done": True}, done_said(item, "already", app.config), item=key))
            if how == "do":
                return _society(lambda: app.events.reply(
                    event, shown("Please do this for me.", app.config),
                    (held or {}).get("items") or [], about=str(item.get("title") or ""), item=key))
            # "Prepare your part now" went with the old daily agenda (the user, 2026-11-23: "好的").
            raise ValueError("a thing of yours is answered: already or do")
        text = str(request.get("text") or "").strip()
        words = {"yes": str(item.get("yes") or "Approve"), "no": str(item.get("no") or "Not right"),
                 "already": str(item.get("yes") or "I have done it") if item.get("user_acts")
                 else "Already done"}.get(how, text)
        return _society(lambda: app.events.answer(
            event, words,
            lambda: app.approvals.decide(ref, how in ("yes", "text"), text if how == "text" else "",
                                         already=how == "already"),
            done_said(item, how, app.config), source=ref.partition(":")[0],
            run_id=str(item.get("run") or ""), item=key))

    @route("POST", "/api/report/ok_all")
    def report_ok_all(request: Any) -> Any:
        """OK FOR ALL OF THEM (the user, 2026-11-13: "要有ok for all 的选项"): each thing done by the agent given -
        seen, not shown again. How many."""
        from ..agent.reports import seen
        keys = [str(one) for one in request.get("keys") or [] if str(one).startswith("did:")][:500]
        return {"seen": sum(1 for key in keys if seen(app.db, key.partition(":")[2]))}

    @route("POST", "/api/report/event/reply")
    def report_event_reply(request: Any) -> Any:
        """THE USER'S WORDS ON AN EVENT: the agent answers and acts, with the event's whole context."""
        event, held = _report_held(request)
        # UNDER A THING ITS WORK MADE: to that work, with all it has (the user, 2026-11-12: "满工具的chat基于
        # work的context进行回答") - the plan's thing's run, a draft, a run's command; else the chat agent.
        ref = str(request.get("ref") or "")
        source = ref.partition(":")[0]
        key = str(request.get("item") or "")
        items = (held or {}).get("items") or []
        item = next((one for one in items if (key and one.get("key") == key)
                     or (not key and ref and one.get("ref") == ref)), {})
        key = key or str(item.get("key") or "")
        text = str(request.get("text") or "")
        if request.get("chat"):
            # THIS ITEM ONLY, A CHAT (the user, 2026-11-22): the agent answers in the thing's own thread, and acts
            # on that thing as the user's words there say (report_item_answer).
            return _society(lambda: app.events.reply(event, text, items, about=str(item.get("title") or ""),
                                                     item=key, ref=ref))
        if ref and source in ("society", "work") and item.get("kind") == "approve":
            return _society(lambda: app.events.reply_to_work(
                event, text, source, str(item.get("run") or ""),
                lambda: app.approvals.decide(ref, False, text), item=key))
        return _society(lambda: app.events.reply(event, text, items,
                                                 about=str(request.get("about") or item.get("title") or ""),
                                                 item=key))

    @route("POST", "/api/approvals/check")
    def approvals_check(_request: Any) -> Any:
        """What is done already, looked for now - and let go of, with why."""
        return {"let_go": app.approvals.check_done(force=True)}

    @route("POST", "/api/approvals/decide")
    def approvals_decide(request: Any) -> Any:
        """One answered: `yes` - only a plain yes approves; `text` - an answer the agent asked for; `same_as` - a work's
        question the user says is the same as that one, answered ("Same as the answered one - close", 2026-11-24)."""
        yes = request.get("yes")
        return app.approvals.decide(str(request.require("key")),
                                    yes is True or str(yes).lower() in ("true", "1", "yes"),
                                    str(request.get("text") or ""),
                                    already=request.get("already") is True,
                                    same_as=str(request.get("same_as") or ""))

    @route("POST", "/api/approvals/all")
    def approvals_all(request: Any) -> Any:
        """Approve all: each a plain yes approves - of `keys`, as the user saw them."""
        keys = request.get("keys")
        return {"done": app.approvals.approve_all([str(one) for one in keys]
                                                  if isinstance(keys, list) else None)}

    @route("POST", "/api/approvals/times")
    def approvals_times(request: Any) -> Any:
        return {"times": app.approvals.set_times(str(request.get("times") or ""))}

    # -- the inbox, as an email program shows it (the user, 2026-11-12) ------------------------
    @route("GET", "/api/society/threads")
    def society_threads(_request: Any) -> Any:
        """Each thread - what was sent and what came back - and what has become of it."""
        return {"threads": app.society.threads()}

    @route("GET", "/api/society/thread")
    def society_thread(request: Any) -> Any:
        """One thread, read by the user when `read` - or, for a new message, only whom to
        (`peer`, no `id`)."""
        key = str(request.get("id") or "")
        if key:
            said = _society(lambda: app.society.thread(key, read=bool(request.get("read"))))
        else:
            from ..society import identity as society_ids
            peer = society_ids.normal_id(str(request.require("peer")))
            if not peer:
                raise ApiError("that is not an account id: pa-XXXX-XXXX", 400)
            said = {"id": "", "kind": "message", "peer_id": peer, "subject": "", "status": "",
                    "messages": []}
        peer = said["peer_id"]
        said.update(contact=app.society.contact(peer) or {"peer_id": peer})
        return said

    @route("GET", "/api/society/connections")
    def society_connections(request: Any) -> Any:
        """People in the user's Connections, to say who an agent is."""
        found = app.connections.search(str(request.get("q") or ""), most=12)
        return {"people": [{"id": one["id"], "name": one.get("name") or "",
                            "relationship": one.get("relationship") or "",
                            "org": one.get("org") or ""} for one in found]}

    # (No box opened for the browser extension's host any more, /api/open_box: its Delegate work is gone -
    # the user, 2026-11-23: "extension里这部分也要删除".)

    @route("POST", "/api/society/refresh")
    def society_refresh(_request: Any) -> Any:
        return _society(app.society.refresh)

    @route("GET", "/api/society/people")
    def society_people(request: Any) -> Any:
        return _society(lambda: app.society.people(str(request.get("q") or "")))

    @route("GET", "/api/society/suggest")
    def society_suggest(request: Any) -> Any:
        return _society(lambda: app.society.suggest(str(request.get("q") or "")))

    @route("GET", "/api/society/messages")
    def society_messages(request: Any) -> Any:
        return {"messages": app.society.messages(str(request.get("which") or "")),
                "contacts": app.society.contacts()}

    @route("POST", "/api/society/collect")
    def society_collect(_request: Any) -> Any:
        return _society(app.society.collect)

    @route("POST", "/api/society/read")
    def society_read(request: Any) -> Any:
        app.society.mark_read(str(request.require("id")))
        return {"ok": True}

    @route("POST", "/api/society/drafts/save")
    def society_draft_save(request: Any) -> Any:
        """THE AGENT'S DRAFT, EDITED BY THE USER - the agent's still, sent by it (the user, 2026-11-15: "draft给人审核
        之后，人edit好也是由agent发送的"). No new one by the user's hand ("只有agent发")."""
        if not str(request.get("id") or ""):
            from ..society.service import AGENT_ONLY
            raise ApiError(AGENT_ONLY, 403)
        return {"draft": _society(lambda: app.society.review_draft(
            str(request.require("id")), str(request.get("subject") or ""), str(request.get("text") or "")))}

    @route("POST", "/api/society/drafts/remove")
    def society_draft_remove(request: Any) -> Any:
        app.society.remove_draft(str(request.require("id")))
        return {"ok": True}

    @route("POST", "/api/society/send")
    def society_send(request: Any) -> Any:
        """THE USER'S SEND - the one door a message leaves by: the draft, as
        the user saw it (its content hash), sent to its account - or kept on the
        website as a draft ("status": "site_draft", "said") when the key may not send it."""
        return {"sent": _society(lambda: app.society.send_draft(
            str(request.require("id")), str(request.require("hash"))))}

    # -- the user's own profile, from the account; the posts (the site's API, 2026-11-12) ---------
    @route("POST", "/api/society/profile/pull")
    def society_profile_pull(_request: Any) -> Any:
        """The user's own profile brought from their Agents Society account now - as it is also
        after the key is given and at every refresh."""
        return {"pulled": _society(app.society.pull_profile)}

    @route("GET", "/api/society/posts")
    def society_posts(_request: Any) -> Any:
        return _society(app.society.posts)

    @route("POST", "/api/society/posts/add")
    def society_post_add(request: Any) -> Any:
        """THE USER'S CLICK - a post, public at once."""
        return {"post": _society(lambda: app.society.add_post(
            str(request.require("title")), str(request.get("text") or "")))}

    @route("POST", "/api/society/posts/delete")
    def society_post_delete(request: Any) -> Any:
        return _society(lambda: app.society.delete_post(str(request.require("id"))))

    # -- THE ACCOUNT'S GROUPS (society/site_groups.py; the user, 2026-11-13) --------------------
    @route("GET", "/api/society/site_groups")
    def society_site_groups(request: Any) -> Any:
        """The groups, each with its unread; the invitations; what
        the key permits. `fresh=1`: read from the website first."""
        if request.get("fresh"):
            _society(app.society.site_groups.read)
        return _society(app.society.site_groups.shown)

    @route("GET", "/api/society/site_group")
    def society_site_group(request: Any) -> Any:
        return _society(lambda: app.society.site_groups.thread(
            str(request.require("id")), read=bool(request.get("read"))))

    @route("POST", "/api/society/site_group/send")
    def society_site_group_send(_request: Any) -> Any:
        """NOTHING WRITTEN BY THE USER IN A GROUP (the user, 2026-11-15: "只有agent发"): the agent writes there."""
        from ..society.service import AGENT_ONLY
        raise ApiError(AGENT_ONLY, 403)

    @route("POST", "/api/society/site_group/create")
    def society_site_group_create(request: Any) -> Any:
        return _society(lambda: app.society.site_groups.create(
            str(request.require("name")), str(request.get("description") or ""),
            bool(request.get("public")), by="user"))

    @route("POST", "/api/society/site_group/invite")
    def society_site_group_invite(request: Any) -> Any:
        return _society(lambda: app.society.site_groups.invite(
            str(request.require("group")), str(request.require("account")), by="user"))

    @route("POST", "/api/society/site_group/invitation")
    def society_site_group_invitation(request: Any) -> Any:
        """The user accepts (join) or declines an invitation."""
        return _society(lambda: app.society.site_groups.answer_invitation(
            str(request.require("group")), bool(request.get("join")), by="user"))

    # -- THE ACCOUNT'S CALENDAR (society/site_calendar.py; the user, 2026-11-14) -----------------------
    @route("GET", "/api/society/calendar")
    def society_calendar(request: Any) -> Any:
        """The events ahead, the invitations waiting, what the key permits.
        `fresh=1`: read from the website first."""
        if request.get("fresh"):
            _society(app.society.site_calendar.read)
        return _society(app.society.site_calendar.shown)

    @route("POST", "/api/society/calendar/respond")
    def society_calendar_respond(request: Any) -> Any:
        """THE USER'S OWN ANSWER to an invitation: accepted, tentative or declined."""
        return _society(lambda: app.society.site_calendar.respond(
            str(request.require("id")), str(request.require("response")),
            str(request.get("scope") or ""), by="user"))

    @route("POST", "/api/society/calendar/do")
    def society_calendar_do(request: Any) -> Any:
        """The user's own doing on their calendar: create, edit, invite, uninvite, cancel."""
        fields = {key: request.get(key) for key in (
            "id", "title", "description", "location", "start", "end", "all_day", "timezone",
            "attendees", "account", "recurrence", "scope") if request.get(key) is not None}
        op = str(request.require("op"))
        if op == "respond":
            raise ApiError("an answer goes to /api/society/calendar/respond", 400)
        return _society(lambda: app.society.site_calendar.do(op, fields, by="user"))

    @route("GET", "/api/updates")
    def updates(_request: Any) -> Any:
        """Which version this is, the latest release, and what is being done."""
        return app.updater.status()

    @route("POST", "/api/updates/check")
    def updates_check(_request: Any) -> Any:
        """Looked for at once (on the updater's own thread)."""
        return app.updater.check_now()

    @route("POST", "/api/updates/seen")
    def updates_seen(_request: Any) -> Any:
        """The window of what is new in this version was closed."""
        return app.updater.seen()

    @route("POST", "/api/updates/restart")
    def updates_restart(_request: Any) -> Any:
        """The user's "Restart now": the version made ready, used at once."""
        try:
            return app.updater.restart_now()
        except RuntimeError as exc:
            raise ApiError(str(exc), 409)

    @route("POST", "/api/updates/install")
    def updates_install(request: Any) -> Any:
        """The user's "Install this version" - one of those listed, newer or to go back to."""
        version = str(request.get("version") or "")
        listed = {one.get("tag") for one in app.updater.status().get("versions") or []}
        if version and version not in listed:
            raise ApiError("that version is not one of those listed", 404)
        return app.updater.install_now(version)

    @route("GET", "/api/permissions")
    def system_permissions(_request: Any) -> Any:
        """What the operating system must allow, beside each switch that
        needs it - on every platform (platform_layer/permissions.py)."""
        from ..platform_layer import permissions
        return permissions.status(app.config)

    @route("POST", "/api/permissions/open")
    def system_permission_open(request: Any) -> Any:
        """The place in the system's settings where one is switched on,
        opened on the user's click; then how it stands."""
        from ..platform_layer import permissions
        key = str(request.require("key"))
        if key not in permissions.catalog():
            raise ApiError("no such permission here", 404)
        return {"opened": permissions.open_place(key), **permissions.status(app.config)}

    # -- ACCOUNTS THE AGENT MAY SIGN IN WITH (common/accounts.py; the user, 2026-11-21) - added, changed and taken off
    # by the user only: from their own page, which alone holds the key every request here needs.
    def _accounts() -> Any:
        accounts = getattr(app, "accounts", None)
        if accounts is None:
            raise ApiError("no accounts here", 404)
        return accounts

    def _account_said(one: Dict[str, Any]) -> Dict[str, Any]:
        from ..common.accounts import Accounts
        return dict(one, said=Accounts.said_of(one))

    @route("GET", "/api/accounts")
    def accounts_list(_request: Any) -> Any:
        """The accounts kept, without their secrets; what kinds there are; whether a browser can be driven here."""
        from ..common.accounts import ACTIONS, KINDS
        browser = getattr(app, "site_browser", None)
        return {"accounts": [_account_said(one) for one in _accounts().list()],
                "kinds": {k: {"words": v["words"], "secrets": list(v["secrets"]), "needs": list(v["needs"])}
                          for k, v in KINDS.items()},
                "actions": list(ACTIONS), "browser": browser.available() if browser else "no browser here",
                # THE APP'S OWN GOOGLE CLIENT (common/google_client.py): a Chrome Web Store account by signing in alone.
                "google_client": bool(_google_client()[0])}

    @route("POST", "/api/accounts")
    def accounts_add(request: Any) -> Any:
        """An account kept by the user, for the site they named - said back plainly."""
        from ..common.accounts import AccountError
        try:
            one = _accounts().add(kind=str(request.get("kind") or ""), name=str(request.get("name") or ""),
                                  site=str(request.get("site") or ""), username=str(request.get("username") or ""),
                                  secrets=dict(request.get("secrets") or {}), actions=list(request.get("actions") or []),
                                  extra=dict(request.get("extra") or {}), by="user")
        except AccountError as refused:
            raise ApiError(str(refused))
        return {"account": one, "said": one["said"]}

    @route("POST", "/api/accounts/actions")
    def accounts_actions(request: Any) -> Any:
        from ..common.accounts import AccountError
        try:
            one = _accounts().set_actions(str(request.require("id")), list(request.get("actions") or []), by="user")
        except AccountError as refused:
            raise ApiError(str(refused))
        return {"account": one, "said": one["said"]}

    @route("POST", "/api/accounts/extra")
    def accounts_extra(request: Any) -> Any:
        """ONE OF A KEPT ACCOUNT'S IDS CHANGED IN SETTINGS (the user, 2026-11-29: "已存的账号允许修改发布者 ID，不用删了重加") -
        behind the key or the sign-in cookie, as its other settings are."""
        from ..common.accounts import AccountError
        try:
            one = _accounts().set_extra(str(request.require("id")), str(request.require("key")),
                                        str(request.get("value") or ""), by="user")
        except AccountError as refused:
            raise ApiError(str(refused))
        return {"account": one, "said": one["said"]}

    @route("POST", "/api/accounts/delete")
    def accounts_delete(request: Any) -> Any:
        from ..common.accounts import AccountError
        try:
            gone = _accounts().delete(str(request.require("id")), by="user")
        except AccountError as refused:
            raise ApiError(str(refused))
        browser = getattr(app, "site_browser", None)
        if browser is not None:
            browser.close(str(request.require("id")))
        return {"deleted": gone}

    def _google_client(client_id: str = "", client_secret: str = "") -> tuple:
        from ..common.account_web import cws_client
        return cws_client(client_id, client_secret)

    def _cws_account(request: Any, name: str, actions: List[str]) -> Dict[str, Any]:
        """A CHROME WEB STORE ACCOUNT, THE USER SIGNING IN TO GOOGLE (its consent page in their own browser) - under
        their own OAuth client when they give one, else the app's own (the user, 2026-11-29: "不是就登陆我的google 账号就好了
        吗"); the refresh token into the keychain, the account kept by the user."""
        from ..common.account_web import cws_authorize
        client_id, client_secret = _google_client(str(request.get("client_id") or ""),
                                                  str(request.get("client_secret") or ""))
        if not client_id:
            raise ApiError("give the OAuth client's id and secret (Google Cloud > Credentials)")
        extra = dict(request.get("extra") or {})
        # ITS PUBLISHER'S OWN ID, ASKED FIRST (the user, 2026-11-29: "不再默认填 me") - before Google's page is opened.
        from ..common.accounts import AccountError, CWS_PUBLISHER_HELP
        publisher = str(request.get("publisher_id") or extra.get("publisher_id") or "").strip()
        if not publisher or publisher.lower() == "me":
            raise AccountError(f"give {CWS_PUBLISHER_HELP}")
        token = cws_authorize(client_id, client_secret)
        return _accounts().add(kind="chrome_web_store", name=name, site="https://chromewebstore.googleapis.com",
                               username=str(request.get("username") or ""),
                               secrets={"client_id": client_id, "client_secret": client_secret, "refresh_token": token},
                               actions=actions,
                               extra={"item_id": str(request.get("item_id") or extra.get("item_id") or "").strip(),
                                      "publisher_id": publisher},
                               by="user")

    @route("POST", "/api/accounts/chrome_web_store")
    def accounts_cws(request: Any) -> Any:
        """A Chrome Web Store account in one click: Google's own consent page opened for the user's OAuth client,
        their "allow" turned into a refresh token kept in the keychain - then the account kept (common/account_web.py
        cws_authorize). Waits for them (up to five minutes)."""
        from ..common.accounts import AccountError
        try:
            one = _cws_account(request, str(request.get("name") or "Chrome Web Store"),
                               list(request.get("actions") or ["submit"]))
        except AccountError as refused:
            raise ApiError(str(refused))
        return {"account": one, "said": one["said"]}

    # -- WHAT WAITS FOR THE USER'S CLICK (common/action_requests.py; the user, 2026-11-22: "每次有网站登录请求，购买请求等，全部
    # 都需要我按钮点击（在sidebar里，agent是不能操作sidebar的按钮的)"): listed for the side panel's Approvals tab, and approved or
    # declined by its two buttons ALONE - these routes, behind the key or the sign-in cookie no agent can read, are the
    # only callers of `answer_by_click`; no tool of any agent reaches them, and words in a chat or on a page never count.
    def _action_requests() -> Any:
        store = getattr(app, "action_requests", None)
        if store is None:
            raise ApiError("nothing waits for a click here", 404)
        return store

    def _action_shown(one: Dict[str, Any]) -> Dict[str, Any]:
        """One request as the side panel shows it - not its fingerprint."""
        shown = {key: one.get(key, "") for key in (
            "id", "kind", "what", "why", "does", "site", "account", "project", "project_title", "run", "status",
            "note", "created_at", "answered_at", "expires_at", "used_at")}
        if one.get("kind") == "account":
            # What the card's form is for - nothing secret is ever in it.
            asks = one.get("asks") if isinstance(one.get("asks"), dict) else {}
            shown["asks"] = dict(asks, google_client=bool(_google_client()[0]))
        elif one.get("kind") != "command":
            # ITS OVERVIEW, ITS ITEMS, WHAT IT SENDS WHOLE AND ITS APPENDIX (the user, 2026-12-01: "我好像看不到他的body是什么
            # ... 我又看不到release note了" - every other kind's card came without them since cards moved into a task's
            # panel): the card as its asker made it (common/action_requests.py).
            asks = one.get("asks") if isinstance(one.get("asks"), dict) else {}
            # (+ where it goes, and whether it is the id kept with the account - common/account_web.py `_target`)
            shown["asks"] = {key: asks.get(key) for key in ("overview", "items", "shows", "files", "sent", "package",
                                                            "page", "changes", "target", "target_kept",
                                                            # a command the chat runs (agent/chat_commands.py)
                                                            "shell", "cwd", "judged",
                                                            # a work's, outside its sandbox (`request_outside`)
                                                            "tried", "acts") if asks.get(key)}
            # Each draft said the same as what is sent or not, as the rule is now - a check or evidence: no mark.
            if asks.get("files") and asks.get("shows"):
                from ..common.action_requests import appendix_matches
                try:
                    shown["asks"]["appendix_matches"] = appendix_matches(asks["files"], asks["shows"], asks.get("drafts"))
                except Exception:
                    log.debug("a card's appendix could not be compared", exc_info=True)
        if one.get("kind") == "command":
            # THE COMMANDS WHOLE, AS THEY WILL RUN (common/local_commands.py) - and whether they may be always allowed.
            asks = one.get("asks") if isinstance(one.get("asks"), dict) else {}
            shown["asks"] = {key: asks.get(key) for key in ("shown", "folder", "deletes", "result", "by_rule", "pushes")}
        return shown

    @route("GET", "/api/action-requests")
    def action_requests_list(_request: Any) -> Any:
        """What waits for the user's click - the oldest first - and those answered lately."""
        store = _action_requests()
        pending = [_action_shown(one) for one in store.pending()]
        # AND EACH WORK PAUSED FOR THE USER'S ANSWER, UNDER "WAITING FOR YOU" (agent/approvals.py waiting_works; the user,
        # 2026-11-24: "在等我回答的工作要放到approval panel里（变成waiting for you)") - one per request, answered by
        # /api/approvals/decide as its cards are; the tab's count is both.
        waiting: List[Dict[str, Any]] = []
        listing = getattr(getattr(app, "approvals", None), "waiting_works", None)
        if callable(listing):
            try:
                waiting = listing()
            except Exception:
                log.warning("the works waiting for the user's answer could not be listed", exc_info=True)
        # A TASK ASKED IN THE CHAT ASKS IN ITS OWN PROGRESS PANEL ALONE (the user, 2026-11-29: "问题按来源放 ... 可以的"):
        # its questions not listed for the Work drawer's "Questions for you".
        task_of = getattr(getattr(app, "chat_work", None), "task_of_run", None)
        if callable(task_of):
            waiting = [one for one in waiting
                       if not any(task_of(run) for run in [one.get("run"), *(one.get("runs") or [])] if run)]
            # A WORK'S CLICKS IN ITS PROGRESS ALONE (the user, 2026-11-30: "这个是work的session, 全部放在work progress里
            # 就行"): each card of a chat task's run named by its task - drawn in that task's panel, with its buttons,
            # left out of Approvals.
            for one in pending:
                task = task_of(one.get("run")) if one.get("run") else ""
                if task:
                    one["task"] = task
                    # ITS TASK BY ITS NAME, opened from its card (the user, 2026-12-01: "For只显示任务名 ... 这个可以的")
                    try:
                        row = app.db.query_one("SELECT label, title FROM chat_works WHERE id = ?", (task,)) or {}
                        one["task_label"] = str(row["label"] or row["title"] or "") if row else ""
                    except Exception:
                        one["task_label"] = ""
        # THE APPROVALS NOT YET USED - each its card's, no time - to be taken back (the user, 2026-11-30); a work's own
        # in its progress alone, as its cards are.
        approved = [_action_shown(one) for one in store.approved_unused()]
        if callable(task_of):
            approved = [one for one in approved if not (one.get("run") and task_of(one["run"]))]
        held = app.screen_held() if callable(getattr(app, "screen_held", None)) else ""
        return {"pending": pending, "count": len([one for one in pending if not one.get("task")]) + len(waiting),
                "waiting": waiting, "approved": approved, "screen_held": held,
                "recent": [_action_shown(one) for one in store.recent()]}

    def _action_answered(request: Any, approve: bool, ident: str = "") -> Any:
        from ..common.action_requests import ActionRequestError
        ident = ident or str((getattr(request, "params", None) or {}).get("id") or "")
        if not ident:
            raise ApiError("which request?", 404)
        # NOT WHILE THE AGENT HAS THE SCREEN (agent/screen_control.py keeps it off the side panel; this holds besides):
        # the user's own hand takes the screen back first - and then their press counts.
        control = getattr(app, "screen_control", None)
        # BUT THE ONE ITS QUESTION'S PANEL IS ABOUT (agent/screen_control.py screen_ask about; the user, 2026-11-29): asked
        # there, the agent waiting - its hands off the screen till the user answers.
        asking = getattr(control, "asking", None) if control is not None else None
        about = (asking or {}).get("about") if isinstance(asking, dict) else None
        if control is not None and getattr(control, "on", False) is True and not (
                isinstance(about, dict) and about.get("request") == ident):
            raise ApiError("your agent has the screen now - take it back (move the mouse or press a key), then press "
                           "again", 409)
        if approve:
            store = _action_requests()
            row = store.get(ident) or {}
            held = app.screen_held() if callable(getattr(app, "screen_held", None)) else ""
            if row.get("kind") == "screen" and held and held != ident:
                # (the user, 2026-11-30: "我点下批准的时候，所有屏幕按钮就不能再用，直到批准screen control被取消或者批准被
                # cancle之类")
                raise ApiError("one screen step at a time - the one you approved goes first; this card waits", 409)
        try:
            done = _action_requests().answer_by_click(ident, approve, "" if approve else str(request.get("words") or ""))
        except ActionRequestError as refused:
            raise ApiError(str(refused), 409)
        # ALWAYS ALLOW THESE COMMANDS (common/local_commands.py; the user, 2026-11-29: "允许用户把这个命令添加进permanent
        # allow"): the user's press alone - each exact command in its folder; never one that deletes.
        if approve and done.get("kind") == "command" and request.get("always"):
            from ..common.local_commands import add_rule
            asks = done.get("asks") or {}
            for argv in asks.get("commands") or []:
                add_rule(app.config, argv, str(asks.get("folder") or ""), why=str(done.get("what") or ""))
        # A CHAT COMMAND ALWAYS ALLOWED HERE (agent/chat_commands.py; the user, 2026-12-12): ticked on its card - this exact
        # command, in its shell and its folder, runs without a card from now on.
        if approve and done.get("kind") == "run" and request.get("always"):
            from ..agent.chat_commands import add_rule as add_chat_rule
            asks = done.get("asks") or {}
            add_chat_rule(app.config, str(asks.get("shows") or ""), str(asks.get("shell") or ""),
                          str(asks.get("cwd") or ""), why=str(done.get("why") or ""))
        hook = getattr(app, "action_request_answered", None)
        if callable(hook):
            try:
                hook(done)
            except Exception:
                log.warning("the work that asked could not be told of the user's click", exc_info=True)
        return {"request": _action_shown(done)}

    @route("POST", "/api/action-requests/<id>/approve")
    def action_request_approve(request: Any) -> Any:
        """THE USER'S APPROVE, PRESSED IN THE SIDE PANEL: good once, for exactly that action - no time (2026-11-30)."""
        return _action_answered(request, True)

    @route("POST", "/api/action-requests/<id>/take-back")
    def action_request_take_back(request: Any) -> Any:
        """AN APPROVAL NOT YET USED, TAKEN BACK BY THE USER'S PRESS (Approvals' "Approved, not used yet")."""
        ident = str((getattr(request, "params", None) or {}).get("id") or "")
        done = _action_requests().take_back(ident)
        if done is None:
            raise ApiError("it is not an approval waiting to be used", 409)
        if callable(getattr(app, "screen_held", None)):
            app.screen_held()                            # a screen approval taken back: the other cards free
        events = getattr(app, "side_events", None)
        if events is not None:
            events.tell("actions")
        return {"request": _action_shown(done)}

    @route("POST", "/api/action-requests/<id>/decline")
    def action_request_decline(request: Any) -> Any:
        """THE USER'S DECLINE, PRESSED IN THE SIDE PANEL."""
        return _action_answered(request, False)

    @route("GET", "/api/command-rules")
    def command_rules_list(_request: Any) -> Any:
        """THE COMMANDS THE USER ALWAYS ALLOWS (common/local_commands.py) - each exact command and its folder."""
        from ..agent import chat_commands
        from ..common.local_commands import rules, shown
        return {"rules": [{"n": n, "command": shown(one["argv"]), "folder": one.get("folder", ""),
                           "why": one.get("why", ""), "added_at": one.get("added_at", "")}
                          for n, one in enumerate(rules(app.config))],
                # the chat's, ticked on their cards: run without a card
                "chat": [{"n": n, "command": one["command"], "shell": one.get("shell", ""),
                          "folder": one.get("folder", ""), "why": one.get("why", ""),
                          "added_at": one.get("added_at", "")}
                         for n, one in enumerate(chat_commands.rules(app.config))]}

    @route("POST", "/api/command-rules/remove")
    def command_rules_remove(request: Any) -> Any:
        """One taken away - asked by its click again from now on."""
        from ..agent import chat_commands
        from ..common.local_commands import remove_rule
        try:
            n = int(request.require("n"))
        except (TypeError, ValueError):
            raise ApiError("which one?", 400)
        chat = bool(request.get("chat"))
        if not (chat_commands.remove_rule if chat else remove_rule)(app.config, n):
            raise ApiError("no such rule", 404)
        return {"removed": True}

    @route("POST", "/api/action-requests/<id>/account")
    def action_request_account(request: Any) -> Any:
        """AN ACCOUNT ASKED FOR, ADDED BY THE USER IN ITS CARD (the user, 2026-11-29: "模型应该直接有一个request (在approval里）
        告诉我是什么账号，什么网站 让我approve login"): typed there - its password or key - and kept as the user's own
        (common/accounts.py add, by="user") for the site the card names, and only that: the request's, never one in
        what is sent. A Chrome Web Store account: Google's own page, the user signing in and allowing. Said back
        plainly; the work that asked is told. Behind the key or the sign-in cookie, as Approve is - no agent's tool
        reaches it."""
        from ..common.accounts import AccountError
        from ..common.action_requests import ActionRequestError, PENDING
        ident = str((getattr(request, "params", None) or {}).get("id") or "")
        store = _action_requests()
        asked = store.get(ident) if ident else None
        if asked is None or asked.get("kind") != "account":
            raise ApiError("no such request for an account", 404)
        if asked.get("status") != PENDING:
            raise ApiError(f"it is no longer waiting ({asked.get('status')})", 409)
        control = getattr(app, "screen_control", None)
        if control is not None and getattr(control, "on", False) is True:
            raise ApiError("your agent has the screen now - take it back (move the mouse or press a key), then press "
                           "again", 409)
        asks = asked.get("asks") or {}
        kind, actions = str(asks.get("account_kind") or "password"), list(asks.get("actions") or ["login"])
        hints = dict(asks.get("hints") or {})
        name = " ".join(str(request.get("name") or asks.get("name") or "").split())
        secrets = dict(request.get("secrets") or {})
        extra = {key: str(value).strip() for key, value in dict(request.get("extra") or {}).items()
                 if key in ("item_id", "publisher_id", "addon_id", "header") and str(value or "").strip()}
        try:
            if kind == "chrome_web_store":
                one = _cws_account({"client_id": request.get("client_id"), "client_secret": request.get("client_secret"),
                                    "extra": dict(hints, **extra)}, name, actions)
            else:
                if kind == "firefox_addons" and hints.get("addon_id"):
                    extra.setdefault("addon_id", hints["addon_id"])
                if kind == "password":
                    extra["login_url"] = hints.get("login_url") or asked["site"]
                one = _accounts().add(kind=kind, name=name, site=asked["site"],
                                      username=str(request.get("username") or hints.get("username") or ""),
                                      secrets=secrets, actions=actions, extra=extra, by="user")
        except AccountError as refused:
            raise ApiError(str(refused))
        try:
            done = store.account_added(asked["id"], one)
        except ActionRequestError as refused:
            raise ApiError(f"the account was kept, but the request: {refused}", 409)
        hook = getattr(app, "action_request_answered", None)
        if callable(hook):
            try:
                hook(dict(done, said=one["said"]))
            except Exception:
                log.warning("the work that asked could not be told the account was added", exc_info=True)
        return {"request": _action_shown(done), "account": _account_said(one), "said": one["said"]}

    # NO LOCAL INDEX ANY MORE, nor its routes (the user, 2026-11-22: "remove it").

    # NO LEARNING PANEL, nor its routes (the user, 2026-11-23: "现在不需要有个explicit的学习面板了。没有需要用户设置的地方"):
    # /api/learning (GET, POST), /api/learning/unit and /api/learning/examples were read by that panel alone. Learning
    # runs by itself every 12 hours (learning/service.py); what it spends is its class in /api/usage/classes.

    @route("GET", "/api/permissions/macos")
    def macos_permissions(_request: Any) -> Any:
        """What macOS allows the agent, of what its switches need - looked
        at, never asked (platform_layer/macos_permissions.py)."""
        from ..platform_layer import macos_permissions
        return macos_permissions.status(app.config)

    @route("POST", "/api/permissions/macos/open")
    def macos_permission_open(request: Any) -> Any:
        """The user's click: ask macOS where it lets a program ask, and open
        the pane of System Settings where it is switched on."""
        from ..platform_layer import macos_permissions
        key = request.require("key")
        if key not in macos_permissions.PANES:
            raise ApiError("there is no such permission")
        opened = macos_permissions.open_pane(str(key))
        return {"opened": opened, **macos_permissions.status(app.config)}

    @route("POST", "/api/permissions/macos/start_again")
    def macos_start_again(_request: Any) -> Any:
        """The user's click: quit and open again, so Screen Recording
        switched on meanwhile applies (platform_layer/updater.py)."""
        updater = getattr(app, "updater", None)
        if updater is None or not updater.start_again():
            raise ApiError("the agent cannot open itself again here - quit it and open it again")
        return {"starting_again": True}

    @route("GET", "/api/settings/defaults")
    def settings_defaults(_request: Any) -> Any:
        """Section 12.1: what this user has chosen, and what the program ships."""
        return {
            "builtin": app.config.builtin_defaults(),
            **app.config.describe_defaults(),
        }

    @route("POST", "/api/settings/reset")
    def settings_reset(request: Any) -> Any:
        """Undo a choice: forget the user default and restore the built-in."""
        key = request.get("key")
        if key:
            return {"reset": {key: app.config.reset(str(key))},
                    "values": app.config.all()}
        app.config.reset_all()
        return {"reset": "all", "values": app.config.all()}

    @route("GET", "/api/settings/schema")
    def settings_schema(_request: Any) -> Any:
        return {"schema": app.config.schema()}

    @route("POST", "/api/settings")
    def update_settings(request: Any) -> Any:
        values = request.body.get("values") if "values" in request.body else request.body
        if not isinstance(values, dict) or not values:
            raise ApiError("no settings supplied")
        effort = values.get("primary_reasoning_effort", "default")
        if effort != "default":
            # Checked against the model this edit leaves selected - which may
            # be changing in the same edit - and before anything is written,
            # so a refused effort does not leave half an edit saved.
            provider_id = str(values.get("primary_provider",
                                         app.config.get("primary_provider")))
            model_id = str(values.get("primary_model", app.config.get("primary_model")))
            if "/" in model_id:
                provider_id, model_id = model_id.split("/", 1)
            codex = app.models.provider(provider_id)
            if provider_id != "codex" or codex is None:
                raise ApiError("A reasoning effort can only be chosen when the "
                               "primary provider is Codex")
            if effort not in codex.reasoning_options(model_id)["efforts"]:
                raise ApiError(f"The selected Codex model does not take the "
                               f"reasoning effort {effort!r}")
        if values.get("start_at_login") is True and _start_held_by():
            # Before anything is written: the entry is another copy's.
            from ..platform_layer.autostart import HELD_BY_ANOTHER
            from ..version import APP_NAME
            raise ApiError(HELD_BY_ANOTHER.format(app=APP_NAME, holder=_start_held_by()),
                           status=409)
        applied = app.config.update(values)
        # A model belongs to a provider. Changing one without the other leaves
        # the agent asking a provider for a model it has never heard of, which
        # surfaces as a bare 404 rather than as the setting it really is.
        corrected = app.models.reconcile_primary()
        if corrected:
            applied.update({key: corrected[key] for key in ("primary_provider", "primary_model")
                            if key in corrected})
        # And an effort belongs to a model. One the newly chosen model does
        # not take - or any, when the new provider takes none - goes back to
        # the default, and says so, rather than failing every call later.
        if "primary_model" in values or "primary_provider" in values:
            current = str(app.config.get("primary_reasoning_effort") or "default")
            reasoning = _primary_reasoning()
            if current != "default" and (reasoning is None
                                         or current not in reasoning["efforts"]):
                app.config.set("primary_reasoning_effort", "default")
                corrected = dict(corrected or {})
                corrected["primary_reasoning_effort"] = "default"
                applied["primary_reasoning_effort"] = "default"
        app.models.invalidate()
        # Starting at sign-in: the system's entry made so at once.
        if "start_at_login" in values and getattr(app, "autostart", None) is not None:
            try:
                app.autostart.follow(bool(app.config.get("start_at_login")))
            except Exception as exc:
                raise ApiError(f"starting at sign-in could not be set: {exc}") from exc
        # Another avatar, or another name: the desktop one, its window's icon
        # and the tray's, changed at once.
        if "character" in values or "agent_name" in values:
            app.bus.publish("character.changed",
                            {"name": str(app.config.get("character", ""))})
        # (Explorer's "Delegate work", made again in a new face or language, is gone - 2026-11-23.)
        # THE SIDE PANEL IN THE NEW LANGUAGE TOO (the user, 2026-11-19: "你现在这个中英文切换的setting好像没做呀"): its
        # own window, drawn again - the Play world's words with it.
        if "display_language" in values and getattr(app, "side_events", None) is not None:
            app.side_events.tell("language", language=str(app.config.get("display_language", "") or ""))
        # THE WORLD PUT INTO IT, ONE AFTER ANOTHER (the user, 2026-11-19: "设置了切换为中文，会开始逐个翻译，直到所有都变成中文"):
        # at once, in the background; what was put in another language before is kept, a change back needs nothing asked.
        world = getattr(app, "play_world", None)
        changed = "display_language" in values or "play_language" in values     # Play's own too (its panel's button)
        if changed and world is not None and hasattr(world, "translate_all"):
            import threading as _threading
            side = getattr(app, "side_events", None)
            if "play_language" in values and side is not None:
                side.tell("world")                       # shown at once in what it has of that language
            _threading.Thread(target=world.translate_all, name="play-world-language", daemon=True,
                              kwargs={"on_round": (lambda: side.tell("world")) if side is not None else None}).start()
        return {"applied": applied, "values": app.config.all(),
                "corrected": corrected}

    # ---------------------------------------------------------------- models
    @route("GET", "/api/models")
    def models(_request: Any) -> Any:
        return app.models.describe()

    @route("POST", "/api/models/claude/recheck")
    def recheck_claude(request: Any) -> Any:
        """CHECK AGAIN, AS A RESTART WOULD (the user, 2026-10-29): what is
        kept of a Claude client let go, looked for again, its sign-in asked
        again - and its aliases asked which model each means, now."""
        provider = app.models.provider(str(request.get("provider") or "claude_code"))
        if provider is None or not hasattr(provider, "forget"):
            raise ApiError("not a Claude client", 404)
        provider.forget()
        said = provider.models_by_alias(force=True)
        app.models.invalidate()
        return {"provider": provider.provider_id, **said,
                "auth_status": provider.get_auth_status().to_dict(),
                "models": [model.to_dict() for model in provider.list_models()]}

    @route("POST", "/api/models/claude/sign_in")
    def sign_in_claude(request: Any) -> Any:
        """A PLACE TO SIGN IN (the user, 2026-11-21: "你那个mac, claude cli 没有登录，你要给一个登录的位置"): the Claude
        client's own `auth login` run in a terminal window the user sees (platform_layer/terminal.py) - it opens its
        browser page and asks its own questions; "Check again" reads the result."""
        from pathlib import Path

        from ..platform_layer.terminal import open_in_terminal
        provider = app.models.provider(str(request.get("provider") or "claude_code"))
        if provider is None or not hasattr(provider, "executable"):
            raise ApiError("not a Claude client", 404)
        path = provider.executable()
        if not path:
            raise ApiError("Claude Code is not installed on this computer: https://claude.com/claude-code", 400)
        opened = open_in_terminal([path, "auth", "login"], "Sign in to Claude Code",
                                  Path(app.data_dir) / "sign_in",
                                  said_after="Done? Go back to Personal Agent WaterMelon and press Check again.")
        return {"opened": opened}

    @route("GET", "/api/models/attention")
    def models_attention(_request: Any) -> Any:
        """WHETHER A MODEL WANTS THE USER (2026-11-21): none that can answer - the stand-in "offline" first on the
        list - or the Claude client on it not signed in; for the side panel's line at its top."""
        try:
            chain = app.models.chain() if hasattr(app.models, "chain") else []
        except Exception:
            chain = []
        providers = [str(getattr(one, "provider_id", "") or "") for one in chain or []]
        first = providers[0] if providers else "offline"
        claude = app.models.provider("claude_code")
        signed_in = None
        if claude is not None and "claude_code" in providers[:1]:
            try:
                signed_in = claude.get_auth_status().to_dict().get("state") == "authenticated"
            except Exception:
                signed_in = None
        # NO SUBSCRIPTION, APART FROM NOT SIGNED IN (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开"):
        # the first model's last refusal for its plan, till it answers again - never a usage limit (that is the token
        # bar's, /api/usage/budget).
        plan = None
        try:
            trouble = app.models.plan_trouble() if hasattr(app.models, "plan_trouble") else None
            if trouble:
                named = getattr(app.models.provider(trouble["provider"]), "display_name", "") or trouble["provider"]
                plan = {"provider": trouble["provider"], "name": str(named), "reason": trouble["reason"][:300]}
        except Exception:
            plan = None
        # GOOGLE ANTIGRAVITY FIRST AND NOT SIGNED IN (the user, 2026-11-23): said the same way, with its own sign-in.
        antigravity = None
        if first == "antigravity":
            agy = app.models.provider("antigravity")
            try:
                state = agy.get_auth_status().to_dict().get("state") if agy is not None else None
                antigravity = {"installed": bool(agy.executable()), "signed_in": state == "authenticated",
                               "desktop_app": bool(agy.desktop_app().get("found"))}
            except Exception:
                antigravity = None
        # ANY OTHER CODING CLIENT FIRST - KIMI CODE, QWEN CODE, CODEX (the user, 2026-11-23): installed? signed in? its
        # desktop app, and whether it shares the sign-in - for the side panel's model line (notes.js).
        client = None
        if first in ("kimi_code", "qwen_code", "codex"):
            one = app.models.provider(first)
            try:
                state = one.get_auth_status().to_dict().get("state") if one is not None else None
                desk = one.desktop_app() if hasattr(one, "desktop_app") else {}
                client = {"provider": first, "name": str(getattr(one, "display_name", first)),
                          "installed": bool(one.executable()), "signed_in": state == "authenticated",
                          "desktop_app": bool(desk.get("found")), "shares_sign_in": bool(desk.get("shares_sign_in"))}
            except Exception:
                client = None
        return {"offline": first in ("", "offline"), "first": first,
                "claude_installed": bool(claude is not None and getattr(claude, "executable", lambda: None)()),
                "claude_signed_in": signed_in, "plan": plan, "antigravity": antigravity, "client": client}

    @route("POST", "/api/models/client/refresh")
    def refresh_client(request: Any) -> Any:
        """A CODING CLIENT'S OR AN API'S MODELS AND PLAN, ASKED NOW (the user, 2026-11-23: "token plan extraction"): Kimi
        Code, Qwen Code, Codex - their models and whether they are signed in - and, for each with a plan reader, its
        windows (Codex's app-server) or its balance (DeepSeek's, Moonshot's). Only when asked."""
        provider_id = str(request.require("provider"))
        provider = app.models.provider(provider_id)
        if provider is None:
            raise ApiError(f"unknown provider {provider_id}", 404)
        models = []
        if hasattr(provider, "refresh_models"):
            try:
                models = provider.refresh_models()
            except (OSError, RuntimeError) as exc:
                app.models.invalidate()
                raise ApiError(str(exc), 502) from exc
        plan: Dict[str, Any] = {"read": False}
        if hasattr(provider, "read_plan"):
            try:
                plan = provider.read_plan()
            except Exception as exc:              # its plan unread: its models stand
                plan = {"read": False, "how": str(exc)[:200]}
        app.models.invalidate()
        return {"provider": provider_id, "models": [model.to_dict() for model in models or provider.list_models()],
                "plan": {"read": bool(plan.get("read")), "credits": str(plan.get("credits") or ""),
                         "how": str(plan.get("how") or "")},
                "auth_status": provider.get_auth_status().to_dict()}

    @route("POST", "/api/models/antigravity/refresh")
    def refresh_antigravity(_request: Any) -> Any:
        """GOOGLE ANTIGRAVITY'S MODELS AND PLAN, ASKED NOW (the user, 2026-11-23): `agy models` - which says whether it
        is signed in too - and `agy -p /usage` for its plan's windows. Only when asked: Settings reads what was kept."""
        provider = app.models.provider("antigravity")
        if provider is None:
            raise ApiError("Google Antigravity is not a provider in this build", 404)
        try:
            models = provider.refresh_models()
        except (OSError, RuntimeError) as exc:
            app.models.invalidate()
            raise ApiError(str(exc), 502) from exc
        try:
            plan = provider.read_plan()
        except Exception as exc:                  # its plan unread: its models stand
            plan = {"read": False, "why": str(exc)[:200]}
        app.models.invalidate()
        return {"provider": "antigravity", "models": [model.to_dict() for model in models],
                "plan": {"read": bool(plan.get("read")), "credits": str(plan.get("credits") or "")},
                "auth_status": provider.get_auth_status().to_dict()}

    @route("POST", "/api/models/antigravity/allow")
    def allow_antigravity_tools(_request: Any) -> Any:
        """THE AGENT'S TOOLS ALLOWED IN ANTIGRAVITY, AT THE USER'S CLICK (the user, 2026-11-24: "是的，加个按钮"): `mcp(pa/*)`
        added to permissions.allow of agy's own settings.json - reached only from Settings' button, never called by
        anything else. A file that cannot be read as settings is left untouched and the user told to add it by hand."""
        provider = app.models.provider("antigravity")
        if provider is None or not hasattr(provider, "allow_agent_tools"):
            raise ApiError("Google Antigravity is not a provider in this build", 404)
        try:
            said = provider.allow_agent_tools()
        except OSError as exc:
            raise ApiError(f"Could not write your Antigravity settings: {exc}", 500) from exc
        if not said.get("ok"):
            raise ApiError(str(said.get("error") or "Could not add the rule"), 409)
        app.models.invalidate()
        return {"provider": "antigravity", "allow": said}

    @route("POST", "/api/models/codex/refresh")
    def refresh_codex_models(_request: Any) -> Any:
        """Ask the installed Codex for its model list, now.

        The one place a Codex process is started for its catalog: Settings
        reads only the client's cache. Nothing chosen is changed - the list
        of what can be chosen is.
        """
        provider = app.models.provider("codex")
        if provider is None:
            raise ApiError("Codex is not a provider in this build", 404)
        try:
            models = provider.refresh_models()
        except (OSError, RuntimeError) as exc:
            # What Settings shows is asked again either way (`forget`).
            app.models.invalidate()
            raise ApiError(str(exc), 502) from exc
        app.models.invalidate()
        return {"provider": "codex", "models": [model.to_dict() for model in models]}

    @route("GET", "/api/modules")
    def modules_list(request: Any) -> Any:
        """Each module that runs by itself: on or off, what it does, what
        turning it off means - and what it spent in the last `days` days."""
        from ..common.modules import described, shares
        hours = max(1, min(24 * 30, request.int_param("hours", 72)))
        return dict(described(app.config, shares(app.db, hours)), hours=hours)

    @route("GET", "/api/pending")
    def pending_list(_request: Any) -> Any:
        """What is waiting for a time, and what was lately resolved or
        dropped - and what the rules that run at once lately did."""
        return {"open": app.pending.open(), "recent": app.pending.recent(20),
                "triggers": app.triggers.history[:20]}

    @route("POST", "/api/pending")
    def pending_change(request: Any) -> Any:
        """The user's say on one: drop it, reword it - or add one."""
        action = str(request.require("action"))
        if action == "add":
            app.pending.add(str(request.require("title")), str(request.get("detail") or ""),
                            by="user")
        elif action == "drop":
            if not app.pending.close(str(request.require("id")), "dropped",
                                     str(request.get("why") or "taken off by the user")):
                raise ApiError("no such open one", 404)
        elif action == "edit":
            if not app.pending.edit(str(request.require("id")), str(request.get("title") or ""),
                                    request.get("detail")):
                raise ApiError("no such one", 404)
        else:
            raise ApiError("action is add, drop or edit", 400)
        return {"open": app.pending.open(), "recent": app.pending.recent(20)}

    @route("GET", "/api/ocr")
    def ocr_status(_request: Any) -> Any:
        """Which of the five languages the words in a picture are read in
        here, on this computer - and which can be added."""
        from ..platform_layer.ocr import current
        return current().status()

    @route("POST", "/api/ocr/add")
    def ocr_add(request: Any) -> Any:
        """Add languages to this computer's OCR - asked by the user, with the
        button: on Windows, after the administrator's yes Windows asks for."""
        from ..platform_layer.ocr import LANGUAGES, current
        known = {code for code, _name in LANGUAGES}
        codes = [str(one) for one in request.get("codes") or [] if str(one) in known]
        if not codes:
            raise ApiError("no language to add", 400)
        ocr = current()
        return {**ocr.add(codes), **ocr.status()}

    @route("POST", "/api/models/sees_images")
    def models_sees_images(request: Any) -> Any:
        """Whether a model is given pictures, as the user says - over what
        its name suggests (models/vision.py)."""
        provider = str(request.require("provider"))
        model = str(request.require("model"))
        said = dict(app.config.get("model_sees_images", {}) or {})
        said[f"{provider}/{model}"] = bool(request.require("sees"))
        app.config.set("model_sees_images", said, internal=True)
        return app.models.describe()

    @route("POST", "/api/models/chain")
    def models_chain(request: Any) -> Any:
        """THE MODELS, IN ORDER, as the user arranged them: [{provider, model}]
        - each call goes to the first that works."""
        chain = request.get("chain")
        # EMPTY IS ALLOWED: the user may remove every model, and then nothing
        # that needs one runs until one is added.
        if not isinstance(chain, list):
            raise ApiError("the list of models is missing", 400)
        try:
            app.models.set_chain(chain)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        return app.models.describe()

    @route("POST", "/api/models/check")
    def check_model(request: Any) -> Any:
        role = request.get("role", "primary")
        return app.models.check_availability(role, force=True).to_dict()

    @route("POST", "/api/models/authenticate")
    def authenticate_model(request: Any) -> Any:
        provider_id = request.require("provider")
        provider = app.models.provider(provider_id)
        if provider is None:
            raise ApiError(f"unknown provider {provider_id}", 404)
        method = request.get("method", AuthMethod.API_KEY.value)
        config = {"method": method}
        if method == AuthMethod.API_KEY.value:
            config["api_key"] = request.require("api_key")
        config["model"] = request.get("model")
        if request.get("base_url") is not None:
            # A service at an address of the user's (an OpenAI-compatible API).
            config["base_url"] = str(request.get("base_url"))
        result = provider.authenticate(config)
        app.models.invalidate()
        # Authenticating with a provider is a way of choosing one, so the model
        # has to follow it here too (section 82, as amended).
        corrected = app.models.reconcile_primary()
        # The response deliberately carries state only, never credentials.
        return {"provider": provider_id, "auth_status": result.to_dict(),
                "corrected": corrected}

    # -- browser based account sign-in (sections 75.1, 75.2) ----------------
    def _login_provider(request: Any):
        provider = app.models.provider(request.require("provider"))
        if provider is None:
            raise ApiError("unknown provider", 404)
        if not hasattr(provider, "start_account_login"):
            raise ApiError("this provider has no account sign-in", 400)
        return provider

    @route("POST", "/api/models/login/start")
    def start_account_login(request: Any) -> Any:
        provider = _login_provider(request)
        result = provider.start_account_login(
            open_browser=bool(request.get("open_browser", True)))
        return {"provider": provider.provider_id, "login": result}

    @route("POST", "/api/models/login/complete")
    def complete_account_login(request: Any) -> Any:
        provider = _login_provider(request)
        result = provider.submit_account_login_code(request.require("code"))
        app.models.invalidate()
        return {"provider": provider.provider_id, "login": result,
                "auth_status": provider.get_auth_status().to_dict()}

    @route("POST", "/api/models/login/cancel")
    def cancel_account_login(request: Any) -> Any:
        provider = _login_provider(request)
        return {"provider": provider.provider_id, "login": provider.cancel_account_login()}

    @route("GET", "/api/models/login/tools")
    def account_login_tools(request: Any) -> Any:
        provider = app.models.provider(request.get("provider", "anthropic"))
        if provider is None or not hasattr(provider, "account_login_tools"):
            return {"tools": []}
        return {"provider": provider.provider_id, "tools": provider.account_login_tools()}

    @route("GET", "/api/models/login/status")
    def account_login_status(request: Any) -> Any:
        provider = app.models.provider(request.get("provider", "anthropic"))
        if provider is None or not hasattr(provider, "account_login_status"):
            return {"login": {"state": "idle", "detail": "", "authorization_url": None,
                              "awaiting_code": False, "finished": True}}
        return {"provider": provider.provider_id, "login": provider.account_login_status()}

    @route("POST", "/api/models/logout")
    def logout_model(request: Any) -> Any:
        provider = app.models.provider(request.require("provider"))
        if provider is None:
            raise ApiError("unknown provider", 404)
        result = provider.logout()
        app.models.invalidate()
        return {"auth_status": result.to_dict()}

    # -------------------------------------------------------------- overview
    @route("GET", "/api/overview")
    def overview(request: Any) -> Any:
        return app.overview.summary(hours=request.int_param("hours", 24))

    @route("GET", "/api/overview/history")
    def overview_history(request: Any) -> Any:
        return {"days": app.overview.history(days=request.int_param("days", 7))}

    @route("GET", "/api/overview/hourly")
    def overview_hourly(request: Any) -> Any:
        return app.overview.hourly(hours=request.int_param("hours", 24))

    @route("GET", "/api/overview/pages")
    def overview_pages(request: Any) -> Any:
        return app.overview.pages(hours=request.int_param("hours", 24),
                                  limit=request.int_param("limit", 40))

    @route("GET", "/api/overview/files")
    def overview_files(request: Any) -> Any:
        return app.overview.files(hours=request.int_param("hours", 24),
                                  limit=request.int_param("limit", 40))

    @route("GET", "/api/overview/assistants")
    def overview_assistants(request: Any) -> Any:
        return app.overview.assistants(hours=request.int_param("hours", 24))

    @route("GET", "/api/overview/file-activity")
    def overview_file_activity(request: Any) -> Any:
        """Section 19, as amended: what was read, and what was written."""
        return app.overview.file_activity(
            hours=request.int_param("hours", 24),
            limit=request.int_param("limit", 60),
        )

    @route("GET", "/api/overview/application")
    def overview_application(request: Any) -> Any:
        return app.overview.application_detail(
            str(request.require("name")), limit=request.int_param("limit", 100),
            # Section 9, as amended: one site inside an application is a
            # narrower version of the same question.
            site=request.get("site") or None,
            # The same window the rest of the tab is showing, so that
            # selecting an application does not quietly answer about a
            # different stretch of time from the list it was selected in.
            hours=request.int_param("hours", 24),
        )

    @route("GET", "/api/overview/page")
    def overview_page(request: Any) -> Any:
        """Section 9, as amended: a page can be asked about in its own right."""
        return app.overview.page_detail(str(request.require("url")))

    @route("GET", "/api/agent/progress")
    def agent_progress(request: Any) -> Any:
        """Section 15.1: what the agent is doing while someone waits on it.

        Restricted to the asking origin so that a person waiting on their own
        question is not shown a background heartbeat that happened to start
        while they waited.
        """
        observability = getattr(app, "observability", None)
        if observability is None or not hasattr(observability, "active_progress"):
            return {"active": False, "steps": []}
        progress = observability.active_progress(kind=request.get("origin", "user"))
        if not progress:
            return {"active": False, "steps": []}
        return {"active": True, "task_id": progress.get("task_id"),
                "origin": progress.get("kind"), "summary": progress.get("summary"),
                "started_at": progress.get("started_at"),
                "steps": progress.get("steps", []), "text": progress.get("text", "")}

    # ------------------------------------------------------------- states
    @route("GET", "/api/debugger/connections")
    def connections_debugger(request: Any) -> Any:
        """THE CONNECTION DEBUGGER: every change to the contacts, newest
        first - who made it, when, what it changed - and, for the agent's,
        the start of what its model was asked and answered (the whole is
        kept in a file: /api/debugger/connections/call)."""
        store = app.connections
        most = max(1, min(1000, request.int_param("most", 200)))
        changes = store.changes(most, str(request.get("person") or ""))
        shown = 1500
        for one in changes:
            call = one.get("call")
            if call:
                one["call"] = {key: call.get(key) for key in (
                    "id", "at", "source", "span", "prompt_chars", "answer_chars", "archive")}
                one["call"]["prompt_start"] = str(call.get("prompt_head") or "")[:shown]
                one["call"]["answer_start"] = str(call.get("answer_head") or "")[:shown]
        return {"changes": changes, "shown_chars": shown}

    @route("GET", "/api/debugger/connections/call")
    def connections_debugger_call(request: Any) -> Any:
        """One model call that changed the contacts, whole."""
        said = app.connections.call_whole(str(request.require("id")))
        if said is None:
            raise ApiError("no such call", 404)
        return said

    @route("GET", "/api/debugger/memory")
    def memory_debugger(request: Any) -> Any:
        """WHAT HOLDS THE PROGRAM'S MEMORY (the user, 2026-11-20: "主进程 900MB ... 继续分析"): the process's own figures;
        the live objects by type, how many and their own size; the largest collections and whose attribute holds them;
        with the program started under PA_TRACEMALLOC=1, the lines that allocated the most. Types, counts, sizes and
        names only - never what any of it holds. The Debugger's alone."""
        import gc
        import os
        import threading
        import tracemalloc
        from collections import Counter

        out: Dict[str, Any] = {}
        try:
            import psutil
            info = psutil.Process().memory_full_info()
            out["process_mb"] = {k: round(v / 2 ** 20) for k, v in info._asdict().items()
                                 if k in ("rss", "private", "uss", "peak_wset", "vms")}
        except Exception as exc:
            out["process_mb"] = {"error": str(exc)}
        counts, sizes = Counter(), Counter()
        big, big_ids = [], set()
        for one in gc.get_objects():
            kind = type(one)
            name = f"{kind.__module__}.{kind.__qualname__}"
            counts[name] += 1
            try:
                sizes[name] += sys.getsizeof(one)
            except Exception:
                pass
            # A dict or a list of strings and numbers only is not tracked by gc: found through what holds it.
            for part in [one, *(gc.get_referents(one) if kind is not type(sys) else [])]:
                if type(part) in (dict, list, set) and len(part) >= 20000 and id(part) not in big_ids:
                    big_ids.add(id(part))
                    big.append(part)
        out["types"] = [{"type": name, "count": counts[name], "own_mb": round(size / 2 ** 20, 1)}
                        for name, size in sizes.most_common(40)]
        held = []
        for one in sorted(big, key=len, reverse=True)[:12]:
            owners = []
            for ref in gc.get_referrers(one):
                if isinstance(ref, dict):                 # an object's __dict__, a module's globals: the attribute's name
                    names = [k for k, v in ref.items() if v is one and isinstance(k, str)][:2]
                    holder = next((o for o in gc.get_referrers(ref) if getattr(o, "__dict__", None) is ref), None)
                    where = (f"{type(holder).__module__}.{type(holder).__qualname__}" if holder is not None
                             else ref.get("__name__", "a dict") if isinstance(ref.get("__name__"), str) else "a dict")
                    owners += [f"{where}.{n}" for n in names] or [where]
                elif not isinstance(ref, (list, type(sys._getframe()))):
                    owners.append(f"{type(ref).__module__}.{type(ref).__qualname__}")
            held.append({"type": type(one).__name__, "length": len(one), "held_by": owners[:4]})
        out["largest_collections"] = held
        # THE SETS AND LISTS, BY WHO HOLDS THEM - A SAMPLE (2026-11-20: grouped for every one, the look took over 25
        # minutes inside the application and held its threads; now twenty of each kind, chosen evenly, each its holder
        # found by gc.get_referrers - a few seconds each - and named by class and attribute only, never a plain
        # dict's key, which may be the user's).
        # ONLY WHEN ASKED (?holders=1): even sampled, inside a busy application it ran past fifteen minutes and held its
        # threads (2026-11-20) - not done by default.
        import random
        name = lambda x: f"{type(x).__module__}.{type(x).__qualname__}"   # noqa: E731

        def holder_of(child: Any) -> str:
            for ref in gc.get_referrers(child):
                if ref is child or isinstance(ref, (type(sys._getframe()),)):
                    continue
                if isinstance(ref, dict):
                    up = next((o for o in gc.get_referrers(ref) if getattr(o, "__dict__", None) is ref), None)
                    if up is not None:
                        keys = [k for k, v in ref.items() if v is child and isinstance(k, str)][:1]
                        return f"{name(up)}.{keys[0] if keys else '?'}"
                    if isinstance(ref.get("__name__"), str):
                        return f"module {ref['__name__']}"
                    outer = next((o for o in gc.get_referrers(ref) if isinstance(o, dict) and o is not ref), None)
                    if outer is not None:
                        top = next((o for o in gc.get_referrers(outer) if getattr(o, "__dict__", None) is outer), None)
                        if top is not None:
                            keys = [k for k, v in outer.items() if v is ref and isinstance(k, str)][:1]
                            return f"a dict in {name(top)}.{keys[0] if keys else '?'}"
                    return "a dict"
                if isinstance(ref, list) and len(ref) > 1000:
                    return f"a list of {len(ref)}"
                return name(ref)
            return "nothing found"
        sampled: Dict[str, List[float]] = {}
        for kind in ((set, list) if str(request.get("holders") or "") == "1" else ()):
            ones = [o for o in gc.get_objects() if type(o) is kind and len(o) >= 50]
            total = sum(sys.getsizeof(o) for o in ones)
            for one in random.Random(7).sample(ones, min(20, len(ones))):
                key = f"{kind.__name__} held by {holder_of(one)}"
                entry = sampled.setdefault(key, [0, 0.0])
                entry[0] += 1
                entry[1] += total / max(1, min(20, len(ones)))          # each sampled one stands for its share
        out["held_by_holder"] = [{"what": key, "of_20_sampled": n, "about_mb": round(mb / 2 ** 20, 1)}
                                 for key, (n, mb) in sorted(sampled.items(), key=lambda kv: -kv[1][1])]
        # TEXT AND BYTES, NOT TRACKED BY gc: found through what holds them - their total by type, and the largest
        # with whose they are (sizes and names only).
        flat, flat_ids, largest = Counter(), set(), []
        for one in gc.get_objects():
            for part in gc.get_referents(one):
                if type(part) in (str, bytes, bytearray, memoryview) and id(part) not in flat_ids:
                    flat_ids.add(id(part))
                    size = sys.getsizeof(part)
                    flat[type(part).__name__] += size
                    if size >= 1_000_000:
                        largest.append((size, type(part).__name__, one))
        out["text_and_bytes_mb"] = {k: round(v / 2 ** 20, 1) for k, v in flat.items()}
        out["largest_text_and_bytes"] = []
        for size, name, holder in sorted(largest, key=lambda x: -x[0])[:12]:
            where = f"{type(holder).__module__}.{type(holder).__qualname__}"
            if isinstance(holder, dict):
                owner = next((o for o in gc.get_referrers(holder) if getattr(o, "__dict__", None) is holder), None)
                keys = [k for k, v in holder.items() if isinstance(k, str) and type(v).__name__ == name
                        and sys.getsizeof(v) == size][:1]
                if owner is not None:
                    where = f"{type(owner).__module__}.{type(owner).__qualname__}.{keys[0] if keys else '?'}"
            out["largest_text_and_bytes"].append({"type": name, "mb": round(size / 2 ** 20, 1), "held_by": where})
        out["python_blocks"] = sys.getallocatedblocks()
        out["threads"] = threading.active_count()
        if tracemalloc.is_tracing():
            snapshot = tracemalloc.take_snapshot().filter_traces(
                (tracemalloc.Filter(False, tracemalloc.__file__), tracemalloc.Filter(False, __file__)))
            top = snapshot.statistics("lineno")[:30]
            out["allocated_by_line"] = [{"where": f"{s.traceback[0].filename}:{s.traceback[0].lineno}",
                                         "mb": round(s.size / 2 ** 20, 1), "blocks": s.count} for s in top]
            # WHOSE (2026-11-20): the largest by the chain of calls that made them - the application's own frames.
            mine = "personalized_agent"
            out["allocated_by_calls"] = [
                {"mb": round(s.size / 2 ** 20, 1), "blocks": s.count,
                 "calls": [f"{os.path.basename(f.filename)}:{f.lineno}" for f in s.traceback if mine in f.filename][:6]
                 or [f"{os.path.basename(s.traceback[0].filename)}:{s.traceback[0].lineno}"]}
                for s in snapshot.filter_traces([tracemalloc.Filter(True, one.traceback[0].filename, one.traceback[0].lineno)
                                                 for one in top[:6]]).statistics("traceback")[:20]]   # the top lines' only: fast
        else:
            out["allocated_by_line"] = "start the program with PA_TRACEMALLOC=1 to see where it was allocated"
        return out

    @route("GET", "/api/debugger/states")
    def states(request: Any) -> Any:
        """Section 34.1, as amended: states are internal, and shown here only.

        A state is what the agent believes is true over a stretch of time, and
        it is half of the context behind every answer. That makes it worth
        being able to look at - and it does not make it something to put on
        the user's calendar beside the things they scheduled.

        Two reasons it moved off the calendar. Every task now writes an
        accompanying state, so the calendar was showing the same thing twice,
        once as a task and once as a span saying the task was going to happen.
        And the rest of the states are the agent's inferences about the user -
        "quiet desk since 11:53" - which is material for the Debugger, not
        entries in a diary the user keeps.

        This route lives under the Debugger, so a build made without it
        (``build.py --no-debugger``) does not answer here at all.
        """
        from datetime import datetime, timedelta, timezone

        days = max(1, min(120, request.int_param("days", 35)))
        centre = parse_iso(str(request.get("around") or "")) or datetime.now(timezone.utc)
        start, end = centre - timedelta(days=days), centre + timedelta(days=days)
        return {"states": [s.to_dict() for s in app.states.between(start, end)],
                "covering_now": [s.to_dict() for s in app.states.covering()],
                "counts": app.states.counts()}

    # --------------------------------------------------------------- library
    # A record, by its id - what the Debugger's trail opens. There is no
    # listing to browse: the page has no memory tab, and nothing searches
    # the library as a whole.
    @route("GET", "/api/library/record")
    def library_record(request: Any) -> Any:
        """One record, by its id - read from its folder when that is given."""
        record = app.library.get(str(request.require("id")),
                                 folder=str(request.get("folder") or "") or None)
        if record is None:
            raise ApiError("record not found", 404)
        return record.to_dict()

    @route("GET", "/api/library/stats")
    def library_stats(_request: Any) -> Any:
        return app.library.stats()

    # ------------------------------------------------------------- scheduler
    @route("GET", "/api/tasks")
    def list_tasks(request: Any) -> Any:
        start = parse_iso(request.get("start"))
        end = parse_iso(request.get("end"))
        # A repeating task is stored once and drawn many times, so the window
        # has to be searched from before it: a task first scheduled in March
        # that repeats daily still has an occurrence today. Section 52.3.
        tasks = app.scheduler.store.list(status=request.get("status"), start=start, end=end,
                                         limit=request.int_param("limit", 300))
        if not request.get("expand"):
            return {"tasks": [t.to_dict() for t in tasks],
                    "status": app.scheduler.status()}
        repeating = [t for t in app.scheduler.store.list(limit=500)
                     if t.recurrence and t.status in ("pending", "running")]
        known = {t.id for t in tasks}
        drawn = [t.to_dict() for t in tasks if not t.recurrence]
        for task in repeating:
            drawn.extend(_occurrences_of(task, start, end,
                                         include_first=task.id in known))
        return {"tasks": drawn, "status": app.scheduler.status()}

    def _occurrences_of(task: Any, start: Any, end: Any,
                        include_first: bool) -> List[Dict[str, Any]]:
        """Draw one repeating task as the blocks it will actually run in.

        Nothing here is stored. Each block carries the series' own fields, its
        own time, and enough identification to get back to the one row that
        owns it - so acting on a block acts on the series.
        """
        from ..scheduler.core.recurrence import occurrences
        from ..scheduler.core import series

        blocks: List[Dict[str, Any]] = []
        # Occurrences are computed from the series anchor rather than from
        # scheduled_at, so that moving one block does not drag the rest of the
        # grid after it. They agree until something is overridden.
        anchor = series.anchor_of(task)
        for index, moment in occurrences(task.recurrence, anchor, 0, None, None):
            if index < task.runs:
                continue                      # already happened
            override = series.override_for(task, index)
            if override.get("skipped"):
                continue                      # the user deleted this one
            moment = parse_iso(override.get("scheduled_at")) or moment
            if not _within_window(moment, start, end):
                continue
            block = task.to_dict()
            # When the series runs next, and what it is called, whichever
            # block this is: editing a series edits the live row, and the
            # card's form has to show it rather than the block opened.
            block["series_at"] = block["scheduled_at"]
            block["series_title"] = task.title
            block["scheduled_at"] = moment.isoformat()
            block["occurrence_index"] = index
            block["occurrence_of"] = task.id
            series.apply_override(block, override)
            if index != task.runs:
                # Every block after the next one is a drawing of a run that
                # has not been reached; only the first is the live row.
                block["id"] = f"{task.id}#{index}"
                block["status"] = "scheduled"
            elif not include_first:
                continue
            blocks.append(block)
        return blocks

    def _within_window(moment: Any, start: Any, end: Any) -> bool:
        if start is not None and moment < start:
            return False
        if end is not None and moment > end:
            return False
        return True

    def _creation_payload(request: Any) -> Dict[str, Any]:
        """Section 52.2: a task the user makes themselves also states the choice.

        Silence is the right resting state for what the agent schedules for
        itself, but a reminder the user sat down and created is usually one
        they want to be reminded by. So the form's own default follows what
        they asked for - a notification notifies - and an explicit choice in
        the request always wins.
        """
        payload = dict(request.get("payload") or {})
        if "notify" in request.body:
            payload["notify_user"] = bool(request.body["notify"])
        elif "notify_user" not in payload:
            payload["notify_user"] = (
                str(request.get("execution_type", "notification")) == "notification")
        return payload

    def _creation_recurrence(request: Any) -> Dict[str, Any]:
        from ..scheduler.core.recurrence import RecurrenceError, parse_recurrence

        try:
            return parse_recurrence(request.get("recurrence"))
        except RecurrenceError as exc:
            raise ApiError(str(exc)) from exc

    @route("POST", "/api/tasks")
    def create_task(request: Any) -> Any:
        scheduled_at = parse_iso(request.require("scheduled_at"))
        if scheduled_at is None:
            raise ApiError("scheduled_at must be an ISO-8601 timestamp")
        task = ScheduledTask(
            title=str(request.require("title")),
            description=str(request.get("description", "")),
            scheduled_at=scheduled_at,
            execution_type=_only_notifications(request.get("execution_type")),
            script_path=request.get("script_path"),
            task_payload=_creation_payload(request),
            recurrence=_creation_recurrence(request),
            timezone_name=str(request.get("timezone_name", "UTC")),
            metadata={"created_by": "calendar_ui"},
            # Section 52.7: the user put it there, and that is the whole
            # reason. Asking them to justify their own calendar entry would be
            # the system demanding an explanation from the one participant who
            # does not owe it one - so anything they wrote is kept, and
            # nothing becomes "added by user".
            created_by=BY_USER,
            reason=str(request.get("reason", "")),
        )
        created = app.scheduler.create_task(task)
        app.calendar_nature.record("add", created,
                                   said=str(request.get("reason", "") or ""))
        # Section 60, as amended: the event exists now, holding what the user
        # typed. What they left blank is filled in behind them - waiting on a
        # model call before the event appeared would make the calendar feel
        # broken, and would lose the event entirely if the model were away.
        if app.task_completer is not None:
            created = app.task_completer.request(created) or created
        return created.to_dict()

    def _only_notifications(asked: Any) -> str:
        """Only a notification can be put on the calendar."""
        kind = str(asked or "notification")
        if kind != "notification":
            raise ApiError("only notifications can be scheduled - nothing on "
                           "the calendar executes anything")
        return kind

    def _series_id(raw: Any) -> str:
        """A drawn occurrence points back at the row that owns it."""
        from ..scheduler.core.series import parse_block_id
        return parse_block_id(raw)[0]

    def _scope_of(request: Any, task_id: str, index: Any) -> str:
        """"This event" or "all events", as every calendar asks.

        Defaulting matters more than it looks. A one-off task has only one
        meaning, so asking would be noise. A repeating one defaults to *this
        occurrence*, because that is the smaller claim: a user who meant the
        series and got one run has lost a click, and one who meant one run and
        got the series has lost the series.
        """
        from ..scheduler.core.series import SCOPES, THIS_OCCURRENCE, WHOLE_SERIES
        asked = str(request.get("scope") or "").strip().lower()
        if asked in SCOPES:
            return asked
        task = app.scheduler.store.get(task_id)
        if task is None or not task.recurrence:
            return WHOLE_SERIES
        return THIS_OCCURRENCE if index is not None else WHOLE_SERIES

    @route("POST", "/api/tasks/update")
    def update_task(request: Any) -> Any:
        from ..scheduler.core.series import (OVERRIDABLE, THIS_OCCURRENCE,
                                             parse_block_id)

        task_id, index = parse_block_id(request.require("id"))
        if _scope_of(request, task_id, index) == THIS_OCCURRENCE:
            # "This event": only a time, a title or a description can differ
            # per occurrence. Anything else - what it runs, how it repeats -
            # belongs to the series, and editing one block must not quietly
            # fork the task in two.
            wanted = {k: request.body[k] for k in OVERRIDABLE if k in request.body}
            rejected = sorted(set(request.body) - set(OVERRIDABLE) - {"id", "scope"})
            if rejected:
                raise ApiError(
                    f"{', '.join(rejected)} belongs to the whole series; "
                    f"send scope=all to change it")
            updated = app.scheduler.override_occurrence(task_id, index, wanted)
            if updated is None:
                raise ApiError("task not found", 404)
            return updated.to_dict()

        fields: Dict[str, Any] = {}
        for key in ("title", "description", "status", "execution_type", "script_path",
                    "timezone_name"):
            if key in request.body:
                fields[key] = request.body[key]
        if "scheduled_at" in request.body:
            when = parse_iso(request.body["scheduled_at"])
            if when is None:
                raise ApiError("scheduled_at must be an ISO-8601 timestamp")
            fields["scheduled_at"] = when
        if "payload" in request.body:
            fields["task_payload"] = request.body["payload"]
        if "notify" in request.body:
            # Section 52.2: flipping whether a task interrupts is a change to
            # one flag, not a rewrite of the payload it lives in - the rest of
            # the payload is what the task needs in order to run.
            existing = app.scheduler.store.get(task_id)
            if existing is None:
                raise ApiError("task not found", 404)
            payload = dict(fields.get("task_payload") or existing.task_payload or {})
            payload["notify_user"] = bool(request.body["notify"])
            fields["task_payload"] = payload
        if "metadata" in request.body:
            fields["metadata"] = request.body["metadata"]
        updated = app.scheduler.update_task(task_id, **fields)
        if updated is None:
            raise ApiError("task not found", 404)
        return updated.to_dict()

    @route("GET", "/api/questions")
    def list_questions(request: Any) -> Any:
        """Section 52.4: what the agent is waiting to hear from the user."""
        pending = app.questions.pending(limit=request.int_param("limit", 50))
        return {"questions": [q.to_dict() for q in pending]}

    @route("GET", "/api/questions/history")
    def question_history(request: Any) -> Any:
        answered = app.questions.recent(limit=request.int_param("limit", 50))
        return {"questions": [q.to_dict() for q in answered]}

    @route("POST", "/api/questions/answer")
    def answer_question(request: Any) -> Any:
        question_id = str(request.require("id"))
        answer = str(request.require("answer"))
        try:
            question = app.feedback.answer(question_id, answer,
                                           str(request.get("comment", "")))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        if question is None:
            raise ApiError("question not found", 404)
        return question.to_dict()

    @route("GET", "/api/lessons")
    def lessons(_request: Any) -> Any:
        """The Lessons panel: each kind of lesson, with every record it rests
        on in full. Not experience - nothing here is grouped or retrieved."""
        # The notification lessons, then the connection lessons - the user's
        # own changes to their contacts (heartbeat/connections/store.py).
        return {"kinds": [app.calendar_nature.describe(),
                          app.connections.describe_lessons()]}

    @route("GET", "/api/lessons/cards")
    def lesson_cards(_request: Any) -> Any:
        """THE LESSON CARDS (heartbeat/experience/lesson_cards.py): each
        answered question of the user's work, newest first - its evidence,
        its versions, and how often it was used. None rests on the web."""
        from ..heartbeat.experience.lesson_cards import LessonCards
        cards = LessonCards(app.db)
        shown = []
        for card in cards.cards()[:200]:
            shown.append(dict(card, uses=len(cards.uses(card["id"])),
                              versions=len(cards.versions(card["id"]))))
        return {"cards": shown, "count": len(shown)}

    def _edit_task(request: Any, task_id: str, said: str, scope: str = "", index: Any = None) -> Dict[str, Any]:
        """The user editing an event from its card (scheduler/core/editing.py).

        Only what is sent is edited: title, message (the words the
        notification shows), at (the next run, ISO with its offset) and
        repeat (null or {} for once; {"every", "unit", "until"|"count"}).
        A repeating event is edited whole, whichever block was opened - unless
        `scope` says otherwise (the user, 2026-12-03, as Google Calendar asks):
        "this" changes occurrence `index` alone (its time, title or words -
        how it repeats is the series'), "following" ends the series before it
        and edits a new one from it on.

        The edit is a lesson: what the user wanted INSTEAD of what was there.
        It is recorded with the event as it was and as it is now, both
        whole, and why, if they said - and only when something did change.
        """
        from ..scheduler.core.editing import EditRefused

        # "event_starts" and "event_ends": when what it reminds of is (scheduler/core/event_times.py) - "at" is the
        # reminder's, and neither moves the other.
        from ..scheduler.core import event_times
        asked = {key: request.body[key] for key in ("title", "message", "at", "event_starts", "event_ends")
                 if key in request.body}
        if "repeat" in request.body:
            asked["repeat"] = request.body["repeat"]
        from ..scheduler.core.series import FOLLOWING, THIS_OCCURRENCE
        if scope == THIS_OCCURRENCE:
            if "repeat" in asked:
                raise ApiError("how it repeats belongs to the whole series - choose this and the ones after, or all")
            before = app.scheduler.store.get(task_id)
            if before is None:
                raise ApiError("task not found", 404)
            wanted: Dict[str, Any] = {}
            if str(asked.get("title") or "").strip():
                wanted["title"] = str(asked["title"]).strip()[:200]
            if str(asked.get("message") or "").strip():
                wanted["description"] = str(asked["message"]).strip()[:4000]
            if asked.get("at"):
                moment = parse_iso(str(asked["at"]))
                if moment is None:
                    raise ApiError("at must be an ISO-8601 time")
                wanted["scheduled_at"] = moment.isoformat()
            if "event_starts" in asked or "event_ends" in asked:
                from ..scheduler.core import series
                stood = series.override_for(before, int(index)).get(event_times.EVENT) \
                    or event_times.kept_of(before, series.grid_moment(before, int(index)))
                try:
                    event = event_times.edited(event_times.read(stood), asked.get("event_starts", event_times.UNSET),
                                               asked.get("event_ends", event_times.UNSET))
                except ValueError as exc:
                    raise ApiError(str(exc))
                reminds = parse_iso(str(wanted.get("scheduled_at") or "")) or series.grid_moment(before, int(index))
                if event_times.too_far(event_times.read(event), reminds):
                    raise ApiError(event_times.TOO_FAR)
                wanted[event_times.EVENT] = dict(event, own=True)
            if not wanted:
                return {**before.to_dict(), "changed": []}
            after = app.scheduler.override_occurrence(task_id, index, wanted)
            if after is None:
                raise ApiError("task not found", 404)
            changed = sorted({"scheduled_at": "at", "description": "message", event_times.EVENT: "event time"}.get(key, key)
                             for key in wanted)
            app.calendar_nature.record("edit", before, said=said, after=after)
            _told_its_thing(before, f"changed its notification on {_block_day(before, index)} only ("
                            + ", ".join(changed) + ")" + _event_now(wanted.get(event_times.EVENT)), said)
            return {**after.to_dict(), "changed": changed, "scope": THIS_OCCURRENCE}
        split_from = ""
        if scope == FOLLOWING:
            whole = app.scheduler.store.get(task_id)
            target = app.scheduler.split_series(task_id, index)
            if target is None:
                raise ApiError("task not found", 404)
            if target.id != task_id:
                split_from = _block_day(whole, index)
            task_id = target.id
        try:
            before, after, changed = app.scheduler.edit_task(task_id, **asked)
        except EditRefused as exc:
            raise ApiError(str(exc), exc.status) from exc
        if after is None:
            raise ApiError("task not found", 404)
        if changed:
            app.calendar_nature.record("edit", before, said=said, after=after)
            _told_its_thing(after, "changed its notification" + (f" from {split_from} on" if split_from else "")
                            + " (" + ", ".join(changed) + ")"
                            + (_event_now((after.metadata or {}).get(event_times.EVENT))
                               if "event time" in changed else ""), said)
            # ITS THING'S TIME FOLLOWS - not when only the later ones moved: the thing's is its next.
            if "event time" in changed and not split_from:
                try:
                    app.thing_notices.edited(after)
                except Exception:
                    log.warning("an event's time the user set could not be kept on its thing", exc_info=True)
        return {**after.to_dict(), "changed": changed, **({"scope": FOLLOWING} if scope == FOLLOWING else {})}

    @route("POST", "/api/tasks/action")
    def task_action(request: Any) -> Any:
        from ..scheduler.core.series import THIS_OCCURRENCE, parse_block_id

        task_id, index = parse_block_id(request.require("id"))
        action = str(request.require("action"))
        scope = _scope_of(request, task_id, index)

        # Deleting or cancelling one block of a series removes that run and
        # leaves the rest standing - the "this event" half of the choice every
        # calendar offers. Everything else acts on the series, because there is
        # nothing about a single future occurrence to enable or run now.
        # What the user did to it is written down, as it was before they did
        # it - after a delete there is nothing left to read - with why, if
        # they said.
        before = app.scheduler.store.get(task_id)
        said = str(request.get("why") or "").strip()
        # "THIS AND THE ONES AFTER" (the user, 2026-12-03: as Google Calendar asks) - a scope of its own beside
        # "this" and "all"; the block's index, else the run now waiting.
        from ..scheduler.core.series import FOLLOWING
        following = str(request.get("scope") or "").strip().lower() == FOLLOWING and bool(before and before.recurrence)
        at_index = index if index is not None else int(before.runs or 0) if before is not None else 0

        if action == "edit":
            if following:
                return _edit_task(request, task_id, said, scope=FOLLOWING, index=at_index)
            return _edit_task(request, task_id, said,
                              scope=(THIS_OCCURRENCE if str(request.get("scope") or "").strip().lower() == THIS_OCCURRENCE
                                     and index is not None else ""),
                              index=index)

        if following and action == "delete":
            left = app.scheduler.end_series_before(task_id, at_index)
            if before is not None:
                app.calendar_nature.record("delete", before, said=said)
                _told_its_thing(before, f"deleted its notification from {_block_day(before, at_index)} on", said)
            return {"deleted": True, "scope": FOLLOWING, "occurrence_index": at_index,
                    "task": left.to_dict() if left is not None else None}

        if scope == THIS_OCCURRENCE and action in ("delete", "cancel"):
            removed = app.scheduler.skip_occurrence(task_id, index)
            if removed is None:
                raise ApiError("task not found", 404)
            if action == "delete":
                app.calendar_nature.record("delete", before or removed,
                                           said=said)
                _told_its_thing(before or removed,
                                f"deleted its notification on {_block_day(before or removed, index)} only", said)
            return {"deleted": True, "scope": THIS_OCCURRENCE,
                    "occurrence_index": index, "task": removed.to_dict()}

        if action == "cancel":
            task = app.scheduler.cancel(
                task_id, by="you",
                reason=str(request.get("reason") or "cancelled from the calendar"))
        elif action == "disable":
            task = app.scheduler.disable(task_id)
            if task is not None:
                app.calendar_nature.record("disable", before or task, said=said)
                _told_its_thing(before or task, "paused its notification", said)
        elif action == "enable":
            task = app.scheduler.enable(task_id)
            if task is not None:
                _told_its_thing(task, "turned its notification back on", said)
        elif action == "reopen":
            # A CLOSED EVENT OPENED AGAIN BY THE USER (the user, 2026-11-23: the agent closes, never deletes).
            task = app.scheduler.reopen(task_id, by="you")
        elif action == "run_now":
            task = app.scheduler.reschedule(task_id, utcnow())
        elif action == "delete":
            deleted = app.scheduler.delete(task_id)
            if deleted and before is not None:
                app.calendar_nature.record("delete", before, said=said)
                _told_its_thing(before, "deleted its notification" + (", every time" if before.recurrence else ""),
                                said)
            return {"deleted": deleted, "scope": "all"}
        else:
            raise ApiError(f"unknown action {action}")
        if task is None:
            raise ApiError("task not found", 404)
        return task.to_dict()

    def _block_day(task: Any, index: Any) -> str:
        """The day an occurrence falls on, as the user reads it ("Mon 8 Dec")."""
        from ..scheduler.core import series
        moment = None
        if task is not None and task.recurrence and index is not None:
            moment = (parse_iso(series.override_for(task, int(index)).get("scheduled_at"))
                      or series.grid_moment(task, int(index)))
        moment = moment or (task.scheduled_at if task is not None else None)
        return moment.astimezone().strftime("%a %d %b %H:%M") if moment is not None else "its time"

    def _event_now(kept: Any) -> str:
        """An event's time as the user set it, for its thing's log."""
        from ..scheduler.core import event_times
        event = event_times.read(kept)
        if event is None:
            return ""
        until = f" to {event['ends'].astimezone():%Y-%m-%d %H:%M}" if event["ends"] and not event["ends_guess"] else ""
        return f" - the event is now {event['starts'].astimezone():%Y-%m-%d %H:%M}{until}"

    def _told_its_thing(task: Any, did: str, said: str = "") -> None:
        """WHAT THE USER DID TO A THING'S NOTIFICATION, IN THAT THING'S LOG (the user, 2026-12-03: "你停掉或删掉一条提醒时，
        在那件事的记录里写一笔 ... 用户关掉的提醒不要再加回来，除非情况变了" - "就行"): the work step reads it as it keeps
        the thing (agent/things/work_step.py, the lines "by the user"), and its md's rule says what it means. Only a
        notification the work step set for a thing has one; the user's own reminders have none."""
        thing_id = str(((task.metadata if task is not None and isinstance(task.metadata, dict) else {}) or {})
                       .get("thing") or "")
        from ..agent.things.board import BY_USER_KIND
        board = getattr(app, "things_board", None)
        if not thing_id or board is None:
            return
        words = f'The user {did}: "{str(task.title or "")[:160]}"' + (f" - why: {said[:400]}" if said else "")
        try:
            board.append(thing_id, "user's word", words, data={"kind": BY_USER_KIND, "notification": str(task.id)})
        except Exception:
            log.debug("what the user did to a notification was not written to its thing", exc_info=True)

    # THE CALENDAR THE AGENT KEEPS, IN THE SIDE PANEL'S OWN SMALL DRAWER (notes.js sideCalendarList; the user,
    # 2026-11-24: "这排按钮加一个calender 按钮，显示agent现在manage的calender (只有calender 页，不要是overview panel里那个
    # calender, 单独一个页面，快速打开关闭的那种)"): the events calendar_read gives the agent (scheduler/core/
    # agent_calendar.py event_view), by local day - today and the next 14 days, the past 7 apart as "earlier"; each with
    # what it is, why, who added it, its project if it names one, and how it was closed.
    CALENDAR_BACK_DAYS, CALENDAR_AHEAD_DAYS = 7, 14

    def _calendar_blocks(task: Any, start: Any, end: Any, now: Any) -> List[Dict[str, Any]]:
        """ONE REPEATING EVENT AS EACH OF ITS OCCURRENCES between `start` and `end` (UTC): the event's own fields,
        each at its time, with what was changed of that one alone laid over (its own time, title or words); one
        deleted alone left out. Each block's id is "<event>#<index>" - what the side
        calendar acts on, "only this one" knowing which - with `series` (the event), `index` and `series_at` (its
        next run, what "all of them" edits from).
        THOSE ALREADY TOLD STAY (the user, 2026-12-11: the weekly meeting gone from today once its reminder had come, ten
        minutes before it began): as a one-off does, "Reminded already" - `told`, with nothing to edit or delete."""
        from ..scheduler.core import series

        base = _calendar_event(task, now)
        out = [dict(_calendar_event(one, now), id=f"{task.id}#told-{one.scheduled_at.isoformat()}", told=True)
               for one in series.told_between(task, start, end)]
        for index, at_it, override in series.ahead_between(task, start, end):
            one = dict(_calendar_event(at_it, now), id=f"{task.id}#{index}", series=task.id, index=index,
                       series_title=base.get("title", ""), series_message=base.get("message", ""),
                       series_at=task.scheduled_at.isoformat(), series_starts=base.get("starts", ""),
                       series_ends=base.get("ends", ""), first=index == int(task.runs or 0))
            if override:
                one["own"] = True                     # changed, this one alone
            out.append(one)
        return out

    def _one_an_event(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """AN EVENT REMINDED OF MORE THAN ONCE IS ON ITS DAY ONCE (the user, 2026-12-11: the times of the event and of its
        reminders apart): those of one thing with one start - the one to remind next shown, the rest in its `others`. A
        closed one stands by itself."""
        groups: Dict[Any, List[Dict[str, Any]]] = {}
        for number, one in enumerate(events):
            alike = one.get("starts") and one.get("thing") and not isinstance(one.get("closed"), dict)
            groups.setdefault((one["thing"], one["starts"]) if alike else number, []).append(one)
        out = []
        for group in groups.values():
            group.sort(key=lambda one: (str(one.get("status")) not in ("pending", "running"), bool(one.get("told")),
                                        parse_iso(one["at"])))
            first = group[0]
            if len(group) > 1:
                first = dict(first, others=group[1:],
                             remind=", ".join(one["remind"] for one in sorted(group, key=lambda one: parse_iso(one["at"]))))
            out.append(first)
        return out

    def _calendar_event(task: Any, now: Any) -> Dict[str, Any]:
        from ..common.reason import NOT_RECORDED, USER_ADDED
        from ..scheduler.core import agent_calendar

        from ..scheduler.core import event_times

        out = agent_calendar.event_view(task)
        # ITS OWN TIME AND ITS REMINDER'S (scheduler/core/event_times.py; the user, 2026-12-11: "会议和提醒时间就分开就行"):
        # it stands at its event's start; `at` stays the reminder's, `remind` as it reads.
        event = event_times.event_of(task)
        stands = event["starts"] if event else task.scheduled_at
        over = (event["ends"] or event["starts"]) if event else task.scheduled_at
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        context = metadata.get("context") if isinstance(metadata.get("context"), dict) else {}
        why = str(task.reason or metadata.get("rationale") or "").strip()
        out.update({
            "status": str(task.status or ""), "at": task.scheduled_at.isoformat(),
            "stands": stands.isoformat(), "day": stands.astimezone().date().isoformat(),
            "time": stands.astimezone().strftime("%H:%M"), "past": over < now,
            "description": str((task.task_payload or {}).get("message") or task.description or "")[:2000],
            "why": "" if why == USER_ADDED or why.startswith(NOT_RECORDED[:18]) else why[:1000],
            "by": str(task.created_by or ""),
            "by_words": str(metadata.get("added_by") or metadata.get("created_by_step") or "")[:200],
            "project": str(metadata.get("project_title") or context.get("project_title")
                           or metadata.get("project") or "")[:200]})
        out.pop("what", None)
        out.pop("reminds_at", None)
        # ITS LINK, PRESSED TO GO IN (the user, 2026-12-11: "有url, 也是要显示超链接可以直接进去的那种"): the one its
        # notice was given (details.link), else the first web address in its words.
        details = metadata.get("details") if isinstance(metadata.get("details"), dict) else {}
        link = str(details.get("link") or "").strip()
        if not WEB_ADDRESS.fullmatch(link):
            found = WEB_ADDRESS.search(out["description"])
            link = found.group(0).rstrip(".,;:!?") if found else ""
        if link:
            out["link"] = link[:1000]
        if event:
            day = stands.astimezone().date()

            def reads(moment: Any) -> str:
                """Its hour; its day too when that is another than the event's."""
                here = moment.astimezone()
                return here.strftime("%H:%M" if here.date() == day else "%m-%d %H:%M")

            out.update({"thing": str(metadata.get("thing") or ""), "starts": stands.isoformat(), "ends": event["ends"].isoformat() if event["ends"] else "",
                        "ends_guess": event["ends_guess"], "ends_why": event["why"],
                        "time_to": reads(event["ends"]) if event["ends"] else "", "remind": reads(task.scheduled_at)})
            out.pop("end", None)
        # WHAT ITS EDIT STARTS FROM (the user, 2026-12-03: "侧边栏的日历也要能edit" - the Calendar tab's card gone): its whole
        # message, and how it repeats as the scheduler keeps it - every_seconds, count or until, and the runs made.
        rule = dict(task.recurrence) if isinstance(task.recurrence, dict) else {}
        if hasattr(rule.get("until"), "isoformat"):
            rule["until"] = rule["until"].isoformat()
        out.update({"message": str((task.task_payload or {}).get("message") or task.description or "")[:4000],
                    "recurrence": rule, "runs": int(task.runs or 0)})
        if isinstance(out.get("closed"), dict):
            # When it was closed, on this computer's clock (event_view gives it cut, without its zone).
            kind = "closed" if task.status == "closed" else "cancelled"
            moment = parse_iso(str(metadata.get(f"{kind}_at") or ""))
            out["closed"]["at"] = moment.astimezone().strftime("%Y-%m-%d %H:%M") if moment else ""
        return out

    @route("GET", "/api/calendar/agenda")
    def calendar_agenda(_request: Any) -> Any:
        from datetime import date as day_of, datetime, time as clock, timedelta, timezone
        from ..scheduler.core import event_times, series

        now = datetime.now(timezone.utc)
        today = now.astimezone().date()
        start = datetime.combine(today - timedelta(days=CALENDAR_BACK_DAYS), clock.min).astimezone()
        end = datetime.combine(today + timedelta(days=CALENDAR_AHEAD_DAYS), clock.max).astimezone()
        # A MONTH'S GRID ASKED FOR (the user, 2026-11-24: "这个弹出来的calender要和calender panel里一样用日历"): "from" and
        # "to" (local days, YYYY-MM-DD, the six weeks the grid shows - at most 62 days) - every day of them in "days",
        # the past ones too, nothing apart under "earlier".
        asked = None
        if _request is not None and _request.get("from") and _request.get("to"):
            try:
                first, last = day_of.fromisoformat(str(_request.get("from"))), day_of.fromisoformat(str(_request.get("to")))
            except ValueError:
                raise ApiError("from and to are days, YYYY-MM-DD")
            if last < first or (last - first).days > 62:
                raise ApiError("from .. to is at most 62 days")
            asked = (first, last)
            start = datetime.combine(first, clock.min).astimezone()
            end = datetime.combine(last, clock.max).astimezone()
        # By the events' own times: one whose reminder is outside the window is looked for too (MARGIN).
        rows = app.scheduler.store.list(start=start.astimezone(timezone.utc) - event_times.MARGIN,
                                        end=end.astimezone(timezone.utc) + event_times.MARGIN, limit=5000)
        by_day: Dict[str, List[Dict[str, Any]]] = {}
        for task in rows:
            if task.execution_type == "notification" and not (task.recurrence and task.status in series.LIVE) \
                    and start <= event_times.shown_at(task) <= end:
                one = _calendar_event(task, now)
                by_day.setdefault(one["day"], []).append(one)
        # A REPEATING EVENT, EVERY TIME IT COMES (the user, 2026-12-03: "能不能用google calender的organize方法，重复
        # 事件相当于很多都写，然后删的时候可以选是什么"): each of its occurrences in the window drawn on its own day
        # (`_calendar_blocks`), not only the next.
        for task in series.repeating(app.scheduler.store, start.astimezone(timezone.utc)):
            for one in _calendar_blocks(task, start.astimezone(timezone.utc), end.astimezone(timezone.utc), now):
                by_day.setdefault(one["day"], []).append(one)
        for day, events in by_day.items():
            by_day[day] = _one_an_event(sorted(events, key=lambda one: parse_iso(one["stands"])))
        here = today.isoformat()
        days = [{"day": day, "events": events} for day, events in sorted(by_day.items())]
        if asked:
            return {"today": here, "from": asked[0].isoformat(), "to": asked[1].isoformat(), "earlier": [],
                    "days": days, "count": sum(len(events) for events in by_day.values())}
        return {"today": here, "from": start.date().isoformat(), "to": end.date().isoformat(),
                "earlier": [one for one in days if one["day"] < here],
                "days": [{"day": here, "events": by_day.get(here, [])}] + [one for one in days if one["day"] > here],
                "count": sum(len(events) for events in by_day.values())}

    # ---------------------------------------------------------------- agent
    @route("POST", "/api/chat")
    def chat(request: Any) -> Any:
        attachments = [str(one) for one in request.get("attachments") or []]
        message = str(request.get("message") or "").strip()
        if not message and not attachments:
            raise ApiError("a message needs words or a file")
        try:
            return app.agent.handle_message(
                message, request.get("conversation_id"), attachments=attachments or None,
                mentions=[str(one) for one in request.get("mentions") or []] or None, chat=True)
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    # TWO SPEEDS (agent/two_speed.py): the quick reply now, the full agent after.
    @route("POST", "/api/chat/turn")
    def chat_turn(request: Any) -> Any:
        attachments = [str(one) for one in request.get("attachments") or []]
        mentions = [str(one) for one in request.get("mentions") or []]
        message = str(request.get("message") or "").strip()
        if not message and not attachments:
            raise ApiError("a message needs words or a file")
        # THE USER IS TALKING (app `_chat_seconds`: the delivery holds what is not urgent meanwhile - 2026-11-23).
        app.side_last_said = time.monotonic()
        # ITS PLACE AMONG THOSE SENT (agent/chat_queue.py `Places`): the screen is read for each before it is kept, and
        # one sent just after it is never kept before it.
        places = getattr(app.two_speed, "places", None) if request.get("panel") == "side" else None
        place = places.take() if places is not None else None
        try:
            return _chat_turn(request, message, attachments, mentions, place)
        finally:
            if places is not None:
                places.done(place)

    def _chat_turn(request: Any, message: str, attachments: List[str], mentions: List[str],
                   place: Any) -> Any:
        # A STOP SAID WHILE AN ANSWER COUNTS DOWN (agent/work/waiting_items.py; the user, 2026-11-24: "user喊停就停止"):
        # stopped in code first - then their turn.
        held = getattr(app, "ongoing_items", None)
        if held is not None and message:
            try:
                held.stop_on_words(str(request.get("conversation_id") or (
                    app.side_conversation() if request.get("panel") == "side" else "")), message)
            except Exception:
                log.debug("a stop said could not be looked at", exc_info=True)
        # CHAT ABOUT THIS (agent/chat_about.py; the user, 2026-11-28: no card has its own box - its "Chat about this"
        # puts it here): the card said in full beside the message, kept with it; its word on the card kept after.
        about_said, about = "", None
        if isinstance(request.get("about"), dict):
            from ..agent.chat_about import said_about as _said_about
            try:
                about_said, about = _said_about(app, request.get("about"))
            except Exception:
                log.info("the card chatted about could not be read", exc_info=True)
        try:
            side = request.get("panel") == "side"
            # THE SIDE PANEL IS THE CHAT (the user, 2026-11-16: "你现在的chat框取消，之后sidebar就是一个聊天框"): what is
            # in front of the user goes with its messages, as it went with the bubble's - the window behind it.
            front, seen = "", None
            told: Dict[str, Any] = {}
            look = getattr(app, "front_for_chat", None)
            if side and callable(look):
                try:
                    front, seen = look(told)
                except Exception:
                    log.info("what is in front of the user could not be read", exc_info=True)
            if side:
                # THE SIDE PANEL'S OWN CONVERSATION, ONE (the user, 2026-11-16: "所有agent的话，所有我的话都在一个session里"),
                # Quick or Slow as the panel says ("chat要支持quick和slow mode") - Quick only where quick replies are on.
                quick = app.two_speed.on and str(request.get("mode") or "quick") != "slow"
                conversation = request.get("conversation_id") or app.side_conversation()
                app.side_last_said = time.monotonic()        # the user is talking (the information queue)
                talk = getattr(app, "talk_style", None)
                if talk is not None:
                    talk.maybe_read()                        # how they talk, read again when it is due
                # THE SCREEN OFFERED, NOT SENT (the user, 2026-11-20: "让agent自己决定要不要看 ... 没看就不显示，就当没发"):
                # the picture kept aside for the quick reply and the full agent to look at if they choose; shown with
                # the message only once looked at (the turn tells the panel).
                shown = _side_picture(told)
                # NOT SHOWN AS IT IS SENT - ONLY ONCE THE AGENT LOOKED AT IT (the user, 2026-12-12: "截屏的图只有要用到
                # 才显示，不然不显示" - "发出时不显示截图，只在 agent 看了以后才补上"): the turn tells the page then
                # (two_speed `_looked`). Only why none went (withheld, no picture) is said with the line at once.
                side_now = getattr(app, "side_events", None)
                if shown.get("withheld") and side_now is not None:
                    try:
                        side_now.tell("sent_picture", picture=shown, key=str(request.get("stop_key") or ""))
                    except Exception:
                        log.debug("the picture sent could not be told at once", exc_info=True)
                said = app.two_speed.send(message, conversation, attachments, mentions, front=front,
                                          # about a card: the full agent, whose tools act on it (the quick voice has none)
                                          seen=None, visual=True, quick=quick and about is None,
                                          offered={"pictures": seen, "shown": shown,
                                                   # its words read behind it: no model sees it before (2026-11-25)
                                                   "check": told.get("check"),
                                                   # its window's elements, given first (2026-11-29)
                                                   "elements": told.get("elements")} if seen else None,
                                          about=about, about_said=about_said,
                                          stop_key=str(request.get("stop_key") or ""), place=place)
                if about is not None:
                    from ..agent.chat_about import after as _about_after
                    _about_after(app, about, message)
                # THE PICTURE ONLY IF LOOKED AT ALREADY (2026-12-12, above); why none went, as it is.
                return {**said, "picture": said.get("picture")
                        or ({"withheld": shown["withheld"]} if shown.get("withheld") else {})}
            if app.two_speed.on:
                return app.two_speed.send(message, request.get("conversation_id"), attachments,
                                          mentions, front=front, seen=seen)
            said = app.agent.handle_message(message, request.get("conversation_id"),
                                            attachments=attachments or None,
                                            mentions=mentions or None, chat=True)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        return {**said, "layer": "", "turn": ""}

    @route("POST", "/api/chat/reply_only")
    def chat_reply_only(request: Any) -> Any:
        """A REPLY TO ONE OF THE AGENT'S MESSAGES, AND ONLY TO IT (the user, 2026-11-20: "可以不带context的给agent回复（就
        只针对这个信息）也没有图片input什么的"): answered in a thread of its own - that message, then the reply - without
        the chat round it, a picture of the screen or a file. "message_id", "message"."""
        ident, message = str(request.get("message_id") or ""), str(request.get("message") or "").strip()
        if not message:
            raise ApiError("a reply needs words")
        note = str(request.get("note") or "")
        if note and (not ident or app.conversations.message(ident) is None):
            # A CARD THE AGENT TOLD (a notification, a heads-up, a recommendation): its message in the side panel's
            # conversation (the user, 2026-11-22: "每个conversation, 都要有一个chat bar").
            told = next((one for one in reversed(app.conversations.stretch(app.notes_conversation())
                                    + app.conversations.stretch(app.side_conversation()))
                         if one.get("role") == "assistant"
                         and (one.get("metadata") or {}).get("notification_id") == note), None)
            ident = str(told["id"]) if told else ident
        if not ident:
            raise ApiError("that message is not here", 404)
        target = app.conversations.message(ident)
        if target is None or target.get("role") != "assistant":
            raise ApiError("that message is not here", 404)
        thread = str((target.get("metadata") or {}).get("thread") or "")
        if not thread or app.conversations.ensure(thread) != thread:
            thread = app.conversations.create(title="Reply to one message")
            app.conversations.add_message(thread, "assistant", str(target.get("content") or ""),
                                          metadata={"origin": "thread_of", "of": ident})
            app.conversations.set_metadata(ident, {"thread": thread})
        quick = app.two_speed.on and str(request.get("mode") or "quick") != "slow"
        app.side_last_said = time.monotonic()                # the user is talking (app `_chat_seconds`)
        try:
            said = app.two_speed.send(message, thread, [], [], front="", seen=None, visual=True, quick=quick)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        return {**said, "thread": thread}

    @route("GET", "/api/chat/turn")
    def chat_turn_state(request: Any) -> Any:
        return app.two_speed.state(str(request.require("id")))

    @route("POST", "/api/chat/stop")
    def chat_stop(request: Any) -> Any:
        """ITS X WHILE IT THINKS (agent/two_speed.py `stop`; the user, 2026-11-29: "停止模型的思考（等于没说话）"): the
        message the page's `key` or its `turn` names, taken back - {"stopped", "why"}."""
        return app.two_speed.stop(key=str(request.get("key") or ""), turn=str(request.get("turn") or ""))

    # FILES AND PICTURES ATTACHED IN CHAT (agent/chat_files.py).
    @route("POST", "/api/chat/upload")
    def chat_upload(request: Any) -> Any:
        try:
            data = base64.b64decode(str(request.require("data")), validate=True)
            return app.chat_files.save(request.require("name"), data)
        except (ValueError, binascii.Error) as exc:
            raise ApiError(str(exc), 400)

    @route("POST", "/api/chat/file/remove")
    def chat_file_remove(request: Any) -> Any:
        """A file taken off before it was sent: what it was being read for
        stops, and it goes. One sent goes with its conversation."""
        ident = str(request.require("id"))
        if ident in app.conversations.attachments():
            raise ApiError("that file was sent", 409)
        app.chat_files.forget([ident])
        return {"removed": ident}

    @route("POST", "/api/chat/clipboard")
    def chat_clipboard(request: Any) -> Any:
        """What the user has just pasted, when the page could not read it."""
        return app.chat_files.from_clipboard(bool(request.get("with_text")))

    @route("POST", "/api/clipboard/text")
    def clipboard_text(_request: Any) -> Any:
        """The words on the clipboard, for a box's right-click Paste in the agent's own windows (context-menu.js): WebView2
        would otherwise ask the user for leave to read it."""
        from ..platform_layer import clipboard
        return {"text": clipboard.text_on_it()}

    @route("GET", "/api/chat/file")
    def chat_file(request: Any) -> Any:
        try:
            data, media = app.chat_files.file(str(request.require("id")))
        except KeyError:
            raise ApiError("no such file", 404)
        return Raw(data, media)

    @route("POST", "/api/chat/followup")
    def chat_followup(request: Any) -> Any:
        """A follow-up about one reply, asked on its own (agent_core) - or about a notification the agent told in the
        side panel (`note`): its message there."""
        ident = str(request.get("message_id") or "")
        note = str(request.get("note") or "")
        if note and (not ident or app.conversations.message(ident) is None):
            told = next((one for one in reversed(app.conversations.stretch(app.notes_conversation())
                                    + app.conversations.stretch(app.side_conversation()))
                         if one.get("role") == "assistant"
                         and (one.get("metadata") or {}).get("notification_id") == note), None)
            ident = told["id"] if told else ident
        if not ident:
            raise ApiError("missing parameter: message_id")
        try:
            return app.agent.follow_up(ident,
                                       str(request.get("about") or ""),
                                       str(request.get("question") or ""))
        except ValueError as exc:
            raise ApiError(str(exc), 404)

    @route("POST", "/api/chat/followup/delete")
    def chat_followup_delete(request: Any) -> Any:
        return {"deleted": app.conversations.delete_followup(
            str(request.require("id")))}

    @route("GET", "/api/conversations")
    def conversations(_request: Any) -> Any:
        # Every one: the chat's sidebar lists them all, newest first.
        return {"conversations": app.conversations.conversations(limit=None)}

    @route("GET", "/api/conversations/search")
    def conversations_search(request: Any) -> Any:
        """WORDS FOUND IN THE CHATS (chat-navigation.js's search; the user, 2026-12-06: "chat要有search的功能"): for each
        conversation they are in, the newest message with them, a little round where they are, and how many there are."""
        words = str(request.get("q") or "").strip()[:200]
        hits: Dict[str, Dict[str, Any]] = {}
        for one in app.conversations.search_everywhere(words) if words else []:
            known = hits.get(one["conversation_id"])
            if known is not None:
                known["count"] += 1
                continue
            text = " ".join(str(one.get("content") or "").split())
            at = max(0, text.lower().find(words.lower()))
            start = max(0, at - SIDE_SEARCH_ROUND)
            hits[one["conversation_id"]] = {
                "conversation_id": one["conversation_id"], "id": one["id"], "role": one["role"],
                "created_at": one["created_at"], "count": 1,
                "before": ("…" if start else "") + text[start:at], "found": text[at:at + len(words)],
                "after": text[at + len(words):at + len(words) + SIDE_SEARCH_ROUND * 2]}
        return {"hits": list(hits.values())}

    @route("POST", "/api/conversations")
    def create_conversation(request: Any) -> Any:
        """A new, empty conversation - in a project, when one is named."""
        project_id = request.get("project_id")
        if project_id is not None and not isinstance(project_id, str):
            raise ApiError("project_id must be text")
        try:
            conversation_id = app.conversations.create(project_id=project_id or None)
        except ValueError as exc:
            raise ApiError(str(exc), 404) from exc
        return app.conversations.conversation(conversation_id)

    @route("POST", "/api/conversation/rename")
    def rename_conversation(request: Any) -> Any:
        """The user's own name for a conversation, from the chat's list."""
        conversation_id = request.require("id")
        title = request.require("title")
        if not isinstance(conversation_id, str) or not isinstance(title, str):
            raise ApiError("a conversation's id and its name must be text")
        if not title.strip():
            raise ApiError("a conversation's name cannot be empty")
        if not app.conversations.rename(conversation_id, title):
            raise ApiError("there is no such conversation", 404)
        return {"renamed": conversation_id, "title": title.strip()[:120]}

    @route("POST", "/api/conversation/pin")
    def pin_conversation(request: Any) -> Any:
        """Pinned to the top of the chat's list, or unpinned."""
        conversation_id = request.require("id")
        if not isinstance(conversation_id, str):
            raise ApiError("a conversation's id must be text")
        pinned = request.get("pinned", True) is not False
        if not app.conversations.pin(conversation_id, pinned):
            raise ApiError("there is no such conversation", 404)
        return {"pinned": pinned, "id": conversation_id}

    @route("POST", "/api/conversation/delete")
    def delete_conversation(request: Any) -> Any:
        """A conversation taken off the chat's list, with everything said in it."""
        conversation_id = request.require("id")
        if not isinstance(conversation_id, str):
            raise ApiError("a conversation's id must be text")
        attached = app.conversations.attachments(conversation_id)
        if not app.conversations.delete(conversation_id):
            raise ApiError("there is no such conversation", 404)
        app.chat_files.forget(attached)              # and the files that were in it
        return {"deleted": conversation_id}

    @route("GET", "/api/chat/projects")
    def chat_projects(_request: Any) -> Any:
        return {"projects": app.conversations.projects()}

    @route("POST", "/api/chat/projects")
    def create_chat_project(request: Any) -> Any:
        name = request.require("name")
        if not isinstance(name, str):
            raise ApiError("a project's name must be text")
        try:
            return app.conversations.create_project(name)
        except ValueError as exc:
            raise ApiError(str(exc)) from exc

    # -- CHAT TOPICS (the user, 2026-11-03, from PR #8): renamed, their
    #    shared context written, deleted; a conversation moved under one.
    @route("POST", "/api/chat/summary")
    def chat_summary(request: Any) -> Any:
        """A SUMMARY DOCUMENT of the answers the user ticked, from them alone
        (agent/chat_summary.py) - read here by their ids."""
        from ..agent.chat_summary import answers_of, summarise
        ids = request.require("ids")
        if not isinstance(ids, list):
            raise ApiError("ids is a list of the answers' ids")
        try:
            return summarise(app.models, answers_of(app.conversations, ids),
                             str(request.get("title") or ""), str(request.get("style") or "plain"))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc

    @route("POST", "/api/chat/projects/edit")
    def edit_chat_project(request: Any) -> Any:
        try:
            done = app.conversations.edit_project(str(request.require("id")),
                                                  str(request.require("name")),
                                                  str(request.get("context") or ""))
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        if done is None:
            raise ApiError("there is no such topic", 404)
        return done

    @route("POST", "/api/chat/projects/delete")
    def delete_chat_project(request: Any) -> Any:
        if not app.conversations.delete_project(str(request.require("id"))):
            raise ApiError("there is no such topic", 404)
        return {"deleted": str(request.require("id"))}

    @route("POST", "/api/conversation/topic")
    def conversation_topic(request: Any) -> Any:
        """A conversation put under a topic, or under none (`topic` empty)."""
        conversation_id = str(request.require("id"))
        try:
            moved = app.conversations.move_to_project(conversation_id,
                                                      str(request.get("topic") or "") or None)
        except ValueError as exc:
            raise ApiError(str(exc), 404) from exc
        if not moved:
            raise ApiError("there is no such conversation", 404)
        return {"id": conversation_id, "topic": str(request.get("topic") or "")}

    @route("GET", "/api/conversation")
    def conversation(request: Any) -> Any:
        """A conversation whole, to be drawn again as it was: every message
        with its id, and the follow-ups asked about its replies."""
        conversation_id = str(request.require("id"))
        stored = app.conversations.conversation(conversation_id)
        if stored is None:
            raise ApiError("there is no such conversation", 404)
        messages = app.conversations.messages(conversation_id, limit=None)
        return {"conversation_id": conversation_id,
                "project_id": stored.get("project_id"),
                "title": stored.get("title") or "",
                "messages": messages,
                "followups": app.conversations.followups(
                    [message["id"] for message in messages])}

    # ------------------------------------------------------------ heartbeats
    @route("GET", "/api/heartbeat")
    def heartbeat(_request: Any) -> Any:
        return app.heartbeat.status()

    @route("POST", "/api/heartbeat/run")
    def heartbeat_run(_request: Any) -> Any:
        # Section 37: only the debugger trigger, never a conversation turn.
        # Run with the button: its calls the user's, not the function's own.
        from ..common.observability import started
        with started.now(("heartbeat:", "heartbeat_trigger")):
            return app.heartbeat.run_once(trigger="manual_debug")

    @route("GET", "/api/heartbeat/progress")
    def heartbeat_progress(_request: Any) -> Any:
        """Section 15.1: what the heartbeat is doing while somebody watches.

        Read-only, and safe to call while a run is in flight - it returns a
        copy of what the run has filled in so far.
        """
        return app.heartbeat.progress()

    @route("GET", "/api/heartbeat/checklist")
    def checklist(_request: Any) -> Any:
        # Section 35, as amended: four fixed steps. There is nothing to edit
        # here, so nothing writes.
        return {"items": [i.to_dict() for i in app.checklist.items()],
                "editable": False}

    # -- experience: how the work went, and how the user works --------------
    def _experience_of(_request: Any) -> Any:
        """The learned experience - there is one."""
        return app.experience

    @route("GET", "/api/experience")
    def experience_status(_request: Any) -> Any:
        experience = app.experience
        return {**experience.status(), "units": experience.units()}

    @route("GET", "/api/experience/nature")
    def experience_nature(request: Any) -> Any:
        """One nature, whole: its example, its pattern and principle, the
        lessons it is attached to."""
        said = app.experience.nature(str(request.require("id")))
        if said is None:
            raise ApiError("no such nature", 404)
        return said

    @route("GET", "/api/experience/natures/merge_preview")
    def experience_natures_merge_preview(request: Any) -> Any:
        """A DRY RUN: the natures within each pattern that are the same
        trait, and the one each set would become. Nothing is changed.
        ?mode=similarity (free, the default) or ?mode=model (a call per
        pattern, at most ?budget=); ?patterns=a,b for only those."""
        mode = str(request.get("mode") or "similarity")
        if mode not in ("similarity", "model"):
            raise ApiError("mode is similarity or model", 400)
        patterns = [one for one in str(request.get("patterns") or "").split(",") if one]
        return app.experience.merge_same_natures(
            dry_run=True, mode=mode, patterns=patterns,
            budget=request.int_param("budget", 200))

    @route("POST", "/api/experience/natures/merge")
    def experience_natures_merge(request: Any) -> Any:
        """Merge what the dry run proposed - or the `sets` sent, each
        {keep, merge: [ids], title, content, why}. The files touched are
        copied aside first."""
        from datetime import datetime
        sets = request.get("sets")
        if sets is not None and not isinstance(sets, list):
            raise ApiError("sets is a list", 400)
        backup = (app.data_dir / "backups"
                  / f"before-natures-merged-{datetime.now():%Y%m%d-%H%M%S}")
        try:
            said = app.experience.merge_same_natures(
                dry_run=False, sets=sets, backup=backup)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/experience/learn")
    def experience_learn(request: Any) -> Any:
        """Start, or update, the learning of projects - several at once, as
        many as there is room for; the rest wait their turn. Stopped with
        ?stop=1. What was learned is never cleared."""
        experience = app.experience
        units = [str(one) for one in (request.get("units") or [])
                 if str(one).strip()]
        if request.get("unit"):
            units.append(str(request.get("unit")))
        if request.get("stop"):
            return {"stopping": [one for one in units if experience.stop_learning(one)]}
        if experience.auto_running():
            return {"error": "Automatic learning is running - wait for it to finish",
                    "started": []}
        return {"started": experience.learn(units),
                "learning": {one: experience.learning_of(one) for one in units}}

    @route("GET", "/api/pool")
    def pool_status(_request: Any) -> Any:
        """What is going side by side now, of every kind, and how many may."""
        return app.pool.status()

    @route("GET", "/api/experience/auto")
    def experience_auto(_request: Any) -> Any:
        """The automatic update: its times, the next one, the run going."""
        return app.learning_clock.status()

    @route("POST", "/api/experience/auto")
    def experience_auto_set(request: Any) -> Any:
        """Its times ({"times": "03:00, 15:00"}), or one project on or off
        ({"unit": ..., "on": false})."""
        clock = app.learning_clock
        if request.get("times") is not None:
            clock.set_times(str(request.get("times") or ""))
        if request.get("unit"):
            clock.set_opted(str(request.get("unit")), bool(request.get("on")))
        return clock.status()

    @route("POST", "/api/experience/remove")
    def experience_remove(request: Any) -> Any:
        """Remove a project, as the user confirmed on the page: what was
        learned from it is deleted, the natures it showed kept."""
        unit = str(request.get("unit") or "").strip()
        if not unit:
            return {"error": "which project?"}
        return app.experience.remove_unit(unit)

    @route("GET", "/api/experience/stage_detail")
    def experience_stage_detail(request: Any) -> Any:
        """One stage's natures and what it is found by - asked when its card
        is opened, not with every picture."""
        said = app.experience.stage_detail(str(request.require("stage")))
        if said is None:
            raise ApiError("no such stage", 404)
        return said

    @route("GET", "/api/experience/graph")
    def experience_graph(request: Any) -> Any:
        said = _experience_of(request).graph(str(request.require("unit")))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("GET", "/api/experience/all")
    def experience_all(request: Any) -> Any:
        return {"units": _experience_of(request).all_graphs()}

    @route("GET", "/api/experience/patterns")
    def experience_patterns(request: Any) -> Any:
        return _experience_of(request).pattern_tree()

    @route("GET", "/api/experience/retrieve")
    def experience_retrieve(request: Any) -> Any:
        from ..heartbeat.experience.retrieve import STEPS_AROUND
        kinds = [one for one in str(request.get("kinds") or "").split(",") if one]
        return app.experience.retriever().retrieve(
            str(request.require("q")), kinds=kinds,
            medium=str(request.get("medium") or ""),
            steps=request.int_param("steps", STEPS_AROUND),
            # Each kind's quota may be asked for: ?principle=5&nature=30.
            kept={kind: request.int_param(kind, 0) for kind in
                  ("principle", "pattern", "nature") if request.get(kind)})

    @route("POST", "/api/work/start")
    def work_start(request: Any) -> Any:
        unit = app.experience.unit(str(request.require("unit")))
        if unit is None:
            raise ApiError("no such project or task", 404)
        # packages: "ask" (the default) - each install waits for the user -
        # or "auto". sound: true plays one when the run's session ends.
        said = app.work.start(unit, str(request.get("instruction") or ""),
                              limits=request.get("limits") or {},
                              packages=request.get("packages"),
                              sound=request.get("sound"),
                              **({"unconfined": True} if request.get("unconfined") else {}))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    # ------------------------------------------------------- delegate work
    @route("POST", "/api/work/drafts")
    def work_draft_new(request: Any) -> Any:
        """A piece of work handed over - text, folders, files, the window it
        came from, or the project or task it is for - its context collected
        and its plan drafted, for the user to check before anything runs."""
        def listed(name):
            value = request.get(name) or []
            return [str(one) for one in (value if isinstance(value, list) else [value])]
        draft = app.drafts.create(
            text=str(request.get("text") or ""), folders=listed("folders"),
            files=listed("files"), window=request.get("window") or {},
            unit_id=str(request.get("unit") or ""),
            source=str(request.get("source") or "delegate"),
            # The instruction already typed (Experience's box): what the
            # Delegate work box opens with, to change before Create.
            # A to-do handed over: its id, for what came of it (`of_todos`).
            # `under`: the project a step of it was handed from (the user, 2026-11-08): its work
            # goes in a folder of the project's in the agent's own, a folder of its own in that.
            # `project`, `step`, `whole`: which project, and which step of it - or all of them -
            # it was handed from, for what came of it to show there (`of_projects`).
            options={k: request.get(k) for k in ("limits", "packages", "sound", "instruction",
                                                 "unconfined", "todo", "under", "project",
                                                 "step", "whole", "read_from")
                     if request.get(k) is not None},
            write_first=bool(request.get("write_first", True)))
        return {"draft": draft}

    @route("POST", "/api/work/drafts/compose")
    def work_draft_compose(request: Any) -> Any:
        """Create: the user's instruction taken, the context collected and the
        plan drafted - for them to approve."""
        said = app.drafts.compose(str(request.require("id")),
                                  str(request.get("instruction") or ""))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    # (What a right-click handed over, /api/work/drafts/inbox, is gone with every Delegate work from
    # outside the chat - the user, 2026-11-23: "Remove them all".)

    @route("GET", "/api/work/drafts")
    def work_drafts(request: Any) -> Any:
        ident = str(request.get("id") or "")
        if ident:
            # OPENED, IT GOES ON (the user, 2026-11-09): left half drafted when the agent closed, it is
            # collected and drafted again now - not "Collecting the context" for ever.
            try:
                app.drafts.carry_on(ident)
            except Exception:
                log.warning("a draft left half done could not be carried on", exc_info=True)
            draft = app.drafts.get(ident)
            if draft is None:
                raise ApiError("no such piece of work", 404)
            return {"draft": draft}
        return {"drafts": app.drafts.recent()}

    @route("POST", "/api/work/drafts/start")
    def work_draft_start(request: Any) -> Any:
        """Started with the plan as the user left it."""
        # The settings as the box shows them - limits, packages, sound,
        # without the sandbox - over those it was opened with.
        # ANSWERED AT ONCE: the work is set going apart, and the page asks
        # the draft how it went (`start_apart`).
        said = app.drafts.start_apart(str(request.require("id")), plan=request.get("plan"),
                                      folders=request.get("folders"),
                                      options=request.get("options") or {})
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    # THE PAGES' COUNTS KEPT A WHILE (the user, 2026-12-03: "Overview和achievement运行/点击都很卡" - each open counted
    # the whole database again, half a second to a second): the Overview's counts, the activity path and the growth
    # kept until the next heartbeat round ends or KEPT_PAGES_SECONDS pass, whichever is first, and a new day; the
    # achievements read the Overview's counts kept, not counted a second time.
    kept_pages: Dict[Any, Any] = {}
    kept_pages_lock = threading.Lock()
    KEPT_PAGES_SECONDS = 10 * 60

    def _kept_page(key: Any, make: Callable[[], Any]) -> Any:
        import time as _time
        from datetime import date as _date
        key = (key, _date.today().isoformat())
        with kept_pages_lock:
            hit = kept_pages.get(key)
        if hit is not None and _time.monotonic() - hit[0] < KEPT_PAGES_SECONDS:
            return hit[1]
        said = make()
        with kept_pages_lock:
            kept_pages[key] = (_time.monotonic(), said)
        return said

    def _forget_kept_pages(*_said: Any) -> None:
        with kept_pages_lock:
            kept_pages.clear()

    try:
        app.bus.subscribe("heartbeat.completed", _forget_kept_pages)
    except Exception:                                    # an app without its bus (a test's): kept by time alone
        pass

    def _overview_counts() -> Dict[str, Any]:
        from ..agent.together import counts as _counts
        return _kept_page("overview counts", lambda: _counts(app.db))

    @route("GET", "/api/overview/together")
    def overview_together(request: Any) -> Any:
        """THE OVERVIEW PAGE (the user, 2026-12-03): the avatar, the time with it, how often it was talked with and
        what it did - agent/together.py."""
        from ..agent.together import avatar as _avatar
        return {"avatar": _avatar(app.characters, app.config, app.avatar_name), **_overview_counts()}

    @route("GET", "/api/growth")
    def growth_state(request: Any) -> Any:
        """HOW YOU ARE GROWING (the user, 2026-12-03): the six attributes - each its value, level, base and the agent's
        part - the agent's evaluations, latest first, and the values over `days` days (a number, or "all" - the
        growth over time, the Achievements' Growth view) for the curve - agent/growth.py."""
        from ..agent.growth import DAYS_SHOWN, Growth
        keeper = getattr(app, "growth", None) or Growth(app.db, None, app.config)
        asked = str(request.get("days") or DAYS_SHOWN).strip().lower()
        days = "all" if asked == "all" else (int(asked) if asked.isdigit() else DAYS_SHOWN)
        return _kept_page(("growth", days), lambda: keeper.state(days=days))

    def _play_folder() -> Any:
        """Play's own folder (playworld/): its day threads, its keepsakes and their pictures - read only here."""
        from pathlib import Path
        keeper = getattr(app, "play_world", None)
        if keeper is not None and getattr(keeper, "folder", None) is not None:
            return keeper.folder
        paths = getattr(app, "paths", None)
        return Path(paths.data_dir) / "playworld" if paths is not None else None

    @route("GET", "/api/achievements/path")
    def achievements_path(request: Any) -> Any:
        """THE ACTIVITY PATH (the user, 2026-12-03): the tree of what the user did over the last weeks, lit where the
        agent took part, Play's keepsakes hung on it - agent/activitypath.py. Read only, no model call."""
        from ..agent.activitypath import WEEKS, path as _path
        from ..common.languages import display_language
        try:
            language = str(display_language(app.config) or "").lower()[:2]
        except Exception:
            language = ""
        weeks = request.int_param("weeks", WEEKS)
        return _kept_page(("path", weeks, language), lambda: _path(app.db, _play_folder(), weeks=weeks, language=language))

    @route("GET", "/api/achievements/path/painting")
    def achievements_path_painting(request: Any) -> Any:
        """A keepsake's painting, as its SVG, for its card on the activity path (shown in an <img>, as Play's card)."""
        from ..agent.activitypath import painting_of
        return {"svg": painting_of(_play_folder(), str(request.require("id")))}

    # -- the achievements (the user, 2026-12-03: "再加一个panel，是成就系统"; agent/achievements.py) ----------------
    @route("GET", "/api/achievements")
    def achievements_list(request: Any) -> Any:
        """Every achievement - met or not, its progress - for the Achievements tab (achievements.js)."""
        from ..agent import achievements as _achievements
        return _achievements.listing(app.db, app.paths.data_dir, app.config, counts=_overview_counts())

    @route("GET", "/api/achievements/pending")
    def achievements_pending(request: Any) -> Any:
        """What the side panel is to pop (notes.js): each met since, alone; those found already met, one summary.
        NONE WHERE THE DESKTOP POPS THEM at the top right of the screen (ui/popups.py; the user, 2026-12-03)."""
        from ..agent import achievements as _achievements
        if callable(getattr(app, "show_achievements", None)):
            return {"popups": [], "on_desktop": True}
        return {"popups": _achievements.pending(app.db)}

    @route("POST", "/api/achievements/seen")
    def achievements_seen(request: Any) -> Any:
        """Their popup shown: never again."""
        from ..agent import achievements as _achievements
        ids = request.get("ids")
        return {"seen": _achievements.mark_seen(app.db, ids if isinstance(ids, list) else [])}

    @route("GET", "/api/avatar/icon")
    def avatar_icon(request: Any) -> Any:
        """The avatar's face, small, as each "Delegate work" wears it."""
        import base64
        import io
        from ..ui.tray import icon_image
        size = max(16, min(256, request.int_param("size", 32)))
        image = icon_image(app.characters, str(app.config.get("character", "watermelon")),
                           size)
        if image is None:
            return {"png": ""}
        out = io.BytesIO()
        image.save(out, format="PNG")
        return {"png": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode(),
                "name": app.avatar_name()}

    @route("POST", "/api/work/drafts/save")
    def work_draft_save(request: Any) -> Any:
        """Save as draft: the box kept as it is, to start later."""
        said = app.drafts.save(str(request.require("id")),
                               instruction=request.get("instruction"),
                               plan=request.get("plan"), folders=request.get("folders"),
                               options=request.get("options") or {})
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/work/drafts/remove")
    def work_draft_remove(request: Any) -> Any:
        """A draft, or a work's result, removed as the user confirmed: not
        shown again; its files kept."""
        said = app.drafts.remove(str(request.require("id")))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("GET", "/api/work/drafts/saved")
    def work_drafts_saved(_request: Any) -> Any:
        """The drafts saved and not started, for Work's list of them."""
        return {"drafts": app.drafts.saved()}

    @route("POST", "/api/work/drafts/cancel")
    def work_draft_cancel(request: Any) -> Any:
        return {"ok": app.drafts.cancel(str(request.require("id")))}

    @route("POST", "/api/work/projects")
    def work_project_new(request: Any) -> Any:
        """A new project for the agents: its name, what is wanted, the
        folders they may change, the limits - made, and the work started."""
        name = str(request.get("name") or "").strip()
        instruction = str(request.get("instruction") or "").strip()
        if not name:
            raise ApiError("give the project a name", 400)
        if not instruction:
            raise ApiError("say what you want done: this is new work", 400)
        # A run of the user's own work - the Experience debugger's runs go
        # side by side with theirs.
        # In this process, one run at a time; each in a process of its own,
        # as many as the computer has room for (agent/work/governor.py).
        if app.work.going(debug=False) and not app.work.in_subprocess:
            raise ApiError("a run is already going; stop it first", 409)
        experience = app.experience
        made = experience.store.create_work_project(name)
        unit_id = made["unit_id"]
        for path in request.get("folders") or []:
            said = app.work.grant(unit_id, str(path))
            if said.get("error"):
                experience.store.drop_workspace(unit_id)
                raise ApiError(said["error"], 400)
        unit = experience.unit(unit_id)
        said = app.work.start(unit, instruction, limits=request.get("limits") or {},
                              packages=request.get("packages"),
                              sound=request.get("sound"),
                              **({"unconfined": True} if request.get("unconfined") else {}))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return dict(said, unit=unit_id)

    @route("GET", "/api/work/limits")
    def work_limits(_request: Any) -> Any:
        from ..agent.work.runner import DEFAULT_LIMITS
        # Zero or less is no limit. Tokens in and out are limited apart -
        # what went in counted whole, its cached part too; a caller that
        # sends one "tokens" limit, on both together, still has it honoured.
        # The ways open to the user's own work: the quick alone while the
        # thorough way is switched off (runner.THOROUGH_OPEN).
        return {"defaults": DEFAULT_LIMITS, "none": 0,
                "ways": ["quick", "full"] if getattr(app.work, "thorough_open", True)
                else ["quick"],
                "names": {"minutes": "minutes", "tokens_in": "input tokens",
                          "tokens_out": "output tokens", "calls": "model calls"}}

    @route("GET", "/api/work/folders")
    def work_folders(request: Any) -> Any:
        unit = str(request.require("unit"))
        # Whether the operating system confines the work's code - the panel
        # says "not OS-isolated: <why>" plainly, and Auto installs are off.
        from ..runtime.isolation import describe
        return {"folders": app.work.folders(unit), "warning": app.work.GRANT_WARNING,
                "isolation": describe()}

    @route("POST", "/api/work/folders")
    def work_folder_grant(request: Any) -> Any:
        said = app.work.grant(str(request.require("unit")), str(request.require("path")))
        if said.get("error"):
            raise ApiError(said["error"], 400)
        return said

    @route("POST", "/api/work/folders/remove")
    def work_folder_revoke(request: Any) -> Any:
        return {"removed": app.work.revoke(str(request.require("unit")),
                                           str(request.require("path")))}

    @route("GET", "/api/work/tree")
    def work_tree(request: Any) -> Any:
        unit = app.experience.unit(str(request.require("unit")))
        if unit is None:
            raise ApiError("no such project or task", 404)
        # A try's own tree (the user, 2026-10-31), when one is asked for.
        return app.work.tree(unit, str(request.get("tree") or ""))

    @route("POST", "/api/work/stop")
    def work_stop(request: Any) -> Any:
        # Stopping wraps up - the deck of what exists, the to-do list -
        # unless it is to stop now.
        return {"stopping": app.work.stop_by_user(str(request.require("run")),
                                                  now=bool(request.get("now")))}

    @route("POST", "/api/work/pause")
    def work_pause(request: Any) -> Any:
        """Pause a run that is going: it stops at its next safe point - before
        a model call, before a tool call, between rounds - and does nothing
        until resumed. The application holds where it was; closing the page
        changes nothing, closing the application interrupts it."""
        if not app.work.pause(str(request.require("run"))):
            raise ApiError("that run is not going, or is being stopped", 409)
        return {"paused": True}

    @route("POST", "/api/work/settings")
    def work_settings(request: Any) -> Any:
        """A going run's settings changed now - packages, limits, sound, the
        sandbox - in effect from its next step (the user, 2026-10-27)."""
        settings = {key: request.get(key) for key in ("packages", "limits", "sound", "unconfined")
                    if request.get(key) is not None}
        if not app.work.change_settings(str(request.require("run")), settings):
            raise ApiError("that run is not going", 409)
        return {"changed": True}

    @route("POST", "/api/work/resume")
    def work_resume(request: Any) -> Any:
        """A paused run goes on exactly where it stopped - with the settings
        chosen beside Resume, when sent (packages, limits, sound)."""
        settings = {key: request.get(key) for key in ("packages", "limits", "sound")
                    if request.get(key) is not None}
        if not app.work.resume(str(request.require("run")), settings or None):
            raise ApiError("that run is not going", 409)
        return {"paused": False}

    @route("GET", "/api/work/live")
    def work_live(request: Any) -> Any:
        """A run's live session, as the page follows it: its events after
        `since` (each with seq, at, who, kind, text, detail), its model
        calls numbered after `calls` (each with n, started, finished, who,
        part, tokens_in, tokens_out, failed - for the chart of them), where
        it stands against its limits, its state (going, paused,
        waiting_for_you, ended, interrupted) and the requests waiting for
        your answer. Asked again and again: an answer that has not changed
        is not sent again (the ETag)."""
        def number(name: str) -> int:
            try:
                return max(0, int(request.get(name) or 0))
            except (TypeError, ValueError):
                return 0
        said = app.work.live(str(request.require("run")), number("since"),
                             calls=number("calls"))
        if said is None:
            raise ApiError("no such run", 404)
        return said

    @route("GET", "/api/work/reading")
    def work_reading(_request: Any) -> Any:
        """How far the one-time grant that lets the agents' code read the
        home has got - per root: running, done or failed."""
        from ..runtime.isolation import reading_status
        return {"roots": reading_status()}

    @route("POST", "/api/work/continue")
    def work_continue(request: Any) -> Any:
        """A paused run, carried on from where it stopped with new limits -
        or, with from_version, from that version: an older one rolls the
        work back to it first, and goes on as a new branch. One the
        application closed on goes on from its last milestone."""
        run = app.work.run(str(request.require("run")))
        if run is None:
            raise ApiError("no such run", 404)
        from ..agent.work.debug_projects import is_debug_unit
        if is_debug_unit(run["unit_id"]):
            # One of the Experience debugger's: carried on as its own are.
            return debugger_experience_continue(request)
        unit = app.experience.unit(run["unit_id"])
        if unit is None:
            raise ApiError("its project is gone", 404)
        # Packages asked about as before, unless a choice is sent. With
        # instruction - what to change from here, in the user's words - the
        # contract is amended for the line it goes on, before any work.
        from ..agent.work.runner import INSTRUCTION_CHARS
        said = app.work.continue_run(run["id"], unit, limits=request.get("limits") or {},
                                     packages=request.get("packages"),
                                     from_version=str(request.get("from_version") or ""),
                                     instruction=str(request.get("instruction") or "")
                                     .strip()[:INSTRUCTION_CHARS],
                                     sound=request.get("sound"),
                                     **({"unconfined": True} if request.get("unconfined") else {}))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("GET", "/api/work/clear")
    def work_clear_preview(request: Any) -> Any:
        """What Clear would move to the Recycle Bin, asked before it is."""
        unit = app.experience.unit(str(request.require("unit")))
        if unit is None:
            raise ApiError("no such project or task", 404)
        return app.work.clear_preview(unit)

    @route("POST", "/api/work/clear")
    def work_clear(request: Any) -> Any:
        """CLEAR, as the user confirmed: what the project's work made, in its
        own work folders, moved to the Recycle Bin; nothing else changes."""
        unit = app.experience.unit(str(request.require("unit")))
        if unit is None:
            raise ApiError("no such project or task", 404)
        said = app.work.clear(unit)
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/work/runs/remove")
    def work_run_remove(request: Any) -> Any:
        """A TRY REMOVED, as the user confirmed: not listed in its work again,
        nor its to-do's version; its files are kept."""
        run = str(request.require("run"))
        if not app.work.hide_run(run):
            raise ApiError("it is going, or there is no such run", 409)
        app.drafts.forget_run(run)
        return {"removed": run}

    @route("POST", "/api/work/thorough")
    def work_thorough(request: Any) -> Any:
        """CONTINUE THOROUGHLY: a quick run's work carried on the thorough
        way - a builder and a reviewer - from what it made."""
        run = app.work.run(str(request.require("run")))
        if run is None:
            raise ApiError("no such run", 404)
        unit = app.experience.unit(run["unit_id"])
        if unit is None:
            raise ApiError("its project is gone", 404)
        said = app.work.thorough(run["id"], unit, limits=request.get("limits") or {},
                                 packages=request.get("packages"), sound=request.get("sound"),
                                 **({"unconfined": True} if request.get("unconfined") else {}))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/work/contract/take_out")
    def work_contract_take_out(request: Any) -> Any:
        """What was added to a run's contract and is not the user's words,
        taken out by them - on a run not working now."""
        run = app.work.run(str(request.require("run")))
        if run is None:
            raise ApiError("no such run", 404)
        from ..agent.work.debug_projects import DebugProjects, is_debug_unit, parse_unit
        unit = (DebugProjects(app.work).unit(*parse_unit(run["unit_id"]))
                if is_debug_unit(run["unit_id"])
                else app.experience.unit(run["unit_id"]))
        if unit is None:
            raise ApiError("its project is gone", 404)
        said = app.work.take_out(run["id"], unit, str(request.require("added")))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    def _versions_of(call: Any) -> Any:
        """A version that is not there, or is damaged: not found."""
        from ..agent.work.versions import VersionError
        try:
            return call()
        except VersionError as exc:
            raise ApiError(str(exc), 404)

    @route("GET", "/api/work/versions")
    def work_versions(request: Any) -> Any:
        """A run's versions as a tree: each with its parent and line, what it
        was saved at, and in brief where the run stood; and the head."""
        run_id = str(request.require("run"))
        return _versions_of(lambda: app.work.versions(run_id))

    @route("GET", "/api/work/version")
    def work_version(request: Any) -> Any:
        """One version: its files, to-do list, contract goal, whether it
        has a deck - and its slides: where the whole work stood at it, as
        the work agent showed it then, rendered as a page ("made"), or why
        there are none ("not made", or "none" for a version saved before
        versions had slides)."""
        run_id = str(request.require("run"))
        version_id = str(request.require("id"))
        return _versions_of(lambda: app.work.version(run_id, version_id))

    @route("GET", "/api/work/going")
    def work_going(_request: Any) -> Any:
        """The runs going now, and how - going, paused, waiting for you, and
        for what - for the list of projects and the tab."""
        return {"going": app.work.run_states()}

    @route("POST", "/api/work/approve")
    def work_approve(request: Any) -> Any:
        """The user's answer to a run's request: to install packages, allow
        true installs them, false tells the agent it may not; to a run
        waiting on its model, true tries again now, false ends the run."""
        # Only a plain yes approves: anything unclear is a no.
        allow = request.get("allow")
        # A COMMAND ON A CARD OF ITS OWN (common/action_requests.py "outside"): answered as its card is, where it is kept
        row = _action_requests().get(str(request.require("request"))) if getattr(app, "action_requests", None) else None
        if row is not None and row.get("kind") == "outside" and row.get("run") == str(request.require("run")):
            return _action_answered(request, allow is True or str(allow).lower() in ("true", "1", "yes"), row["id"])
        said = app.work.approve(str(request.require("run")),
                                str(request.require("request")),
                                allow is True or str(allow).lower() in ("true", "1", "yes"))
        if said is None:
            raise ApiError("no such request of a run that is going", 404)
        return {"request": said}

    @route("GET", "/api/work/presentation")
    def work_presentation(request: Any) -> Any:
        """The deck of a run's results, as a page - its figures served by
        the app, from the run's own folders only."""
        from urllib.parse import quote
        from ..agent.work.deck import render
        run = app.work.run(str(request.require("run")))
        version = str(request.get("version") or "")
        if run is not None and version:
            # The deck as it was at a version, its figures as that version
            # holds them.
            deck = _versions_of(lambda: app.work.version_deck(run["id"], version))
            if not deck:
                raise ApiError("that version has no deck", 404)
            page = render(deck, lambda path: (
                f"/api/work/file?run={quote(run['id'])}&path={quote(path)}"
                f"&version={quote(version)}"))
            return Raw(page.encode("utf-8"), "text/html; charset=utf-8")
        if run is None or not (run.get("plan") or {}).get("deck"):
            raise ApiError("this run has no deck", 404)
        page = render(run["plan"]["deck"], lambda path: (
            f"/api/work/file?run={quote(run['id'])}&path={quote(path)}"))
        return Raw(page.encode("utf-8"), "text/html; charset=utf-8")

    @route("GET", "/api/work/file")
    def work_file(request: Any) -> Any:
        """A file a run made - an image for its deck. Only from the run's
        folder and the folders it was granted."""
        import mimetypes
        version = str(request.get("version") or "")
        if version:
            # As a version holds it: from the run's own store only.
            run_id, path = str(request.require("run")), str(request.require("path"))
            kind = mimetypes.guess_type(path)[0]
            data = (_versions_of(lambda: app.work.version_file(run_id, version, path))
                    if (kind or "").startswith("image/") else None)
            if data is None:
                raise ApiError("not a file of this version", 404)
            return Raw(data, kind)
        found = app.work.readable_by(str(request.require("run")),
                                     str(request.require("path")))
        kind = mimetypes.guess_type(str(found))[0] if found else None
        if found is None or not found.is_file() or not (kind or "").startswith("image/"):
            raise ApiError("not a file of this run", 404)
        return Raw(found.read_bytes(), kind)

    @route("POST", "/api/work/reveal")
    def work_reveal(request: Any) -> Any:
        """Show where a deliverable is, in the machine's own file manager.
        Only a file of the run's folders."""
        from ..agent.work.delegate import runs_as_program
        # NO RUN - A PATH THE CHAT WROTE (the user, 2026-12-02: "这个要改"): any work's file, by the works' own folder.
        run = str(request.get("run") or "")
        found = app.work.readable_by(run, str(request.require("path"))) if run else None
        if found is None:
            found = app.work.in_its_works(str(request.require("path")))
        if found is None:
            # A FOLDER OR FILE ELSEWHERE ON THIS COMPUTER, named whole in its instructions (the user, 2026-11-30: "但是这是
            # 个地址，应该打开directory吧"): a folder opened, a file only shown in its folder - nothing outside the run's
            # folders is ever opened in a program, nor run.
            from pathlib import Path as _Path
            from ..platform_layer.front_folder import opened_in_front
            try:
                elsewhere = _Path(str(request.require("path"))).expanduser()
                there = elsewhere.is_absolute() and elsewhere.exists()
            except (OSError, ValueError):
                there = False
            if not there:
                raise ApiError("not a file of this run", 404)
            if elsewhere.is_dir():
                opened_in_front(elsewhere)
                return {"opened": str(elsewhere)}
            opened_in_front(elsewhere, select=True)
            return {"shown": str(elsewhere)}
        # OPENED, asked (a to-do's "Open the result"): a folder, or a file in
        # the program it is opened with - never one that would run as a
        # program itself, which is shown in its folder instead.
        # IN FRONT (the user, 2026-11-08: "folder都不是直接跳出来的"): platform_layer/front_folder.py.
        from ..platform_layer.front_folder import opened_in_front
        if request.get("open") and (found.is_dir() or not runs_as_program(found)):
            opened_in_front(found)
            return {"opened": str(found)}
        opened_in_front(found, select=True)
        return {"shown": str(found)}

    @route("POST", "/api/work/open_logs")
    def work_open_logs(request: Any) -> Any:
        """OPEN LOG FOLDER: the project's run logs - a folder per run, by
        when it started, each with its full transcript and live session -
        in the machine's own file manager. Made first if it is not there
        yet, inside the project's own work folder only."""
        try:
            opened = app.work.open_logs(str(request.require("run")))
        except PermissionError as exc:
            raise ApiError(str(exc), 403)
        if opened is None:
            raise ApiError("no such run", 404)
        return {"opened": str(opened)}

    @route("GET", "/api/work/runs")
    def work_runs(request: Any) -> Any:
        runs = app.work.runs(str(request.get("unit") or ""))
        # WHAT EACH HANDS TO THE USER, with how it is opened for them - in
        # their mail, their calendar, their own browser (handed.py).
        from ..agent.work import handed, mail_pages

        def history() -> list:
            return mail_pages.from_history(app.platform, app.paths.cache_dir)
        place = None
        for run in runs:
            items = (run.get("plan") or {}).get("handed") or []
            if items and place is None:
                place = handed.where(app.config, app.db)
            run["handed"] = [dict(one, actions=handed.actions(one, place, app.db, history))
                             for one in items]
        return {"runs": runs}

    @route("POST", "/api/work/folders/held")
    def work_folders_held(request: Any) -> Any:
        """WHETHER THESE FOLDERS ARE FREE (the user, 2026-10-26): one piece of
        work at a time in a folder - the folders a box would start work in
        (and its project's own), and the work in one of them now, if any."""
        paths = [str(one) for one in (request.get("paths") or []) if str(one).strip()]
        unit = str(request.get("unit") or "")
        if unit:
            paths += app.work.folders(unit)
        held = app.work.folder_in_use(paths, unit)
        return {"held": held, "said": app.work.folder_said(held) if held else ""}

    def _open_handed(run_id: str, at: int, how: str = "", announce: bool = True,
                     only_note: bool = False, scope: str = "", every: bool = False,
                     folder: bool = False) -> Any:
        """WHAT A RUN HANDED TO THE USER, opened for them: an email or an
        event as a page filled in, in their own browser - where they are
        signed in - or their mail or calendar program; a file in the program
        it opens with, a folder. A REPLY IS OPENED IN THE THREAD IT ANSWERS
        wherever it is opened from (the user, 2026-11-01: the to-do's "Open
        the result" opened it as a new message) - its words handed back to
        be copied - unless a new message is asked for ("how": "new").
        Only what that run handed over, and nothing sent, saved or
        submitted. `announce`: its note put on the desktop - not when opened again from that
        note (the user, 2026-11-08), which would take its own place. `only_note`: the note
        alone, nothing opened, nothing copied (the user, 2026-11-08: a project's "What it made"
        opens its instructions panel)."""
        import subprocess
        import sys
        import webbrowser
        from ..agent.work import handed
        from ..agent.work.delegate import runs_as_program
        run = app.work.run(str(run_id))
        if run is None:
            raise ApiError("no such run", 404)
        items = (run.get("plan") or {}).get("handed") or []
        if not 0 <= at < len(items):
            raise ApiError("it handed over no such thing", 404)
        item = items[at]
        # OPENED ONCE THE WORK IS DONE (the user, 2026-11-01): not while it
        # works - on it still, or carried on.
        # ITS RECORD SAYS WHETHER IT IS DONE (the user, 2026-11-25: told "is done", Open said "it is still working"): a
        # run that wrote its end is opened, its process still winding down or not.
        if app.work.run_going(run["id"]) and not item.get("ready") \
                and str(run.get("status") or "") in ("running", "paused", ""):
            raise ApiError("it is still working - what it hands over opens once it is done", 409)
        from ..agent.work import mail_pages
        acts = handed.actions(item, handed.where(app.config, app.db), app.db,
                              lambda: mail_pages.from_history(app.platform, app.paths.cache_dir),
                              handed.person_judge(app.models))

        def start(target: str) -> None:
            # IN FRONT, a folder or a file (the user, 2026-11-08): platform_layer/front_folder.py.
            from ..platform_layer.front_folder import opened_in_front
            opened_in_front(target)
        how = str(how or "")
        reply = acts.get("reply") or {}
        replying = how == "reply" or (not how and bool(reply.get("url")))
        if replying and not reply.get("url"):
            raise ApiError("it answers no email that can be found", 404)
        # A REPLY'S WORDS ON THE CLIPBOARD, put there by the application before
        # anything is opened - a page behind the browser it opens may not
        # (platform_layer/clipboard.py) - and said to be there only if they are.
        copied = False
        from ..platform_layer import clipboard
        if not only_note and (replying or item["kind"] in ("message", "form")) and acts.get("copy"):
            copied = clipboard.copy(acts["copy"])
        from ..common import interface_words

        def say(text: str) -> str:
            return interface_words.shown(text, app.config)
        # A MESSAGE: the chat with them opened where they talk (destinations.py)
        # - in WeChat without a key pressed - the message copied; never sent.
        chat: Dict[str, Any] = {}
        first: List[str] = []
        if only_note:
            pass                                     # nothing opened: what to do is in the note
        elif item["kind"] == "message":
            from ..agent.work import destinations
            store = getattr(app, "connections", None)
            handle = item.get("handle") or destinations.handle_for(
                store, item.get("app", ""), item.get("to", ""))
            chat = destinations.chat_link(item.get("app", ""), handle, item.get("text", ""))
            name = chat["name"]
            if chat["how"] == "wechat":
                # Brought forward - nothing done in it: the user finds the
                # chat (the user, 2026-11-01: clicking is theirs).
                from ..platform_layer.wechat_open import bring_forward
                result = bring_forward()
                chat.update(result)
                who = handle or item.get("to", "")
                first.append(say(f"In WeChat, search {who} (Ctrl+F), open the chat, paste it (Ctrl+V) and send it yourself")
                             if result.get("opened") else
                             say(f"Open WeChat, search {who}, open the chat, paste it (Ctrl+V) and send it yourself"))
            elif chat["how"] == "link":
                if not (chat["url"].startswith("http") and webbrowser.open(chat["url"])):
                    start(chat["url"])
                first.append(say(f"The message is filled in, in {name} - read it, then send it yourself")
                             if chat["fills"] else
                             say(f"{name} shows the chat with {item.get('to', '')} - paste it there and send it yourself"))
            elif chat["how"] == "app":
                start(chat["url"])
                first.append(say(f"{name} is open - open the chat with {item.get('to', '')}, paste it and send it yourself"))
            else:
                first.append(say(f"Open the chat with {item.get('to', '')} in {name} - the message is on your clipboard"))
        elif item["kind"] == "form":
            parts = item.get("parts") or []
            if parts:
                # ITS BOXES FILLED BY THE EXTENSION, where it is in that browser (the user, 2026-11-08):
                # an order left for the page, taken once - nothing pressed, the submit theirs.
                from ..platform_layer.browser_extension import leave_fill_order
                filling = bool(leave_fill_order(app.data_dir, str(item.get("url") or ""), parts,
                                                item.get("attach") or []))
                # ITS FILES, TOLD - NEVER UPLOADED (the user, 2026-11-13: "所有附件不上传，但是instruction告诉我传什么").
                for one in item.get("attach") or []:
                    first.append(say(f"Attach it yourself - {one.get('field', '')}: {one.get('path', '')}"))
                first.append(say(f"The page opens in your browser - where the agent's extension is, its boxes are filled for you and outlined: check them, then submit it yourself; where it is not, paste each part into its box, starting with {parts[0].get('field', '')}")
                             if filling else
                             say(f"The page opens in your browser - paste each part into its box, starting with {parts[0].get('field', '')}"))
        # WHAT IT IS, HOW IT IS USED AND WHAT TO CHECK, on the desktop beside it.
        told = handed.note(item, acts, say, copied=copied)
        told["check"] = first + list(told.get("check") or [])
        # Headed by the work's name (the user, 2026-11-02: "header应该是这个
        # project的name, 而不是before you use it").
        # WHICH KIND OF NOTE (the user, 2026-11-08): a whole project's, or a step's or a to-do's -
        # each taking the place only of the one of its own kind.
        whole = bool(getattr(app, "drafts", None)) and app.drafts.handed_from_a_whole_project(
            str(run.get("unit_id") or ""))
        if scope:                                    # asked for as one item's (`handed_note_of`)
            whole = scope == "project"
        # SEVERAL THINGS ONE WORK MADE, OPENED AT ONCE (the user, 2026-11-08: "一次性都是打开全部的"):
        # listed and guided as a whole project's are - its panel of its own kind.
        if not whole and every and len(items) > 1:
            # SEVERAL THINGS A TO-DO'S WORK MADE (the user, 2026-11-08: "open the instruction 就不应该打开
            # project level 的instruction, 就应该是item level的"): this one's own panel - its guide, if
            # its work wrote one, first in how it is used.
            guide = (run.get("plan") or {}).get("guide") or {}
            if guide.get("how"):
                told["how"] = (say("How to use them all") + ":\n" + str(guide["how"])
                               + ("\n\n" + say("This one") + ":\n" + str(told.get("how") or "")
                                  if told.get("how") else ""))
                told["check"] = list(told.get("check") or []) + [
                    one for one in (guide.get("check") or []) if one not in (told.get("check") or [])]
        if not whole and len(items) > 1:
            # EVERY THING IT MADE, LISTED IN THE ONE PANEL (the user, 2026-11-25: "如果有多个deliverable, 用类似之前project
            # instruction panel的方式，确保每次只打开一个instruction"): each shown in this panel in its place, one at a time.
            told["items"] = [{"n": index, "kind": str(one.get("kind") or ""),
                              "title": str(one.get("title") or one.get("subject") or "")[:200],
                              **({"special": str(one["special"])} if one.get("special") else {})}
                             for index, one in enumerate(items)]
        if whole:
            # EVERY ITEM IT MADE, each opened in its own panel from this one (the user, 2026-11-08:
            # "project level to do instruction 要有每个item 打开的链接").
            told["items"] = [{"n": index, "kind": str(one.get("kind") or ""),
                              "title": str(one.get("title") or one.get("subject") or "")[:200],
                              **({"special": str(one["special"])} if one.get("special") else {})}
                             for index, one in enumerate(items)]
            # THE WHOLE PROJECT'S PART, ON TOP (the user, 2026-11-08): its name, what its work
            # said of it last, and every item to choose.
            # ITS GUIDE, as its work wrote it (handed.PROJECT_GUIDE_RULES) - whole, scrolled (the
            # user, 2026-11-08: "不是截取，而是完整的，可以下拉"); for a work before guides, what it
            # said last.
            guide = (run.get("plan") or {}).get("guide") or {}
            told["project"] = {"title": str(guide.get("title") or run.get("unit_name") or ""),
                               "about": str(guide.get("how")
                                            or (run.get("plan") or {}).get("last_report") or ""),
                               "check": list(guide.get("check") or []),
                               "guided": bool(guide.get("how"))}
        # WHAT ITS OPEN OPENS, NAMED (the user, 2026-11-26: "不要open it, 而是open deliverable (并且标注是email, text, docx或者
        # folder什么的), 如果没有需要打开的就没有open按钮"): "" - nothing to open, its words copied from the panel.
        # A THING'S PANEL LISTS WHAT ALL ITS RUNS HANDED THAT STILL MATTERS, each with its run, and what is obsolete
        # under it, folded, said why (agent/work_stage/work_record.py; the user, 2026-12-01)
        thing_of = getattr(app, "thing_of_run", None)
        thing = thing_of(str(run["id"])) if callable(thing_of) else ""
        record = getattr(app, "work_record", None)
        if thing and record is not None:
            try:
                kept = record.handed(thing)
            except Exception:
                kept = None
            if kept is not None and len(kept["current"]) + len(kept["obsolete"]) > 1:
                told["items"] = [{"run": one["run"], "n": one["n"], "kind": one["kind"], "title": one["title"],
                                  **({"special": one["special"]} if one.get("special") else {})}
                                 for one in kept["current"]]
                told["obsolete"] = [{"run": one["run"], "n": one["n"], "kind": one["kind"], "title": one["title"],
                                     "why": one.get("why") or ""} for one in kept["obsolete"]]
                told["thing"] = thing
        told["opens"] = handed.opens_as(item)
        payload = dict(told, run=run["id"], n=at, work=str(run.get("unit_name") or ""),
                       scope="project" if whole else "todo",
                       # SEVERAL THINGS: its panel opens their folder too (the user, 2026-11-08).
                       many=len(items) > 1 or len(told.get("items") or []) > 1)
        if told.get("thing") and getattr(app, "things", None) is not None:
            # HEADED BY ITS THING'S NAME AS IT IS NOW (named anew by the chat - new_label)
            named = (app.things.get(told["thing"]) or {}).get("title")
            if named:
                payload["work"] = str(named)
        if announce:
            app.bus.publish("work.handed_opened", payload)
        if only_note:
            opened_folder = ""
            if folder and len(items) > 1:
                # THEIR FOLDER OPENED (the user, 2026-11-08: "如果有多个deliverable, 用folder打开").
                where = app.work.readable_by(run["id"], str(run.get("folder") or "")) \
                    if run.get("folder") else None
                if where is not None and where.is_dir():
                    start(str(where))
                    opened_folder = str(where)
            return {"opened": "note", "scope": payload["scope"], "note": payload,
                    **({"folder": opened_folder} if opened_folder else {})}
        if item["kind"] == "message":
            return {"opened": "message", "copied": copied, "in": chat.get("name", ""),
                    "how": chat.get("how", ""), "chat": {key: chat.get(key) for key in
                                                         ("opened", "why", "fills")}}
        if replying:
            # In their own browser, where they are signed in: they reply there.
            if not webbrowser.open(reply["url"]):
                start(reply["url"])
            return {"opened": "reply", "found": reply.get("found", ""),
                    "copy": acts.get("copy", ""), "copied": copied}
        if acts.get("open"):
            # The user's own browser (or mail program, for mailto:) - not
            # this application's window, where they are signed in nowhere.
            if not webbrowser.open(acts["open"]):
                start(acts["open"])
            return {"opened": item["kind"], "whole": acts.get("whole", True),
                    **({"copied": copied} if item["kind"] == "form" else {})}
        if acts.get("ics"):
            folder = app.paths.data_dir / "handed"
            folder.mkdir(parents=True, exist_ok=True)
            file = folder / f"{run['id']}-{at}.ics"
            file.write_text(handed.ics(item), encoding="utf-8", newline="")
            start(str(file))
            return {"opened": "event", "file": str(file)}
        if acts.get("path"):
            found = app.work.readable_by(run["id"], acts["path"])
            if found is None:
                raise ApiError("it is no longer there", 404)
            if found.is_dir() or not runs_as_program(found):
                start(str(found))
                return {"opened": str(found)}
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", f"/select,{found}"])
            return {"shown": str(found)}
        # AN ANSWER, A TEXT: opened where it is read whole - the note on the
        # desktop, published above, to read, change, save and copy (the
        # user, 2026-11-02: "deliverable为什么不能从Work assigned直接打开").
        if item["kind"] in ("answer", "text"):
            return {"opened": "note", "kind": item["kind"]}
        raise ApiError("there is nothing to open: copy it", 409)

    def _open_run_folder(run_id: str) -> Any:
        """A WORK'S OWN FOLDER, OPENED IN FRONT (the user, 2026-11-08: "所有的work status的细节都会有open
        folder的选项 ... 所以我总可以看细节的时候看到"): everything it made and wrote, whatever it
        handed over."""
        from pathlib import Path

        from ..platform_layer.front_folder import opened_in_front
        rows = app.db.query("SELECT folder FROM work_runs WHERE id = ?", (str(run_id),))
        folder = Path(str(rows[0]["folder"])) if rows and rows[0]["folder"] else None
        if folder is None or not folder.is_dir():
            raise ApiError("its folder is not there any more", 404)
        opened_in_front(folder)
        return {"opened": str(folder)}
    app.open_run_folder = _open_run_folder

    @route("POST", "/api/work/folder")
    def work_folder(request: Any) -> Any:
        return _open_run_folder(str(request.require("run")))

    @route("POST", "/api/work/handed/folder")
    def work_handed_folder(request: Any) -> Any:
        """THE DELIVERABLES' FOLDER, ALWAYS BESIDE "OPEN" (the user, 2026-12-08: "固定给一个打开deliverable文件夹的选项(in
        addition to open file)"): the deliverables/ folder the handed thing is in - else the folder it is in - else the
        run's own deliverables/, else the run's folder. Only a folder of that run's; opened in front, nothing run."""
        from pathlib import Path
        from ..platform_layer.front_folder import opened_in_front
        run = app.work.run(str(request.require("run")))
        if run is None:
            raise ApiError("no such run", 404)
        items = (run.get("plan") or {}).get("handed") or []
        at = request.int_param("n", 0)
        item = items[at] if 0 <= at < len(items) and isinstance(items[at], dict) else {}
        places: List[Path] = []
        path = str(item.get("path") or "")
        if path:
            place = Path(path)
            up = next((one for one in [place, *place.parents] if one.name.lower() == "deliverables"), None)
            places += [up] if up is not None else []
            places.append(place if item.get("kind") == "folder" else place.parent)
        if run.get("folder"):
            places += [Path(str(run["folder"])) / "deliverables", Path(str(run["folder"]))]
        for one in places:
            found = app.work.readable_by(run["id"], str(one))
            if found is not None and Path(found).is_dir():
                opened_in_front(Path(found))
                return {"opened": str(found)}
        raise ApiError("its folder is not there any more", 404)

    # OPENED AGAIN FROM ITS NOTE ON THE DESKTOP (the user, 2026-11-08: "在to do help panel里重新打开
    # deliverable的东西"): the same act, no note put up again over itself.
    app.open_handed = lambda run_id, n, how="": _open_handed(str(run_id), int(n), how,
                                                             announce=False)
    # ONE ITEM'S PANEL, opened from its project's: its own kind, the project's left where it is.
    app.handed_note_of = lambda run_id, n: _open_handed(str(run_id), int(n), only_note=True,
                                                        scope="todo")
    # ONE ITEM'S NOTE, HANDED BACK - put up nowhere: the project's panel shows it below its own part.
    app.handed_told = lambda run_id, n: _open_handed(str(run_id), int(n), only_note=True,
                                                     announce=False, scope="todo")["note"]

    @route("GET", "/api/work/handed/recent")
    def work_handed_recent(_request: Any) -> Any:
        """WHAT WAS HANDED OVER LATELY, FOR THE INSTRUCTIONS TAB (notes.js sideHandedList; the user, 2026-11-23: "现在
        instruction打开就一条黑框呀" - opened from its tab, it had nothing in it): the newest 15 told, each with its
        things to open (their instructions: /api/work/handed/open)."""
        out = []
        for row in app.db.query("SELECT title, created_at, metadata FROM notifications WHERE metadata LIKE ? "
                                    "ORDER BY created_at DESC LIMIT 15", ('%"delivered"%',)):
            try:
                meta = json.loads(row["metadata"] or "{}")
            except ValueError:
                continue
            delivered = meta.get("delivered") if isinstance(meta, dict) else None
            if isinstance(delivered, dict) and delivered.get("run"):
                out.append({"title": str(row["title"] or ""), "at": str(row["created_at"] or ""),
                            "run": str(delivered["run"]), "items": list(delivered.get("items") or [])[:6]})
        return {"handed": out}

    @route("GET", "/api/work/ongoing")
    def work_ongoing(_request: Any) -> Any:
        """THE ONGOING WORK TAB (notes.js sideOngoingList; the user, 2026-11-23: "有一个ongoing work panel (在sidebar上),
        里面显示每个chat里打开的ongoing work"): every piece of work started from a chat, newest first, where it stands and,
        done, what it made - from its own records (agent/work/chat_work.py)."""
        works = getattr(app, "chat_work", None)
        if works is None:
            return {"works": [], "running": 0, "finished": 0}
        # HOW LONG IT TOOK, EACH PART (the user, 2026-12-08: "加载个work 这么慢" - "先量"): in a Debugger build only, in
        # the log and to the page (notes.js sideOngoingList, which says it with its own times); else nothing of it.
        began = time.perf_counter()
        said = works.ongoing()
        timing = said.pop("_timing", None) or {}
        if debugger_built_in:
            timing["total_ms"] = round((time.perf_counter() - began) * 1000, 1)
            timing["kb"] = round(len(json.dumps(said, ensure_ascii=False, default=str).encode("utf-8")) / 1024, 1)
            log.info("work list served: %s", ", ".join(f"{key} {value}" for key, value in timing.items()))
            said["timing"] = timing
        return said

    @route("GET", "/api/work/tasks")
    def work_tasks(_request: Any) -> Any:
        """THE TASKS ASKED IN THE CHAT, STILL GOING (agent/work/chat_work.py `tasks`; the user, 2026-11-29): a button each
        under the side panel's collapse tab."""
        works = getattr(app, "chat_work", None)
        return {"tasks": works.tasks() if works is not None else []}

    @route("GET", "/api/work/tasks/one")
    def work_task_one(request: Any) -> Any:
        """A task's progress, read only, as a command line shows it - its run's lines after `since`."""
        works = getattr(app, "chat_work", None)
        said = works.progress(str(request.require("id")), since=request.int_param("since", 0)) \
            if works is not None else None
        if said is None:
            raise ApiError("no such task", 404)
        return said

    @route("POST", "/api/work/tasks/say")
    def work_task_say(request: Any) -> Any:
        """WORDS TYPED IN A TASK'S PANEL (agent/work/chat_work.py `say`; the user, 2026-11-30: "用户可以直接回复打字") -
        behind the key or the sign-in cookie, as every press of theirs; they never approve a click asked."""
        works = getattr(app, "chat_work", None)
        if works is None:
            raise ApiError("no such task", 404)
        said = works.say(str(request.require("id")), str(request.get("words") or ""))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/work/tasks/interrupt")
    def work_task_interrupt(request: Any) -> Any:
        """ITS RUN STOPPED NOW FROM ITS PANEL (the user, 2026-11-30: "可以随时中断")."""
        works = getattr(app, "chat_work", None)
        if works is None:
            raise ApiError("no such task", 404)
        said = works.interrupt(str(request.require("id")))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    # ITS RESOURCES (agent/work/chat_work.py `resources_add`; the user, 2026-12-09: "在交流框左边，有一个resource panel" -
    # "剩下可以用户自己添加 ... 拉进去，就代表加上了这个item的链接"): links the user put in, for the user to open.
    def _task_works() -> Any:
        works = getattr(app, "chat_work", None)
        if works is None:
            raise ApiError("no such task", 404)
        return works

    @route("POST", "/api/work/tasks/resources/add")
    def work_task_resources_add(request: Any) -> Any:
        """{"id", "items": [{"path"} | {"url", "name"}]} - each file, folder or page dropped in its panel."""
        said = _task_works().resources_add(str(request.require("id")), request.get("items") or [])
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("POST", "/api/work/tasks/resources/remove")
    def work_task_resources_remove(request: Any) -> Any:
        said = _task_works().resources_remove(str(request.require("id")), request.int_param("n", -1))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("POST", "/api/work/tasks/resources/place")
    def work_task_resources_place(request: Any) -> Any:
        """{"id", "slots": [the place of each of its resources, from the foot up]}"""
        said = _task_works().resources_place(str(request.require("id")), request.get("slots"))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/work/tasks/resources/rename")
    def work_task_resources_rename(request: Any) -> Any:
        """{"id", "n" (-1: its work directory), "name"} - named so in its panel; no name, its own again."""
        said = _task_works().resources_rename(str(request.require("id")), request.int_param("n", -2),
                                              str(request.get("name") or ""))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("GET", "/api/work/tasks/resources/icon")
    def work_task_resources_icon(request: Any) -> Any:
        """?id=&n= (-1: its work directory): its own icon, as the desktop shows it - of one the user put in alone,
        never of a path asked for. 404: the page shows its own sign."""
        found = _task_works().resource_icon(str(request.require("id")), request.int_param("n", -2))
        if not found:
            raise ApiError("no icon", 404)
        return Raw(found, "image/png")

    @route("POST", "/api/work/tasks/resources/open")
    def work_task_resources_open(request: Any) -> Any:
        """The nth of its resources opened in front - a folder in the file manager, a file in its program, a program or a
        shortcut started (a script shown in its folder instead), a page in the user's own browser."""
        from ..platform_layer.front_folder import opened_in_front
        place = _task_works().resource_place(str(request.require("id")), request.int_param("n", -1))
        if place.get("error"):
            raise ApiError(place["error"], 404)
        if place["kind"] == "url":
            import webbrowser
            return {"opened": bool(webbrowser.open(place["target"]))}
        try:
            opened_in_front(place["target"], select=bool(place.get("select")), program=bool(place.get("program")))
        except OSError as exc:                       # no program for it, its start called off (Windows' own question)
            raise ApiError(f"it could not be opened: {exc.strerror or exc}", 409)
        return {"opened": place["target"], "program": bool(place.get("program"))}

    @route("POST", "/api/work/tasks/workdir")
    def work_task_workdir(request: Any) -> Any:
        """ITS WORK DIRECTORY, the fixed last of its resources: its run's folder, opened in front."""
        from ..platform_layer.front_folder import opened_in_front
        folder = _task_works().workdir(str(request.require("id")))
        if not folder:
            raise ApiError("its work has no folder yet", 404)
        opened_in_front(folder)
        return {"opened": folder}

    @route("POST", "/api/work/tasks/close")
    def work_task_close(request: Any) -> Any:
        """ITS PROGRESS CLOSED - by the user alone (the user, 2026-11-29: "只能用户自己关掉"; "只是不看progress, 不是删掉
        work"): its button gone, the work going on."""
        works = getattr(app, "chat_work", None)
        return {"closed": bool(works.close_panel(str(request.require("id")))) if works is not None else False}

    @route("POST", "/api/work/tasks/show")
    def work_task_show(request: Any) -> Any:
        """Its progress shown again - a link in the chat ("See its progress")."""
        works = getattr(app, "chat_work", None)
        ident = works.show_panel(str(request.get("id") or ""), str(request.get("thing") or "")) if works else ""
        if not ident:
            raise ApiError("no such task", 404)
        return {"shown": ident}

    @route("POST", "/api/work/ongoing/seen")
    def work_ongoing_seen(_request: Any) -> Any:
        """The Work tab opened: what is done counted as seen, its red count gone (the user, 2026-11-25)."""
        works = getattr(app, "chat_work", None)
        return {"seen": works.seen() if works is not None and hasattr(works, "seen") else 0}

    @route("GET", "/api/work/ongoing/one")
    def work_ongoing_one(request: Any) -> Any:
        """One of them opened: what was asked, its steps, its references judged, its deliverables - or a one-click item
        (agent/work/waiting_items.py, "oc_..."): its explanation, its button or steps; either with its own chat."""
        ident = str(request.require("id"))
        # NO ONE-CLICK ITEM OPENED ANY MORE (the user, 2026-11-30: "整个去掉").
        works = getattr(app, "chat_work", None)
        said = works.one(ident) if works is not None and not ident.startswith("oc_") else None
        if said is None:
            raise ApiError("no such work", 404)
        return said

    @route("POST", "/api/work/ongoing/stop")
    def work_ongoing_stop(request: Any) -> Any:
        """AN ANSWER COUNTING DOWN, STOPPED BY THE USER (its Stop, Esc - the user, 2026-11-24: "有停的快捷键button, 点了就停止，
        不需要调用模型反应"): dropped at once, in code, no model asked - `id`, or every one counting in `conversation`."""
        items = getattr(app, "ongoing_items", None)
        if items is None:
            return {"stopped": []}
        return {"stopped": items.stop(str(request.get("id") or ""), str(request.get("conversation") or ""))}

    @route("POST", "/api/work/activity/act")
    def work_activity_act(request: Any) -> Any:
        """A BUTTON ON A WORK CARD THAT WAITS FOR THE USER (the user, 2026-11-26: "这些waiting for you, 我应该都有选项让我
        怎么操作吧"): answer (its choice or words), not_needed, accept, changes (words), resume."""
        works = getattr(app, "chat_work", None)
        if works is None:
            raise ApiError("the Work panel is not ready", 409)
        said = works.act(str(request.require("id")), str(request.require("action")), str(request.get("text") or ""))
        if not said.get("done"):
            raise ApiError(str(said.get("said") or "it could not be done"), 409)
        return said

    @route("POST", "/api/work/ongoing/remove")
    def work_ongoing_remove(request: Any) -> Any:
        """TAKEN OUT OF THE WORK PANEL BY THE USER - the one way anything leaves it (the user, 2026-11-26: "work panel只有
        用户explicitly 移除才移除"): an activity (wa_...) or a work started from the chat. Nothing of the work changes."""
        ident = str(request.require("id"))
        works = getattr(app, "chat_work", None)
        if ident.startswith("wa_") and works is not None and works.held(ident):
            # A TASK THAT WAITS IS THE AGENT'S TO END (the user, 2026-11-26: "这个不能手动关掉，只能让agent关掉").
            return {"removed": False, "why": "it waits on someone or something - the agent ends it when that comes"}
        if ident.startswith("wa_"):
            store = getattr(app, "work_activity", None)
            removed = bool(store is not None and store.remove(ident))
        else:
            works = getattr(app, "chat_work", None)
            removed = bool(works is not None and works.remove(ident))
        if not removed:
            raise ApiError("no such thing in the Work panel", 404)
        return {"removed": ident}

    @route("POST", "/api/work/ongoing/restore")
    def work_ongoing_restore(request: Any) -> Any:
        """PUT BACK FROM THE WORK PANEL'S TRASH (the user, 2026-11-26: "清掉的东西保存3天，这样可以误删了resume")."""
        ident = str(request.require("id"))
        if ident.startswith("wa_"):
            store = getattr(app, "work_activity", None)
            restored = bool(store is not None and store.restore(ident))
        else:
            works = getattr(app, "chat_work", None)
            restored = bool(works is not None and works.restore(ident))
        if not restored:
            raise ApiError("not in the trash", 404)
        return {"restored": ident}

    @route("POST", "/api/work/ongoing/done")
    def work_ongoing_done(request: Any) -> Any:
        """A STEPS ITEM'S DONE, PRESSED BY THE USER (the user, 2026-11-24: "给我什么操作让我做"): marked done, the work told."""
        items = getattr(app, "ongoing_items", None)
        if items is None:
            raise ApiError("no such item", 404)
        return items.done(str(request.require("id")))

    @route("POST", "/api/work/ongoing/chat")
    def work_ongoing_chat(request: Any) -> Any:
        """AN ONGOING WORK ITEM'S OWN CHAT (the user, 2026-11-24: "我在ongoing work 里, 也有一个chat我是可以问的"; "本质上这个
        explanation也是有full 权限的chat"): the main chat's own turn, in its own conversation, from its context."""
        items = getattr(app, "ongoing_items", None)
        if items is None:
            raise ApiError("no such work", 404)
        app.side_last_said = time.monotonic()                # the user is talking (app `_chat_seconds`)
        try:
            return items.chat(str(request.require("ref")), str(request.get("message") or ""),
                              str(request.get("mode") or "quick"))
        except LookupError:
            raise ApiError("no such work", 404)
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    @route("POST", "/api/work/handed/note")
    def work_handed_note(request: Any) -> Any:
        """WHAT IT MADE'S INSTRUCTIONS PANEL, alone (the user, 2026-11-08: "task level 的what it made,
        要加一个打开task level to do instruction panel"): the note on the desktop, nothing opened."""
        # QUIET (the user, 2026-11-26: "现在你切换item的时候感觉很卡"): read for the panel that asked - drawn from this
        # answer, no event sent round for every page to draw it again.
        run_id, at = str(request.get("run") or ""), request.int_param("n", 0)
        thing = str(request.get("thing") or "")
        record = getattr(app, "work_record", None)
        if thing and record is not None:
            # A THING'S ONE LINK (agent/work_stage/work_record.py; the user, 2026-12-01: "永远是一个链接，但是东西是会变的"):
            # the newest of what still matters, whichever run handed it.
            newest = record.newest(thing)
            if newest is not None:
                run_id, at = newest
        if not run_id:
            raise ApiError("it handed over nothing yet", 404)
        return _open_handed(run_id, at, only_note=True,
                            every=bool(request.get("all")), folder=bool(request.get("folder")),
                            announce=not bool(request.get("quiet")))

    @route("GET", "/api/usage/budget")
    def usage_budget_status(_request: Any) -> Any:
        """THE SUBSCRIPTION'S ROOM (models/usage_budget.py): what is kept for the user, the level, and each window's
        share used and when it resets - as Claude Code says it."""
        budget = getattr(app, "usage_budget", None)
        if budget is None:
            raise ApiError("not kept here", 404)
        # WHETHER IT HOLDS ANYTHING NOW (the side panel's bar, notes.js sideUsageBar; 2026-11-22): the room is kept for
        # the calls of a provider whose plan is read (usage_budget.PLAN_KEPT - Claude Code, Google Antigravity; the
        # user, 2026-11-23) - the first model on the list (models/manager.py ModelManager._held), and said of its plan.
        from ..models.usage_budget import PLAN_KEPT
        try:
            chain = app.models.chain() if hasattr(app.models, "chain") else []
            first = str(getattr(chain[0], "provider_id", "")) if chain else ""
        except Exception:
            first = ""
        said = budget.status(provider=first) if first in PLAN_KEPT else budget.status()
        said["applies"] = first in PLAN_KEPT
        named = app.models.provider(first) if first else None
        said["provider_name"] = str(getattr(named, "display_name", "") or first)
        return said

    @route("GET", "/api/usage/classes")
    def usage_by_class(request: Any) -> Any:
        """WHERE THE TOKENS WENT, PER CLASS (common/modules.py by_class; the user, 2026-11-22, the redesign's section 39:
        "the usage panel shows calls / input / cache read / output / cost / tier per class" - "work sessions ALSO per
        project"): over the last ?hours= (a week by default) - each project's work sessions by the runs the work stage
        kept for it."""
        from ..common.modules import by_class
        hours = max(1, min(24 * 90, request.int_param("hours", 168)))
        runs: Dict[str, str] = {}
        titles: Dict[str, str] = {}
        stage = getattr(app, "work_stage", None)
        try:
            for one in (stage.sessions.all() if stage is not None else []):
                project = str(one.get("project") or "")
                if not project:
                    continue
                titles[project] = str(one.get("title") or project)
                for run in list(one.get("runs") or []) + [one.get("run")]:
                    if run:
                        runs[str(run)] = project
        except Exception:
            log.debug("the work sessions' runs could not be read for the usage panel", exc_info=True)
        return by_class(app.db, hours, config=app.config, runs=runs, titles=titles)

    @route("POST", "/api/usage/budget")
    def usage_budget_set(request: Any) -> Any:
        # NO PLAN TO CHOOSE (the user, 2026-11-22: "不要让用户自己选套餐"): only what the user keeps for themselves.
        if request.get("keep_for_me") is not None:
            app.config.set("usage_keep_for_me", max(0, min(90, int(request.get("keep_for_me")))))
        # SMART TOKEN PROTECTION ON OR OFF (the user, 2026-12-01) - on unless turned off
        if request.get("protecting") is not None:
            app.config.set("usage_protection", bool(request.get("protecting")))
        return app.usage_budget.status()

    @route("POST", "/api/markup/start")
    def markup_start(request: Any) -> Any:
        """THE SCREEN TO MARK UP (ui/annotate.py; the user, 2026-11-22): the overlay opened by the desktop. `button`: how
        far down the side panel its button is (0-1) - the tools put beside it."""
        start = getattr(app, "start_markup", None)
        if not callable(start):
            raise ApiError("the screen cannot be marked up here", 404)
        try:
            down = float(request.get("button")) if request.get("button") is not None else None
        except (TypeError, ValueError):
            down = None
        start(button=down)
        return {"started": True}

    @route("POST", "/api/work/handed/save")
    def work_handed_save(request: Any) -> Any:
        """WHAT WAS HANDED OVER, CHANGED IN THE SIDE PANEL'S INSTRUCTIONS AND SAVED (notes.js sideHandedPane)."""
        said = app.work.save_handed(str(request.require("run")), request.int_param("n", 0), str(request.get("text") or ""))
        if isinstance(said, dict) and said.get("error") == "going":
            raise ApiError("It is working on it again - save once it is done; copy it so it is not lost", 409)
        return {"saved": said is not None}

    @route("POST", "/api/work/handed/ticks")
    def work_handed_ticks(request: Any) -> Any:
        """WHAT WAS TICKED OF WHAT TO CHECK, KEPT (as the desktop card keeps it: handed.ticked.<run>.<n>)."""
        n = str(request.get("n") if request.get("n") == "project" else request.int_param("n", 0))
        key = f"handed.ticked.{request.require('run')}.{n}"
        ticked = [str(one) for one in request.get("ticked") or []][:100]
        app.db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (key, json.dumps(ticked, ensure_ascii=False)))
        return {"ticked": ticked}

    @route("POST", "/api/work/handed/open")
    def work_handed_open(request: Any) -> Any:
        """What a run handed over, opened for the user (`_open_handed`)."""
        return _open_handed(str(request.require("run")), request.int_param("n", 0),
                            str(request.get("how") or ""))

    # -- the Experience debugger: the same work done three ways ---------------
    # Its projects are never the user's - never in Experience - and each way
    # of one is a unit of its own (see agent/work/debug_projects.py). A run
    # once started is any run: stopped, paused, followed and opened through
    # the /api/work routes above, which go by the run alone.
    def _debug_projects() -> Any:
        from ..agent.work.debug_projects import DebugProjects
        return DebugProjects(app.work)

    @route("GET", "/api/debugger/experience/projects")
    def debugger_experience_projects(_request: Any) -> Any:
        from ..agent.work.debug_projects import (NO_LIMITS, VARIANT_ABOUT,
                                                 VARIANT_FOLDERS, VARIANT_LABELS, VARIANTS)
        return {"projects": _debug_projects().projects(),
                "variants": [{"variant": one, "label": VARIANT_LABELS[one],
                              "about": VARIANT_ABOUT[one], "folder": VARIANT_FOLDERS[one]}
                             for one in VARIANTS],
                "limits": NO_LIMITS}

    @route("POST", "/api/debugger/experience/projects")
    def debugger_experience_project_change(request: Any) -> Any:
        """create {name, description, folder} - the three subfolders made in
        it; the instruction is given when a way starts; update {id, name?,
        description?}; remove {id} - its records, never its files; clear
        {id, variant} - everything that one way wrote in its folder, and its
        runs, gone: its folder stays, empty, and the other two ways and the
        project as they are; clear_all {id} - the three ways cleared so, all
        or none (not while any goes); new_try {id} - the next try, its own
        folder and three ways, blind to every other try; use_try {id, try} -
        which try is shown and started from; remove_try {id} - that try's
        folder, everything in it, its runs and its sessions, deleted;
        leave_out {id, add?, remove?} - a folder whose learned experience the
        full way is not given (nor any way reads), or no longer."""
        projects = _debug_projects()
        action = str(request.get("action") or "create")
        if action == "create":
            said = projects.create(str(request.get("name") or ""),
                                   str(request.get("description") or ""),
                                   str(request.get("instruction") or ""),
                                   str(request.get("folder") or ""))
        elif action == "update":
            said = projects.update(str(request.require("id")), name=request.get("name"),
                                   description=request.get("description"),
                                   instruction=request.get("instruction"))
        elif action == "remove":
            said = projects.remove(str(request.require("id")))
        elif action == "clear":
            said = projects.clear(str(request.require("id")),
                                  str(request.require("variant")))
        elif action == "clear_all":
            said = projects.clear_all(str(request.require("id")))
        elif action == "new_try":
            # The next try, blind to every other, and shown.
            said = projects.new_try(str(request.require("id")))
        elif action == "use_try":
            said = projects.use_try(str(request.require("id")), request.require("try"))
        elif action == "remove_try":
            # The try shown, its folder and all in it, deleted (confirmed on
            # the page first).
            said = projects.remove_try(str(request.require("id")))
        elif action == "leave_out":
            said = projects.set_leave_out(str(request.require("id")), add=request.get("add"),
                                          remove=request.get("remove"))
        else:
            raise ApiError("action is create, update, remove, clear, clear_all, new_try, "
                           "use_try, remove_try or leave_out", 400)
        if said.get("error"):
            raise ApiError(said["error"], 404 if said["error"] == "no such project" else 400)
        return said

    @route("GET", "/api/debugger/experience/leave_out")
    def debugger_experience_leave_out(request: Any) -> Any:
        """The folders whose learned experience a project's full way is not
        given - its own and those named for it - with what Claude Code and
        Codex kept of work in each, and how many cases that leaves out."""
        said = _debug_projects().leave_out_view(str(request.require("project")))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("POST", "/api/debugger/experience/start")
    def debugger_experience_start(request: Any) -> Any:
        """One way of a project started, with the instruction given now -
        with no limit unless one is given."""
        said = _debug_projects().start(str(request.require("project")),
                                       str(request.require("variant")),
                                       limits=request.get("limits") or {},
                                       packages=request.get("packages"),
                                       instruction=request.get("instruction"),
                                       sound=request.get("sound"))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("POST", "/api/debugger/experience/continue")
    def debugger_experience_continue(request: Any) -> Any:
        """One way's run carried on: with words (what to change from here),
        from a version, with new limits - none unless given."""
        from ..agent.work.debug_projects import parse_unit
        from ..agent.work.runner import INSTRUCTION_CHARS
        run = app.work.run(str(request.require("run")))
        if run is None:
            raise ApiError("no such run", 404)
        parsed = parse_unit(run["unit_id"])
        if parsed is None:
            raise ApiError("that run is not one of the Work debugger's", 409)
        project = str(request.get("project") or parsed[0])
        variant = str(request.get("variant") or parsed[1])
        words = str(request.get("words") or request.get("instruction") or "")
        said = _debug_projects().continue_run(
            project, variant, run["id"], words=words.strip()[:INSTRUCTION_CHARS],
            from_version=str(request.get("from_version") or ""),
            limits=request.get("limits") or {}, packages=request.get("packages"),
            sound=request.get("sound"))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("GET", "/api/debugger/experience/runs")
    def debugger_experience_runs(request: Any) -> Any:
        """One way's runs - each as /api/work/runs gives a run - and, while
        it waits for room to start, how it waits."""
        project, variant = str(request.require("project")), str(request.require("variant"))
        return {"runs": _debug_projects().runs(project, variant),
                "waiting": _debug_projects().waiting(project, variant)}

    @route("POST", "/api/debugger/experience/unwait")
    def debugger_experience_unwait(request: Any) -> Any:
        """A way waiting for room, not started after all."""
        said = _debug_projects().unwait(str(request.require("project")),
                                        str(request.require("variant")))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        return said

    @route("GET", "/api/debugger/experience/tree")
    def debugger_experience_tree(request: Any) -> Any:
        """One way's own tree of cards and stages - as /api/work/tree gives a
        work's - so the debugger shows how its stages evolve as the
        Experience tab does. /api/work/tree finds its unit through the
        experience service, which knows nothing of the debugger's ways: the
        way is found here, through its project."""
        unit = _debug_projects().unit(str(request.require("project")),
                                      str(request.require("variant")))
        if unit is None:
            raise ApiError("no such project or way", 404)
        return app.work.tree(unit)

    @route("GET", "/api/experience/workspaces")
    def experience_workspaces(_request: Any) -> Any:
        return {"workspaces": app.experience.store.workspaces()}

    @route("POST", "/api/experience/workspaces")
    def experience_workspace_set(request: Any) -> Any:
        """Add a folder as a project; correct a project's folder; or remove
        one - its stages stay, it is not read again."""
        experience = app.experience
        unit = str(request.get("unit") or "").strip()
        path = str(request.get("path") or "").strip()
        if request.get("remove") and unit:
            experience.store.drop_workspace(unit)
            return {"removed": unit}
        if not path:
            raise ValueError("a folder is needed")
        try:
            if unit:
                from pathlib import Path as _Path
                folder = _Path(path).expanduser().resolve()
                if not folder.is_dir():
                    raise ValueError(f"not a folder: {folder}")
                held = experience.store.set_workspace(unit, str(folder), "chosen")
            else:
                held = experience.add_directory(path)
        except ValueError as exc:
            return {"error": str(exc)}
        return {"workspace": held}

    @route("GET", "/api/experience/prompts")
    def experience_prompts(request: Any) -> Any:
        """What the stage writer was given for a piece of work, call by call,
        whole: the system prompt, every message and round, and the answer."""
        experience = _experience_of(request)
        if request.get("id"):
            return {"prompt": experience.store.prompt(str(request.get("id")))}
        if request.get("unit"):
            return {"prompts": experience.store.prompts(str(request.get("unit")))}
        # Every piece of work's, listed without their text.
        names = {one["unit_id"]: one["name"]
                 for one in experience.store.workspaces() if one.get("name")}
        try:
            names.update({one["id"]: one["name"] for one in experience.units(leisure=True)})
        except Exception:        # pragma: no cover - names are a nicety
            pass
        units: Dict[str, Any] = {}
        for row in experience.store.prompt_index():
            row["written_by"] = json.loads(row.get("written_by") or "{}")
            units.setdefault(row["unit_id"], {
                "id": row["unit_id"], "name": names.get(row["unit_id"], row["unit_id"]),
                "prompts": []})["prompts"].append(row)
        return {"units": list(units.values())}

    @route("GET", "/api/experience/projects")
    def experience_projects(_request: Any) -> Any:
        """The projects the user made of their folders: each with when it was
        last processed, how many stages it has, and how its processing is
        going if it is."""
        experience = app.experience
        out = []
        for one in experience.store.workspaces(origin="chosen"):
            stages = experience.store.stages([one["unit_id"]])
            out.append({"id": one["unit_id"], "name": one["name"],
                        "paths": one["paths"], "summary": one["summary"],
                        "description": description_of(one),
                        "processed_until": one["processed_until"],
                        "processing_until": one.get("processing_until") or "",
                        "stages": len(stages),
                        "progress": dict(experience.project_progress.get(
                            one["unit_id"], {}))})
        return {"projects": out}

    @route("POST", "/api/experience/projects")
    def experience_project_change(request: Any) -> Any:
        """Make a project of folders, change its folders, change what the
        user says it is for (update: description, and name if given),
        remove it, or process it - the first time or as an update."""
        experience = app.experience
        action = str(request.get("action") or "")
        unit = str(request.get("unit") or "")
        paths = [str(one).strip() for one in (request.get("paths") or [])
                 if str(one).strip()]
        try:
            if action == "create":
                return {"project": experience.create_project(
                    str(request.get("name") or ""), paths,
                    str(request.get("description") or ""))}
            if action == "update" and unit:
                held = experience.store.set_description(
                    unit, str(request.get("description") or ""),
                    name=request.get("name"))
                if held is None:
                    raise ValueError("no such project")
                return {"project": dict(held, description=description_of(held))}
            if action == "set" and unit:
                # A project is its folders: the last one is not taken away.
                if not paths:
                    raise ValueError("a project needs at least one folder")
                for one in paths:
                    from pathlib import Path as _Path
                    if not _Path(one).expanduser().is_dir():
                        raise ValueError(f"not a folder: {one}")
                experience.store.set_paths(
                    unit, [str(__import__("pathlib").Path(one).expanduser().resolve())
                           for one in paths],
                    name=request.get("name"))
                return {"project": experience.store.workspace(unit)}
            if action == "remove" and unit:
                experience.store.drop_workspace(unit)
                return {"removed": unit}
            if action == "process" and unit:
                return {"started": experience.process_project(unit)}
            if action == "resume" and unit:
                return {"started": experience.process_project(unit, resume=True)}
        except ValueError as exc:
            return {"error": str(exc)}
        return {"error": "nothing to do"}

    # THE STATE HEARTBEAT'S ROUTES (/api/state_heartbeat, its picture, rounds, sandbox, tasks and projects) went with it
    # (the user, 2026-11-28: "那你要把旧的停掉呀").

    @route("GET", "/api/projects/picture")
    def project_picture(request: Any) -> Any:
        """ONE WORK PROJECT'S PICTURE AND THE SUMMARY OF ITS CONTEXT, read only - the Overview's (heartbeat/pictures/;
        the user, 2026-11-22)."""
        pictures = getattr(app, "project_pictures", None)
        if pictures is None:
            raise ApiError("the project pictures are not kept here", 404)
        return pictures.view(str(request.require("id")))

    @route("GET", "/api/work_stage")
    def work_stage_view(_request: Any) -> Any:
        """THE WORK VIEW (agent/work_stage/; the user, 2026-11-22): the work scheduler's last round - each to-do, its
        class and why, what became of it - the work sessions, and the latest of the hand-off queue. Read only."""
        stage = getattr(app, "work_stage", None)
        if stage is None:
            raise ApiError("the work stage is not kept here", 404)
        return stage.view()

    # -------------------------------------------------------------- listener
    @route("GET", "/api/listener")
    def listener(_request: Any) -> Any:
        return app.listener.health()

    @route("GET", "/api/debugger/listener/wechat/conversations")
    def wechat_conversations(request: Any) -> Any:
        from ..debugger.listener import _safe
        return _safe(app.raw_store.wechat.list_conversations(request.int_param('limit',30)))

    @route("GET", "/api/debugger/listener/wechat/conversation")
    def wechat_conversation(request: Any) -> Any:
        try:
            result = app.raw_store.wechat.conversation(str(request.require('id')),
                        request.int_param('limit',200), request.get('before'))
        except ValueError as exc:
            raise ApiError(str(exc),400)
        if result is None:
            raise ApiError('No such captured WeChat conversation',404)
        from ..debugger.listener import _safe
        return _safe(result)

    @route("GET", "/api/events")
    def events(request: Any) -> Any:
        rows = app.raw_store.recent_events(
            limit=request.int_param("limit", 100),
            application=request.get("application"),
            event_type=request.get("event_type"),
        )
        return {"events": [e.to_dict() for e in rows]}

    @route("GET", "/api/edits")
    def edits(request: Any) -> Any:
        rows = app.raw_store.recent_edits(limit=request.int_param("limit", 100),
                                          task_id=request.get("task_id"))
        return {"edits": [e.to_dict() for e in rows]}

    @route("POST", "/api/listener/ingest")
    def ingest(request: Any) -> Any:
        """External integrations push normalized events here (sections 24, 64)."""
        try:
            session = app.auth.authenticate(request.token, permission="ingest_events")
        except AuthenticationError as exc:
            raise ApiError(str(exc), 401) from exc
        provider_id = str(request.get("provider", "app_integration"))
        provider = None
        for candidate in app.listener._providers.values():  # noqa: SLF001 - manager lookup
            if candidate.provider_id == provider_id:
                provider = candidate
                break
        if provider is None or not hasattr(provider, "accept"):
            raise ApiError(f"unknown ingest provider {provider_id}", 404)
        payloads = request.get("events") or [request.body]
        accepted = []
        for payload in payloads:
            event = provider.accept(payload, agent_id=session.application_id)
            accepted.append(event.id)
        return {"accepted": accepted}

    # --------------------------------------------------------- notifications
    @route("GET", "/api/notifications")
    def notifications(request: Any) -> Any:
        rows = app.notifications.recent(
            limit=request.int_param("limit", 50),
            unread_only=str(request.get("unread", "false")).lower() == "true")
        part_of: Dict[str, Any] = {}             # (what it was part of went with the grouping, 2026-11-28)
        from ..common.interface_words import shown as in_their_words
        from ..common.notifications import told_from, what_set_it_off
        return {
            "notifications": [dict(one, associated=part_of.get(one["id"], []),
                                   trigger=in_their_words(told_from(one.get("metadata")), app.config)
                                   + (f" - {what_set_it_off(one.get('metadata'))}"
                                      if what_set_it_off(one.get("metadata")) else ""))
                              for one in rows],
            # How long "Remind me in ..." waits, so the button can say it.
            "remind_later_minutes": app.REMIND_LATER_MINUTES,
            # A blocker holds every reminder: they wait, unread, until it is over.
            "blocked": app.activity.blocker,
        }

    @route("GET", "/api/notifications/picture")
    def notifications_picture(request: Any) -> Any:
        """The picture a notification came with, kept here when it was made."""
        shown = app.notifications.get(str(request.require("id"))) or {}
        path = app.notification_picture((shown.get("metadata") or {}).get("picture"))
        if path is None:
            raise ApiError("no picture", 404)
        return Raw(path.read_bytes(), "image/png")

    @route("GET", "/api/debugger/languages")
    def debugger_languages(_request: Any) -> Any:
        """The Language debugger: each model output, and the language it is
        told to write in - English, the display language, mixed, or not said
        (common/output_languages.py)."""
        from ..common.languages import display_language, name_of
        from ..common.output_languages import described
        code = display_language(app.config)
        return described(f"{name_of(code)} ({code})", db=app.db, days=7)

    @route("POST", "/api/lessons/learn")
    def lessons_learn(_request: Any) -> Any:
        """Learn now: what is due - the work's lessons alone (the user, 2026-11-22) - without
        waiting for the end of the next learning update."""
        from ..common.observability import started
        due = app.lessons.due()
        app.lessons.learn_now()
        # Learned with the button: its calls the user's while it learns.
        started.while_running(("lessons_",), app.lessons.learning_now)
        return {"started": True, "due": due}

    @route("POST", "/api/lessons/rule")
    def lessons_rule(request: Any) -> Any:
        """The user's say over one learned lesson: confirm it (a lesson now),
        reject it (never again), pin it (never weakened by itself), unpin
        it, or edit its words."""
        try:
            said = app.lessons.set_state(str(request.require("id")),
                                         str(request.require("op")),
                                         str(request.get("statement") or ""))
        except ValueError as exc:
            raise ApiError(str(exc), 400) from exc
        if said is None:
            raise ApiError("lesson not found", 404)
        return said

    @route("POST", "/api/lessons/delete")
    def lessons_delete(request: Any) -> Any:
        """Delete one lesson; it is no longer given to the agent."""
        kind = str(request.get("kind") or "notifications")
        if kind == "connections":
            if not app.connections.forget_action(str(request.require("id"))):
                raise ApiError("lesson not found", 404)
            return {"deleted": True}
        if kind != "notifications":
            raise ApiError("unknown kind of lesson")
        if not app.calendar_nature.forget(str(request.require("id"))):
            raise ApiError("lesson not found", 404)
        return {"deleted": True}

    # ------------------------------------------------------ connections
    # THE USER'S CONNECTIONS (heartbeat/connections/): the people around
    # them, grouped in the Connections panel; each change the user makes is
    # one of their connection lessons, with its reason if they gave one.
    @route("GET", "/api/connections")
    def connections_list(_request: Any) -> Any:
        from ..heartbeat.connections.store import CLOSENESS, KEEP_ACTIONS
        store = app.connections
        people = store.people()
        counts = {row["person_id"]: row["n"] for row in app.db.query(
            "SELECT person_id, COUNT(*) AS n FROM connection_accounts GROUP BY person_id")}
        for person in people:
            person["accounts_count"] = counts.get(person["id"], 0)
        summary = store.lessons_summary()
        return {"people": people, "me": store.me(), "inbox": store.inbox("open"),
                # The spellings in use, for the boxes to suggest as one types.
                "labels": [one["name"] for one in store.names_in_use("label")],
                "orgs": [one["name"] for one in store.names_in_use("org")],
                "inbox_decided": store.inbox("decided", 20),
                # The usual relationships, then any other in use.
                "relationships": store.relationships_in_use(),
                "closeness": {str(k): v for k, v in CLOSENESS.items()},
                "sources": store.sources(),
                "progress": dict(app.connections_round.progress),
                # When the contacts are next looked up, and in which time zone (schedule.py).
                "schedule": app.connections_clock.status(),
                "deleted": len(store.people(include_deleted=True)) - len(people),
                "lessons": {"kept": len(store.actions("user", KEEP_ACTIONS)),
                            "most": KEEP_ACTIONS, "summarised": int(summary.get("covers") or 0)}}

    @route("POST", "/api/recommend/collection")
    def recommend_collection(request: Any) -> Any:
        """Keep something the agent said in the collection, or take it out ("keep": false) -
        by its id ("story"): one kept already is kept again as it was; one new is kept from the
        "title", "detail" and "url" given (agent/collection.py; the Newspaper it began in was
        taken out, 2026-11-22)."""
        from ..agent.collection import keep, kept_item, take_out
        story = str(request.require("story"))
        kept = kept_item(app.db, story)
        if request.get("keep", True) is False:
            said = take_out(app.db, story)
            # ADDED BY MISTAKE, TAKEN OUT AT ONCE (the user, 2026-11-25): neither learned from.
            mistake = getattr(app, "unlearn_mistake", None)
            if not (callable(mistake) and mistake(story)):
                app.learn_choice(dict(kept or {}, id=story), "taken_out")
        else:
            given = {key: str(request.get(key) or "").strip() for key in ("title", "detail", "url")}
            if kept is None and not given["title"]:
                raise ApiError("no such story", 404)
            item = kept if kept is not None else {key: value for key, value in given.items() if value}
            item = {key: value for key, value in item.items() if key != "id"}
            said = keep(app.db, story, item)
            if not said.get("again"):
                app.learn_choice(dict(item, id=story), "add_to_collection")
        app.collection_changed()
        return said

    @route("GET", "/api/collection")
    def collection_list(_request: Any) -> Any:
        """THE COLLECTIONS PANEL: what was kept, the newest first, in its groups."""
        items = app.collection_items()
        return {"items": items, "groups": _list_groups("collection", items)}

    @route("GET", "/api/connections/person")
    def connections_person(request: Any) -> Any:
        person = app.connections.get(str(request.require("id")), with_details=True)
        if person is None:
            raise ApiError("no such person", 404)
        # HOW THEY STOOD OVER TIME, AND WHAT PASSED WITH THEM (the user, 2026-12-01: "全加上")
        try:
            person["timeline"] = {field: app.connections.timeline(person["id"], field)
                                  for field in ("relationships", "affiliations")}
            person["passed"] = app.connections.passed(person["id"], 12)
        except Exception:
            log.debug("a person's timeline could not be read", exc_info=True)
        return person

    @route("POST", "/api/connections/timing")
    def connections_timing(request: Any) -> Any:
        """HOW LONG THE CONNECTIONS PANEL TOOK, IN THE LOG (app.js cxTimeNote; the user, 2026-12-02: "society ->
        connections 这么卡，切换人什么的都很卡" - "改B"): each person opened, each list read or drawn, each picture
        looked for, each moment the page held - milliseconds and counts only."""
        notes = [" ".join(str(one).split())[:300] for one in (request.get("notes") or [])[:120]]
        if notes:
            log.info("the Connections panel's timings:\n  %s", "\n  ".join(notes))
        return {"kept": len(notes)}

    @route("POST", "/api/connections/writing/forget")
    def connections_writing_forget(request: Any) -> Any:
        """One of the user's own messages kept with a contact, let go."""
        if not app.connections.forget_writing(str(request.require("id"))):
            raise ApiError("no such message", 404)
        return {"forgotten": str(request.require("id"))}

    @route("GET", "/api/connections/merge_preview")
    def connections_merge_preview(request: Any) -> Any:
        """What merging `other` into `id` would bring over - shown before the
        user confirms it."""
        try:
            return app.connections.merge_preview(str(request.require("id")),
                                                 str(request.require("other")))
        except KeyError as exc:
            raise ApiError(str(exc).strip("'"), 404)

    @route("GET", "/api/connections/avatar")
    def connections_avatar(request: Any) -> Any:
        """A person's picture, as the image it is."""
        store = app.connections
        path = store.avatar_path(store.get(str(request.require("id"))))
        if path is None:
            raise ApiError("no picture", 404)
        kinds = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif",
                 ".webp": "image/webp"}
        return Raw(path.read_bytes(), kinds.get(path.suffix.lower(), "image/png"))

    @route("POST", "/api/connections/avatar")
    def connections_avatar_fetch(request: Any) -> Any:
        """Look for a person's picture now, on their public profiles."""
        from ..heartbeat.connections.avatars import fetch_avatar
        said = fetch_avatar(app.connections, str(request.require("id")))
        return dict(said, person=app.connections.get(str(request.require("id"))))

    @route("GET", "/api/connections/lessons")
    def connections_lessons(_request: Any) -> Any:
        store = app.connections
        return {"actions": store.actions("user"), "summary": store.lessons_summary(),
                "deleted": [one for one in store.people(include_deleted=True)
                            if one["deleted"]]}

    @route("POST", "/api/connections/person")
    def connections_change(request: Any) -> Any:
        """add {name, fields...}, edit {id, fields...}, delete {id},
        restore {id}, merge {id, other} - each with an optional reason, and
        each one of the user's connection lessons."""
        store = app.connections
        action = str(request.get("action") or "")
        reason = str(request.get("reason") or "")
        fields = {key: request.get(key) for key in
                  ("relationship", "relationships", "closeness", "org", "role", "affiliations",
                   "profession", "professions", "location", "locations", "summary", "tags",
                   "aliases")
                  if request.get(key) is not None}
        try:
            if action == "add":
                person = store.add(str(request.require("name")), by="user", reason=reason,
                                   **fields)
                # With as many profile links as were given.
                for link in request.get("profiles") or []:
                    link = link if isinstance(link, dict) else {"url": str(link)}
                    if str(link.get("url") or link.get("handle") or "").strip():
                        store.add_profile(person["id"], str(link.get("url") or "").strip(),
                                          str(link.get("platform") or link.get("label") or ""),
                                          str(link.get("handle") or ""), by="user")
                return store.get(person["id"], with_details=True)
            ident = str(request.require("id"))
            if action == "edit":
                if request.get("name"):
                    fields["name"] = request.get("name")
                return store.edit(ident, by="user", reason=reason, **fields)
            if action == "delete":
                return store.delete(ident, by="user", reason=reason)
            if action == "restore":
                return store.restore(ident, by="user", reason=reason)
            if action == "merge":
                return store.merge(ident, str(request.require("other")), by="user",
                                   reason=reason)
            if action == "add_profile":
                return store.add_profile(ident, str(request.get("url") or "").strip(),
                                         str(request.get("platform") or request.get("label")
                                             or ""),
                                         str(request.get("handle") or ""), by="user",
                                         reason=reason)
            if action == "remove_profile":
                return store.remove_profile(ident, str(request.require("account")),
                                            by="user", reason=reason)
            if action == "move_account":
                # `id` is the person it goes to; `account`, the account.
                return store.move_account(str(request.require("account")), ident,
                                          by="user", reason=reason)
        except KeyError as exc:
            raise ApiError(str(exc).strip("'"), 404)
        except ValueError as exc:
            raise ApiError(str(exc), 400)
        raise ApiError("action is add, edit, delete, restore, merge, move_account, "
                       "add_profile or remove_profile", 400)

    @route("POST", "/api/connections/source")
    def connections_source(request: Any) -> Any:
        """One of the user's own public profiles, added - or taken off again
        (`/api/connections/person` add_profile / remove_profile, on them)."""
        store = app.connections
        ident = str(request.get("person_id") or "") or store.me()["id"]
        try:
            if str(request.get("action") or "add") == "remove":
                return store.remove_profile(ident, str(request.require("id")),
                                            reason=str(request.get("reason") or ""))
            return store.add_profile(ident, str(request.require("url")).strip(),
                                     str(request.get("label") or request.get("platform") or ""),
                                     reason=str(request.get("reason") or ""))
        except KeyError as exc:
            raise ApiError(str(exc).strip("'"), 404)
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    @route("POST", "/api/connections/inbox")
    def connections_inbox(request: Any) -> Any:
        """The user's answer to an inbox item - a change to their own profile
        the agent found on a public page: accept (it is made) or dismiss."""
        try:
            return app.connections.decide(str(request.require("id")),
                                          bool(request.get("accept")),
                                          str(request.get("reason") or "").strip())
        except KeyError as exc:
            raise ApiError(str(exc).strip("'"), 404)
        except ValueError as exc:
            raise ApiError(str(exc), 409)

    @route("POST", "/api/connections/run")
    def connections_run(request: Any) -> Any:
        """The Connections step now rather than at the next time set (heartbeat/connections/round.py)."""
        from ..common.observability.started import while_running
        started = app.connections_round.start()
        if started:
            # A round started with the button: its calls the user's while it runs.
            while_running(("connections",), app.connections_round.running)
        return {"started": started, "progress": dict(app.connections_round.progress)}

    # ------------------------------------------------------ testing browser
    # BROWSER TESTING, in Settings (runtime/browser.py): Google's Chrome for
    # Testing headless shell, downloaded only when the user asks.
    @route("GET", "/api/browser")
    def browser_state(_request: Any) -> Any:
        return app.testing_browser.status()

    @route("POST", "/api/browser/install")
    def browser_install(_request: Any) -> Any:
        return app.testing_browser.start()

    @route("POST", "/api/browser/cancel")
    def browser_cancel(_request: Any) -> Any:
        return app.testing_browser.cancel()

    @route("POST", "/api/browser/remove")
    def browser_remove(_request: Any) -> Any:
        try:
            return app.testing_browser.remove()
        except RuntimeError as exc:
            raise ApiError(str(exc), 409)

    # ------------------------------------------------------ lessons package
    # PACKAGE ALL LESSONS / LOAD LESSONS, on the Overview
    # (heartbeat/lessons_package.py): one at a time, in the background.
    @route("GET", "/api/lessons/package")
    def lessons_package_state(_request: Any) -> Any:
        """The package folder, the last packaging's stats and the ones
        before, what is under way, and the last load's report."""
        return app.lessons_package.describe()

    @route("POST", "/api/lessons/package")
    def lessons_package_start(_request: Any) -> Any:
        if not app.lessons_package.start_package():
            raise ApiError("lessons are already being packaged or loaded", 409)
        return app.lessons_package.describe()

    @route("POST", "/api/lessons/package/cancel")
    def lessons_package_cancel(_request: Any) -> Any:
        return {"cancelled": app.lessons_package.cancel()}

    @route("POST", "/api/lessons/package/open")
    def lessons_package_open(_request: Any) -> Any:
        """OPEN PACKAGE FOLDER, in the machine's own file manager - made
        first if no packaging has made it yet."""
        from ..agent.work.runner import open_in_file_manager
        folder = app.lessons_package.folder
        folder.mkdir(parents=True, exist_ok=True)
        open_in_file_manager(folder)
        return {"opened": str(folder)}

    @route("POST", "/api/lessons/load")
    def lessons_load(request: Any) -> Any:
        """LOAD LESSONS from a package: the path given, or one chosen - its
        zip ("pick": "zip", the default) or its folder ("pick": "folder")."""
        from pathlib import Path as _Path
        path = str(request.get("path") or "").strip()
        if not path:
            from ..common import chooser
            if str(request.get("pick") or "zip") == "folder":
                chosen = chooser.choose_directory(title="Choose a learning package folder")
            else:
                chosen = chooser.choose_file(
                    title="Choose a learning package",
                    filetypes=[("Learning package", "*.zip"), ("All files", "*")])
            if not chosen.get("selected"):
                return {"started": False, "chooser": chosen}
            path = str(chosen["selected"])
        if not _Path(path).exists():
            raise ApiError(f"no such file or folder: {path}", 404)
        if not app.lessons_package.start_load(path):
            raise ApiError("lessons are already being packaged or loaded", 409)
        return {"started": True, "path": path, **app.lessons_package.describe()}

    @route("POST", "/api/notifications/later")
    def notifications_later(request: Any) -> Any:
        """Remind me in 30 minutes: the same reminder again then."""
        task = app.remind_later(str(request.require("id")))
        if task is None:
            raise ApiError("notification not found", 404)
        return {"ok": True, "task": task.to_dict()}

    # THE TO-DO LIST'S ROUTES (/api/todos, add, edit, tick, delete, decline, done; a notification's "Add to to-do") went
    # with the list (the user, 2026-11-28: "这些待办都可以删掉，也不用检查了，之后也不会增加了").

    @route("GET", "/api/work/of_projects")
    def work_of_projects(_request: Any) -> Any:
        """WHAT CAME OF A PROJECT'S STEPS HANDED OVER, and of the project's whole (the user,
        2026-11-08): by project, its versions each, to open where it was handed over."""
        try:
            return {"projects": app.drafts.of_projects()}
        except Exception:        # pragma: no cover - the card shows without it
            log.debug("what came of the projects' steps could not be read", exc_info=True)
            return {"projects": {}}

    @route("GET", "/api/work/assigned")
    def work_assigned(_request: Any) -> Any:
        """WORK ASSIGNED, on the Overview left of To do: the work delegated
        not from a to-do, each with where it stands."""
        try:
            assigned = app.drafts.assigned()
        except Exception:        # pragma: no cover - the panel shows without it
            log.debug("the work assigned could not be read", exc_info=True)
            return {"assigned": []}
        part_of: Dict[str, Any] = {}             # (what it was part of went with the grouping, 2026-11-28)
        return {"assigned": [dict(one, associated=part_of.get(one["id"], [])) for one in assigned],
                "groups": _list_groups("assigned", assigned)}

    def _list_groups(which: str, items: List[Dict[str, Any]]) -> Any:
        grouper = getattr(app, "list_groups", None)
        if grouper is None:
            return None
        try:
            return grouper.view(which, items)
        except Exception:        # pragma: no cover - the list shows ungrouped
            log.debug("the %s list's groups could not be read", which, exc_info=True)
            return None

    # -- THE USER MOVES THE GROUPS (list_groups.py): each change kept, the
    #    next grouping told it first.
    @route("POST", "/api/lists/groups/rename")
    def list_groups_rename(request: Any) -> Any:
        try:
            return {"groups": app.list_groups.rename(str(request.require("list")),
                                                     str(request.require("from")),
                                                     str(request.require("to")))}
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    @route("POST", "/api/lists/groups/move")
    def list_groups_move(request: Any) -> Any:
        """An item put in a group - one there is or a new one - or, `to`
        empty, in Others."""
        try:
            return {"groups": app.list_groups.move(str(request.require("list")),
                                                   str(request.require("item")),
                                                   str(request.get("to") or ""))}
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    # -- THE MONITOR'S ROUTES WENT WITH IT (the user, 2026-11-23: "monitor删掉") - but its "No notifications" (the
    #    user, 2026-11-13: "点击之后所有notification都不会弹，但是其它功能正常"), Settings > Notifications' now: kept here too.
    @route("POST", "/api/monitor/no_notifications")
    def monitor_no_notifications(request: Any) -> Any:
        """NO NOTIFICATIONS: all waits in the list; the rest runs on."""
        from ..delivery import NO_NOTIFICATIONS
        on = bool(request.get("on"))
        app.config.set(NO_NOTIFICATIONS, on)
        app.activity.blocker = app.delivery.quiet()
        return {"no_notifications": on, "blocker": app.activity.blocker}

    @route("POST", "/api/lists/groups/add")
    def list_groups_add(request: Any) -> Any:
        """A group with nothing in it yet (the user, 2026-11-03)."""
        try:
            return {"groups": app.list_groups.add_group(str(request.require("list")),
                                                        str(request.require("name")))}
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    @route("POST", "/api/lists/groups/delete")
    def list_groups_delete(request: Any) -> Any:
        """A group deleted by the user: its items in Others."""
        try:
            return {"groups": app.list_groups.delete_group(str(request.require("list")),
                                                           str(request.require("name")))}
        except ValueError as exc:
            raise ApiError(str(exc), 400)

    # THE DAY'S AGENDA'S ROUTES (/api/agenda, its who, feedback, approval, undo, plan) went with the old daily agenda
    # (the user, 2026-11-23: "好的").

    # A NUDGE OF WAITING ON SOMEONE, ANSWERED (/api/waiting/answer) went with the old daily agenda (the user, 2026-11-23).

    # THE NOTIFICATION MODEL (agent/notify_model/; the user, 2026-11-22): the daily report's page and its issues, opened
    # in the browser from the side panel; an offline-done ask answered by its quick buttons.
    def _notify_model() -> Any:
        model = getattr(app, "notify_model", None)
        if model is None:
            raise ApiError("there is no notification model here", 404)
        return model

    @route("GET", "/api/notify/report")
    def notify_report_page(request: Any) -> Any:
        """AN ISSUE OF THE DAILY REPORT, AS A PAGE (?issue=<id>; the latest without one) - the issues before it beside it."""
        return Raw(_notify_model().page(str(request.get("issue") or "")).encode("utf-8"), "text/html; charset=utf-8")

    @route("GET", "/api/notify/report/card")
    def notify_report_card(request: Any) -> Any:
        """AN ISSUE'S SECTIONS FOR A CARD TOLD BEFORE THEY CAME WITH IT (notes.js sideDailyReportHtml; the user,
        2026-11-23: "还是没改呀"): ?issue=<id>."""
        model = _notify_model()
        return {"sections": model.card_sections(model.store.issue(str(request.require("issue"))))}

    @route("GET", "/api/notify/report/issues")
    def notify_report_issues(_request: Any) -> Any:
        return {"issues": _notify_model().issues()}

    @route("POST", "/api/notify/open")
    def notify_open(request: Any) -> Any:
        """WHAT A CARD NAMES, OPENED FROM IT (agent/notify_model/context.py; the user, 2026-11-23, on a card that named
        a draft by its id: "这个也是没头没尾的"): {notification, n} - only what that card's own context names, never a
        path sent from the page. A draft: its words, shown in the card; a file or a folder: opened in front; a run: its
        logs; a page: in the user's own browser."""
        row = app.notifications.get(str(request.require("notification")))
        if row is None:
            raise ApiError("no such card", 404)
        about = (row.get("metadata") or {}).get("context")
        opens = about.get("opens") if isinstance(about, dict) else None
        # A THING OF A REPORT LAID OUT IN THE CARD (the user, 2026-11-24: "这个怎么没有open program list之类的东西可以让我
        # 打开"): {notification, section, item, n} - what that thing names in the issue this card told, as it was kept
        # (agent/notify_model/service.py `_gather`); a card from before, or a thing with none: nothing to open.
        if request.get("section") not in (None, ""):
            report = (row.get("metadata") or {}).get("daily_report")
            issue = None
            if isinstance(report, dict) and report.get("issue"):
                model = getattr(app, "notify_model", None)
                store = getattr(model, "store", None)
                issue = store.issue(str(report["issue"])) if store is not None else None
            things = ((issue or {}).get("sections") or {}).get(str(request.get("section"))) \
                if isinstance((issue or {}).get("sections"), dict) else None
            try:
                place = int(request.get("item"))
                thing = things[place] if isinstance(things, list) and 0 <= place < len(things) else None
            except (TypeError, ValueError):
                thing = None
            opens = thing.get("opens") if isinstance(thing, dict) else None
        try:
            at = int(request.get("n") or 0)
        except (TypeError, ValueError):
            at = -1
        if not isinstance(opens, list) or not 0 <= at < len(opens) or not isinstance(opens[at], dict):
            raise ApiError("the card names no such thing", 404)
        kind, ref = str(opens[at].get("kind") or ""), str(opens[at].get("ref") or "")
        if kind == "draft":
            draft = app.drafts.get(ref) if getattr(app, "drafts", None) is not None else None
            if draft is None:
                raise ApiError("that draft is not there any more", 404)
            plan = draft.get("plan") if isinstance(draft.get("plan"), dict) else {}
            parts = [str(plan.get(key) or "").strip() for key in ("title", "understanding", "goal")]
            parts.append(str(draft.get("text") or "").strip())
            # What its work made of it, when it ran: each thing it handed over, in its own words.
            run = app.work.run(str(draft.get("run_id"))) if draft.get("run_id") else None
            for one in ((run or {}).get("plan") or {}).get("handed") or []:
                if isinstance(one, dict):
                    parts.append("\n".join(filter(None, [str(one.get("title") or "").strip(),
                                                         str(one.get("body") or one.get("text") or "").strip()])))
            words = "\n\n".join(dict.fromkeys(one for one in parts if one))
            return {"kind": "draft", "text": words[:20000], "label": str(opens[at].get("label") or "")}
        if kind == "run":
            # ITS INSTRUCTIONS, NOT ITS FOLDER (the user, 2026-11-25: "我点open, 展开的为什么不是一个instrutcion panel一类，
            # 而是只有一个folder"): what the run handed over, in the Instructions panel; nothing handed, its own last
            # words shown in the card to read and copy; neither - its logs, as before.
            run = app.work.run(ref) if getattr(app, "work", None) is not None else None
            if run is not None:
                if (run.get("plan") or {}).get("handed"):
                    _open_handed(ref, 0, only_note=True)
                    return {"kind": "run", "handed": True}
                final = run.get("final")
                if isinstance(final, str):
                    try:
                        final = json.loads(final)
                    except ValueError:
                        final = {"answer": final}
                answer = str((final or {}).get("answer") or "").strip() if isinstance(final, dict) else ""
                if answer:
                    # ITS INSTRUCTIONS PANEL ALL THE SAME (the user, 2026-11-25: "如果有open XX, 就是open instruction
                    # panel"): what it wrote, whole, to read and copy - and "Open it" for its folder.
                    from ..agent.work import handed as _handed
                    from ..common import interface_words as _words
                    say = lambda text: _words.shown(text, app.config)   # noqa: E731
                    item = {"kind": "text", "title": str(run.get("unit_name") or opens[at].get("label") or ""),
                            "text": answer[:20000]}
                    app.bus.publish("work.handed_opened", dict(
                        _handed.note(item, None, say), run=run["id"], n=0, work=str(run.get("unit_name") or ""),
                        scope="todo", many=False, how=say("What the work wrote - copy what you need from it.")))
                    return {"kind": "run", "handed": True}
            try:
                opened = app.work.open_logs(ref)
            except PermissionError as exc:
                raise ApiError(str(exc), 403)
            if opened is None:
                raise ApiError("no such run", 404)
            return {"kind": "run", "opened": str(opened)}
        if kind == "url":
            if not ref.lower().startswith(("http://", "https://")):
                raise ApiError("only a web address is opened")
            import webbrowser
            return {"kind": "url", "opened": bool(webbrowser.open(ref))}
        if kind in ("file", "folder"):
            from pathlib import Path
            found = Path(ref)
            if not found.exists():
                raise ApiError("it is not there any more", 404)
            from ..agent.work.delegate import runs_as_program
            from ..platform_layer.front_folder import opened_in_front
            if found.is_dir() or not runs_as_program(found):
                opened_in_front(found)
                return {"kind": kind, "opened": str(found)}
            opened_in_front(found, select=True)        # one that would run as a program: shown in its folder
            return {"kind": kind, "shown": str(found)}
        raise ApiError("the card names no such thing", 404)

    @route("POST", "/api/notify/report/open")
    def notify_report_open(request: Any) -> Any:
        """The daily report opened in the user's browser - that issue, or the latest."""
        return {"opened": _notify_model().open_report(str(request.get("issue") or ""))}

    @route("POST", "/api/notify/ask/answer")
    def notify_ask_answer(request: Any) -> Any:
        """DONE AWAY FROM THE COMPUTER? ANSWERED - done, not yet, not needed: the to-do set in its project's picture."""
        asks = _notify_model().asks
        ident = str(request.require("ask"))
        said = asks.answer(ident, str(request.require("how")))
        if said.get("error"):
            raise ApiError(said["error"], 404)
        if not said.get("already"):
            _, ask = asks.by_id(ident)
            if ask is not None:
                _done_ask_answered(ask, str(said.get("label") or said.get("answered") or ""))
        return said

    def _done_ask_answered(ask: Dict[str, Any], label: str) -> None:
        """THE ANSWER KEPT ON EVERY CARD THAT ASKED IT, AND ITS THING WOKEN (the user, 2026-11-30: "我已经回复的是不是应该保留
        我回复的内容（不让我再选一次）"; "work 根据用户的反馈，选择接下来干什么（可以选择关掉）" - "改"): each card says the
        answer, with no buttons; the thing woken with the answer, for the work step after the next heartbeat to decide
        what follows - closed, or not. The code closes nothing itself."""
        from ..agent.approvals import display_words
        cards = []
        for card in ask.get("cards") or []:
            try:
                row = app.notifications.get(str(card))
            except Exception:
                row = None
            if row is not None:
                cards.append(row)
        fold = getattr(app, "_fold_cards", None)
        if cards and callable(fold):
            try:
                fold(cards, {"answered_elsewhere": {"answer": label, "on": str(ask.get("id") or ""),
                                                    "said": display_words("Your answer: {0}", app.config, label)}})
            except Exception:
                log.warning("the cards of an answered question could not show the answer", exc_info=True)
        thing = next((str(one) for one in (ask.get("todo"), ask.get("project")) if str(one or "").startswith("th_")), "")
        things = getattr(app, "things", None)
        if thing and things is not None:
            try:
                things.wake(thing, f"The user answered whether \u201c{ask.get('text')}\u201d was done away from the "
                                   f"computer: {ask.get('answer') or label}. Decide what follows from it - close it if "
                                   "it is done or no longer needed.", by="the user's answer", open_it=False)
            except Exception:
                log.warning("the thing of an answered question could not be woken", exc_info=True)

    @route("GET", "/api/notify/view")
    def notify_view(_request: Any) -> Any:
        """What the notification model is doing: its last batch, what waits for the report, its asks, its decisions."""
        return _notify_model().view()

    # THE QUESTION AGENT (agent/question_agent/; the user, 2026-11-22): its question answered by its quick replies (keep /
    # fix / hide), a change it made undone by the card's Undo, and a look at how it stands.
    def _question_agent() -> Any:
        agent = getattr(app, "question_agent", None)
        if agent is None:
            raise ApiError("there is no question agent here", 404)
        return agent

    @route("POST", "/api/question_agent/answer")
    def question_agent_answer(request: Any) -> Any:
        """KEEP, FIX OR HIDE - the user's answer to the question agent, done."""
        said = _question_agent().answer(str(request.require("ask")), str(request.require("how")))
        if said.get("error") and not said.get("answered"):
            raise ApiError(said["error"], 404)
        return said

    @route("POST", "/api/question_agent/undo")
    def question_agent_undo(request: Any) -> Any:
        """A change the question agent made, taken back as it was."""
        said = _question_agent().undo(str(request.require("fix")))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("GET", "/api/question_agent/view")
    def question_agent_view(_request: Any) -> Any:
        """When it last looked and ran, each file and when it was checked, its questions and its changes."""
        return _question_agent().view()

    @route("POST", "/api/notifications/answered")
    def notifications_answered(request: Any) -> Any:
        """A CARD ANSWERED BY ONE OF ITS OWN BUTTONS, KEPT SO (the user, 2026-11-30: "我已经回复的是不是应该保留我回复的内容
        （不让我再选一次）"): its answer said on it from now on, no buttons - drawn again, after a restart too."""
        from ..agent.approvals import display_words
        ident, words = str(request.require("id")), " ".join(str(request.get("said") or "").split())[:200]
        try:
            row = app.notifications.get(ident)
        except Exception:
            row = None
        if row is None:
            raise ApiError("no such card", 404)
        app._fold_cards([row], {"answered_elsewhere": {"answer": words, "on": ident,
                                                       "said": display_words("Your answer: {0}", app.config, words)}})
        return {"ok": True}

    @route("POST", "/api/notifications/chat")
    def notifications_chat(request: Any) -> Any:
        """Written on a notification: it closes, and it is a lesson. Nothing answers."""
        if not app.notification_chat(str(request.require("id")), str(request.require("text"))):
            raise ApiError("no such notification, or nothing written", 404)
        return {"ok": True}

    @route("GET", "/api/notifications/waiting_list")
    def notifications_waiting_list(_request: Any) -> Any:
        """THE WAITING NOTIFICATIONS, AS THE SIDE PANEL SHOWS THEM (the user, 2026-11-13: "直接占满整个侧边框
        的那种"): by kind, each with its words, why it was told and its answers."""
        # IN PRIVATE MODE, SAID AT ITS TOP (the user, 2026-11-16: "如果现在是private mode, 这个sidebar上面会显示 you are on
        # private mode之类的").
        return {"sections": app._waiting_sections(side=True),
                "private": bool(app.config.get("listener_private_mode", False))}

    # THE PICTURE OF THE SCREEN THAT WENT WITH A SIDE PANEL MESSAGE, as the bubble showed it under the message
    # (the user, 2026-11-16: "之前的feature, 包括当前屏幕，context什么的都要实现") - in memory only, the last few.
    side_pictures: Dict[str, bytes] = {}

    def _side_picture(told: Dict[str, Any]) -> Dict[str, Any]:
        if told.get("withheld"):
            return {"withheld": str(told["withheld"])}
        if not told.get("how"):
            return {}
        out: Dict[str, Any] = {"how": told["how"], "why": str(told.get("why") or "")}
        if told.get("picture"):
            ident = new_id("pic")
            side_pictures[ident] = told["picture"]
            while len(side_pictures) > SIDE_PICTURES_KEPT:
                side_pictures.pop(next(iter(side_pictures)))
            out["url"] = f"/api/side/picture?id={ident}"
            out["id"] = ident
        return out

    # A PICTURE SENT WITH A MESSAGE AND NEVER LOOKED AT, LET GO HERE TOO (agent/two_speed.py `_unlooked`; the user,
    # 2026-11-23: "如果agent没用就在历史记录里删掉这个图片") - beside what app.py lets go of it.
    _two = getattr(app, "two_speed", None)
    if _two is not None:
        _kept_hook = getattr(_two, "on_unlooked", None)

        def _picture_let_go(offer: Dict[str, Any]) -> None:
            side_pictures.pop(str((offer.get("shown") or {}).get("id") or ""), None)
            if callable(_kept_hook):
                _kept_hook(offer)
        _two.on_unlooked = _picture_let_go

    @route("POST", "/api/notifications/seen")
    def notifications_seen(request: Any) -> Any:
        """SHOWN IN THE SIDE PANEL, AS THE AGENT SAYING IT (the user, 2026-11-16: "现在notification 不用快速回复了"): told,
        read - no answer to learn from, none asked for."""
        ids = [str(one) for one in request.get("ids") or []][:200]
        for ident in ids:
            app.notifications.mark_read(ident)
        return {"seen": ids}

    @route("GET", "/api/side/control")
    def side_control(_request: Any) -> Any:
        """WHETHER THE AGENT HAS THE SCREEN NOW, asked by the side panel when it opens or its line comes back (the
        user, 2026-11-18: "那个sidebar上面不是要有红色栏吗") - a panel put away missed the moment it was told."""
        control = getattr(app, "screen_control", None)
        return control.state() if control is not None else {"on": False, "count": 0}

    @route("POST", "/api/side/control/stop")
    def side_control_stop(_request: Any) -> Any:
        """STOP ON THE RED BAR (the user, 2026-11-29: the count after Approve - "倒计时期间反悔用停止按钮 ... 可以的"): the
        screen not taken, or given back - pressed on the side panel alone, behind the key or the sign-in cookie."""
        control = getattr(app, "screen_control", None)
        if control is None:
            raise ApiError("no screen control here", 404)
        return control.stop(by_user=True)

    @route("POST", "/api/side/control/answer")
    def side_control_answer(request: Any) -> Any:
        """THE USER'S ANSWER TO THE AGENT'S QUESTION WHILE IT HAS THE SCREEN (agent/screen_control.py ask; the user,
        2026-11-29): pressed on the side panel alone - behind the key or the sign-in cookie, which no agent can read; no
        tool reaches it. A choice, their own words, skip, or stop."""
        control = getattr(app, "screen_control", None)
        if control is None:
            raise ApiError("no screen control here", 404)
        said = control.answer(str(request.get("id") or ""), choice=request.get("choice"),
                              text=str(request.get("text") or ""), skip=bool(request.get("skip")),
                              stop=bool(request.get("stop")))
        if said.get("error"):
            raise ApiError(said["error"], 409)
        return said

    @route("GET", "/api/side/told")
    def side_told(_request: Any) -> Any:
        """WHAT THE AGENT TOLD LATELY, READ OR NOT (the side panel's drawer, the user, 2026-11-16: "再展开一层sidebar ...
        里面有各种功能"): the last SIDE_HOURS, none held - each as it was said, with where to open it."""
        from ..common.notifications import SIDE_HOURS, category_of
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        since = (_dt.now(_tz.utc) - _td(hours=SIDE_HOURS)).isoformat()
        out = []
        for one in app.notifications.recent(200):
            meta = one.get("metadata")
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta or "{}")
                except ValueError:
                    meta = {}
            meta = meta or {}
            if meta.get("held") or str(one.get("created_at") or "") < since:
                continue
            out.append({"id": one["id"], "at": one.get("created_at"), "title": one.get("title") or "",
                        "said": meta.get("said") or "", "words": one.get("message") or "",
                        "url": meta.get("url") or "", "kind": category_of(one), "read": bool(one.get("read")),
                        "rules": list(meta.get("rules_used") or [])[:3]})
        return {"told": out}

    @route("POST", "/api/notifications/panel_toggle")
    def notifications_panel_toggle(_request: Any) -> Any:
        """ITS TAB PRESSED (the user, 2026-11-16): put away to it at the screen's edge, or back."""
        toggle = getattr(app, "toggle_notes_panel", None)
        if not callable(toggle):
            return {"peeking": False, "done": False}
        try:
            return {"peeking": bool(toggle()), "done": True}
        except Exception:
            log.info("the side panel could not be put away or brought back", exc_info=True)
            return {"peeking": False, "done": False}

    @route("POST", "/api/side/project_pop")
    def side_project_pop(request: Any) -> Any:
        """A CARD'S PROJECT IN A WINDOW OF ITS OWN (ui/desktop.py project_pop; the user, 2026-11-26: "那个panel允许拖到左边
        屏幕上"): {"show": true, "top": pixels down the panel} shown - {"apart": whether it is}, else the page shows it in
        itself; {"show": false} hidden, its place kept."""
        pop = getattr(app, "project_pop", None)
        show = bool(request.get("show"))
        try:
            top = max(0, int(request.get("top") or 0))
        except (TypeError, ValueError):
            top = 0
        try:
            done = bool(pop(show, top)) if callable(pop) else False
        except Exception:
            log.info("the project's window could not be shown or hidden", exc_info=True)
            done = False
        return {"apart": done} if show else {"hidden": done}

    @route("POST", "/api/side/chat_pop")
    def side_chat_pop(request: Any) -> Any:
        """A CHAT IN A WINDOW OF ITS OWN (ui/desktop.py chat_pop; the user, 2026-12-06: "在screen上打开chat ... 就是单独的
        chat panel" - "一个新的、分开的对话"): {"show": true} shown - {"shown": whether it is, or on its way}; {"show":
        false} hidden, its conversation and its place kept - {"hidden": whether it was}."""
        pop = getattr(app, "chat_pop", None)
        show = bool(request.get("show"))
        try:
            done = bool(pop(show)) if callable(pop) else False
        except Exception:
            log.info("the chat's window could not be shown or hidden", exc_info=True)
            done = False
        return {"shown": done} if show else {"hidden": done}

    @route("POST", "/api/side/chat_pop_max")
    def side_chat_pop_max(_request: Any) -> Any:
        """THE CHAT'S WINDOW'S HEAD PRESSED (ui/desktop.py chat_pop_max; the user, 2026-12-06: "这个chat 的header点击可以最大化/
        最小化"): as large as its screen, or back as it was - {"max": whether it is as large as the screen now}."""
        grow = getattr(app, "chat_pop_max", None)
        try:
            return {"max": bool(grow()) if callable(grow) else False}
        except Exception:
            log.info("the chat's window could not be made larger or smaller", exc_info=True)
            return {"max": False}

    @route("POST", "/api/side/window_drag")
    def side_window_drag(request: Any) -> Any:
        """A PRESS ON A WINDOW'S EDGE OR HEAD, FROM ITS PAGE (ui/desktop.py window_drag; the user, 2026-11-26: "这个work
        panel也要可以鼠标resize"): {"which": "project" | "chat" | "drawer", "sides": "move" or edges ("w", "se"...)} - followed
        where the pointer really is till it is let go. {"followed": whether it is}; false: nothing here can."""
        drag = getattr(app, "window_drag", None)
        try:
            done = bool(drag(str(request.get("which") or ""), str(request.get("sides") or ""))) if callable(drag) else False
        except Exception:
            log.info("a window's edge could not be followed", exc_info=True)
            done = False
        return {"followed": done}

    @route("POST", "/api/side/drawer_front")
    def side_drawer_front(request: Any) -> Any:
        """A TASK'S BUTTON PRESSED WHILE ITS DRAWER STANDS OPEN (ui/desktop.py drawer_front; the user, 2026-12-12): its
        window brought to the front when another is over it. {"in_sight", "brought", "why"}; in_sight None: nothing
        here can tell - the press does as before."""
        front = getattr(app, "drawer_front", None)
        try:
            said = front() if callable(front) else None
        except Exception:
            log.info("whether the drawer's window can be seen could not be told", exc_info=True)
            said = None
        return said if isinstance(said, dict) else {"in_sight": None, "brought": False, "why": "cannot be told here"}

    @route("POST", "/api/side/project_pop_move")
    def side_project_pop_move(request: Any) -> Any:
        """THE PROJECT'S WINDOW MOVED BY ITS HEAD, SIZED BY ITS EDGES (api/web/project_pop.js): {"x", "y"} - and "w",
        "h" - in the screen's own pixels; or none, where it is: {"at": [x, y, width, height]} (null where there is no
        such window)."""
        move = getattr(app, "project_pop_move", None)
        try:
            x, y, w, h = (int(request.get(key)) if request.get(key) is not None else None for key in ("x", "y", "w", "h"))
        except (TypeError, ValueError):
            raise ApiError("x, y, w and h are numbers")
        try:
            at = move(x, y, w, h) if callable(move) else None
        except Exception:
            log.debug("the project's window could not be moved", exc_info=True)
            at = None
        return {"at": list(at) if at else None}

    @route("GET", "/api/side/drawer_window")
    def side_drawer_window(_request: Any) -> Any:
        """WHETHER THE DRAWER'S OWN WINDOW IS SHOWN, as the screen says (the user, 2026-11-27): its page, hidden by the
        desktop, was still told "visible" by its browser - asked before it takes itself for shown and empty. True where
        it cannot be told."""
        shown = getattr(app, "drawer_window_shown", None)
        try:
            return {"shown": bool(shown()) if callable(shown) else True}
        except Exception:
            return {"shown": True}

    @route("POST", "/api/side/drawer_empty")
    def side_drawer_empty(request: Any) -> Any:
        """A DRAWER SHUT FOR BEING EMPTY (notes.js sideDrawerPageWatchEmpty; the user, 2026-11-25: an empty black drawer
        came out while the model worked): which, and what it was told - in the log, to find what left it empty."""
        log.info("the side panel's drawer was shut empty: %s (told: %s)", str(request.get("which") or "?")[:40],
                 str(request.get("told") or "")[:400])
        return {"ok": True}

    @route("GET", "/api/side/trail_on")
    def side_trail_on(_request: Any) -> Any:
        """WHETHER THE SIDE PAGES KEEP THEIR TRAIL AT ALL (the user, 2026-12-03: "你现在这些log都是debugger版才有的吧，安装版没有
        log, 也不会运行代码（不然会卡）"): only in a build that carries the Debugger - a released one runs none of it."""
        return {"on": bool(debugger_built_in)}

    @route("POST", "/api/side/drawer_trail")
    def side_drawer_trail(request: Any) -> Any:
        """THE DRAWER'S TRAIL, FROM BOTH PAGES (notes.js sideTrail; the user, 2026-11-29, the sixth empty drawer: "这个你好好
        记（上次你和我说你每个都记了，怎么没用）"): each step that opens, shuts, hides or fills a drawer - in the side panel's
        page and in the drawer's own - said in the log as it comes, with who called it and how each page stood; the
        drawer page's last word kept for the desktop's watch of its window (ui/desktop.py `_drawer_watch`). In a build
        with the Debugger only (`side_trail_on`): in any other it is not served at all (below)."""
        lines = request.get("lines") or []
        for one in lines[:60] if isinstance(lines, list) else []:
            if not isinstance(one, dict):
                continue
            state = one.get("state") if isinstance(one.get("state"), dict) else {}
            extra = one.get("extra")
            line = (f"[{str(state.get('page') or '?')[:8]} {str(one.get('at') or '')[:12]}] "
                    f"{str(one.get('what') or '')[:200]} (by {str(one.get('by') or '?')[:160]}) | "
                    f"apart={state.get('apart')} now={str(state.get('now') or '')[:20]!r} "
                    f"task={str(state.get('task') or '')[:24]!r} column={str(state.get('column') or '')[:8]} "
                    f"filled={state.get('filled')} seen={str(state.get('seen') or '')[:10]}"
                    + (f" | {json.dumps(extra, ensure_ascii=False, default=str)[:300]}" if extra else ""))
            log.info("drawer trail %s", line)
            if state.get("page") == "drawer":
                app.drawer_page_said = {"line": line, "column": state.get("column"), "filled": state.get("filled"),
                                       "at": time.monotonic()}
        return {"ok": True}

    @route("POST", "/api/side/unused_trail")
    def side_unused_trail(request: Any) -> Any:
        """THE TURN BACK TO NOTIFICATIONS, ITS COUNT IN THE LOG (notes.js sideUnusedSay; the user, 2026-12-03: "想确认到底是
        哪一下清零的"): what set the count of time unused back to 0, and each turn. Debugger builds only, as the trail."""
        log.info("side auto-turn %s", str(request.get("what") or "")[:200])
        return {"ok": True}

    # NOT SERVED WITHOUT THE DEBUGGER (the user, 2026-12-03: "是不是应该安装版直接不跑"): its pages never send it there
    # (notes.js asks /api/side/trail_on first), and nothing stands ready for it.
    if not debugger_built_in:
        routes.pop(("POST", "/api/side/drawer_trail"), None)
        routes.pop(("POST", "/api/side/unused_trail"), None)

    @route("POST", "/api/side/touched")
    def side_touched(_request: Any) -> Any:
        """The side panel used - pressed on, typed in: a panel a notification opened is left where it is."""
        app.side_touched_at = time.monotonic()
        return {"ok": True}

    @route("GET", "/api/side/picture")
    def side_picture(request: Any) -> Any:
        found = side_pictures.get(str(request.require("id")))
        if found is None:
            raise ApiError("that picture is no longer kept", 404)
        return Raw(found, "image/png")

    @route("GET", "/api/side/screen_now")
    def side_screen_now(_request: Any) -> Any:
        """THE SCREEN NOW, FOR THE SMALL SCREEN TO DRAW ON (the user, 2026-11-17: "image界面可以允许模型画图，也允许我做
        screenshot ... 我可以edit, 然后模型会看到这个"): taken as a message's picture is - the side panel left out,
        nothing while private mode or a private folder is open. The next message takes the screen afresh, and goes with
        both (notes.js sideBoardForMessage)."""
        from ..common.privacy_folders import why_no_picture
        held = why_no_picture(app.config)
        if held:
            raise ApiError(f"no picture now: {held}", 409)
        pictures = getattr(app, "front_pictures", None)
        if pictures is None:
            raise ApiError("the screen cannot be taken here", 404)
        pictures.take(words=False)
        shot = pictures.latest(wait=8)
        pictures.used = True
        from pathlib import Path
        path = Path(str(shot.get("path") or "")) if shot else None
        if not path or not path.is_file():
            raise ApiError(str(getattr(pictures, "why", "") or "the screen could not be taken"), 409)
        return Raw(path.read_bytes(), "image/jpeg")

    @route("GET", "/api/play/world")
    def play_world(_request: Any) -> Any:
        """THE PLAY VIEW'S WORLD (agent/playworld.py): its rooms and things, each thing's picture by its address. Made
        the first time it is asked for - and grown at once then, from what the user lived."""
        world_keeper = getattr(app, "play_world", None)
        if world_keeper is None:
            raise ApiError("the play world is not here", 404)
        new = world_keeper.load() is None
        world = world_keeper.world()
        if new and world_keeper.on():
            world_keeper.grow_soon()
        try:
            world_keeper.cards_now(world)          # the widgets and great pieces as far as the work is now
        except Exception:
            pass
        for one in world.get("items", []):
            one["picture_url"] = f"/api/play/picture?id={one['id']}" if one.get("picture") else ""
            # A THING'S SCREENSHOT, IN ITS CARD; EACH PICTURE'S ORIGINAL, OPENED FROM THERE (agent/playworld.py _attach_shot).
            one["shot_url"] = f"/api/play/picture?id=shot-{one['id']}" if one.get("shot") else ""
            source = one.get("shot_source") or one.get("picture_source")
            one["original_url"] = (f"/api/play/picture?id={'shot-' if one.get('shot') else ''}{one['id']}&full=1"
                                   if source else "")
            for hidden in ("shot_source", "picture_source"):
                one.pop(hidden, None)                    # where it is on their disk stays here
        for one in world.get("zones", []):
            one["floor_picture_url"] = f"/api/play/picture?id=floor-{one['id']}" if one.get("floor_picture") else ""
        try:                                           # the ways through, in the order it was lived (arrows, signs)
            world["routes"] = world_keeper.routes(world)
        except Exception:
            world["routes"] = {"rooms": {}, "grounds": {}}
        try:
            made = world_keeper.made()                  # the things and floors the agent made, kept to be used again
        except Exception:
            made = {"items": {}, "floors": {}}
        try:                                           # its calls waiting for tokens (PlayWorld.held; 2026-11-22)
            held = world_keeper.held() if world_keeper.on() else {}
        except Exception:
            held = {}
        return {"world": world, "made": made, "growing": world_keeper._growing.locked(), "grows": world_keeper.on(),
                # Not yet caught up: more is coming, even between two parts (the page keeps looking).
                "behind": bool(world_keeper.on() and world_keeper.behind()),
                # NOT ENOUGH TOKENS (the user, 2026-11-22: "包括play什么的暂停，也要让他知道是token不够而不是没有subscription"):
                # {"back", "window", "level"} while its calls wait - said where it says it is adding more, not an error.
                "held": held,
                # The language it is shown in: Play's own, chosen in its panel, else the display language.
                "language": world_keeper._shown_language(),
                "play_language": str(app.config.get("play_language", "") or "")}

    @route("GET", "/api/play/picture")
    def play_picture(request: Any) -> Any:
        world_keeper = getattr(app, "play_world", None)
        if world_keeper is not None and str(request.get("full") or "") == "1":
            whole = world_keeper.original(str(request.require("id")))    # the original, opened from its card
            if whole is None:
                raise ApiError("no picture for that thing", 404)
            return Raw(*whole)
        found = world_keeper.picture(str(request.require("id"))) if world_keeper is not None else None
        if found is None:
            raise ApiError("no picture for that thing", 404)
        return Raw(found, "image/jpeg")

    @route("POST", "/api/side/board_snip")
    def side_board_snip(request: Any) -> Any:
        """The small screen's screenshot button: a part of the screen cut out into it, as Ctrl+Alt+S does."""
        snip = getattr(app, "snip_into_board", None)
        if not callable(snip):
            return {"error": "Cutting out the screen needs the desktop app."}
        snip()
        return {"started": True}

    @route("GET", "/api/play/minimap")
    def play_minimap(request: Any) -> Any:
        """THE MAP'S PICTURES, KEPT BESIDE THE WORLD (play.js playMiniKept; the user, 2026-11-20): each block's picture
        and what made it - {"v", "blocks": {key: [sig, url]}}."""
        world = getattr(app, "play_world", None)
        return world.minimap() if world is not None else {"v": "", "blocks": {}}

    @route("POST", "/api/play/minimap")
    def play_minimap_keep(request: Any) -> Any:
        """Blocks drawn anew, kept with the rest (playMiniKeep): {"v", "blocks": [[key, sig, url], ...]}."""
        world = getattr(app, "play_world", None)
        if world is None:
            return {"kept": 0}
        return {"kept": world.keep_minimap(str(request.get("v") or ""), request.get("blocks") or [],
                                           request.get("whole"))}

    @route("POST", "/api/play/translate")
    def play_translate(request: Any) -> Any:
        """One thing of the world put into Play's language now - looked at before the rounds reached it
        (agent/playworld.py translate_one)."""
        world = getattr(app, "play_world", None)
        key = str(request.get("key") or "")[:80]
        if world is None or not key:
            return {"language": "", "words": {}}
        return world.translate_one(key)

    @route("POST", "/api/play/pause")
    def play_pause(request: Any) -> Any:
        """THE WORLD'S DRAWING PAUSED OR RESUMED (the user, 2026-11-20: "debugger 版的代码，play加一个暂停框，是暂停drawing") -
        "paused" true or false; none, only asked. Only in a build that carries the Debugger, its collecting on ("can")."""
        from ..build_flags import debugger_available
        world_keeper = getattr(app, "play_world", None)
        can = bool(world_keeper is not None and debugger_available() and app.config.get("debugger_enabled", True))
        if not can:
            return {"paused": False, "can": False}
        said = request.get("paused")
        paused = world_keeper.paused() if said is None else world_keeper.pause(bool(said))
        return {"paused": bool(paused), "can": True}

    @route("POST", "/api/play/note")
    def play_note(request: Any) -> Any:
        """THE PLAY VIEW'S FIRST SECONDS, IN THE LOG (play.js playNote; the user, 2026-11-18: "开始的时候play不能操控"):
        when it opened and loaded, each key and where the keys were, whether the walker moved - keys' names and focus
        only. Read by whoever looks into why it would not move. KEPT IN THE DEBUGGER'S MODE ONLY (the user, 2026-11-18:
        "要把你继续监控着（对debugger模式生效)"): a build that carries the Debugger, its collecting on."""
        from ..build_flags import debugger_available
        if not (debugger_available() and bool(app.config.get("debugger_enabled", True))):
            return {"kept": 0}
        notes = [" ".join(str(one).split())[:240] for one in (request.get("notes") or [])[:40]]
        # LATER, WHERE IT HELD (play.js playLaterNote; the user, 2026-11-21: "我现在在的这个位置还是会卡").
        log.info("the Play view's %s:\n  %s", "slow moments, later" if request.get("later") else "first seconds",
                 "\n  ".join(notes) or "(nothing)")
        return {"kept": len(notes)}

    @route("POST", "/api/play/showing")
    def play_showing(request: Any) -> Any:
        """The Play view open or shut: the avatar off the screen while it walks in the world (ui/desktop.py)."""
        said = getattr(app, "avatar_in_play", None)
        if callable(said):
            said(bool(request.get("on")))
        return {"told": callable(said)}

    @route("POST", "/api/play/grow")
    def play_grow(_request: Any) -> Any:
        """Grown now (off this thread) - the user asked."""
        world_keeper = getattr(app, "play_world", None)
        if world_keeper is None or not world_keeper.on():
            raise ApiError("the play world is switched off", 409)
        return {"started": world_keeper.grow_soon()}

    @route("GET", "/api/side/board_inbox")
    def side_board_inbox(_request: Any) -> Any:
        """THE PARTS OF THE SCREEN CUT OUT FOR THE SMALL SCREEN, waiting to be taken (ui/desktop.py _snip_into_the_board)."""
        return {"cuts": list((getattr(app, "board_inbox", None) or {}).keys())}

    @route("GET", "/api/side/board_cut")
    def side_board_cut(request: Any) -> Any:
        """One part cut out, as a PNG - taken once."""
        inbox = getattr(app, "board_inbox", None) or {}
        found = inbox.pop(str(request.require("id")), None)
        if found is None:
            raise ApiError("that part of the screen is no longer kept", 404)
        return Raw(found, "image/png")

    @route("POST", "/api/side/fetch_picture")
    def side_fetch_picture(request: Any) -> Any:
        """A PICTURE DRAGGED OFF A PAGE THAT WILL NOT LET THE PANEL TAKE IT (the user, 2026-11-17: "一张图片，我直接拖，而不是
        下载什么的"): fetched here, as the user's browser would, for the small screen - a web address only, a picture
        only, no larger than SIDE_PICTURE_MOST; kept nowhere."""
        url = str(request.require("url")).strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ApiError("only a picture on the web is fetched")
        import urllib.request
        asked = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "image/*"})
        try:
            with urllib.request.urlopen(asked, timeout=20) as answer:
                kind = str(answer.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                body = answer.read(SIDE_PICTURE_MOST + 1)
        except Exception as exc:
            raise ApiError(f"the picture could not be fetched: {exc}"[:200], 502)
        if not kind.startswith("image/") or len(body) > SIDE_PICTURE_MOST:
            raise ApiError("that is not a picture, or it is too large", 415)
        return Raw(body, kind)

    @route("GET", "/api/side/front")
    def side_front(_request: Any) -> Any:
        """WHAT IS IN FRONT OF THE USER, AS THE BUBBLE SAID IT UNDER ITS HEAD ("On your screen, given as context:"):
        the window behind the side panel - none in private mode."""
        if app.config.get("listener_private_mode", False):
            return {"line": ""}
        from ..agent.front_screen import front_now, shown_line
        try:
            return {"line": shown_line(front_now(app.db, app.config))}
        except Exception:
            return {"line": ""}

    @route("GET", "/api/side/conversation")
    def side_conversation(request: Any) -> Any:
        """THE SIDE PANEL'S ONE CONVERSATION (app.side_conversation), A STRETCH AT A TIME (the user, 2026-11-17: "模型默认
        显示的是到上上个summary point 为止的history, 如果用户继续上翻会继续load之前的（不用一次性load所有)。每次多load一个
        summary point之类（或者按照条数)"): from the summary point before last; `before` (the oldest shown), the
        stretch back to the summary point before it - SIDE_FIRST_MOST of them where there is none; `around` (a
        message found), from a few before it up to `before`. "earlier": whether more was said before what comes.
        BY COUNT TOO (the user, 2026-11-24): the first stretch and each one back at most SIDE_FIRST_MOST messages said
        (the marks are not counted) - whichever is fewer, that or back to the point; the rest as the user scrolls up."""
        # THE NOTIFICATIONS' OWN (view "notes"; the user, 2026-11-30: two views) - or the chat's.
        notes_view = str(request.get("view") or "") == "notes"
        ident = app.notes_conversation() if notes_view else app.side_conversation()
        before = str(request.get("before") or "") or None
        around = str(request.get("around") or "")
        marks = [one for one in app.conversations.stretch(ident, before=None)
                 if one.get("role") == "system" and (one.get("metadata") or {}).get("origin") == "compacted"]
        points = sorted({str((one["metadata"] or {}).get("at") or "") for one in marks} - {""})
        if around:
            found = app.conversations.message(around)
            if not found or found.get("conversation_id") != ident:
                return {"conversation_id": ident, "messages": [], "followups": [], "earlier": bool(before),
                        "from": before or ""}
            lead = app.conversations.stretch(ident, before=found["created_at"], limit=SIDE_AROUND)
            since = lead[0]["created_at"] if lead else found["created_at"]
            said = app.conversations.stretch(ident, before=before, since=since, limit=SIDE_MOST_AT_ONCE,
                                             said_only=True)
        else:
            back = [one for one in points if not before or one < before]
            # The point before the last one under it: what is shown begins just after the last one - at most
            # SIDE_FIRST_MOST of it, the newest (2026-11-24).
            start = back[-2] if len(back) >= 2 else None
            said = app.conversations.stretch(ident, before=before, after=start,
                                             limit=SIDE_NOTES_MOST if notes_view else SIDE_FIRST_MOST,
                                             said_only=True)
        oldest = said[0]["created_at"] if said else (before or "")
        # Its summary marks, where they stand among what comes.
        shown = said + [one for one in marks if oldest <= str((one["metadata"] or {}).get("at") or "")
                        and (not before or str((one["metadata"] or {}).get("at") or "") < before)]
        # Only what was said counts: a mark alone before it is nothing more to scroll up to.
        earlier = bool(oldest and app.conversations.stretch(ident, before=oldest, limit=1, said_only=True))
        _with_own_answers(shown)
        # NOT READ YET, EACH SAID SO (agent/side_reads.py; the user, 2026-12-03) - the page marks it.
        try:
            unread = _side_unread()
            still = set(unread["notes" if notes_view else "chat"])
            for one in shown:
                if one.get("id") in still:
                    one["unread"] = True
        except Exception:
            log.debug("what is unread could not be read", exc_info=True)
            unread = None
        return {"conversation_id": ident, "messages": shown, "from": oldest, "earlier": earlier,
                **({"unread": unread} if unread is not None else {}),
                # WHAT WAITS FOR ITS TURN (agent/two_speed.py `queue`): over the box, not in the chat yet
                **({"queue": app.two_speed.queue(ident)} if not before and not around else {}),
                # THE OTHER VIEW'S CONVERSATION, known at once - its history drawn only when it is shown
                "notes_conversation_id": ident if notes_view else app.notes_conversation(),
                "followups": app.conversations.followups([one["id"] for one in said])}

    def _side_unread() -> Dict[str, Any]:
        from ..agent import side_reads as _side_reads
        return _side_reads.unread(app.db, app.side_conversation(), app.notes_conversation())

    @route("GET", "/api/side/unread")
    def side_unread(request: Any) -> Any:
        """WHAT THE AGENT SAID AND THE USER HAS NOT READ YET, by view (agent/side_reads.py): the page's marks and dots."""
        return _side_unread()

    @route("GET", "/api/side/idle")
    def side_idle(request: Any) -> Any:
        """HOW LONG SINCE THE USER'S LAST KEY OR MOVE OF THE MOUSE, anywhere (the system's own count) - for the side panel
        to count a message read that stood in view while they were at the computer (notes.js sideReadSweep); None where
        the system does not say."""
        try:
            idle = app.platform.activity.seconds_since_input()
        except Exception:
            idle = None
        return {"idle": None if idle is None else round(float(idle), 1)}

    @route("POST", "/api/side/read")
    def side_read(request: Any) -> Any:
        """READ (the user, 2026-12-03: "滚到眼前，加一个兜底是鼠标点一下"): these messages (`ids`) and the messages of these
        notifications (`notes`) - what is unread after it said back."""
        from ..agent import side_reads as _side_reads
        ids, notes = request.get("ids"), request.get("notes")
        _side_reads.mark(app.db, [str(one) for one in ids] if isinstance(ids, list) else [],
                         [str(one) for one in notes] if isinstance(notes, list) else [],
                         notes_conversation=app.notes_conversation())
        return _side_unread()

    def _with_own_answers(messages: List[Dict[str, Any]]) -> None:
        """A notification told in the chat before its own answers were kept with it (the user, 2026-11-24: "这里怎么
        又变成got it 而不是之前的downloaded"): its answers and its question read from the notification itself, so the
        card drawn again from the chat offers them rather than the generic ones."""
        service = getattr(app, "notifications", None)
        if service is None:
            return
        for one in messages:
            meta = one.get("metadata")
            if not isinstance(meta, dict) or meta.get("origin") != "notification" or "quick" in meta:
                continue
            ident = str(meta.get("notification_id") or "")
            try:
                told = service.get(ident) if ident else None
            except Exception:
                told = None
            kept = (told or {}).get("metadata") or {}
            if isinstance(kept.get("quick"), list):
                meta["quick"] = kept["quick"]
            if kept.get("work_question") and not meta.get("work_question"):
                meta["work_question"] = kept["work_question"]

    def _learn_reaction(reply: Dict[str, Any], meaning: str, action: str) -> None:
        """The user's reaction to one of the agent's chat replies: a lesson's evidence, kept as every other - the
        reply, what they had said to it, and what they made of it."""
        lessons = getattr(app, "lessons", None)
        if lessons is None:
            return
        try:
            # Up to it, those said in the same instant too (made one after another, they can share their time).
            asked = [one for one in app.conversations.stretch(str(reply.get("conversation_id") or ""),
                                                              before=str(reply.get("created_at") or "") + "￿",
                                                              limit=8)
                     if one.get("role") == "user" and one.get("id") != reply.get("id")]
            situation = (f"The agent answered in the chat: \"{str(reply.get('content') or '')[:1500]}\""
                         + (f" - to the user's \"{str(asked[-1].get('content') or '')[:500]}\"" if asked else ""))
            lessons.record("general", str(reply.get("id") or ""), situation, action=action, reason=meaning,
                           content=situation)
        except Exception:
            log.info("a reaction to a chat reply could not be learned from", exc_info=True)

    @route("POST", "/api/side/react")
    def side_react(request: Any) -> Any:
        """A QUICK REACTION TO WHAT THE AGENT SAID (the user, 2026-11-17: "agent的每个回复，有一个快速emoji功能") - an
        emoji, or `bad` (the content was bad: "要在emoji旁边加一个快速的bad content"): put on (`on`) or taken off - kept
        with the message (and with the notification it told), told to the turns after; on a notification, an answer to
        learn from, as every other ("bad content, emoji都是要被作为学习的对象")."""
        from ..agent.chat_pictures import BAD_CONTENT, GOOD_CONTENT, REACTIONS
        # GOOD OR BAD CONTENT, THE THUMBS (the user, 2026-11-20: "所有content, good 和bad 都放在快速栏，(大拇指和倒拇指)
        # ... good 和bad是代表好推送和坏推送"): one of them at most - pressing one takes the other off.
        good = bool(request.get("good", False))
        bad = bool(request.get("bad", False)) and not good
        judged = good or bad
        emoji = "" if judged else str(request.get("emoji") or "")
        if not judged and emoji not in REACTIONS:
            return {"error": "not a reaction"}
        on = bool(request.get("on", True))
        judgement = ({"good_content": on, **({"bad_content": False} if on else {})} if good else
                     {"bad_content": on, **({"good_content": False} if on else {})} if bad else {})
        meaning = GOOD_CONTENT if good else BAD_CONTENT if bad else f"reacted with {emoji} ({REACTIONS.get(emoji, '')})"
        action = "good_content" if good else "bad_content" if bad else "reaction"

        def flip(kept: Any) -> List[str]:
            now = [one for one in (kept or []) if one != emoji]
            return now + [emoji] if on else now
        ident, note = str(request.get("id") or ""), str(request.get("note") or "")
        side = app.side_conversation()
        target = app.conversations.message(ident) if ident else None
        if target is None and note:
            target = next((one for one in reversed(app.conversations.stretch(side))
                           if one.get("role") == "assistant"
                           and (one.get("metadata") or {}).get("notification_id") == note), None)
        if target is not None:
            kept = target.get("metadata") or {}
            app.conversations.set_metadata(target["id"], judgement if judged
                                           else {"reactions": flip(kept.get("reactions"))})
            if on and not note and not kept.get("notification_id"):
                # A CHAT REPLY'S, LEARNED FROM AT ONCE (the user, 2026-11-17: "这个一点反应就立刻学习"): not left to the
                # quiet summary - a reply already summarised would never be learned from.
                _learn_reaction(target, meaning, action)
        told = app.notifications.get(note) if note else None
        if told is not None:
            meta = dict(told.get("metadata") or {})
            if judged:
                meta.update(judgement)
            else:
                meta["reactions"] = flip(meta.get("reactions"))
            app.notifications.set_metadata(note, meta)
            if on:
                try:
                    app.learn_answer(told, action, meaning=meaning)
                except Exception:
                    log.info("a reaction could not be learned from", exc_info=True)
        return {"ok": target is not None or told is not None}

    @route("GET", "/api/side/search")
    def side_search(request: Any) -> Any:
        """WORDS FOUND IN WHAT WAS SAID (the user, 2026-11-17: "要支持搜索功能，可以做exact match找到之前的聊天内容并且
        display in chat context (类似wechat的搜索机制)"): the messages with them, exactly, the newest first - each with
        a little round where they are."""
        words = str(request.get("q") or "").strip()
        # THE NOTIFICATIONS TOO (the user, 2026-12-08: "sidebar的整体search, 是不是只对main chat有效，对notification无效。
        # 能不能都有效"): their own conversation (app.notes_conversation) searched as the chat's, each hit saying whose -
        # the newest of both first.
        found = []
        if words:
            for view, ident in (("chat", app.side_conversation()), ("notes", app.notes_conversation())):
                found += [dict(one, view=view) for one in app.conversations.search(ident, words, limit=SIDE_SEARCH_MOST)]
            found.sort(key=lambda one: str(one.get("created_at") or ""), reverse=True)
            found = found[:SIDE_SEARCH_MOST]
        hits = []
        for one in found:
            text = str(one.get("content") or "")
            at = text.lower().find(words.lower())
            start = max(0, at - SIDE_SEARCH_ROUND)
            hits.append({"id": one["id"], "role": one["role"], "created_at": one["created_at"], "view": one["view"],
                         "before": ("…" if start else "") + text[start:at], "found": text[at:at + len(words)],
                         "after": text[at + len(words):at + len(words) + SIDE_SEARCH_ROUND * 2]})
        return {"hits": hits}

    # -- THE INSTRUCTION PANEL (agent/instruction/; the user, 2026-12-03) ------------------------------------------
    def _instruction() -> Any:
        chat = getattr(app, "instruction", None)
        if chat is None:
            raise ApiError("the Instruction panel is not ready", 409)
        return chat

    @route("GET", "/api/instruction")
    def instruction_opening(_request: Any) -> Any:
        """Its conversation, what is new in the manual since the update before, and the questions a press away."""
        return _instruction().opening()

    @route("POST", "/api/instruction/ask")
    def instruction_ask(request: Any) -> Any:
        """A question answered - its words, and the places it points at (shown, a button, a picture)."""
        about = request.get("about")
        # ITS FILES AND PICTURES, READ AS THE CHAT READS THEM (the user, 2026-12-03: "就和chat什么的一样").
        asked = request.get("attachments")
        ids = [str(one) for one in asked if str(one or "").strip()] if isinstance(asked, list) else []
        attached = None
        if ids:
            files = getattr(app, "chat_files", None)
            if files is None:
                raise ApiError("the files cannot be read just now", 409)
            try:
                attached = files.for_the_model(ids)
            except ValueError as exc:
                raise ApiError(str(exc))
        said = _instruction().ask(str(request.get("message") or ""), about if isinstance(about, dict) else None,
                                  attached=attached)
        if said.get("error"):
            raise ApiError(said["error"])
        return said

    @route("POST", "/api/instruction/clear")
    def instruction_clear(_request: Any) -> Any:
        """The conversation begun again (its notes kept)."""
        _instruction().clear()
        return {"cleared": True}

    @route("GET", "/api/instruction/help")
    def instruction_help(request: Any) -> Any:
        """A FEATURE'S "?" (the user, 2026-12-03: "点开之后是一个描述（用display language), 然后可以chat about this"): its
        title and summary, in the display language where the interface's words have them."""
        one = _instruction().help_of(str(request.require("id")))
        if one is None:
            raise ApiError("no such feature in the manual", 404)
        from ..common import interface_words
        return dict(one, title=interface_words.shown(one["title"], app.config),
                    summary=interface_words.shown(one["summary"], app.config))

    @route("GET", "/api/instruction/places")
    def instruction_places(_request: Any) -> Any:
        """Every place the manual names, by its section - where the page puts each feature's "?"."""
        return {"places": [{"id": ident, "places": places} for ident, places in _instruction().manual.places().items()]}

    @route("POST", "/api/instruction/about")
    def instruction_about(request: Any) -> Any:
        """A "?"'s Chat about this pressed in the main window: the side panel turned to the Instruction tab with it
        as the reference."""
        one = _instruction().help_of(str(request.require("id")))
        if one is None:
            raise ApiError("no such feature in the manual", 404)
        from ..common import interface_words
        app.side_events.tell("instruction_about", id=one["id"], title=interface_words.shown(one["title"], app.config))
        return {"told": True}

    @route("POST", "/api/instruction/open")
    def instruction_open(request: Any) -> Any:
        """A PLACE IN THE MAIN WINDOW, OPENED (the user chose, 2026-12-03: "只讲 + 一键打开那一页"): the app's window at
        its tab, the place lit there - signed in, as a notification's link opens it."""
        from urllib.parse import quote
        tab, selector = str(request.get("tab") or ""), str(request.get("selector") or "")
        if not tab and not selector:
            raise ApiError("no place")
        # its Settings view and what is pressed open there too (api/web/goto.js; 2026-12-03: "add model的提示，最好有
        # 链接直接弹add model的那个panel")
        place = "/#show=" + "|".join(quote(part, safe="") for part in (
            tab, selector, str(request.get("words") or ""), str(request.get("view") or ""),
            str(request.get("press") or "")))
        # IN THE APP'S OWN WINDOW, ONE ONLY (the user, 2026-12-03: "是打开自己的panel, 不是网页，一次也只能打开一个"): brought
        # back where it is open; the browser only where there is no desktop (a server run alone).
        opener = getattr(app, "open_page_at", None)
        if callable(opener) and opener(tab or "overview", place[2:]):
            return {"opened": True}
        import webbrowser
        url = app.sign_in_url(place) if callable(getattr(app, "sign_in_url", None)) else place
        return {"opened": bool(webbrowser.open(url))}

    @route("POST", "/api/instruction/picture")
    def instruction_picture(request: Any) -> Any:
        """A picture of a place in the side panel, its box as the page measured it on the screen."""
        box = request.get("box")
        said = _instruction().picture(box if isinstance(box, list) else [], str(request.get("words") or ""),
                                      str(request.get("place") or ""))
        if said.get("error"):
            raise ApiError(said["error"])
        return said

    @route("GET", "/api/instruction/picture")
    def instruction_picture_file(request: Any) -> Any:
        path = _instruction().picture_path(str(request.require("id")))
        if path is None:
            raise ApiError("no such picture", 404)
        return Raw(path.read_bytes(), "image/png")

    @route("GET", "/api/side/stream")
    def side_stream(request: Any) -> Any:
        """THE SIDE PANEL TOLD WHAT CHANGED, AS IT CHANGES (api/side_events.py): one connection held open -
        "notes", the waiting list; "turn", a chat turn by its id. Back after a moment away, what it missed
        since the last it had (its Last-Event-ID, or ?since=)."""
        said = request.headers.get("Last-Event-ID") or request.get("since") or 0
        try:
            since = int(said)
        except (TypeError, ValueError):
            since = 0
        return Stream(app.side_events.stream(since))

    @route("POST", "/api/notifications/open_link")
    def notifications_open_link(request: Any) -> Any:
        """A LINK IN THE SIDE PANEL, IN THE USER'S OWN BROWSER (the user, 2026-11-13: "open the page 弹出来的google
        chrome没法显示" - the panel's own browser, kept off the screen and signed in nowhere, opened it) -
        a web address only."""
        url = str(request.require("url")).strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ApiError("only a web address is opened")
        # A PLACE IN THE REPORT (the user, 2026-11-17: "这个需要加link, 跳到panel里的细节"): the app's own window
        # turned to the report, that event opened - as a notification's "Go to it" does.
        from ..agent.reports import REPORT_PLACE
        base = getattr(app, "api_base_url", "")
        own, _hash, place = url.partition("#")
        if isinstance(base, str) and base and own.rstrip("/") == base.rstrip("/") and place.startswith(REPORT_PLACE):
            from urllib.parse import unquote
            import time as _time
            app.report_wanted = {"place": {"event": unquote(place[len(REPORT_PLACE):])}, "at": _time.time()}
            opener = getattr(app, "open_report_window", None)
            return {"opened": bool(opener()) if callable(opener) else False, "report": True}
        import webbrowser
        return {"opened": bool(webbrowser.open(url))}

    @route("POST", "/api/notifications/go_to")
    def notifications_go_to(request: Any) -> Any:
        """A NOTIFICATION'S "GO TO IT" (the user, 2026-11-15: "应该能直接到他这个task item的位置"): the app's window
        turned to the report, at the event and the entry of its thing."""
        said = app.go_to_in_report(str(request.require("id")))
        if not said.get("place"):
            raise ApiError("it is in no event of the report", 404)
        return said

    @route("POST", "/api/notifications/panel_hide")
    def notifications_panel_hide(_request: Any) -> Any:
        """THE SIDE PANEL PUT AWAY, slid out to the edge and kept for the next time (the user,
        2026-11-13: "有没有更natural的方式从侧边弹出") - `hidden` False where the desktop cannot: the page
        closes itself."""
        hide = getattr(app, "hide_notes_panel", None)
        try:
            return {"hidden": bool(hide()) if callable(hide) else False}
        except Exception:
            return {"hidden": False}

    @route("POST", "/api/notifications/panel_wide")
    def notifications_panel_wide(request: Any) -> Any:
        """THE SIDE PANEL WIDER FOR ITS PICTURE, OR BACK (2026-11-16) - `wide` False where the desktop cannot
        make it so: the page puts the picture above the chat."""
        # DRAGGED BY ITS EDGE (2026-11-16: "那个side bar 要允许我鼠标拖动size"): "width" as it is dragged, "final"
        # when it is let go - kept, and the other windows moved for it then.
        # PRESSED, ON WINDOWS: followed by the desktop from where the pointer is, till it is let go.
        if request.get("grab"):
            grab = getattr(app, "grab_notes_panel", None)
            try:
                return {"grabbed": bool(grab(bool(request.get("wide")))) if callable(grab) else False}
            except Exception:
                return {"grabbed": False}
        if request.get("width") is not None:
            size = getattr(app, "size_notes_panel", None)
            try:
                return {"sized": bool(size(int(request.get("width")), bool(request.get("final")),
                                           bool(request.get("wide"))))
                        if callable(size) else False}
            except (TypeError, ValueError):
                raise ApiError("width is a number")
            except Exception:
                return {"sized": False}
        widen = getattr(app, "widen_notes_panel", None)
        try:
            return {"wide": bool(widen(bool(request.get("wide")))) if callable(widen) else False}
        except Exception:
            return {"wide": False}

    @route("POST", "/api/notifications/panel_drawer")
    def notifications_panel_drawer(request: Any) -> Any:
        """A DRAWER OF THE SIDE PANEL'S RAIL OUT TO ITS LEFT, OUTSIDE IT, OR SHUT (the user, 2026-11-24: "不要弹在sidebar里，
        弹在sidebar左边" - "空间更大"): {"width": n} - the page's pixels - out: {"out": whether it is}; {"out": false} shut:
        {"in": whether one was out}. "out" False where the desktop cannot: the page opens it over the chat."""
        drawer = getattr(app, "drawer_notes_panel", None)
        if request.get("width") is None:
            try:
                return {"in": bool(drawer(None)) if callable(drawer) else False}
            except Exception:
                return {"in": False}
        try:
            width = max(1, min(4000, int(request.get("width"))))
        except (TypeError, ValueError):
            raise ApiError("width is a number")
        # "apart": IN A WINDOW OF ITS OWN against the panel's left edge, the panel untouched - nothing flashes (the user,
        # 2026-11-24: "还是要先闪一下 ... 能不能有不闪的方法"); {"out": true, "apart": true} - or out False, and the page
        # asks again without it (the panel widened leftwards).
        if request.get("apart"):
            apart = getattr(app, "drawer_apart_notes_panel", None)
            try:
                out = bool(apart(width, str(request.get("size") or "full"), str(request.get("which") or "")[:40])) \
                    if callable(apart) else False
            except Exception:
                out = False
            # WHICH DRAWER, AND WHAT OPENED IT, in the log (2026-11-25: a black drawer at the panel's left while the user
            # typed - "你查不出是什么吗"): the page says them.
            # ITS WINDOW STILL BEING MADE (the user, 2026-11-30, just after a start: the panel widened instead, and a
            # drawer made smaller there left the rest black): said, for the page to wait and ask again.
            made = getattr(app, "drawer_being_made", None)
            making = bool(not out and callable(made) and made())
            log.info("the side panel's drawer shown apart: %s (%s), %s px - %s", str(request.get("which") or "?")[:40],
                     str(request.get("by") or "?")[:80], width,
                     "out" if out else "its window still being made" if making else "not out")
            return {"out": out, "apart": out, **({"making": True} if making else {})}
        try:
            return {"out": bool(drawer(width)) if callable(drawer) else False}
        except Exception:
            return {"out": False}

    @route("POST", "/api/notifications/drawer_size")
    def notifications_drawer_size(request: Any) -> Any:
        """THE DRAWER'S WINDOW AS TALL AS ASKED - "full", "small" or "bar" (the instructions panel's collapse and size
        buttons; the user, 2026-11-30) - "which": the drawer now in it, taken to its own place and size when it is another
        than before (the user, 2026-12-11: "每个打开的大小和位置都是单独保存的"). {"placed": whether its window was} - False where it is no window of its own (the
        page lays itself out alone)."""
        size = str(request.get("size") or "")
        if size not in ("full", "small", "bar"):
            raise ApiError("size is full, small or bar")
        sized = getattr(app, "drawer_size_notes_panel", None)
        try:
            return {"placed": bool(sized(size, str(request.get("which") or "")[:40])) if callable(sized) else False}
        except Exception:
            return {"placed": False}

    @route("POST", "/api/notifications/panel_pin")
    def notifications_panel_pin(request: Any) -> Any:
        """THE SIDE PANEL PINNED TO THE RIGHT, OR NOT (the user, 2026-11-16: "只有user主动选择固定在右边，才是缩放的
        view") - "pinned" true or false; none, only asked. Whether it is pinned."""
        pin = getattr(app, "pin_notes_panel", None)
        said = request.get("pinned")
        try:
            return {"pinned": bool(pin(None if said is None else bool(said))) if callable(pin) else False}
        except Exception:
            return {"pinned": False}

    @route("POST", "/api/notifications/panel_full")
    def notifications_panel_full(request: Any) -> Any:
        """THE SIDE PANEL OVER THE WHOLE SCREEN, OR BACK (the user, 2026-11-20: "加一个全屏图标") - "full" true or
        false; none, only asked. Whether it is full; "can" False where the desktop cannot make it so."""
        full = getattr(app, "full_notes_panel", None)
        said = request.get("full")
        if not callable(full):
            return {"full": False, "can": False}
        try:
            # On a Mac too (2026-11-21: "你mac side panel怎么没有全屏这个" - ui/mac_panel.py fill_side_panel).
            return {"full": bool(full(None if said is None else bool(said))), "can": sys.platform in ("win32", "darwin")}
        except Exception:
            return {"full": False, "can": False}

    @route("POST", "/api/notifications/bad")
    def notifications_bad(request: Any) -> Any:
        """The user marked a notification as a bad one: a lesson."""
        lesson = app.bad_notification(str(request.require("id")),
                                      said=str(request.get("why") or ""))
        if lesson is None:
            raise ApiError("notification not found", 404)
        return {"ok": True, "lesson": lesson}

    @route("POST", "/api/notifications/answer")
    def notifications_answer(request: Any) -> Any:
        """An answer given in the waiting list, as on the bubble: the notification is done with."""
        ident = str(request.require("id"))
        try:
            question = app.feedback.answer(str(request.require("question")),
                                           str(request.require("answer")), notification_id=ident)
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        if question is None:
            raise ApiError("question not found", 404)
        app.notifications.mark_read(ident)
        return {"ok": True}

    @route("POST", "/api/notifications/read")
    def notifications_read(request: Any) -> Any:
        if request.get("all"):
            app.notifications.mark_all_read()
        else:
            app.notification_got_it(str(request.require("id")))
        return {"ok": True}

    # ---------------------------------------------------------------- tokens
    # WHAT THE MODELS SPENT, FOR THE OVERVIEW - in every build (found
    # 2026-10-27: the Overview's Token usage asked the Debugger's routes,
    # which a released build does not serve, and was empty for everyone).
    @route("GET", "/api/tokens")
    def tokens(_request: Any) -> Any:
        """Tokens spent, call by call (the latest), and by kind of work."""
        metrics = app.observability.snapshot().get("model_metrics") or {}
        return {key: metrics.get(key) for key in
                ("tokens_over_time", "measured_since", "by_task", "totals")}

    @route("GET", "/api/tokens/by_day")
    def tokens_by_day(request: Any) -> Any:
        """Tokens spent per day and kind of work, over the last ?days= days,
        cut at the reader's midnight (?east= minutes east of UTC)."""
        return app.model_calls.by_day(days=request.int_param("days", 30),
                                      minutes_east=request.int_param("east", 0))

    # -------------------------------------------------------------- debugger
    @route("GET", "/api/debugger/tokens_by_day")
    def debugger_tokens_by_day(request: Any) -> Any:
        """Tokens spent per day and kind of work, over the last ?days= days,
        cut at the reader's midnight (?east= minutes east of UTC)."""
        return app.model_calls.by_day(days=request.int_param("days", 30),
                                      minutes_east=request.int_param("east", 0))

    @route("GET", "/api/debugger/call_cache")
    def debugger_call_cache(request: Any) -> Any:
        """EACH CALL'S CACHE AND COST (models/call_cache.py; the user, 2026-11-24: "所有prompt调用在debugger模式运行的情况下
        都记录cache cost, 真实cost, 是否hit cache之类。这样之后就不用replay, 可以直接看到cost"): the latest rows and each kind
        summed - ?task= (a kind, its causes with it), ?hours= (the last so many; 24 by default, 0 for all kept) or
        ?since= (an ISO time), ?limit= rows."""
        from datetime import timedelta as _timedelta

        from ..common.events.models import iso as _iso, utcnow as _utcnow
        keeper = getattr(getattr(app, "models", None), "call_cache", None)
        if keeper is None:
            return {"on": False, "kept_days": 0, "rows": [], "by_task": []}
        since = str(request.get("since") or "").strip() or None
        if since is None:
            hours = request.int_param("hours", 24)
            since = _iso(_utcnow() - _timedelta(hours=hours)) if hours > 0 else None
        return keeper.report(task=str(request.get("task") or "").strip()[:120], since=since,
                             limit=request.int_param("limit", 100))

    @route("GET", "/api/debugger")
    def debugger(_request: Any) -> Any:
        snapshot = app.observability.snapshot()
        # Section 105 - the release version is visible in the Debugger.
        snapshot["application"] = {
            "name": APP_NAME,
            "version": __version__,
            "packaged": is_frozen(),
            "paths": app.paths.describe(),
        }
        snapshot["agent_metrics"].update(
            {
                "heartbeat_executions": app.observability.get_state("heartbeat.last"),
                "scheduler": app.scheduler.status(),
                "listener_provider_state": app.listener.health()["providers"],
                "library": app.library.stats(),
            }
        )
        snapshot["models"] = app.models.describe()
        snapshot["runtime"] = app.runtime.describe()
        return snapshot

    @route("GET", "/api/bus")
    def bus(request: Any) -> Any:
        return {"events": app.bus.recent(limit=request.int_param("limit", 50))}

    # ------------------------------------------------- system debugger (§14)
    def _window(request: Any):
        """Live vs. historical mode (section 14.32.10)."""
        minutes = request.get("minutes")
        return app.observability_service.window(int(minutes)) if minutes else None

    @route("GET", "/api/debugger/modules")
    def debugger_modules(request: Any) -> Any:
        """Section 14.33: one panel per module - what it is, and what is in it."""
        from ..debugger.modules import has_detail

        service = app.observability_service
        components = service.registry.components()
        wanted = str(request.get("type") or "")
        modules = []
        for component in components:
            described = component.to_dict() if hasattr(component, "to_dict") else dict(component)
            if described.get("component_type") == "subsystem":
                continue          # a grouping, not a module with contents
            if wanted and described.get("component_type") != wanted:
                continue
            modules.append({
                "id": described.get("id"),
                "name": described.get("name"),
                "description": described.get("description") or "",
                "component_type": described.get("component_type"),
                "parent": described.get("parent_component"),
                "status": _safe_call(component, "status_provider"),
                "metrics": _safe_call(component, "metrics_provider"),
                "has_detail": has_detail(str(described.get("id"))),
            })
        modules.sort(key=lambda m: (not m["has_detail"], m["name"] or ""))
        return {"monitoring": service.monitoring_enabled, "modules": modules}

    def _safe_call(component: Any, attribute: str) -> Any:
        provider = getattr(component, attribute, None)
        if not callable(provider):
            return {}
        try:
            return provider() or {}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    @route("GET", "/api/debugger/module")
    def debugger_module(request: Any) -> Any:
        """What one module actually holds (section 14.33)."""
        from ..debugger.modules import detail_for

        module_id = str(request.require("id"))
        options = {key: request.get(key) for key in
                   ("event_type", "source", "type", "status", "limit")
                   if request.get(key)}
        return {"id": module_id,
                "monitoring": app.observability_service.monitoring_enabled,
                "detail": detail_for(app, module_id, options)}

    @route("GET", "/api/debugger/listener")
    def debugger_listener(request: Any) -> Any:
        from ..debugger.listener import snapshot

        return snapshot(app, hours=request.int_param("hours", 24),
                        application=str(request.get("application") or "")[:300],
                        source=str(request.get("source") or "")[:100],
                        limit=request.int_param("limit", 30))

    @route("POST", "/api/debugger/monitoring")
    def debugger_monitoring(request: Any) -> Any:
        """The master switch (section 14.33).

        Written to settings as well as applied, so it survives a restart -
        a switch that silently turns itself back on is worse than none.
        """
        enabled = bool(request.require("enabled"))
        app.config.set("debugger_enabled", enabled)
        app.observability_service.set_monitoring(enabled)
        return {"monitoring": app.observability_service.monitoring_enabled}

    @route("GET", "/api/debugger/topology")
    def debugger_topology(_request: Any) -> Any:
        """Section 14.16 - generated from the runtime component registry."""
        return app.observability_service.topology()

    @route("GET", "/api/debugger/component")
    def debugger_component(request: Any) -> Any:
        detail = app.observability_service.component_detail(
            str(request.require("id")), since=_window(request)
        )
        if detail is None:
            raise ApiError("unknown component", 404)
        return detail

    @route("GET", "/api/debugger/connection")
    def debugger_connection(request: Any) -> Any:
        detail = app.observability_service.connection_detail(
            str(request.require("id")), since=_window(request)
        )
        if detail is None:
            raise ApiError("unknown connection", 404)
        return detail

    @route("GET", "/api/debugger/timeline")
    def debugger_timeline(request: Any) -> Any:
        """Section 14.31.5 / 14.31.6 - the trace timeline and its filters."""
        filters: Dict[str, Any] = {}
        for key in ("task_id", "trace_id", "component", "connection_id", "severity",
                    "event_type"):
            value = request.get(key)
            if value:
                filters[key] = value
        since = _window(request)
        if since:
            filters["since"] = since
        return {"traces": app.observability_service.timeline(
            limit=request.int_param("limit", 40), **filters)}

    @route("GET", "/api/debugger/trace")
    def debugger_trace(request: Any) -> Any:
        return app.observability_service.trace_detail(str(request.require("id")))

    @route("GET", "/api/debugger/tests")
    def debugger_tests(request: Any) -> Any:
        service = app.observability_service
        component_id = request.get("component")
        connection_id = request.get("connection")
        if component_id:
            tests = service.diagnostics.for_component(str(component_id))
        elif connection_id:
            tests = service.diagnostics.for_connection(str(connection_id))
        else:
            tests = service.diagnostics.all()
        return {"tests": [t.to_dict() for t in tests],
                "grouped": service.diagnostics.grouped(),
                "history": service.diagnostics.history(limit=25)}

    @route("POST", "/api/debugger/tests/run")
    def debugger_run_test(request: Any) -> Any:
        """Section 14.32.7 - runs inside the normal permission boundaries."""
        result = app.observability_service.diagnostics.run(str(request.require("test_id")))
        return result.to_dict()

    # ------------------------------------------------------- chat debugger
    # The chat, run with every step written down: scripted scenarios on a
    # throwaway application, or a prompt of the user's own on this one. Made
    # the first time its tab asks, and - like every route under this prefix -
    # not served at all by a build without the Debugger, which never imports
    # it.
    import threading as _threading

    chat_debugger_made = _threading.Lock()

    def _chat_debugger() -> Any:
        from ..debugger.chat import ChatDebugger

        with chat_debugger_made:
            if getattr(app, "chat_debugger", None) is None:
                app.chat_debugger = ChatDebugger(app)
            return app.chat_debugger

    # ------------------------------------------- what the lessons gave each decision
    @route("GET", "/api/debugger/lessons/retrievals")
    def lesson_retrievals(request: Any) -> Any:
        """EVERY RETRIEVAL OF THE LESSONS (the user, 2026-11-07), newest first, by site: what it
        was asked with, in English, and what came back with its score (lessons/retrieve.py)."""
        from ..heartbeat.lessons.retrieve import recorded
        return recorded(app.db, str(request.get("site") or ""),
                        request.int_param("most", 200))

    # ---------------------------------------------------- resource debugger
    # What the application costs the computer, as it goes: its processes'
    # processors, memory and graphics, by what each is for, and its folders
    # on disk (debugger/resources.py). Sampled only while its tab asks.
    resources_made = _threading.Lock()

    def _resources() -> Any:
        from ..debugger.resources import ResourceWatch

        with resources_made:
            if getattr(app, "resource_watch", None) is None:
                app.resource_watch = ResourceWatch(app)
            return app.resource_watch

    @route("GET", "/api/debugger/resources")
    def resource_debugger_now(_request: Any) -> Any:
        return _resources().now()

    @route("POST", "/api/debugger/resources/disk")
    def resource_debugger_disk(_request: Any) -> Any:
        """The folders measured again, behind the page."""
        return _resources().measure_disk()

    @route("POST", "/api/debugger/resources/leftovers")
    def resource_debugger_leftovers(_request: Any) -> Any:
        """The processes an earlier run of the application left, ended -
        each with what it started."""
        return {"ended": app.end_leftovers()}

    @route("GET", "/api/debugger/chat")
    def chat_debugger_runs(_request: Any) -> Any:
        return _chat_debugger().snapshot()

    @route("GET", "/api/debugger/chat/run")
    def chat_debugger_run_detail(request: Any) -> Any:
        try:
            return _chat_debugger().detail(str(request.require("id")))
        except KeyError:
            raise ApiError("there is no such chat debugger run", 404)

    @route("POST", "/api/debugger/chat/run")
    def chat_debugger_run(request: Any) -> Any:
        from ..debugger.chat import ChatDebuggerBusy

        message = request.get("message")
        test_id = request.get("test_id")
        conversation_id = request.get("conversation_id")
        if message is not None:
            if not isinstance(message, str) or not message.strip():
                raise ApiError("the prompt is empty")
            if test_id:
                raise ApiError("run either a test or a prompt, not both")
        elif not isinstance(test_id, str) or not test_id:
            raise ApiError("name a test to run, or write a prompt")
        if conversation_id is not None and not isinstance(conversation_id, str):
            raise ApiError("conversation_id must be text")
        try:
            return _chat_debugger().run(test_id=test_id, message=message,
                                        conversation_id=conversation_id or None)
        except KeyError:
            raise ApiError("there is no such chat test", 404)
        except ChatDebuggerBusy as exc:
            raise ApiError(str(exc), 409)

    @route("GET", "/api/debugger/search")
    def debugger_search(request: Any) -> Any:
        return app.observability_service.search(str(request.get("q", "")),
                                                limit=request.int_param("limit", 30))

    @route("POST", "/api/debugger/export")
    def debugger_export(request: Any) -> Any:
        """Section 14.27 - redacted, and written inside the workspace only."""
        service = app.observability_service
        report = service.diagnostic_report(
            trace_ids=request.get("trace_ids"),
            platform=app.platform.describe(),
        )
        from ..common.events.models import new_id

        name = f"diagnostic-report-{new_id('rep')}.json"
        path = app.runtime.write_text(
            # Section 32, as amended: a produced artifact, so it lands where
            # produced artifacts land. It still goes through the validated
            # write, so the route cannot be talked into writing anywhere else.
            app.policy.agent_subdir("exports") / name,
            __import__("json").dumps(report, indent=2, default=str),
        )
        return {"written": str(path), "bytes": path.stat().st_size,
                "workspace_only": True}

    # ------------------------------------------------------------ characters
    @route("GET", "/api/characters")
    def characters(request: Any) -> Any:
        """The avatars, each as the Avatar panel draws it; `?layers=1` with
        the pictures a live face is drawn on (large: asked for once)."""
        from ..agent.character.manager import DEFAULT_CHARACTER, avatar_name
        selected = str(app.config.get("character", DEFAULT_CHARACTER))
        layers = str(request.get("layers") or "") in ("1", "true")
        return {"characters": [app.characters.described(one["name"], layers=layers)
                               for one in app.characters.list_characters()],
                "selected": selected, "name": avatar_name(app.config, app.characters),
                "preview": app.characters.preview(selected)}

    @route("POST", "/api/characters/avatar")
    def create_avatar(request: Any) -> Any:
        """Set the active avatar from an uploaded or pixel-painted image."""
        package = app.characters.create_avatar(
            str(request.require("image")), pixel_art=bool(request.get("pixel_art", False))
        )
        app.config.set("character", package["name"])
        app.bus.publish("character.changed", {"name": package["name"]})
        return {"selected": package, "preview": app.characters.preview(package["name"])}

    # -------------------------------------------------------------- protocol
    @route("GET", "/api/protocol/identity")
    def identity(_request: Any) -> Any:
        if app.identity is None:
            raise ApiError("the agent protocol is unavailable (cryptography missing)", 503)
        return app.identity.public_identity()

    @route("POST", "/api/protocol/sign")
    def sign(request: Any) -> Any:
        """Prove possession of the private key to an external application."""
        if app.identity is None:
            raise ApiError("the agent protocol is unavailable", 503)
        return app.identity.sign_challenge(str(request.require("challenge")))

    @route("GET", "/api/protocol/applications")
    def applications(_request: Any) -> Any:
        return {"applications": app.app_registry.list(),
                "sessions": app.auth.describe()}

    @route("POST", "/api/protocol/register")
    def register_application(request: Any) -> Any:
        application_id = str(request.require("application_id"))
        public_key = str(request.require("public_key"))
        permissions = list(request.get("permissions") or ["ingest_events"])
        if not getattr(request, "authorized", True):
            # WITHOUT THE KEY: an application connecting itself. It may ask
            # for what such an application does, pushing events, and nothing more;
            # and it may not take over an application already registered -
            # replace its key, or undo the user's revoking it - since
            # anything on this machine can call this. It may say again what
            # it already is, which is what a reconnect does.
            from .access import EXTERNAL_PERMISSIONS

            if not set(permissions) <= EXTERNAL_PERMISSIONS:
                raise ApiError("an application may register itself only to push "
                               "events; anything more is granted from the "
                               "agent's own page", 403)
            existing = next((a for a in app.app_registry.list()
                             if a.get("application_id") == application_id), None)
            if existing is not None and (existing.get("revoked")
                                         or existing.get("public_key") != public_key):
                raise ApiError("that application is registered already; it can "
                               "be changed from the agent's own page", 403)
        return app.app_registry.register(
            application_id=application_id,
            public_key=public_key,
            permissions=permissions,
            display_name=str(request.get("display_name", "")),
        )

    @route("POST", "/api/protocol/revoke")
    def revoke_application(request: Any) -> Any:
        application_id = str(request.require("application_id"))
        revoked = app.app_registry.revoke(application_id)
        sessions = app.auth.revoke_application_sessions(application_id)
        return {"revoked": revoked, "sessions_terminated": sessions}

    @route("POST", "/api/protocol/permissions")
    def set_permissions(request: Any) -> Any:
        return app.app_registry.set_permissions(
            str(request.require("application_id")), list(request.require("permissions"))
        )

    @route("POST", "/api/protocol/challenge")
    def challenge(request: Any) -> Any:
        try:
            return app.auth.begin(str(request.require("application_id")))
        except AuthenticationError as exc:
            raise ApiError(str(exc), 401) from exc

    @route("POST", "/api/protocol/authenticate")
    def protocol_authenticate(request: Any) -> Any:
        try:
            return app.auth.complete(
                str(request.require("application_id")),
                str(request.require("challenge")),
                str(request.require("signature")),
            )
        except AuthenticationError as exc:
            raise ApiError(str(exc), 401) from exc

    return routes
