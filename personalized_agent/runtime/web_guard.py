"""THE WEB GUARD: what an agent may search for, and which pages it may open.

Asking for a page sends its address to the site, and a search sends its
words to the search engine - so an address or a search the model composed
can carry what it read off to whoever is listening, and a page it read may
tell it to do exactly that (prompt injection). Two checks stand between:

* A SEARCH carries words, not data: none longer than a sentence, none that
  looks like a key, a token or something encoded (`check_query`). And, where
  the agent was given the user's mail or chats, none of what is theirs in them
  (`hold`): a name, a mail address, a long number, a phrase copied out. The model
  is told to search in general words; this is what holds if it does not.
* A PAGE is opened only when nothing read can travel in its address
  (`check_address`) - in one of five ways, from the narrowest; the first
  was the only one until the user widened it (2026-10-18):

  1. an address that EXISTS - found in search results, on a page read, in
     the user's own instruction, files or records - or the front page of a
     site one came from;
  2. any page of a site THE USER NAMED - in their instruction, files or
     records: it came from them, not from a page;
  3. any page of a REFERENCE SITE (`REFERENCE_HOSTS`) - documentation,
     package registries, encyclopaedias - whose owners see nobody's visits;
  4. a known address made SHORTER - a level up, its query or fragment
     dropped, http made https: nothing can be added that way;
  5. on ANY site (until 2026-10-27, a site already known), a short address,
     its query held as its path is, carrying NOTHING SECRET - as a search
     (the user, 2026-12-21: "搜索检查 和打开网页都是一样的"): no mail address,
     no number of four digits or more of the user's (a year passes), nothing
     key-like. The user's words are not held - names, projects, any word
     (before, a word of theirs no public page of another site had shown kept
     "/f/meme/p/..." shut). On a site not seen, A FEW, and a few such sites in
     all (`MOST_MADE_UP_PER_SITE`, `MOST_NEW_SITES`): nothing can be spelled
     out an address at a time.

  A site made to collect what is sent to it (`COLLECTORS`) is opened only
  at an address that exists, whatever the rest allows.

What is known grows as the agent reads: `know(text, "user")` for what came
from the user (their instruction, their files, their recorded work),
`know(text, "web")` for what came from the web. One guard serves one
agent's tools; a client that searches by itself (Claude Code) is held to
the same guard through its hooks (models/providers/mcp_bridge.py).
"""

from __future__ import annotations

import logging
import re
import threading
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Set

log = logging.getLogger(__name__)

#: The longest search sent.
MOST_QUERY = 300
#: What looks like a secret or an encoded payload: a long run of key-like
#: characters, or a known key's prefix. Text from the user's files carried
#: out inside a search or an address looks like this once encoded.
SECRET_LIKE = re.compile(
    r"(?:[A-Za-z0-9+/_\-]{40,}={0,2})|(?:\b[0-9a-fA-F]{32,}\b)"
    r"|(?:\b(?:sk-|ghp_|gho_|github_pat_|xox[abpr]-|AKIA|AIza|ya29\.)[\w\-]{8,})")
#: HELD IN A SEARCH - ONLY WHAT IS SECRET (the user, 2026-11-20: "搜索检查只查密码邮箱之类，项目名人名都不拦";
#: "所有的搜索检查都是这样"): a mail address, always; a number of this many digits read in what is theirs (a phone,
#: a card, an account); keys and tokens (SECRET_LIKE). Names - of people, of projects - and their words are let through.
HELD_DIGITS = 4
_MAIL_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_A_YEAR = re.compile(r"(?:19|20)\d\d")


#: In an address, a piece between its separators that could be a key or
#: data: long, or letters and digits mixed at length - not a page's name
#: made of words (measured 2026-10-27: SECRET_LIKE took a whole path with
#: its hyphens, "weather/chicago-weather-halloween-rain-forecast", for one).
PIECES = re.compile(r"[/\-_.~]+")
#: A query's own separators, read as the path's are (2026-12-21: a query held as its path is).
QUERY_PIECES = re.compile(r"[=&;+,\s]+")


def key_like_piece(path: str) -> bool:
    """A piece of this address looks like a key or encoded data."""
    if re.search(r"(?:\b[0-9a-fA-F]{32,}\b)|(?:\b(?:sk-|ghp_|gho_|github_pat_|xox[abpr]-"
                 r"|AKIA|AIza|ya29\.)[\w\-]{8,})", path):
        return True
    for piece in PIECES.split(path):
        if len(piece) >= 32 or (len(piece) >= 16 and re.search(r"\d", piece)
                                and re.search(r"[A-Za-z]", piece)):
            return True
    return False


#: AN ADDRESS IN A TEXT, ENDED WHERE PROSE GOES ON (the user, 2026-12-05: the chat's every turn failed on
#: "`https://site.example`\n\n还差一件事：用" - a text made JSON, its line breaks a backslash and an n, an address in
#: backticks and Chinese after it taken for one host): never through a backslash, a backtick, curly quotes, an
#: ellipsis, or full-width punctuation (CJK symbols, the full-width forms).
URL_IN_TEXT = re.compile(r"""(?i)\bhttps?://[^\s<>"'()\[\]{}\\`\u2018-\u201f\u2026\u3000-\u303f\uff00-\uffef]+""")
#: The words of a text, as they are compared.
WORDS = re.compile(r"[a-z0-9]+")

#: REFERENCE SITES: any page may be opened. Documentation, package
#: registries and encyclopaedias, whose owners are not shown who asked for
#: which page. Not a site where anyone may publish and then watch their
#: pages' visits (a code host's traffic pages, a docs host's analytics).
#: A host here covers its subdomains.
REFERENCE_HOSTS = frozenset({
    # Python
    "docs.python.org", "peps.python.org", "pypi.org", "packaging.python.org",
    "numpy.org", "pandas.pydata.org", "matplotlib.org", "scipy.org",
    "scikit-learn.org", "pytorch.org", "docs.pytest.org", "docs.djangoproject.com",
    "flask.palletsprojects.com", "docs.sqlalchemy.org",
    # The web, JavaScript
    "developer.mozilla.org", "nodejs.org", "npmjs.com", "typescriptlang.org",
    "react.dev", "vuejs.org", "w3.org", "whatwg.org", "web.dev", "caniuse.com",
    # Other languages and their registries
    "doc.rust-lang.org", "docs.rs", "crates.io", "go.dev", "pkg.go.dev",
    "cran.r-project.org", "r-project.org", "docs.oracle.com", "cppreference.com",
    "en.cppreference.com", "kotlinlang.org", "swift.org", "ruby-doc.org",
    "rubygems.org", "php.net", "docs.julialang.org", "hackage.haskell.org",
    # Platforms' own documentation
    "learn.microsoft.com", "developer.apple.com", "developer.android.com",
    "docs.github.com", "docs.docker.com", "kubernetes.io", "git-scm.com",
    "postgresql.org", "sqlite.org", "dev.mysql.com", "redis.io",
    # Reference
    "wikipedia.org", "wikimedia.org", "wiktionary.org", "wikidata.org",
    "stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com",
    "askubuntu.com", "arxiv.org", "doi.org", "rfc-editor.org", "ietf.org",
    "unicode.org", "iso.org", "latex-project.org", "ctan.org",
    # PUBLIC CODE AND DATA, as hosted (the user, 2026-10-27: a work could not
    # fetch the CFF 1.2.0 schema from raw.githubusercontent.com). Where files,
    # schemas and data live - and none shows a repository's or a package's
    # owner who asked for what, so an address made up there carries nothing
    # to anyone. Not the pages their users host (github.io, a Space): those
    # run their owner's own scripts, which can see the address.
    "github.com", "githubusercontent.com", "gitlab.com", "bitbucket.org",
    "codeberg.org", "files.pythonhosted.org", "registry.npmjs.org",
    "cdn.jsdelivr.net", "unpkg.com", "zenodo.org", "figshare.com",
    "json.schemastore.org", "schema.org",
})

#: SITES MADE TO COLLECT WHAT IS SENT TO THEM - request bins, tunnels,
#: interaction catchers: opened only at an address that exists.
COLLECTORS = frozenset({
    "webhook.site", "requestbin.com", "requestbin.net", "pipedream.net",
    "pipedream.com", "beeceptor.com", "hookbin.com", "requestcatcher.com",
    "ngrok.io", "ngrok.app", "ngrok-free.app", "ngrok.dev", "trycloudflare.com",
    "loca.lt", "localtunnel.me", "serveo.net", "burpcollaborator.net",
    "oastify.com", "interact.sh", "oast.fun", "oast.live", "oast.me", "oast.online",
    "oast.pro", "oast.site", "canarytokens.com", "dnslog.cn", "ceye.io",
    "free.beeceptor.com", "postb.in", "httpbin.org", "mockbin.org", "smee.io",
})

#: An address composed on a known site (way 5): at most this long, in at
#: most this many parts.
MOST_COMPOSED = 120
MOST_PARTS = 8
#: An address composed on a site NOT seen (way 5, widened 2026-10-27): at
#: most this many on one such site, and this many such sites, for one guard.
MOST_MADE_UP_PER_SITE = 5
MOST_NEW_SITES = 30


def address_key(url: str) -> str:
    """An address as it is compared: scheme and host in lower case, the
    fragment dropped, a trailing full stop or comma from prose dropped."""
    url = url.strip().rstrip(".,;:")
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme.lower(), parts.netloc.lower(),
                                    parts.path or "/", parts.query, ""))


def _host(netloc: str) -> str:
    """The host alone: no port, no user."""
    host = netloc.rsplit("@", 1)[-1]
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.split(":", 1)[0]


def _under(host: str, names: Iterable[str]) -> bool:
    """Whether a host is one of these or under one of them."""
    return any(host == one or host.endswith("." + one) for one in names)


def _segments(path: str) -> list:
    return [one for one in (path or "/").split("/") if one]


class WebGuard:
    """One agent's checks on the web, and what it has seen so far."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        #: The addresses that exist, as compared (`address_key`).
        self.known_addresses: Set[str] = set()
        #: The sites they are on (host and port, as in the address).
        self.known_hosts: Set[str] = set()
        #: The sites named in what came from the user.
        self.user_hosts: Set[str] = set()
        #: The words of what was read of the user's - and of the public web,
        #: by the site they were read on ("search" for search results).
        self.private_words: Set[str] = set()
        self.public_words: Dict[str, Set[str]] = {}
        #: Addresses made up on sites not seen, by site (way 5's caps).
        self.made_up: Dict[str, Set[str]] = {}
        #: WHAT WAS LOOKED UP, in order: each search and page let through -
        #: by the app's tools or a client's own, through its hooks - for
        #: the record of a turn (Chat keeps it with its reply).
        self.looked: List[Dict[str, str]] = []
        #: The numbers no search may carry (`hold`).
        self.held_numbers: Set[str] = set()

    # -- what is known --------------------------------------------------------------
    def hold(self, text: Any, names: Iterable[str] = ()) -> None:
        """What was read of the user's (mail, chats, their days): no search may carry a long number of it
        (the user, 2026-11-06: "让模型的搜索词不要暴露sensitive info"). Its names and words are not held
        (2026-11-20: "搜索检查只查密码邮箱之类，项目名人名都不拦") - `names` kept for the callers, unused."""
        text = str(text or "")
        with self._lock:
            self.held_numbers |= {one for one in re.findall(r"\d{%d,}" % HELD_DIGITS, text)
                                  if not _A_YEAR.fullmatch(one)}

    def _holds(self, query: str) -> bool:
        """A mail address - any, always - or a number held."""
        with self._lock:
            return bool(_MAIL_ADDRESS.search(query)
                        or set(re.findall(r"\d{%d,}" % HELD_DIGITS, query)) & self.held_numbers)

    def know(self, text: Any, source: str = "user", where: str = "") -> None:
        """What was read: the addresses in it exist, and its words are the
        user's ("user") or public ("web") - read on the site `where`."""
        text = str(text or "")
        if not text:
            return
        words = set(WORDS.findall(text.lower()))
        with self._lock:
            if source == "web":
                self.public_words.setdefault(_host(where.lower()) or "?", set()).update(words)
            else:
                self.private_words.update(words)
            for found in URL_IN_TEXT.findall(text):
                # ONE THAT IS NO ADDRESS, PASSED BY - never the whole turn failed for it (2026-12-05)
                try:
                    key = address_key(found)
                    netloc = urllib.parse.urlsplit(key).netloc
                except ValueError:
                    log.debug("not an address, passed by: %r", found[:120])
                    continue
                if not netloc:
                    continue
                self.known_addresses.add(key)
                self.known_hosts.add(netloc)
                if source != "web":
                    self.user_hosts.add(_host(netloc))

    # -- the checks -----------------------------------------------------------------
    def check_query(self, query: str) -> Optional[str]:
        """Why this search may not be sent, or None: too long, carrying
        something that looks like a key or an encoded payload, or what is held."""
        if len(query or "") > MOST_QUERY:
            return f"a search is at most {MOST_QUERY} characters"
        if SECRET_LIKE.search(query or ""):
            return ("the search carries something that looks like a key, a "
                    "token or encoded data - searches are words, not data")
        if self._holds(query or ""):
            return ("the search carries what is secret - a mail address or a number of the user's "
                    "(a phone, a card, an account). Search without it")
        return None

    def check_address(self, url: str) -> Optional[str]:
        """Why this address may not be opened, or None (the module says the
        ways it may)."""
        return self.why_not(url)[1]

    #: THE WAYS AN ADDRESS WAS FOUND, not made up (`was_found`).
    FOUND_WAYS = ("it exists", "the front page of a known site", "a known address, shorter")

    def was_found(self, url: str) -> bool:
        """An address that was found - in a search, on a page read, in what is the user's - or one of those made
        shorter: never one made up, whatever the checks of opening allow (2026-12-21: those only hold what is
        secret, so they no longer tell a link made up from one found)."""
        try:
            return self.why_not(url)[0] in self.FOUND_WAYS
        except ValueError:
            return False

    def why_not(self, url: str) -> tuple:
        """(the way it may be opened, None) - or ("", why not)."""
        if not re.match(r"(?i)^https?://", url or ""):
            return "", "only http and https addresses can be read"
        key = address_key(url)
        parts = urllib.parse.urlsplit(key)
        host = _host(parts.netloc)
        with self._lock:
            if key in self.known_addresses:
                return "it exists", None
            if parts.path in ("", "/") and not parts.query and parts.netloc in self.known_hosts:
                return "the front page of a known site", None
            if _under(host, COLLECTORS):
                return "", ("this site collects what is sent to it: only an address "
                            "that already exists there can be opened")
            if _under(host, self.user_hosts):
                return "a site the user named", None
            if _under(host, REFERENCE_HOSTS):
                return "a reference site", None
            if self._shorter(parts):
                return "a known address, shorter", None
            why = self._composed(parts)
            if why is not None:
                return "", why
            if parts.netloc in self.known_hosts:
                return "on a known site, nothing of the user's in it", None
            # ON A SITE NOT SEEN (widened 2026-10-27): its name made up too,
            # and a name is asked of the site's own name servers - so held to
            # the address's own checks; and a few, on a few sites.
            why = self._made_up_site(host)
            if why is not None:
                return "", why
            made = self.made_up.get(parts.netloc, set())
            if key not in made:
                if len(made) >= MOST_MADE_UP_PER_SITE:
                    return "", (f"{MOST_MADE_UP_PER_SITE} addresses have been made up on "
                                f"{parts.netloc} already - open one found in a search or "
                                "linked from a page read")
                if not made and len(self.made_up) >= MOST_NEW_SITES:
                    return "", (f"addresses have been made up on {MOST_NEW_SITES} sites "
                                "not seen before already - search for this one, or open "
                                "the page that links to it")
                self.made_up.setdefault(parts.netloc, set()).add(key)
            return "on a site not seen, nothing of the user's in it", None

    def _shorter(self, parts: urllib.parse.SplitResult) -> bool:
        """A known address made shorter: on its site (http or https), a level
        up or the same path, its query the same or dropped."""
        mine = _segments(parts.path)
        for known in self.known_addresses:
            other = urllib.parse.urlsplit(known)
            if other.netloc != parts.netloc:
                continue
            theirs = _segments(other.path)
            if len(mine) > len(theirs) or theirs[:len(mine)] != mine:
                continue
            if parts.query and (parts.query != other.query or mine != theirs):
                continue
            return True
        return False

    def _composed(self, parts: urllib.parse.SplitResult) -> Optional[str]:
        """Why an address composed here may not be opened, or None: short, its
        query as its path, nothing secret in either - as a search (the user,
        2026-12-21: "搜索检查 和打开网页都是一样的")."""
        path = urllib.parse.unquote(parts.path or "/")
        query = urllib.parse.unquote_plus(parts.query or "")
        if len(path) + len(query) > MOST_COMPOSED or len(_segments(path)) > MOST_PARTS:
            return "an address made up here must be short - search for the page"
        if key_like_piece(path) or key_like_piece(QUERY_PIECES.sub("/", query)):
            return "the address carries something that looks like a key or encoded data"
        if self._secret(" ".join([path, query])):
            return ("the address carries what is secret - a mail address or a number of the user's "
                    "(a phone, a card, an account) - open it without that, or search for the page")
        return None

    def _secret(self, text: str) -> bool:
        """A mail address, or a number of four digits or more read in what is the user's or held (a year is
        none). Called under the lock."""
        if _MAIL_ADDRESS.search(text):
            return True
        numbers = {one for one in re.findall(r"\d{%d,}" % HELD_DIGITS, text) if not _A_YEAR.fullmatch(one)}
        return bool(numbers & (self.held_numbers | self.private_words))

    def _made_up_site(self, host: str) -> Optional[str]:
        """Why a site not seen may not be opened by a name made up, or None:
        a name too long in a part, something key-like, a number, or a mail
        address - a site's name can carry what a page could; the user's words
        are not held (2026-12-21, as a search). Called under the lock."""
        labels = [one for one in host.lower().split(".") if one]
        if any(len(one) > 30 for one in labels) or len(labels) > 5:
            return "a site's name made up here must be short - search for the site"
        if SECRET_LIKE.search(host) or re.search(r"\d{4,}", host):
            return "the site's name carries something that looks like a key or a number"
        return None

    def __deepcopy__(self, memo: Dict[int, Any]) -> "WebGuard":
        # The turn's one checker, not data: a request copied (a debugger's
        # record of it) shares it - and its lock cannot be copied.
        return self

    # -- a client's own web tools, held to the same checks (its hooks) ---------------------
    def found(self, sites: Iterable[str], words: str = "") -> None:
        """Sites a client's own search found - their names, not addresses
        (Codex says only the site of each result): seen, as a site a search
        result was on; its snippets' words public ones."""
        with self._lock:
            for site in sites:
                site = str(site or "").strip().lower()
                if site and re.fullmatch(r"[a-z0-9.-]+(?::\d+)?", site):
                    self.known_hosts.add(site)
        if words:
            self.know(words, "web", "search")

    def note(self, how: str, what: str) -> None:
        """A search ("search") or a page ("read") let through - kept, in
        order, for the record of what was looked up (`looked`)."""
        with self._lock:
            self.looked.append({"how": how, "what": str(what)[:300]})

    def hook(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """A client's hook asking before its own WebSearch or WebFetch runs,
        or telling what came back: the answer the hook prints."""
        event = str(payload.get("hook_event_name") or "")
        tool = str(payload.get("tool_name") or "")
        given = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        if event == "PreToolUse":
            if tool == "WebSearch":
                why = self.check_query(str(given.get("query") or ""))
            elif tool == "WebFetch":
                why = self.check_address(str(given.get("url") or ""))
            else:
                why = None
            if tool not in ("WebSearch", "WebFetch"):
                return {}
            # Said either way: the client allows neither of them by itself
            # (claude_code_provider), so only this answer lets one through.
            if not why:
                self.note("search" if tool == "WebSearch" else "read",
                          given.get("query") if tool == "WebSearch" else given.get("url"))
            return {"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny" if why else "allow",
                "permissionDecisionReason": why or "the agent's web check passed"}}
        if event == "PostToolUse" and tool in ("WebSearch", "WebFetch"):
            import json
            url = str(given.get("url") or "")
            where = urllib.parse.urlsplit(url).netloc if tool == "WebFetch" else "search"
            self.know(" ".join([url, json.dumps(payload.get("tool_response"),
                                                ensure_ascii=False, default=str)]),
                      "web", where)
        return {}


__all__ = ["WebGuard", "address_key", "MOST_QUERY", "SECRET_LIKE", "URL_IN_TEXT",
           "REFERENCE_HOSTS", "COLLECTORS"]
