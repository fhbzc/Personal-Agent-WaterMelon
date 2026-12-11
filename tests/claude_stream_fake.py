"""A STAND-IN FOR CLAUDE CODE (tests/test_chat_live.py) - never the real client, which the tests must not run.

It speaks as the client does, as far as the application reads it:

* `auth status --json` and `--version`, answered at once;
* `-p` with no `--input-format`: the prompt read whole from standard input, one "result" printed, gone;
* `-p --input-format stream-json`: a LIVE SESSION - a turn for each {"type": "user", ...} line, each its stream of
  events and its "result", the conversation held: each turn's cache read grows by what it held before. A
  control_request {"subtype": "interrupt"} ends the turn under way (its "result" said "interrupted").

What it was started with and every turn's words are written, a JSON line each, to the file PA_FAKE_CLAUDE_LOG names.
Without --no-session-persistence it writes a session where the real client would - under the home's .claude - so
that a test can see none is ever written.

What a turn's words ask of it: "[[wait]]" - nothing till told to stop; "[[deaf]]" - deaf to that, for a while;
"[[limit]]" - the session limit's failure; "[[exit]]" - gone mid-turn; "[[tool:NAME]]" - the tool NAME called through
the application's own server (its --mcp-config) and what came back said; "[[slow:S]]" - S seconds before answering.
Everything here is made up.
"""

import json
import os
import queue
import re
import sys
import threading
import time
import urllib.request

ARGS = sys.argv[1:]
LOG = os.environ.get("PA_FAKE_CLAUDE_LOG", "")


def log(kind, **data):
    if not LOG:
        return
    with open(LOG, "a", encoding="utf-8") as kept:
        kept.write(json.dumps({"pid": os.getpid(), "kind": kind, **data}, ensure_ascii=False) + "\n")


def out(event):
    sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def flag(name):
    return ARGS[ARGS.index(name) + 1] if name in ARGS and ARGS.index(name) + 1 < len(ARGS) else ""


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(str(one.get("text") or "") for one in content or [] if one.get("type") == "text")


def pictures_of(content):
    return 0 if isinstance(content, str) else sum(1 for one in content or [] if one.get("type") == "image")


def call_tool(name, arguments):
    """A tool of the application's, called as the client calls one: over its MCP server."""
    config = json.loads(flag("--mcp-config") or "{}")
    url = ((config.get("mcpServers") or {}).get("pa") or {}).get("url")
    if not url:
        return "no server"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}}).encode()
    request = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        said = json.loads(answer.read() or b"{}")
    return (((said.get("result") or {}).get("content") or [{}])[0]).get("text", "")


def main():
    for stream in (sys.stdin, sys.stdout):              # UTF-8 both ways, as the client reads and writes
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if ARGS[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": True, "email": "someone@example.org", "subscriptionType": "max"}))
        return 0
    if ARGS[:1] == ["--version"]:
        print("9.9.9 (Claude Code, a stand-in)")
        return 0
    log("start", args=ARGS, live="--input-format" in ARGS, resumed=flag("--resume") or "")
    if "--no-session-persistence" not in ARGS:
        # Kept where the real client keeps it: <home>/.claude/projects/<its folder>/<session id>.jsonl - and a session
        # resumed that is not there refused, as the real client refuses it.
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or "."
        kept = os.path.join(home, ".claude", "projects", "stand-in")
        ident = flag("--resume") or flag("--session-id") or "session"
        path = os.path.join(kept, f"{ident}.jsonl")
        if flag("--resume") and not os.path.exists(path):
            sys.stderr.write(f"No conversation found with session ID: {ident}\n")
            return 1
        os.makedirs(kept, exist_ok=True)
        with open(path, "a", encoding="utf-8") as session:
            session.write("{}\n")
    model = flag("--model") or "claude-opus-5-5"
    if "--input-format" not in ARGS:
        prompt = sys.stdin.read()
        log("once", text=prompt[-2000:])
        out({"type": "result", "subtype": "success", "is_error": False, "result": "A summary, made up.",
             "usage": {"input_tokens": 9, "output_tokens": 4}, "modelUsage": {model: {"costUSD": 0.001}}})
        return 0
    inbox = queue.Queue()

    def read():
        for line in sys.stdin:
            inbox.put(line)
        inbox.put(None)
    threading.Thread(target=read, daemon=True).start()

    held, turn = 0, 0
    while True:
        line = inbox.get()
        if line is None:
            log("eof")
            return 0
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "control_request":
            out({"type": "control_response", "response": {"subtype": "success",
                                                          "request_id": event.get("request_id")}})
            continue
        if event.get("type") != "user":
            continue
        turn += 1
        content = (event.get("message") or {}).get("content")
        words = text_of(content)
        log("turn", n=turn, text=words, pictures=pictures_of(content))
        if turn == 1:
            out({"type": "system", "subtype": "init", "session_id": "stand-in", "model": model})
        out({"type": "stream_event", "event": {"type": "message_start"}})
        if "[[exit]]" in words:
            sys.stderr.write("the stand-in fell over\n")
            sys.stderr.flush()
            os._exit(3)
        if "[[limit]]" in words:
            out({"type": "result", "subtype": "success", "is_error": True,
                 "result": "You've hit your session limit · resets 11:50pm (Europe/Lisbon)"})
            continue
        stopped = False
        if "[[wait]]" in words or "[[deaf]]" in words:
            until = time.monotonic() + 20
            while time.monotonic() < until:
                try:
                    more = inbox.get(timeout=0.1)
                except queue.Empty:
                    continue
                if more is None:
                    return 0
                asked = json.loads(more)
                if asked.get("type") == "control_request" and "[[wait]]" in words:
                    out({"type": "control_response", "response": {"subtype": "success",
                                                                  "request_id": asked.get("request_id")}})
                    stopped = True
                    break
        if stopped:
            log("interrupted", n=turn)
            out({"type": "result", "subtype": "error_during_execution", "is_error": False, "result": "",
                 "usage": {"input_tokens": 3, "output_tokens": 0, "cache_read_input_tokens": held // 4}})
            held += len(words)
            continue
        slow = re.search(r"\[\[slow:([\d.]+)\]\]", words)
        if slow:
            time.sleep(float(slow.group(1)))
        said = ""
        for name in re.findall(r"\[\[tool:(\w+)\]\]", words):
            said += f" {name} said {call_tool(name, {'code': 'print(1)'})}"
        own = [one for one in words.strip().splitlines() if one.strip() and not one.startswith("[")]
        reply = f"echo {turn}: {own[-1][:80] if own else ''}{said}"
        out({"type": "stream_event", "event": {"type": "content_block_delta",
                                               "delta": {"type": "text_delta", "text": reply}}})
        usage = {"input_tokens": 5, "cache_creation_input_tokens": len(words) // 4,
                 "cache_read_input_tokens": held // 4, "output_tokens": 7}
        out({"type": "assistant", "message": {"id": f"m{turn}", "usage": usage,
                                              "content": [{"type": "text", "text": reply}]}})
        out({"type": "result", "subtype": "success", "is_error": False, "result": reply, "usage": usage,
             "session_id": "stand-in", "total_cost_usd": 0.01 * turn, "modelUsage": {model: {"costUSD": 0.01}}})
        held += len(words) + len(reply)


if __name__ == "__main__":
    sys.exit(main())
