/* WHAT IS READ AND WRITTEN ON THE WEB, KEPT FOR THE USER'S OWN AGENT (0.0.9; the user, 2026-11-23: "浏览器extension做
   更aggresively的content retrieval，比如你那些gmail的信息，gpt.com/claude.com的信息都得保留"; "Scope: every";
   "extension会实时把信息传给app").

   On every site, the whole page - not just the part in view:
   * MAIL (Gmail, Outlook on the web): the open thread's subject, each mail's sender, time and full text, its
     attachments' names;
   * AI CHATS (ChatGPT, Claude, Gemini): the whole conversation, both sides, sent when each answer has finished;
   * GitHub, Notion, Slack: the main text and its discussion;
   * GOOGLE DOCS (0.0.10; the user, 2026-11-24): its text is drawn on a canvas, so the page holds none of it -
     the document's name (the tab's title), its outline (the left pane, when open) and its text from the
     document's own "Download > Plain text" link (/document/d/<id>/export?format=txt), asked by background.js
     at most every three minutes. A document whose download is turned off for you: its name and outline only.
     Nothing is typed or pressed in it - the export is a plain read;
   * OVERLEAF (0.0.10): the project's name, the file open (its file tree), the file's outline and the compiled
     PDF's text (the preview's own text layer) - NEVER the editor: what is typed there is a box, never read;
   * ANY OTHER PAGE: its main text, after ten seconds on it.
   Each site's reader checks itself: one that finds nothing gives way to the main-text reading, and says so.
   A MutationObserver sends only what changed: each part (a mail, a message, a paragraph) by its fingerprint, sent
   once. WHAT IS IN VIEW (0.0.13; the user, 2026-12-02: "extension读可见内容是不是更准"): with each, the page's text
   that is on the screen now (`view`) - sent again when it changes, scrolling included - for the agent's reading of
   what the user saw; the whole page stays what is kept. Everything goes to background.js, and down its one line to the agent on this computer - nowhere else.

   NEVER READ: a private window (the manifest's "incognito", and asked again here); a site asking for private mode
   (agent-private-mode); a bank's, a payment's or a brokerage's site, by its address or by the page's own signs. (The
   agent's private mode and the user's private addresses are held by the agent itself.) NEVER KEPT: a box - what is
   typed before it is sent, a password, anything in a field - is never read; card numbers, id numbers and codes in a
   page's text are cut out before it is sent. ON A FORM, WHICH OPTION WAS CHOSEN (2026-12-08, choicesOf): a radio's,
   a checkbox's, a list's option's own words as the page shows them - never what is typed. */
(() => {
  const ext = globalThis.browser || globalThis.chrome;
  const TEST = globalThis.__watermelonTest === true;
  if (!TEST && window.top !== window) return;                 // the page itself, not its frames
  try {
    if (!TEST && ext && ext.extension && ext.extension.inIncognitoContext) return;
  } catch (_err) { return; }

  const GENERIC_AFTER_MS = 10000, SETTLE_MS = 2500, ANSWER_SETTLE_MS = 3000, LOOK_EVERY_MS = 1000;
  const MOST_TEXT = 200000, MOST_PART = 20000, MOST_PARTS = 400, MOST_VIEW = 20000;
  const HIDDEN = "[hidden]";

  /* BANKS, PAYMENTS, BROKERAGES - NEVER READ (the user: "no finance"); the agent holds the same list
     (heartbeat/activity/web_records.py FINANCE_SITES). */
  const FINANCE_SITES = ["chase.com", "bankofamerica.com", "wellsfargo.com", "citi.com", "citibank.com",
    "capitalone.com", "usbank.com", "pnc.com", "td.com", "tdbank.com", "hsbc.com", "hsbc.co.uk", "hsbc.com.hk",
    "hsbc.com.cn", "barclays.co.uk", "barclays.com", "santander.com", "santander.co.uk", "lloydsbank.com",
    "natwest.com", "rbs.co.uk", "halifax.co.uk", "rbc.com", "rbcroyalbank.com", "scotiabank.com", "bmo.com",
    "cibc.com", "ally.com", "discover.com", "americanexpress.com", "usaa.com", "navyfederal.org", "sofi.com",
    "chime.com", "revolut.com", "wise.com", "monzo.com", "n26.com", "starlingbank.com", "deutsche-bank.de", "db.com",
    "commerzbank.de", "ing.com", "ing.nl", "ing.de", "abnamro.nl", "rabobank.nl", "bnpparibas.com",
    "mabanque.bnpparibas", "credit-agricole.fr", "societegenerale.fr", "ubs.com", "credit-suisse.com",
    "postfinance.ch", "dbs.com", "dbs.com.sg", "ocbc.com", "uob.com.sg", "anz.com", "commbank.com.au",
    "westpac.com.au", "nab.com.au", "icbc.com.cn", "ccb.com", "boc.cn", "bankofchina.com", "abchina.com",
    "bankcomm.com", "cmbchina.com", "spdb.com.cn", "cib.com.cn", "cebbank.com", "cmbc.com.cn", "pingan.com",
    "psbc.com", "citicbank.com", "hxb.com.cn", "cgbchina.com.cn", "bankofbeijing.com.cn", "webank.com", "mybank.cn",
    "hangseng.com", "bochk.com", "mufg.jp", "bk.mufg.jp", "smbc.co.jp", "mizuhobank.co.jp", "resonabank.co.jp",
    "japanpost.jp", "jp-bank.japanpost.jp", "rakuten-bank.co.jp", "kbstar.com", "shinhan.com", "wooribank.com",
    "hanabank.com", "paypal.com", "venmo.com", "stripe.com", "squareup.com", "cash.app", "zellepay.com",
    "alipay.com", "alipay.hk", "tenpay.com", "pay.weixin.qq.com", "pay.google.com", "payments.google.com",
    "wallet.google.com", "pay.amazon.com", "klarna.com", "afterpay.com", "affirm.com", "payoneer.com", "skrill.com",
    "westernunion.com", "remitly.com", "unionpayintl.com", "95516.com", "paysafecard.com", "adyen.com", "schwab.com",
    "fidelity.com", "vanguard.com", "etrade.com", "tdameritrade.com", "robinhood.com", "interactivebrokers.com",
    "ibkr.com", "webull.com", "merrilledge.com", "firstrade.com", "tastytrade.com", "public.com", "wealthfront.com",
    "betterment.com", "m1finance.com", "acorns.com", "stash.com", "questrade.com", "wealthsimple.com",
    "trading212.com", "etoro.com", "degiro.com", "hl.co.uk", "ajbell.co.uk", "futunn.com", "futuhk.com",
    "futuhk.com.hk", "moomoo.com", "tigerbrokers.com", "itiger.com", "htsc.com.cn", "gtja.com", "citics.com",
    "sbisec.co.jp", "rakuten-sec.co.jp", "nomura.co.jp", "coinbase.com", "binance.com", "kraken.com", "okx.com",
    "bybit.com", "crypto.com", "gemini.com", "bitstamp.net", "huobi.com", "htx.com"];
  const FINANCE_HOST = /(?:^|\.)(?:e|i|net|online|web|my|mobile|personal|secure)?-?bank(?:ing)?\./i;
  const FINANCE_WORDS = new RegExp("online banking|internet banking|net ?banking|mobile banking|account balance|"
    + "available balance|brokerage account|buying power|portfolio value|wire transfer|routing number|checkout|"
    + "payment details|网上银行|网银|手机银行|账户余额|可用余额|证券账户|资金账户|转账汇款|收银台|支付密码|網上銀行|網路銀行|"
    + "帳戶餘額|證券帳戶|ネットバンキング|インターネットバンキング|残高照会|인터넷뱅킹|계좌\\s?잔액", "i");

  function hostOf(url) {
    try { return new URL(url).hostname.toLowerCase().replace(/^www\./, ""); } catch (_err) { return ""; }
  }
  function financeHost(host) {
    return FINANCE_SITES.some((one) => host === one || host.endsWith("." + one)) || FINANCE_HOST.test(host + ".");
  }
  /* THE PAGE'S OWN SIGNS: its title and headings, or a box for a card. */
  function financePage(doc) {
    const heads = [doc.title || ""];
    for (const one of doc.querySelectorAll("h1, h2")) heads.push(textOf(one).slice(0, 200));
    if (heads.some((one) => FINANCE_WORDS.test(one))) return true;
    return doc.querySelectorAll("input[autocomplete^='cc-'], input[name*='cardnumber'], input[name*='cvv'], "
      + "input[id*='cardnumber'], input[id*='cvv']").length > 0;
  }
  /* A SITE'S PRIVATE MODE (the protocol agent-private-mode): its pages are never read. */
  function asksPrivate(doc) {
    try {
      const root = doc.documentElement;
      if (root && root.getAttribute("data-agent-private-mode") === "on") return true;
      return Array.from(doc.querySelectorAll("meta[name]")).some((one) =>
        String(one.getAttribute("name")).toLowerCase() === "agent-private-mode"
        && String(one.getAttribute("content")).toLowerCase() === "on");
    } catch (_err) { return true; }
  }

  /* NEVER KEPT: a card number (13-19 digits that pass the card check), an id number, a code. */
  function luhn(digits) {
    let total = 0, odd = false;
    for (let i = digits.length - 1; i >= 0; i -= 1) {
      let n = Number(digits[i]);
      if (odd) { n *= 2; if (n > 9) n -= 9; }
      total += n; odd = !odd;
    }
    return total % 10 === 0;
  }
  function scrub(text) {
    return String(text || "")
      .replace(/(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)/g, (found) => {
        const digits = found.replace(/\D/g, "");
        return digits.length >= 13 && digits.length <= 19 && luhn(digits) ? HIDDEN : found;
      })
      .replace(/(?<![\dA-Za-z])\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![\dA-Za-z])/g, HIDDEN)
      .replace(/(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)/g, HIDDEN)
      .replace(/((?:verification|security|one[- ]time|login|sign[- ]in|auth(?:entication)?)\s*code|otp|pin|验证码|驗證碼|校验码|动态码|密码|口令)(\s*[:：]?\s*)[A-Za-z0-9-]{4,10}/gi,
        (_all, word, gap) => `${word}${gap}${HIDDEN}`);
  }

  /* A PAGE'S TEXT, WHOLE - never a box: an input, a text area, a list's choice, anything written in, a password. */
  const SKIPPED = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "CANVAS", "INPUT", "TEXTAREA", "SELECT",
    "OPTION", "BUTTON", "IFRAME", "OBJECT", "HEAD"]);
  const BLOCKS = new Set(["P", "DIV", "LI", "UL", "OL", "TR", "TABLE", "SECTION", "ARTICLE", "MAIN", "HEADER",
    "FOOTER", "ASIDE", "NAV", "H1", "H2", "H3", "H4", "H5", "H6", "PRE", "BLOCKQUOTE", "BR", "HR", "DD", "DT",
    "FIGCAPTION", "TD", "TH"]);
  function aBox(el) {
    const editable = String(el.getAttribute("contenteditable") || "").toLowerCase();
    const role = String(el.getAttribute("role") || "").toLowerCase();
    return editable === "" && el.hasAttribute("contenteditable") || editable === "true" || editable === "plaintext-only"
      || role === "textbox" || role === "searchbox" || role === "combobox";
  }
  function unseen(el) {
    return el.hasAttribute("hidden") || el.getAttribute("aria-hidden") === "true";
  }
  function textOf(root) {
    const out = [];
    const walk = (node, depth) => {
      if (depth > 60) return;
      if (node.nodeType === 3) { out.push(node.nodeValue); return; }
      if (node.nodeType !== 1) return;
      const tag = String(node.tagName || "").toUpperCase();
      if (SKIPPED.has(tag) || aBox(node) || unseen(node)) return;
      const block = BLOCKS.has(tag);
      if (block) out.push("\n");
      for (const child of node.childNodes) walk(child, depth + 1);
      if (block) out.push("\n");
    };
    if (root) walk(root, 0);
    return out.join("").replace(/\r\n?/g, "\n")
      .replace(/[ \t ]+/g, " ").replace(/ *\n */g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  }
  /* WHAT IS ON THE SCREEN (0.0.13): the text of the page's main part (`mainOf`) whose element is in the window now - read as `textOf` reads,
     an element out of view (or not drawn at all) left with all that is in it. Never a box, as everywhere here. */
  function inView(el) {
    if (typeof el.getClientRects === "function" && !el.getClientRects().length) return false;    // not drawn
    if (typeof el.getBoundingClientRect !== "function") return true;
    const box = el.getBoundingClientRect();
    if (!box || (!box.width && !box.height)) return true;                // drawn as nothing itself: what is in it
    const high = globalThis.innerHeight || 0, wide = globalThis.innerWidth || 0;
    return box.bottom > 0 && box.right > 0 && (!high || box.top < high) && (!wide || box.left < wide);
  }
  /* Drawn at all: a block hidden, or drawn as nothing, is no page's main part (0.0.14 - Bilibili's hidden "network
     error" help, a few paragraphs, was taken for its video page's main part, and nothing of it was in view). */
  function drawn(el) {
    if (!el) return false;
    if (typeof el.getClientRects === "function" && !el.getClientRects().length) return false;
    if (typeof el.getBoundingClientRect !== "function") return true;
    const box = el.getBoundingClientRect();
    return Boolean(box && box.width && box.height);
  }
  /* `roots` (0.0.14; the user, 2026-12-04): a site's own reader says which parts of the page are its words - a
     video's title, description and comments; a mail list's rows; a search's results - and what is in view is read of
     those alone; else the page's main part. Inside open shadow roots too (Bilibili draws each comment in one). */
  function viewOf(doc, roots) {
    const out = [];
    let size = 0;
    const walk = (node, depth) => {
      if (depth > 60 || size > MOST_VIEW) return;
      if (node.nodeType === 3) { out.push(node.nodeValue); size += String(node.nodeValue || "").length; return; }
      if (node.nodeType !== 1 && node.nodeType !== 11) return;
      if (node.nodeType === 1) {
        const tag = String(node.tagName || "").toUpperCase();
        if (SKIPPED.has(tag) || aBox(node) || unseen(node) || !inView(node)) return;
      }
      const block = node.nodeType === 1 && BLOCKS.has(String(node.tagName || "").toUpperCase());
      if (block) out.push("\n");
      if (node.shadowRoot) for (const child of node.shadowRoot.childNodes) walk(child, depth + 1);
      for (const child of node.childNodes) walk(child, depth + 1);
      if (block) out.push("\n");
    };
    if (Array.isArray(roots) && roots.length) {
      for (const root of roots) { if (root) { walk(root, 0); out.push("\n"); } }
    } else {
      const marked = doc && doc.body && ["article", "main", "[role=main]"]
        .map((selector) => doc.querySelector(selector)).find((one) => drawn(one));
      const root = (doc && doc.body && (marked || mainOf(doc))) || (doc && doc.body);       // its main part, never its bars and menus
      if (root) walk(root, 0);
    }
    return scrub(out.join("").replace(/\r\n?/g, "\n").replace(/[ \t\u00a0]+/g, " ").replace(/ *\n */g, "\n")
      .replace(/\n{2,}/g, "\n").trim().slice(0, MOST_VIEW));
  }
  const one = (doc, selectors, within) => {
    for (const selector of selectors) {
      const found = (within || doc).querySelector(selector);
      if (found) return found;
    }
    return null;
  };
  const all = (doc, selector, within) => Array.from((within || doc).querySelectorAll(selector));
  const part = (text, more) => Object.assign({ text: scrub(String(text || "").slice(0, MOST_PART)) }, more || {});

  /* A FINGERPRINT of a part's words (FNV-1a), spaces and case aside: the same part is sent once. */
  function fingerprint(text) {
    const words = String(text || "").toLowerCase().replace(/\s+/g, " ").trim();
    let hash = 0x811c9dc5;
    for (let i = 0; i < words.length; i += 1) {
      hash ^= words.charCodeAt(i);
      hash = Math.imul(hash, 0x01000193) >>> 0;
    }
    return hash.toString(16) + ":" + words.length;
  }

  /* TWO OR THREE WAYS TO EACH THING (0.0.14; the user, 2026-12-04: "认结构多于认名字...同一样东西准备两三种找法" -
     "可以的"): a site's class names are changed as it is rebuilt; its structure - a table's rows, a link's heading, a
     mail address on its sender - lasts longer. The first way that finds anything is used. */
  const first = (doc, ways, within) => {
    for (const selector of ways) {
      const found = all(doc, selector, within);
      if (found.length) return found;
    }
    return [];
  };

  /* A MAIL LIST (0.0.14; the user, 2026-12-04: "浏览器extension难道不能读 Gmail 收件箱列表...吗" - "当然"): Gmail with
     no thread open - its inbox, a label, a search - each row its senders, subject, opening words and time, unread
     said; one record per list. Nothing opened or pressed. */
  function mailList(doc, url) {
    const rows = first(doc, ["tr.zA", "[role=main] table[role=grid] tr[role=row]", "table[role=grid] tr[role=row]"])
      .slice(0, 100);
    if (!rows.length) return null;
    const parts = [], roots = [];
    for (const row of rows) {
      const senders = first(doc, ["span.yP, span.zF", "span[email]"], row).map(senderOf).filter((one) => one.name);
      const subject = textOf(first(doc, ["span.bog", ".xT span", ".y6 span"], row)[0]);
      const opening = textOf(first(doc, ["span.y2"], row)[0]).replace(/^[\s\-–—]+/, "");
      const when = first(doc, ["td.xW span[title]", "td[role=gridcell] span[title]", "span[title]"], row);
      const at = when.length ? (when[when.length - 1].getAttribute("title") || textOf(when[when.length - 1])) : "";
      if (!subject && !senders.length) continue;
      const unread = /(^|\s)zE(\s|$)/.test(String(row.getAttribute("class") || ""))
        || /(^|\s)(unread|未读)(\s|,|$)/i.test(String(row.getAttribute("aria-label") || ""));
      parts.push(part(`${unread ? "[unread] " : ""}${namesOf(senders)} - ${subject}`
        + (opening ? ` - ${opening}` : ""), { who: whoOf(senders), at }));
      roots.push(row);
    }
    if (!parts.length) return null;
    const list = decodeURIComponent(String(new URL(url).hash || "#inbox").slice(1).split("/")[0] || "inbox");
    return { kind: "page", key: `list:${list}`, title: doc.title, fields: { list }, parts, roots };
  }

  /* WHO SENT A MAIL OF A LIST, WITH THE ADDRESS (the user, 2026-12-05, of a neighbourhood list's post taken for a
     mail to them, its sender lost: "扩展多读发件地址" - "可以先做"): a row shows a name; the address on the name's own
     element - Gmail's email=, QQ Mail's e=, a title or a label "Name <address>" - is what tells a person from a
     newsletter, a neighbourhood or mailing list, a noreply. The row's words keep the names alone (each row is known
     by its words, and an address added would make every row already sent new once); the address goes in `who`. */
  const ADDRESS = /[^\s<>"'(),;:　]+@[^\s<>"'(),;:　]+\.[a-z]{2,}/i;
  const ADDRESS_AT = ["email", "e", "data-email", "data-address", "data-mail", "title", "aria-label", "data-tooltip"];
  function senderOf(el) {
    let address = "", told = "";
    for (const name of ADDRESS_AT) {
      const value = String(el.getAttribute(name) || "");
      const found = value.match(ADDRESS);
      if (found) { address = found[0]; told = value.replace(found[0], "").replace(/[<>"()]/g, " ").trim(); break; }
    }
    let name = String(el.getAttribute("name") || el.getAttribute("n") || el.getAttribute("data-name") || "").trim()
      || textOf(el) || told;
    if (address && name.includes(address)) name = name.replace(address, "").replace(/[<>"()]/g, " ").trim() || told;
    return { name: (name || address).replace(/\s+/g, " ").trim(), address };
  }
  const namesOf = (senders) => Array.from(new Set(senders.map((one) => one.name))).join(", ");
  const whoOf = (senders) => Array.from(new Set(senders.map((one) =>
    (one.address && one.address !== one.name ? `${one.name} <${one.address}>` : one.name)))).join(", ");

  /* OTHER MAIL SITES' LISTS (the user, 2026-12-05: "不只是gmail, 常见的qq邮箱，outlook, 163邮箱之类也是一样的"): their
     inbox, a folder, a search - each row a mail, its senders with their addresses, subject, opening words and time,
     unread said; one record per list, as Gmail's. Found by structure first - rows of a list, each holding a sender's
     address on an element of its own - then by the site's own names (`ways`). Its frames of the same site too (QQ
     Mail's older pages draw the list in one). Two rows at least: one row with an address is likelier an opened mail's
     heading, which the main text reads. Nothing opened or pressed. */
  const ROW_WAYS = ["[role=option]", "[role=row]", "[role=listitem]", "tr", "li"];
  /* Each site's own names, tried before the structure: rows, the sender's element, subject, opening words, time -
     only those likely to last; the rest of a row is its own words (NOT YET CHECKED on the live sites, 2026-12-05:
     to be looked at with the site readers before the extension's next release). */
  const MAIL_LISTS = {
    outlook: { rows: ["[role=listbox] [role=option]", "div[data-convid]"], from: ["span[title*='@']"] },
    qqmail: { rows: ["table.i", ".mail-list-page-item"], from: ["span[e]", "[e]"], subject: ["u.tt"] },
    mail163: { rows: ["div[sign=letter]"], from: ["[title*='@']"] },
    yahoo_mail: { rows: ["li[data-test-id=message-list-item]", "a[data-test-id=message-list-item]"],
                  from: ["[data-test-id=senders] [title*='@']", "span[title*='@']"],
                  subject: ["[data-test-id=message-subject]"], opening: ["[data-test-id=snippet]"], time: ["time"] },
  };
  const SENDER_WAYS = ["[email]", "[e]", "[data-email]", "[data-address]", "[title*='@']", "[aria-label*='@']"];
  function framesOf(doc) {
    const out = [];
    for (const frame of all(doc, "iframe, frame")) {
      try { if (frame.contentDocument && frame.contentDocument.body) out.push(frame.contentDocument); } catch (_err) { /* another site's */ }
    }
    return out;
  }
  function sendersIn(doc, row, ways) {
    for (const selector of [...(ways.from || []), SENDER_WAYS.join(", ")]) {
      const found = all(doc, selector, row).filter((el) => ADDRESS_AT.some((name) => ADDRESS.test(String(el.getAttribute(name) || ""))));
      if (found.length) return found.map(senderOf).filter((one) => one.name);
    }
    return [];
  }
  function mailRows(doc, url, ways) {
    for (const page of [doc, ...framesOf(doc)]) {
      for (const selector of [...(ways.rows || []), ...ROW_WAYS]) {
        const rows = all(page, selector).filter((row) => !row.parentElement || !row.parentElement.closest(selector))
          .filter((row) => textOf(row).length < 3000).slice(0, 100);
        const parts = [], roots = [];
        for (const row of rows) {
          const senders = sendersIn(page, row, ways);
          if (!senders.length) continue;
          const subject = textOf(one(page, ways.subject || [], row));
          const opening = textOf(one(page, ways.opening || [], row)).replace(/^[\s\-–—]+/, "");
          const when = one(page, [...(ways.time || []), "time", "[datetime]"], row);
          const at = when ? (when.getAttribute("title") || when.getAttribute("datetime") || textOf(when)) : "";
          // What else the row says - its senders' names, subject and time taken out: its opening words where the
          // site's own were not found, the whole of it where no subject was either.
          let left = textOf(row).replace(/\s+/g, " ");
          for (const said of [...senders.map((s) => s.name), subject, when ? textOf(when) : ""]) {
            if (said) left = left.replace(said.replace(/\s+/g, " "), " ");
          }
          left = left.replace(/\s+/g, " ").replace(/^[\s\-–—|]+/, "").trim();
          const rest = subject ? subject + ((opening || left) ? ` - ${opening || left}` : "") : left;
          const marks = `${String(row.getAttribute("class") || "")} ${String(row.getAttribute("aria-label") || "")}`;
          const unread = (ways.unread ? ways.unread(row) : false)
            || /(^|[\s_-])(unread|unseen)([\s_-]|$)|未读/i.test(marks);
          parts.push(part(`${unread ? "[unread] " : ""}${namesOf(senders)} - ${rest}`, { who: whoOf(senders), at }));
          roots.push(row);
        }
        if (parts.length >= 2) {
          const place = new URL(url);
          const list = decodeURIComponent(String(place.hash || "").slice(1).split(/[/?]/)[0]
            || place.pathname.split("/").filter(Boolean).pop() || "inbox");
          return { kind: "page", key: `list:${list}`, title: doc.title, fields: { list }, parts, roots };
        }
      }
    }
    return null;
  }

  /* SEARCH RESULTS (0.0.14; the user, 2026-12-04): Google's - the words searched, and each result's title, address
     and the words shown under it; one record per search. */
  const SEEN_OVERVIEW = new WeakSet();                       // an AI overview's blocks once on the screen
  function searchResults(doc, url) {
    const query = new URL(url).searchParams.get("q") || "";
    const within = first(doc, ["#rso", "[role=main]", "#search", "#center_col"])[0] || doc.body;
    const parts = [], roots = [], seen = new Set();
    for (const heading of all(doc, "a h3", within).slice(0, 40)) {
      const link = heading.closest("a");
      const address = link ? String(link.getAttribute("href") || "") : "";
      const title = textOf(heading);
      if (!title || seen.has(address + title)) continue;
      seen.add(address + title);
      // Its result: Google's own block, else the nearest one holding no other result's heading.
      let holder = heading.closest("div.MjjYud") || heading.closest("div.g");
      if (!holder) {
        for (let at = link || heading; at && at !== within; at = at.parentElement) {
          if (all(doc, "a h3", at).length > 1) break;
          holder = at;
        }
      }
      const under = holder ? textOf(first(doc, [".VwiC3b", "div[style*=line-clamp]", "[data-sncf]"], holder)[0]) : "";
      parts.push(part(`${title} - ${address}` + (under ? `\n${under}` : "")));
      roots.push(holder || heading);
    }
    // ITS AI OVERVIEW AND ITS QUESTIONS (the user, 2026-12-04: "Google 首屏的 AI 概览和'相关问题'...让扩展读"): what the
    // first screen of a search often holds, its results below. The overview whole (its words for screen readers, such
    // as "[Highlight start]", left out); each question as asked, and its answer when the user opened it.
    const AI_HEADING = /^(AI Overview|AI 概览|AI 概覽|AI による概要|AI 개요)$/i;
    let overview = first(doc, ["[data-subtree=aimc]", "#m-x-content"])[0] || null;
    if (!overview) {                                           // its heading, and the block around it holding its words
      for (let at = all(doc, "[role=heading]").find((one) => AI_HEADING.test(textOf(one))); at && at !== within;
        at = at.parentElement) {
        if (textOf(at).length > 200) { overview = at; break; }
      }
    }
    // ONLY WHAT WAS ON THE SCREEN (the user, 2026-12-04: "只记 AI 概览默认展开的那一段，或者你点开了才记全文"; "只记屏幕上的"):
    // a long overview is not kept whole - each of its blocks once it has been in the window, gathered as the user
    // scrolls (SEEN_OVERVIEW: the page's own elements, kept while the page is), and while it is folded, only what is
    // drawn above its "Show more". Each block its own part, so each is sent once.
    const holder = overview && (overview.closest("#m-x-content") || overview.parentElement);
    const more = holder ? all(doc, "[role=button][aria-expanded=false], button[aria-expanded=false]", holder.parentElement || holder)
      .find((one) => /^(Show more|显示更多|顯示更多|展开|もっと見る|더보기)$/i.test(textOf(one))) : null;
    const cut = more && typeof more.getBoundingClientRect === "function" ? more.getBoundingClientRect().top : null;
    const high = globalThis.innerHeight || 0;
    const LABEL = /^(AI Mode Conversation|AI Mode replied:?|You said:.*|AI Overview|AI 概览|AI 概覽|AI による概要|AI 개요)$/i;
    const blocks = [];
    const walk = (node, block) => {
      if (node.nodeType === 3) {
        if (!String(node.nodeValue || "").trim() || !block) return;
        const box = node.parentElement && node.parentElement.getBoundingClientRect();
        const onScreen = box && box.bottom > 0 && (!high || box.top < high) && (cut === null || box.top < cut);
        if (onScreen) SEEN_OVERVIEW.add(block);
        if (!blocks.includes(block)) blocks.push(block);
        return;
      }
      if (node.nodeType !== 1) return;
      const tag = String(node.tagName || "").toUpperCase();
      if (SKIPPED.has(tag) || aBox(node) || unseen(node)) return;
      const leaf = BLOCKS.has(tag) ? node : block;
      for (const child of node.childNodes) walk(child, leaf);
    };
    if (overview) walk(overview, overview);
    const onScreenWords = blocks.filter((block) => SEEN_OVERVIEW.has(block) && !blocks.some((other) => other !== block
      && block.contains(other) && SEEN_OVERVIEW.has(other)))                  // the innermost block, never its holder too
      .map((block) => textOf(block).replace(/\[(?:Highlight (?:start|end)|标记开始|标记结束)\]\s*/gi, "").trim())
      .filter((words) => words && !LABEL.test(words));
    if (onScreenWords.length) {
      parts.unshift(...onScreenWords.map((words, at) => part(at ? words : `AI Overview:\n${words}`)));
      roots.unshift(overview);
    }
    for (const pair of first(doc, [".related-question-pair[data-q]", "[data-q][data-lk]", "[data-q]"]).slice(0, 12)) {
      const asked = String(pair.getAttribute("data-q") || "").trim();
      if (!asked || asked.toLowerCase() === query.toLowerCase()) continue;
      const answer = textOf(pair).replace(asked, "").trim();      // a closed question holds a few words of its button
      parts.push(part(`Question: ${asked}` + (answer.length > 80 ? `\n${answer}` : "")));
      roots.push(pair);
    }
    if (!parts.length) return null;
    return { kind: "page", key: `search:${query}`, title: doc.title, fields: { searched: query }, parts, roots };
  }

  /* VIDEO SITES (the user, 2026-12-04: "视频网站给个title差不多了"; "包括抖音，小红书，快手之类的，你都要做相关处理，只需要
     视频和description什么差不多"; the uploader and the description kept - "这个可以留"): a video's page is its title, who
     put it up, its description as shown before it is opened - whole once the user opens it - and at most ten tags, said
     once; never its comments, its danmaku, its player, or what is recommended beside it. A site's home and feeds ("平台首页
     不读细节"): their title and address alone, no picture taken. Either way its window is not read off the screen
     (`covered`). Bilibili and YouTube read as their pages were on 2026-12-04; Douyin, Xiaohongshu and Kuaishou by the
     ways such pages are commonly built - finding none, the video's title alone, counted as a miss. */
  const SHORT_DESCRIPTION = 200, MOST_TAGS = 10;
  const metaOf = (doc, names) => {
    for (const name of names) {
      const found = doc.querySelector(`meta[property='${name}'], meta[name='${name}'], meta[itemprop='${name}']`);
      const said = found ? String(found.getAttribute("content") || "").trim() : "";
      if (said) return said;
    }
    return "";
  };
  function shortened(text) {
    const said = String(text || "").trim();
    if (said.length <= SHORT_DESCRIPTION) return said;
    const head = said.slice(0, SHORT_DESCRIPTION);
    const end = Math.max(head.lastIndexOf("\n"), ...["。", "！", "？", ". ", "! ", "? "].map((one) => head.lastIndexOf(one)));
    return (end >= SHORT_DESCRIPTION / 2 ? head.slice(0, end + 1) : head).trim() + " …";
  }
  // Opened by the user: the description's holder marked expanded, or a control beside it offering to fold it again.
  function opened(described) {
    for (let at = described, up = 0; at && up < 4; at = at.parentElement, up += 1) {
      if (at.hasAttribute && (at.hasAttribute("is-expanded") || at.getAttribute("aria-expanded") === "true")) return true;
      const folds = Array.from(at.querySelectorAll ? at.querySelectorAll("button, [role=button], span, a, div") : [])
        .some((one) => one.children.length === 0 && /^(收起|收回|Show less|less|Less)$/.test(textOf(one)));
      if (folds) return true;
    }
    return false;
  }
  const VIDEO_SITES = [
    { name: "bilibili", hosts: (host) => host === "bilibili.com" || host === "m.bilibili.com",   // hostOf: no "www."
      id: (url) => (url.pathname.match(/\/video\/((?:BV|av)\w+)/i) || [])[1] || "",
      feed: (url) => url.pathname === "/" || /^\/(v|c)\/[\w-]+\/?$/.test(url.pathname),
      title: ["h1.video-title", ".video-title", ".video-info h1", "h1"],
      uploader: [".up-name", ".up-detail-top a", ".staff-name", "a[href*='space.bilibili.com']"],
      description: [".desc-info-text", ".basic-desc-info", "#v_desc", ".video-desc"],
      tags: [".tag-link", ".tag-panel a", "a[href*='/v/topic/']"],
      keywords: true },
    { name: "youtube", hosts: (host) => host === "youtube.com" || host === "m.youtube.com",
      id: (url) => (url.pathname === "/watch" ? url.searchParams.get("v") : (url.pathname.match(/^\/shorts\/([\w-]+)/) || [])[1]) || "",
      feed: (url) => url.pathname === "/" || /^\/feed\//.test(url.pathname),
      title: ["ytd-watch-metadata h1", "#title h1", "ytd-reel-video-renderer[is-active] h2", "h1.title", "h1"],
      uploader: ["ytd-watch-metadata ytd-channel-name a", "#owner #channel-name a", "ytd-reel-video-renderer[is-active] ytd-channel-name a", "#channel-name a"],
      description: ["#description #attributed-snippet-text", "ytd-text-inline-expander #snippet", "#description-inline-expander"],
      whole: ["ytd-text-inline-expander #expanded", "#description-inline-expander"],
      tags: ["ytd-watch-metadata #super-title a", "#description a[href^='/hashtag/']"] },
    { name: "douyin", hosts: (host) => host === "douyin.com",
      id: (url) => (url.pathname.match(/^\/(?:video|note)\/(\d+)/) || [])[1] || url.searchParams.get("modal_id") || "",
      feed: (url) => /^\/(jingxuan|discover|recommend|follow|hot|channel\/\d+)?\/?$/.test(url.pathname),
      title: ["[data-e2e=video-desc] h1", "[data-e2e=detail-video-info] h1", "h1"],
      uploader: ["[data-e2e=video-author-name]", "[data-e2e=user-info] [data-e2e=user-name]", "[data-e2e=user-info] a[href*='/user/']"],
      description: ["[data-e2e=video-desc]", "[data-e2e=detail-video-info] [data-e2e*=desc]"],
      tags: ["[data-e2e=video-desc] a[href*='/search/']", "[data-e2e=video-desc] a[href*='hashtag']"] },
    { name: "xiaohongshu", hosts: (host) => host === "xiaohongshu.com" || host === "rednote.com",
      id: (url) => (url.pathname.match(/^\/(?:explore|discovery\/item)\/([0-9a-f]{16,})/i) || [])[1] || "",
      feed: (url) => /^\/(explore\/?)?$/.test(url.pathname),
      title: ["#detail-title", ".note-content .title", ".note-container .title"],
      uploader: [".author-wrapper .username", ".author-container .username", ".author .name"],
      description: ["#detail-desc", ".note-content .desc", ".note-container .desc"],
      tags: ["#detail-desc a.tag", "#detail-desc a[href*='search_result']", ".note-content a.tag"] },
    { name: "kuaishou", hosts: (host) => host === "kuaishou.com" || host === "v.kuaishou.com",
      id: (url) => (url.pathname.match(/^\/(?:short-video|video)\/([\w-]+)/) || [])[1] || "",
      feed: (url) => /^\/(new-reco|brilliant|hot)?\/?$/.test(url.pathname),
      title: [".video-info-title", ".short-video-info .title", "h1"],
      uploader: [".profile-user-name-title", ".video-info .user-name", ".author-name"],
      description: [".video-info-content", ".video-info-title", ".short-video-info .desc"],
      tags: [".video-info-tag a", ".video-info a[href*='/search/']"] },
  ];
  // The site's name its pages' titles end with: "<title>_哔哩哔哩_bilibili", "<title> - YouTube", "<title> - 抖音".
  const SITE_IN_TITLE = /\s*(?:_哔哩哔哩_bilibili|[-–—|]\s*(?:YouTube|抖音|小红书|rednote|快手)[^-–—|]*)\s*$/i;
  function videoPage(doc, url, site) {
    const at = new URL(url);
    const id = site.id(at);
    if (!id) return null;
    const ownTitle = textOf(first(doc, site.title)[0]);
    const uploader = textOf(first(doc, site.uploader)[0]);
    let described = first(doc, site.description)[0] || null;
    const whole = Boolean(described) && opened(described);
    if (whole && site.whole) described = first(doc, site.whole)[0] || described;
    let about = textOf(described);
    about = whole ? about : shortened(about);
    // Its address said in its meta (og:url): only then are its meta words this video's, not the first page's.
    const metaUrl = metaOf(doc, ["og:url"]);
    const metaIsIt = !metaUrl || metaUrl.includes(id);
    const title = ownTitle || (metaIsIt && metaOf(doc, ["og:title"]).replace(SITE_IN_TITLE, "")) ||
      String(doc.title || "").replace(SITE_IN_TITLE, "").trim();
    if (!about && metaIsIt && !ownTitle) about = shortened(metaOf(doc, ["og:description", "description"]));
    if (about && title && about.replace(/\s+/g, "") === title.replace(/\s+/g, "")) about = "";   // Douyin's title is its words
    let tags = first(doc, site.tags).map((one) => textOf(one).replace(/^#/, "").trim()).filter(Boolean);
    if (!tags.length && site.keywords && metaIsIt) {
      tags = metaOf(doc, ["keywords"]).split(/[,，]/).map((one) => one.trim()).filter((one) => one && one !== title).slice(0, MOST_TAGS + 4);
      tags = tags.filter((one) => !/^(哔哩哔哩|bilibili|B站|弹幕)$/i.test(one));
    }
    tags = Array.from(new Set(tags)).slice(0, MOST_TAGS);
    const view = [title, uploader ? `by ${uploader}` : "", about, tags.length ? `Tags: ${tags.join(", ")}` : ""]
      .filter(Boolean).join("\n");
    return { kind: "page", key: `${site.name}:${id}`, title, fields: { uploader, tags },
             parts: about ? [part(about, { who: uploader })] : [], alone: true, view, covered: true,
             missed: !ownTitle && !textOf(described) };
  }
  /* A POST ON A FEED THE USER DID SOMETHING WITH (the user, 2026-12-04: "我觉得这些首页可以不是，但是点开的帖子，或者交互的帖子
     要留吧"): liked, answered, shared, opened out, written under - its words kept, the rest of the feed not. One opened
     is a page of its own, read as any page is. Never what the user writes in its box. */
  const POSTS = ["[data-testid=tweet]", "shreddit-post", ".ContentItem", ".TopstoryItem", ".card-wrap",
                 ".feed-shared-update-v2", "[data-pagelet^=FeedUnit]", "[role=article]", "article"].join(", ");
  const MOST_POST = 3000, MOST_POSTS = 50;
  const FEED_POSTS = [];
  function postOf(target) {
    const at = target && target.nodeType === 1 ? target : target && target.parentElement;
    if (!at || typeof at.closest !== "function") return null;
    const control = at.closest("button, [role=button], a, [contenteditable], [role=textbox], textarea, input");
    const post = control ? control.closest(POSTS) : null;
    return post && post !== at.ownerDocument.body ? post : null;
  }
  function noteInteraction(target) {
    const post = postOf(target);
    if (!post || FEED_POSTS.includes(post)) return Boolean(post);
    FEED_POSTS.push(post);
    if (FEED_POSTS.length > MOST_POSTS) FEED_POSTS.shift();
    return true;
  }
  function feedPage(doc, url) {
    const parts = FEED_POSTS.filter((post) => post.isConnected !== false)
      .map((post) => textOf(post).split("\n").filter((line) => !/^[\d.,万千kKmM+]*$/.test(line.trim())).join("\n").slice(0, MOST_POST))
      .filter(Boolean).map((words) => part(words));
    return { kind: "page", key: `feed:${hostOf(url)}${new URL(url).pathname}`, title: String(doc.title || ""), fields: {}, parts,
             alone: true, view: "", covered: true, no_picture: true, feed: true };
  }
  const videoAdapter = (site) => ({
    name: site.name, kind: "page", for: site.hosts, video: true,
    mine: (url) => { const at = new URL(url); return Boolean(site.id(at)) || site.feed(at); },
    isFeed: (url) => { const at = new URL(url); return !site.id(at) && site.feed(at); },
    read(doc, url) { return site.id(new URL(url)) ? videoPage(doc, url, site) : feedPage(doc, url); },
  });

  /* OTHER PLATFORMS' HOMES AND FEEDS (the user, 2026-12-04: "包括什么facebook 首页，instgram首页，包括电商平台首页，都存一个
     网址就行"): what they push at the user, not what the user went to - their address and title alone, no picture.
     Only these pages of theirs: a post, a product, a profile, a search is read as any page is. */
  const FEED_SITES = [
    { name: "facebook", host: /^(m\.)?facebook\.com$/, path: /^\/(home\.php|watch|reel|marketplace|gaming)?\/?$/ },
    { name: "instagram", host: /^instagram\.com$/, path: /^\/(explore|reels)?\/?$/ },
    { name: "x", host: /^(x|twitter)\.com$/, path: /^\/(home|explore)\/?$/ },
    { name: "threads", host: /^threads\.(net|com)$/, path: /^\/?$/ },
    { name: "tiktok", host: /^tiktok\.com$/, path: /^\/(foryou|explore|following)?\/?$/ },
    { name: "reddit", host: /^(old\.)?reddit\.com$/, path: /^\/(r\/(popular|all)|best|hot|new|top)?\/?$/ },
    { name: "linkedin", host: /^linkedin\.com$/, path: /^\/(feed)?\/?$/ },
    { name: "pinterest", host: /^pinterest\.[a-z.]+$/, path: /^\/?$/ },
    { name: "weibo", host: /^(m\.)?weibo\.(com|cn)$/, path: /^\/(hot|u\/page\/follow)?\/?$/ },
    { name: "zhihu", host: /^zhihu\.com$/, path: /^\/(follow|hot)?\/?$/ },
    { name: "douban", host: /^douban\.com$/, path: /^\/?$/ },
    { name: "netflix", host: /^netflix\.com$/, path: /^\/(browse)?\/?$/ },
    { name: "twitch", host: /^twitch\.tv$/, path: /^\/(directory)?\/?$/ },
    // Shops: their front pages.
    { name: "amazon", host: /^amazon\.(com|ca|cn|in|de|fr|it|es|nl|se|pl|sg|ae|sa|com\.[a-z]{2}|co\.[a-z]{2})$/, path: /^\/(gp\/goldbox)?\/?$/ },
    { name: "taobao", host: /^(taobao|tmall|world\.taobao)\.com$/, path: /^\/?$/ },
    { name: "jd", host: /^(jd|global\.jd)\.com$/, path: /^\/?$/ },
    { name: "pinduoduo", host: /^(pinduoduo|mobile\.yangkeduo)\.com$/, path: /^\/(index\.html)?\/?$/ },
    { name: "ebay", host: /^ebay\.(com|ca|de|fr|it|es|co\.uk|com\.au)$/, path: /^\/?$/ },
    { name: "walmart", host: /^walmart\.(com|ca)$/, path: /^\/?$/ },
    { name: "target", host: /^target\.com$/, path: /^\/?$/ },
    { name: "bestbuy", host: /^bestbuy\.(com|ca)$/, path: /^\/?$/ },
    { name: "costco", host: /^costco\.(com|ca)$/, path: /^\/?$/ },
    { name: "etsy", host: /^etsy\.com$/, path: /^\/?$/ },
    { name: "temu", host: /^temu\.com$/, path: /^\/([a-z]{2}(-[a-z]{2})?)?\/?$/ },
    { name: "shein", host: /^(us\.)?shein\.com$/, path: /^\/?$/ },
    { name: "aliexpress", host: /^aliexpress\.(com|us)$/, path: /^\/?$/ },
    { name: "1688", host: /^1688\.com$/, path: /^\/?$/ },
    { name: "rakuten", host: /^rakuten\.(co\.jp|com)$/, path: /^\/?$/ },
  ];
  const feedSite = (host) => FEED_SITES.find((one) => one.host.test(host));
  const FEED_ADAPTER = {
    name: "feeds", kind: "page", feeds: true,
    for: (host) => Boolean(feedSite(host)),
    mine: (url) => { const at = new URL(url); const site = feedSite(hostOf(url)); return Boolean(site) && site.path.test(at.pathname); },
    read(doc, url) { return feedPage(doc, url); },
    isFeed: (url) => FEED_ADAPTER.mine(url),
  };

  /* WHAT WAS CHOSEN ON A FORM (the user, 2026-12-08: a form sent with "No" read as both its answers, "Yes No", and the
     agent could not tell which - "记下单选/多选选中的是哪个选项，只记选项文字，不记你在框里打的字" - "好的"): each
     question's chosen option, by its words alone - a radio, a checkbox, an option of a page's own list, as the page
     marks it chosen (aria-checked, aria-selected, checked), a page's own <select> once the user changed it. NEVER what
     is typed in a box, a password, a field's value - only the words of an option shown on the page. */
  const CHOICE_ROLES = "[role=radio], [role=checkbox], [role=option], [role=menuitemradio], [role=menuitemcheckbox]";
  const CHOSEN_SELECTS = new WeakSet();                        // the <select>s the user changed (`chose`, below)
  const clip = (text, most) => String(text || "").replace(/\s+/g, " ").trim().slice(0, most);
  function labelledBy(doc, el) {
    const ids = String(el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    return ids.map((id) => { const at = doc.getElementById(id); return at ? textOf(at) : ""; }).join(" ").trim();
  }
  function optionWords(doc, el) {
    return clip(el.getAttribute("aria-label") || el.getAttribute("data-value") || el.getAttribute("data-answer-value")
      || labelledBy(doc, el) || textOf(el), 200);
  }
  function inputWords(doc, el) {
    const held = el.closest("label");
    const named = el.id ? doc.querySelector(`label[for="${el.id}"]`) : null;
    return clip(el.getAttribute("aria-label") || (named && textOf(named)) || (held && textOf(held))
      || labelledBy(doc, el) || el.getAttribute("value"), 200);
  }
  /* The question a choice answers: its group's own name, else the heading of the item it is in (a form's question). */
  function questionOf(doc, el) {
    const group = el.closest("[role=radiogroup], [role=group], [role=listbox], fieldset");
    if (group) {
      const legend = group.tagName === "FIELDSET" ? one(doc, ["legend"], group) : null;
      const named = group.getAttribute("aria-label") || labelledBy(doc, group) || (legend && textOf(legend));
      if (named) return clip(named.replace(/\s*\*\s*$/, ""), 300);
    }
    const item = el.closest("[role=listitem], .form-group, .question, li");
    const heading = item ? one(doc, ["[role=heading]", "h1", "h2", "h3", "h4", "legend", "label"], item) : null;
    return heading ? clip(textOf(heading).replace(/\s*\*\s*$/, ""), 300) : "";
  }
  /* A choice the page holds as a form's - in a form, a fieldset, or a group of choices - never a list's row checked
     (a mail list's), nor a toggle of the site's own. */
  // (a list's option only on a form itself: a mail list's row selected is an option of a list box too - Outlook's)
  const onAForm = (el) => Boolean(String(el.getAttribute("role") || "") === "option"
    ? el.closest("form, [role=form], fieldset") : el.closest("form, [role=form], fieldset, [role=radiogroup]"));
  function choicesOf(doc, within) {
    const root = within || doc.body;
    if (!root) return [];
    const chosen = new Map();                                  // question -> its chosen options' words
    const add = (question, words) => {
      if (!words) return;
      const had = chosen.get(question) || [];
      if (!had.includes(words)) had.push(words);
      chosen.set(question, had);
    };
    for (const el of all(doc, CHOICE_ROLES, root)) {
      const role = String(el.getAttribute("role") || "");
      const on = role === "option" ? el.getAttribute("aria-selected") === "true" : el.getAttribute("aria-checked") === "true";
      if (on && onAForm(el) && !aBox(el)) add(questionOf(doc, el), optionWords(doc, el));
    }
    for (const el of all(doc, "input", root)) {
      const type = String(el.getAttribute("type") || "").toLowerCase();
      if ((type === "radio" || type === "checkbox") && el.checked) add(questionOf(doc, el), inputWords(doc, el));
    }
    for (const el of all(doc, "select", root)) {
      if (!CHOSEN_SELECTS.has(el)) continue;                   // a list's first option is no one's choice
      const picked = Array.from(el.options || []).filter((option) => option.selected);
      for (const option of picked) add(questionOf(doc, el), clip(textOf(option) || option.textContent, 200));
    }
    return Array.from(chosen.entries()).slice(0, 60).map(([question, words]) =>
      part(`Chosen${question ? ` - ${question}` : ""}: ${words.join("; ")}`, { role: "choice" }));
  }

  /* GOOGLE FORMS (the user, 2026-12-08): a form's questions and descriptions are in its own blocks, not paragraphs -
     the main text read its footer alone, and its "Your response has been recorded" page went unsaid. Its whole text
     as the page shows it (never a box), each question with its options and the one chosen, under the form's id - its
     pages one record, so a page after Next, or the page after Submit, goes on as what is new of it. */
  function formsPage(doc, url) {
    const id = (String(new URL(url).pathname).match(/^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?([A-Za-z0-9_-]{20,})/) || [])[1];
    if (!id) return null;
    const root = one(doc, ["form", "[role=list]", "[role=main]"]) || doc.body;
    const parts = textOf(root).split(/\n{2,}|\n/).map((one) => one.trim()).filter((one) => one.length > 1)
      .map((one) => part(one));
    for (const item of all(doc, "[role=listitem]", root)) {
      const heading = one(doc, ["[role=heading]"], item);
      const options = all(doc, CHOICE_ROLES, item);
      if (!heading || !options.length) continue;
      const words = options.map((el) => optionWords(doc, el)).filter(Boolean);
      const picked = options.filter((el) => (el.getAttribute("role") === "option"
        ? el.getAttribute("aria-selected") === "true" : el.getAttribute("aria-checked") === "true"))
        .map((el) => optionWords(doc, el)).filter(Boolean);
      parts.push(part(`Question: ${clip(textOf(heading).replace(/\s*\*\s*$/, ""), 300)}\nOptions: ${words.join(" / ")}\n`
        + `Chosen: ${picked.length ? picked.join("; ") : "(none yet)"}`, { role: "question" }));
    }
    if (!parts.length) return null;
    return { kind: "page", key: `form:${id}`, title: doc.title, fields: { site: "Google Forms" }, parts, ownChoices: true };
  }

  /* GITHUB, PAGE BY PAGE (the user, 2026-12-14: "为什么不是extension做更好的github专用读法，支持不同页面" - "做"): its
     reader read an issue's or a pull request's discussion alone, and every other page of the site - a run of Actions,
     a file, a folder - was a miss of it: five in a row while a release was watched, and the report said the site was
     likely changed, three times in ten minutes. Now each kind of page has its own reading (`githubWhat`): a
     repository's home (its About and README), a discussion, a list of issues, pull requests or runs, a run (what
     started it, its status, its jobs, its annotations) and a job (its steps; a failed step's last lines), a file (its
     text as the site shows it), a folder (each entry with its last commit), commits, the changes of a pull request, a
     commit or a comparison (each file, its lines added and taken out), releases. A page of none of these - settings,
     notifications, a profile, a search - is its main text and no miss of the reader; a list read empty is no miss
     either (an empty list is likely). Found by structure and lasting attributes first - the site's class names are
     hashed and changed as it is rebuilt. Looked at on GitHub's own pages, 2026-12-14, signed out; a job's log is
     shown signed in only - NOT YET CHECKED on the live site. */
  const GITHUB_NOT_REPOS = new Set(["settings", "notifications", "login", "logout", "signup", "join", "sessions",
    "marketplace", "explore", "topics", "trending", "search", "orgs", "organizations", "sponsors", "features",
    "pricing", "enterprise", "about", "codespaces", "new", "pulls", "issues", "dashboard", "account", "apps",
    "collections", "events", "stars", "watching", "copilot", "security", "customer-stories", "readme", "site",
    "contact", "users", "resources", "solutions", "team"]);
  /* Its pages read as a list: read empty, no miss (`listsOnly`). */
  const GITHUB_LISTS = new Set(["list", "runs"]);
  function githubWhat(url) {
    let path;
    try { path = new URL(url).pathname.split("/").filter(Boolean); } catch (_err) { return ""; }
    if (path.length < 2 || GITHUB_NOT_REPOS.has(path[0].toLowerCase())) return "";
    const [section = "", n = "", tab = "", ...rest] = path.slice(2);
    if (!section) return "home";
    if (["issues", "pull", "pulls", "discussions"].includes(section)) {
      if (!n) return section === "pull" ? "" : "list";
      if (!/^\d+$/.test(n)) return "";
      if (!tab) return section === "pulls" ? "" : "discussion";
      if (section === "pull" && (tab === "files" || tab === "changes")) return "changes";
      if (section === "pull" && tab === "commits") return rest.length ? "changes" : "commits";
      return "";
    }
    if (section === "actions") {
      if (!n || (n === "workflows" && tab && !rest.length)) return "runs";
      if (n === "runs" && /^\d+$/.test(tab)) {
        if (!rest.length) return "run";
        if (rest.length === 2 && rest[0] === "job" && /^\d+$/.test(rest[1])) return "job";
      }
      return "";
    }
    if (section === "blob" && tab) return "code";
    if (section === "tree") return "folder";
    if (section === "commits") return "commits";
    if ((section === "commit" || section === "compare") && n) return "changes";
    if (section === "releases") return !n || (n === "tag" && tab) ? "releases" : "";
    return "";
  }
  const githubAt = (el) => (el ? (el.getAttribute("datetime") || textOf(el)) : "");

  /* An issue's, a pull request's or a discussion's conversation: each comment, who and when. */
  function githubDiscussion(doc) {
    const comments = all(doc, ".js-comment-body, [data-testid='markdown-body'], .markdown-body");
    return comments.map((body) => {
      const holder = body.closest(".timeline-comment, .TimelineItem, [data-testid='comment-viewer-outer-box']")
        || body.parentElement;
      const author = holder ? one(doc, ["a.author", "[data-testid='avatar-link']", ".author"], holder) : null;
      const when = holder ? one(doc, ["relative-time", "time"], holder) : null;
      return part(textOf(body), { who: author ? textOf(author) : "",
                                  at: when ? (when.getAttribute("datetime") || "") : "" });
    }).filter((one) => one.text);
  }

  /* A repository's home: what its About says, its topics, its README. */
  function githubHome(doc) {
    const parts = [];
    const about = all(doc, "h2").find((one) => textOf(one) === "About");
    const told = about && about.parentElement ? one(doc, ["p"], about.parentElement) : null;
    const topics = Array.from(new Set(all(doc, "a[href^='/topics/']").map((one) => textOf(one)).filter(Boolean)));
    const said = [told ? textOf(told) : "", topics.length ? `Topics: ${topics.join(", ")}` : ""].filter(Boolean);
    if (said.length) parts.push(part(said.join("\n"), { role: "about" }));
    const readme = one(doc, ["article.markdown-body", "#readme .markdown-body", ".markdown-body"]);
    if (readme && textOf(readme)) parts.push(part(textOf(readme), { role: "readme" }));
    return parts;
  }

  /* A list - issues, pull requests, discussions, runs of Actions: each row one line, its status said (a run's row
     says it in its label: "completed successfully: Run 12 of Tests."). */
  function githubList(doc) {
    const rows = first(doc, ["ul[data-listview-component=items-list] > li", ".js-issue-row", "[id^=check_suite_]",
                             ".Box-row"]).slice(0, 100);
    return rows.map((row) => {
      const label = String(row.getAttribute("aria-label") || "")
        .replace(/\.?\s*More information available below\.?\s*$/i, "").trim();
      const text = clip(textOf(row), 400);
      return part(label && !text.startsWith(label) ? `${label} - ${text}` : text,
                  { at: githubAt(one(doc, ["relative-time", "time"], row)) });
    }).filter((one) => one.text);
  }

  /* A run of Actions: what started it, its status, how long; each job with its status; each annotation. */
  function githubRun(doc) {
    const parts = [];
    const facts = all(doc, "span.d-block.text-small.color-fg-muted").map((label) => {
      const holder = label.parentElement;
      const name = textOf(label);
      const whole = holder ? clip(textOf(holder), 300) : "";
      // the label and its value, a space between (each its own block on the page, none in its words)
      const value = name && whole.startsWith(name) ? whole.slice(name.length).trim() : "";
      return value ? `${name} ${value}` : "";
    }).filter(Boolean);
    if (facts.length) parts.push(part(facts.join("\n"), { role: "run" }));
    const jobs = first(doc, ["streaming-graph-job", "a[href*='/job/']"]).map((job) => {
      const status = all(doc, "[aria-label]", job).map((one) => clip(one.getAttribute("aria-label"), 80))
        .find((one) => /:\s*$|success|fail|cancel|skip|progress|queued|waiting/i.test(one)) || "";
      return clip(`${status.replace(/:\s*$/, "")}${status ? ": " : ""}${textOf(job)}`, 300);
    }).filter(Boolean);
    if (jobs.length) parts.push(part(`Jobs:\n${Array.from(new Set(jobs)).join("\n")}`, { role: "jobs" }));
    for (const note of all(doc, "annotation-message").slice(0, 50)) {
      const text = textOf(note);
      if (text) parts.push(part(text, { role: "annotation" }));
    }
    return parts;
  }

  /* A job of a run: each step and how it ended; of a failed or cancelled one, its log's last lines. */
  function githubJob(doc) {
    return all(doc, "check-step").map((step) => {
      const name = step.getAttribute("data-name") || textOf(one(doc, [".CheckStep-header", "summary"], step));
      const how = step.getAttribute("data-conclusion") || "";
      let text = `Step: ${clip(name, 200)}${how ? ` - ${how}` : ""}`;
      if (/fail|cancel|timed/i.test(how)) {
        const lines = first(doc, [".js-check-line-content", ".CheckStep-line"], step).map((line) => textOf(line))
          .filter(Boolean);
        if (lines.length) text += "\n" + lines.slice(-40).join("\n");
      }
      return part(text, { role: "step" });
    }).filter((one) => one.text);
  }

  /* A file: a document as the site draws it (Markdown), else its text - the read-only text area GitHub keeps the
     whole file in, nothing ever typed there - else its lines as drawn. */
  function githubCode(doc) {
    const drawn = one(doc, ["article.markdown-body", ".markdown-body"]);
    const area = one(doc, ["textarea[data-testid=read-only-cursor-text-area]", "textarea[aria-readonly=true]"]);
    let text = "";
    if (drawn) text = textOf(drawn);
    else if (area) text = String(area.value || area.textContent || "");
    else text = first(doc, [".react-file-line", "td.blob-code"]).map((line) => String(line.textContent || "")).join("\n");
    text = String(text).replace(/\r\n?/g, "\n").replace(/\s+$/, "");
    return text.trim() ? [part(text, { role: "file" })] : [];
  }

  /* A folder: each entry - a folder said with "/" - with its last commit and when; its README under it. */
  function githubFolder(doc) {
    const parts = [];
    for (const row of first(doc, ["tr.react-directory-row", "[aria-labelledby=folders-and-files] tr",
                                  "div[role=row].js-navigation-item"]).slice(0, 300)) {
      const named = all(doc, "a[aria-label]", row).map((one) => String(one.getAttribute("aria-label") || ""))
        .find((one) => /, \((Directory|File|Submodule|Symlink[^)]*)\)$/.test(one));
      const link = one(doc, ["a.Link--primary", "a.js-navigation-open"], row);
      const name = named ? named.replace(/, \([^)]*\)$/, "") : (link ? textOf(link) : "");
      if (!name || name === "..") continue;
      const folder = named ? /\(Directory\)$/.test(named) : false;
      const commit = one(doc, ["a[href*='/commit/']"], row);
      parts.push(part(`${name}${folder ? "/" : ""}${commit ? ` - ${clip(textOf(commit), 200)}` : ""}`,
                      { at: githubAt(one(doc, ["relative-time", "time"], row)) }));
    }
    const readme = one(doc, ["article.markdown-body", ".markdown-body"]);
    if (readme && textOf(readme)) parts.push(part(textOf(readme), { role: "readme" }));
    return parts;
  }

  /* Commits: each one's short id, its title, who and when. */
  function githubCommits(doc) {
    return first(doc, ["[data-testid=commit-row-item]", "li.js-commits-list-item"]).slice(0, 100).map((row) => {
      const title = one(doc, ["h4", "p.mb-1", "a.Link--primary"], row);
      const link = one(doc, ["a[href*='/commit/']"], row);
      const sha = link ? (String(link.getAttribute("href") || "").split("/commit/")[1] || "").slice(0, 7) : "";
      const by = all(doc, "[data-testid=author-link], a.commit-author", row).map((one) => textOf(one)).filter(Boolean);
      const said = textOf(row).match(/(\S+)\s+(?:authored|committed)\b/);
      return part(`${sha ? sha + " " : ""}${clip(textOf(title || row), 300)}`,
                  { who: by.length ? Array.from(new Set(by)).join(", ") : (said ? said[1] : ""),
                    at: githubAt(one(doc, ["relative-time", "time"], row)) });
    }).filter((one) => one.text);
  }

  /* The changes of a pull request, a commit or a comparison: a commit's message, then each file - its lines added
     ("+") and taken out ("-") as far as the page has drawn them; a file not drawn yet is its name alone. */
  function githubChanges(doc) {
    const parts = [];
    const message = one(doc, ["[class*=commitMessage]", ".commit-title"]);
    if (message && textOf(message)) {
      const more = one(doc, [".commit-desc"]);
      parts.push(part(textOf(message) + (more && !message.contains(more) ? "\n" + textOf(more) : ""), { role: "message" }));
    }
    const files = [];
    for (const table of all(doc, "table[aria-label^='Diff for: ']")) {           // as the site draws it now
      const lines = all(doc, "td.diff-text-cell", table).map((cell) => {
        const style = String(cell.getAttribute("style") || "");
        const sign = /additionLine/.test(style) ? "+" : (/deletionLine/.test(style) ? "-" : "");
        // the cell starts with its own "+" or "-" (drawn as text now): said once
        return sign ? sign + " " + clip(textOf(cell).replace(/^[+-]\s?/, ""), 300) : "";
      }).filter(Boolean);
      files.push({ path: String(table.getAttribute("aria-label")).replace(/^Diff for: /, ""), lines });
    }
    if (!files.length) {                                                       // as it drew them before
      for (const file of first(doc, ["copilot-diff-entry[data-file-path]", "[data-tagsearch-path]", ".file[data-path]"])) {
        const lines = all(doc, "td.blob-code-addition, td.blob-code-deletion", file).map((cell) =>
          (/blob-code-addition/.test(cell.className) ? "+ " : "- ") + clip(textOf(cell), 300));
        files.push({ path: file.getAttribute("data-file-path") || file.getAttribute("data-tagsearch-path")
          || file.getAttribute("data-path") || "", lines });
      }
    }
    for (const file of files.slice(0, 100)) {
      if (!file.path) continue;
      const added = file.lines.filter((one) => one[0] === "+").length;
      const gone = file.lines.length - added;
      parts.push(part(`${file.path}${file.lines.length ? ` (+${added} -${gone})` : ""}`
        + (file.lines.length ? "\n" + file.lines.slice(0, 80).join("\n") : ""), { role: "file" }));
    }
    return parts;
  }

  /* Releases: each one's name, when, and its notes. */
  function githubReleases(doc) {
    const sections = all(doc, "section").filter((one) => {
      const notes = one.querySelector(".markdown-body");
      return notes && notes.closest("section") === one;
    });
    return (sections.length ? sections : [doc]).map((holder) => {
      const name = one(doc, holder === doc ? ["h1"] : ["h2", "h1"], holder);
      const notes = one(doc, [".markdown-body"], holder);
      if (!notes || !textOf(notes)) return null;
      return part(`${name ? clip(textOf(name), 200) + "\n" : ""}${textOf(notes)}`,
                  { at: githubAt(one(doc, ["relative-time"], holder)) });
    }).filter(Boolean).slice(0, 30);
  }

  const GITHUB_READS = { home: githubHome, list: githubList, runs: githubList, run: githubRun, job: githubJob,
    code: githubCode, folder: githubFolder, commits: githubCommits, changes: githubChanges, releases: githubReleases };
  function githubPage(doc, url) {
    const what = githubWhat(url);
    const path = new URL(url).pathname.split("/").filter(Boolean);
    if (what === "discussion") {                                    // as it was read before
      const parts = githubDiscussion(doc);
      if (!parts.length) return null;
      const title = one(doc, ["bdi.js-issue-title", ".js-issue-title", "[data-testid='issue-title']", "h1"]);
      return { kind: "discussion", key: path.slice(0, 4).join("/"),
               title: title ? textOf(title) : doc.title, fields: { site: "GitHub" }, parts };
    }
    const read = GITHUB_READS[what];
    const parts = read ? read(doc, url) : [];
    if (!parts.length) return null;
    const fields = { site: "GitHub", page: what, repository: path.slice(0, 2).join("/") };
    if (what === "code" || what === "folder") {
      fields.ref = path[3] || "";
      fields.path = path.slice(4).join("/");
    }
    return { kind: what === "home" || what === "releases" ? "doc" : "page",
             // A list by its address, its filters with it; any other page by its path.
             key: GITHUB_LISTS.has(what) ? "" : path.join("/").slice(0, 300),
             title: doc.title, fields, parts };
  }

  /* THE SITES' OWN READERS. Each says whether it is for this address, and reads a record: {kind, key, title, fields,
     parts, busy} - `busy`: an answer still being written (sent once it has finished). null: nothing found. */
  const ADAPTERS = [
    // `only` (2026-12-08): its site's other pages go on to the next reader for it - a form, then the documents.
    { name: "google_forms", kind: "page", for: (host) => host === "docs.google.com",
      only: (url) => /^\/forms\//.test(new URL(url).pathname),
      read(doc, url) { return formsPage(doc, url); } },
    // `mine`: the pages it is for - another of the site's is the main text, nothing said (0.0.14).
    { name: "google_search", kind: "page",
      for: (host) => /^(www\.)?google\.[a-z.]+$/.test(host),
      mine: (url) => /^\/search/.test(new URL(url).pathname),
      read(doc, url) { return searchResults(doc, url); } },
    ...VIDEO_SITES.map(videoAdapter),                         // the video sites: their videos and feeds
    FEED_ADAPTER,                                              // other platforms' homes and feeds, shops' fronts
    { name: "gmail", kind: "mail", for: (host) => host === "mail.google.com",
      read(doc, url) {
        const subject = one(doc, ["h2.hP", "[data-thread-perm-id]", "h2[data-legacy-thread-id]"]);
        const mails = all(doc, "div.adn, div[data-message-id]");
        if (!subject || !mails.length) return mailList(doc, url);
        const key = subject.getAttribute("data-thread-perm-id") || subject.getAttribute("data-legacy-thread-id")
          || (String(new URL(url).hash || "").split("/").pop() || "");
        const parts = [], senders = [], attachments = [];
        for (const mail of mails) {
          const from = one(doc, ["span.gD", "[email]"], mail);
          const who = from ? `${textOf(from) || from.getAttribute("name") || ""}`
            + (from.getAttribute("email") ? ` <${from.getAttribute("email")}>` : "") : "";
          const when = one(doc, ["span.g3", "[title][alt]"], mail);
          const body = one(doc, ["div.a3s", "div[dir=ltr]", "div[dir=auto]"], mail);
          for (const file of all(doc, "span.aV3, div.aQH span[download_url], [data-attachment-name]", mail)) {
            attachments.push(file.getAttribute("data-attachment-name") || textOf(file));
          }
          if (who) senders.push(who);
          const text = textOf(body || mail);
          if (text) parts.push(part(text, { who, at: when ? (when.getAttribute("title") || textOf(when)) : "" }));
        }
        return { kind: "mail", key, title: textOf(subject),
                 fields: { subject: textOf(subject), senders: Array.from(new Set(senders)),
                           attachments: Array.from(new Set(attachments.filter(Boolean))) }, parts };
      } },
    { name: "outlook", kind: "mail",
      for: (host) => ["outlook.live.com", "outlook.office.com", "outlook.office365.com"].includes(host),
      read(doc, url) {
        const pane = one(doc, ["[data-app-section='ConversationContainer']", "#ReadingPaneContainerId",
                               "[aria-label='Reading Pane']", "[role=main]"]);
        if (!pane) return mailRows(doc, url, MAIL_LISTS.outlook);      // no mail open: its list (2026-12-05)
        const subject = one(doc, ["[role=heading][aria-level='2']", "[role=heading]", "h1", "h2"], pane);
        const mails = all(doc, "[aria-label='Message body'], [aria-label='邮件正文'], div[id^='UniqueMessageBody']", pane);
        if (!subject || !mails.length) return mailRows(doc, url, MAIL_LISTS.outlook);
        const parts = [], senders = [], attachments = [];
        for (const body of mails) {
          const holder = body.closest("[role=listitem], [data-convid], [aria-expanded]") || body.parentElement || pane;
          const from = one(doc, ["[aria-label^='From'], [aria-label^='发件人'], span[title*='@']"], holder);
          const who = from ? (from.getAttribute("title") || textOf(from)) : "";
          const when = one(doc, ["[data-testid='SentReceivedSavedTime']", "time"], holder);
          for (const file of all(doc, "[role=option][title], [data-testid='AttachmentCard'] [title]", holder)) {
            attachments.push(file.getAttribute("title"));
          }
          if (who) senders.push(who);
          const text = textOf(body);
          if (text) parts.push(part(text, { who, at: when ? textOf(when) : "" }));
        }
        const key = (String(new URL(url).pathname).match(/\/id\/([^/?#]+)/) || [])[1] || textOf(subject);
        return { kind: "mail", key, title: textOf(subject),
                 fields: { subject: textOf(subject), senders: Array.from(new Set(senders)),
                           attachments: Array.from(new Set(attachments.filter(Boolean))) }, parts };
      } },
    // QQ MAIL, NETEASE'S (163, 126, yeah.net), YAHOO (2026-12-05): their lists; an opened mail left to the main text,
    // and a page with no list no miss of the reader (`listsOnly` - most of a mail site's pages are mails).
    { name: "qqmail", kind: "page", listsOnly: true,
      for: (host) => ["mail.qq.com", "wx.mail.qq.com", "exmail.qq.com"].includes(host),
      read(doc, url) { return mailRows(doc, url, MAIL_LISTS.qqmail); } },
    { name: "mail163", kind: "page", listsOnly: true,
      for: (host) => /^(mail|email)\.(163|126)\.com$|^mail\.yeah\.net$|^vip\.(163|126)\.com$/.test(host),
      read(doc, url) { return mailRows(doc, url, MAIL_LISTS.mail163); } },
    { name: "yahoo_mail", kind: "page", listsOnly: true, for: (host) => host === "mail.yahoo.com",
      read(doc, url) { return mailRows(doc, url, MAIL_LISTS.yahoo_mail); } },
    { name: "chatgpt", kind: "ai_chat", for: (host) => host === "chatgpt.com" || host === "chat.openai.com",
      read(doc, url) {
        const turns = all(doc, "[data-message-author-role]");
        if (!turns.length) return null;
        const parts = turns.map((turn) => {
          const role = turn.getAttribute("data-message-author-role") === "user" ? "user" : "assistant";
          return part(textOf(one(doc, [".markdown", ".whitespace-pre-wrap"], turn) || turn), { role });
        }).filter((one) => one.text);
        const key = (String(new URL(url).pathname).match(/\/c\/([^/?#]+)/) || [])[1] || "";
        const busy = !!one(doc, ["[data-testid='stop-button']", "button[aria-label*='Stop']"]);
        return { kind: "ai_chat", key, title: doc.title, fields: { assistant: "ChatGPT" }, parts, busy };
      } },
    { name: "claude", kind: "ai_chat", for: (host) => host === "claude.ai",
      read(doc, url) {
        const TURN = "[data-testid='user-message'], .font-claude-message, .font-claude-response, [data-is-streaming]";
        const turns = all(doc, TURN);
        if (!turns.length) return null;
        const parts = [];
        for (const turn of turns) {
          // An answer's holder and its words inside it are one turn: the outermost read.
          if (turn.parentElement && turn.parentElement.closest(TURN)) continue;
          const role = turn.getAttribute("data-testid") === "user-message" ? "user" : "assistant";
          const text = textOf(turn);
          if (text) parts.push(part(text, { role }));
        }
        const key = (String(new URL(url).pathname).match(/\/chat\/([^/?#]+)/) || [])[1] || "";
        const busy = !!one(doc, ["[data-is-streaming='true']"]);
        return { kind: "ai_chat", key, title: doc.title, fields: { assistant: "Claude" }, parts, busy };
      } },
    { name: "gemini", kind: "ai_chat", for: (host) => host === "gemini.google.com",
      read(doc, url) {
        const turns = all(doc, "user-query, model-response");
        if (!turns.length) return null;
        const parts = turns.map((turn) => part(
          textOf(one(doc, [".query-text", "message-content", ".markdown"], turn) || turn),
          { role: String(turn.tagName).toUpperCase() === "USER-QUERY" ? "user" : "assistant" }))
          .filter((one) => one.text);
        const key = (String(new URL(url).pathname).match(/\/app\/([^/?#]+)/) || [])[1] || "";
        const busy = !!one(doc, ["button[aria-label*='Stop']", ".stop-icon"]);
        return { kind: "ai_chat", key, title: doc.title, fields: { assistant: "Gemini" }, parts, busy };
      } },
    // THE OTHER SITES (phase 5): their main text and their discussion.
    // GITHUB (2026-12-14): each kind of its pages by its own reading (githubPage); a page of none of them is no
    // page of its reader (`mine`), and a list read empty no miss of it (`listsOnly`).
    { name: "github", kind: "page", for: (host) => host === "github.com",
      mine: (url) => Boolean(githubWhat(url)),
      listsOnly: (url) => GITHUB_LISTS.has(githubWhat(url)),
      read(doc, url) { return githubPage(doc, url); } },
    { name: "notion", kind: "doc", for: (host) => host === "notion.so" || host.endsWith(".notion.site"),
      read(doc, url) {
        const page = one(doc, [".notion-page-content"]);
        if (!page) return null;
        const blocks = all(doc, "[data-block-id]", page).filter((block) =>
          !block.parentElement || !block.parentElement.closest("[data-block-id]"));
        const parts = (blocks.length ? blocks : [page]).map((block) => part(textOf(block))).filter((one) => one.text);
        const title = one(doc, [".notion-page-block h1", "h1"]);
        const comments = all(doc, ".notion-discussion-comment, [data-testid='comment']").map((one) => part(textOf(one),
          { role: "comment" })).filter((one) => one.text);
        return { kind: "doc", key: (String(new URL(url).pathname).match(/([0-9a-f]{32})/) || [])[1] || "",
                 title: title ? textOf(title) : doc.title, fields: { site: "Notion" }, parts: parts.concat(comments) };
      } },
    { name: "slack", kind: "discussion", for: (host) => host === "app.slack.com",
      read(doc, url) {
        const messages = all(doc, "[data-qa='message_container'], .c-message_kit__background");
        if (!messages.length) return null;
        const parts = messages.map((message) => {
          const who = one(doc, ["[data-qa='message_sender_name']", ".c-message__sender_button"], message);
          const when = one(doc, ["a.c-timestamp", "[data-ts]"], message);
          const body = one(doc, ["[data-qa='message-text']", ".c-message_kit__blocks", ".p-rich_text_section"], message);
          return part(textOf(body || message), { who: who ? textOf(who) : "",
                                                 at: when ? (when.getAttribute("aria-label") || "") : "" });
        }).filter((one) => one.text);
        const channel = one(doc, ["[data-qa='channel_name']", ".p-view_header__channel_title"]);
        return { kind: "discussion", key: String(new URL(url).pathname).split("/").slice(2, 4).join("/"),
                 title: channel ? textOf(channel) : doc.title, fields: { site: "Slack" }, parts };
      } },
    /* GOOGLE DOCS (0.0.10; the user, 2026-11-24: "Google Docs draws its text on a canvas - read it another way that
       works without the user's editing being touched"). Since 2021 Docs draws a document's words on a canvas
       (Google's Workspace Updates, 2021-05-11, "Google Docs will now use canvas based rendering"); the page's own
       text layer for extensions ("annotated canvas", window._docs_annotate_canvas_by_ext) is turned on only for
       the extensions Google lets (Chromium's reading_mode_gdocs_helper/gdocs_script.js sets it to its own id; the
       chromium-extensions group, 2022-11 - 2023-02: asked for, never answered), so it is not used here. What is:
       the tab's title (the document's name), the outline pane's headings when it is open, and - asked of
       background.js, which may follow its redirect - the document's own plain-text download (`export`). Its words
       come back through withDocText; this reader alone keeps the record by its name and outline (`alone`). */
    { name: "gdocs", kind: "doc", for: (host) => host === "docs.google.com",
      read(doc, url) {
        const id = gdocId(url);
        if (!id) return null;                                   // a sheet, a slide, the documents' list: not this
        const outline = [];
        for (const item of all(doc, ".navigation-item")) {
          const words = textOf(one(doc, [".navigation-item-content"], item) || item);
          const level = (String(item.className).match(/navigation-item-level-(\d)/) || [])[1];
          if (words) outline.push(`${"  ".repeat(Number(level) || 0)}${words}`.slice(0, 300));
        }
        const title = String(doc.title || "").replace(GDOCS_TITLE, "").trim();
        return { kind: "doc", key: id, title, alone: true, export: id,
                 fields: { site: "Google Docs", outline: outline.slice(0, 50) }, parts: [] };
      } },
    /* OVERLEAF (0.0.10; the user, 2026-11-24: "for Overleaf read the project's name, the file open, and the compiled
       PDF preview's text / the outline, NOT the editor's typed text"). From Overleaf's own source
       (github.com/overleaf/overleaf, services/web/frontend/js): the tab's title "<project> - Online LaTeX Editor
       Overleaf" (shared/context/editor-context.tsx), the toolbar's .ide-redesign-toolbar-project-name
       (ide-react/components/toolbar/project-title.tsx), the file tree's li[role=treeitem][aria-selected=true]
       with its aria-label (file-tree/components/file-tree-doc.tsx), the outline's li.outline-item with its
       aria-label (outline/components/outline-item.tsx), and the PDF preview's .pdfjs-viewer-inner, PDF.js pages
       with their .textLayer (pdf-preview/components/pdf-js-viewer.tsx). The editor (CodeMirror's contenteditable
       .cm-content) is never read: none of these are in it, and textOf leaves every box. */
    { name: "overleaf", kind: "doc", for: (host) => host === "overleaf.com",
      read(doc, url) {
        const project = (String(new URL(url).pathname).match(/^\/project\/([0-9a-f]{24})(?:[/?#]|$)/) || [])[1];
        if (!project) return null;                              // the projects' list, a help page: their main text
        const named = one(doc, [".ide-redesign-toolbar-project-name", ".toolbar-center .name", ".project-name .name"]);
        const name = (named ? textOf(named) : "")
          || String(doc.title || "").replace(/^\[PDF\]\s*/, "").replace(/\s+-\s+Online LaTeX Editor.*$/, "").trim();
        const open = one(doc, ["[role=tree] li[role=treeitem][aria-selected=true]",
                               "li[role=treeitem][aria-selected=true]"]);
        const path = [];
        for (let at = open; at; at = at.parentElement && at.parentElement.closest("li[role=treeitem]")) {
          const called = at.getAttribute("aria-label");
          if (called) path.unshift(called);
        }
        const outline = all(doc, "li.outline-item[aria-label]").map((item) => {
          let depth = 0;                                        // how far in: the outline items it is inside
          for (let at = item.parentElement; at; at = at.parentElement) if (at.matches("li.outline-item")) depth += 1;
          return `${"  ".repeat(Math.min(depth, 6))}${item.getAttribute("aria-label")}`.slice(0, 300);
        }).slice(0, 80);
        const viewer = one(doc, [".pdfjs-viewer-inner", ".pdfViewer"]);
        const parts = viewer ? all(doc, ".page", viewer).map((page, at) => {
          const layer = one(doc, [".textLayer"], page);
          return part(layer ? textOf(layer) : "", { role: `pdf page ${page.getAttribute("data-page-number") || at + 1}` });
        }).filter((one) => one.text) : [];
        return { kind: "doc", key: project, title: name, alone: true,
                 fields: { site: "Overleaf", project: name, file: path.join("/"), outline }, parts };
      } },
  ];

  /* GOOGLE DOCS' DOCUMENT, BY ITS ADDRESS: /document/d/<id>/..., or /document/u/<n>/d/<id>/... for a second
     account - never a published copy (/d/e/...), which is a plain page. */
  const GDOCS_TITLE = /\s+[-–—]\s+Google\s*(?:Docs|文档|文件|ドキュメント|문서|Dokumente|Documentos|Documents|Documenti)\s*$/i;
  function gdocId(url) {
    let path = "";
    try { const at = new URL(url); if (at.hostname !== "docs.google.com") return ""; path = at.pathname; }
    catch (_err) { return ""; }
    const found = path.match(/^\/document\/(?:u\/\d+\/)?d\/([A-Za-z0-9_-]{20,})(?:\/|$)/);
    return found ? found[1] : "";
  }
  /* ITS WORDS, AS ITS DOWNLOAD GAVE THEM (background.js "doc-text"): one part a paragraph - only the paragraphs
     that changed are sent again - put together where there are more of them than a record takes. No text (its
     download turned off, not reached): its name and outline alone, and said so. */
  function docParts(text) {
    const paragraphs = String(text || "").replace(/^﻿/, "").replace(/\r\n?/g, "\n").slice(0, MOST_TEXT)
      .split(/\n+/).map((one) => one.trim()).filter(Boolean);
    if (paragraphs.length <= MOST_PARTS) return paragraphs.map((one) => part(one));
    const target = Math.ceil(paragraphs.reduce((sum, one) => sum + one.length + 1, 0) / (MOST_PARTS - 1));
    const out = [];
    let held = "";
    for (const one of paragraphs) {
      held = held ? `${held}\n${one}` : one;
      if (held.length >= target) { out.push(part(held)); held = ""; }
    }
    if (held) out.push(part(held));
    return out.slice(0, MOST_PARTS);
  }
  function withDocText(record, said) {
    const text = said && typeof said.text === "string" ? said.text : null;
    const out = Object.assign({}, record, { fields: Object.assign({}, record.fields) });
    delete out.export;
    if (text !== null) {
      out.parts = docParts(text);
      out.fields.text_from = "the document's plain-text download";
    } else {
      out.parts = [];
      out.fields.text_from = `its name and outline only - ${String((said && said.error) || "its text was not given")}`
        .slice(0, 200);
    }
    return out;
  }

  /* THE MAIN TEXT OF ANY OTHER PAGE: its article or main part, else the part with the most paragraphs; read in
     its headings, paragraphs, list items, quotes and code. */
  function mainOf(doc) {
    const marked = ["article", "main", "[role=main]", "#content", ".content", "#main"]
      .map((selector) => doc.querySelector(selector)).find((one) => drawn(one));
    if (marked && textOf(marked).length > 200) return marked;
    let best = null, bestScore = 0;
    for (const holder of all(doc, "div, section")) {
      if (!drawn(holder)) continue;                                  // hidden: no main part (0.0.14)
      const paragraphs = all(doc, "p", holder).filter((p) => p.parentElement === holder);
      const score = paragraphs.reduce((sum, p) => sum + Math.min(400, textOf(p).length), 0);
      if (score > bestScore) { best = holder; bestScore = score; }
    }
    return best || doc.body;
  }
  function generic(doc) {
    const main = mainOf(doc);
    if (!main) return null;
    const blocks = all(doc, "h1, h2, h3, h4, p, li, blockquote, pre, td, dd, figcaption", main)
      .filter((block) => !block.parentElement || !block.parentElement.closest("p, li, blockquote, pre, td, dd"));
    let parts = blocks.map((block) => part(textOf(block))).filter((one) => one.text && one.text.length > 1);
    if (!parts.length) {
      const whole = textOf(main);
      parts = whole ? whole.split(/\n{2,}/).map((one) => part(one)).filter((one) => one.text) : [];
    }
    if (!parts.length) return null;
    return { kind: "page", key: "", title: doc.title, fields: {}, parts };
  }

  /* ITS SITE'S READER: the first for its address - one that is `only` for some of its site's pages passed by on the
     rest (Google Forms on docs.google.com, the documents' reader next). */
  function readerFor(host, url) {
    return ADAPTERS.find((one) => {
      if (!one.for(host)) return false;
      try { return !one.only || one.only(url); } catch (_err) { return false; }
    }) || null;
  }

  /* WHAT THIS PAGE IS, READ NOW: its site's reader, or - finding nothing, or none for it - the main text. */
  function readNow(doc, url) {
    const host = hostOf(url);
    if (!host || financeHost(host) || asksPrivate(doc) || financePage(doc)) return { never: true };
    let adapter = readerFor(host, url);
    if (adapter && adapter.mine && !adapter.mine(url)) adapter = null;     // another page of its site (0.0.14)
    let record = null, fellBack = "";
    if (adapter) {
      try { record = adapter.read(doc, url); } catch (_err) { record = null; }
      // `alone` (Google Docs, Overleaf - 0.0.10): kept by its name and fields though no text is read yet - its page's
      // own words are menus and boxes, never the main text.
      if (record && record.alone && Array.isArray(record.parts)) {
        /* kept as it is */
      } else if (!record || !record.parts || !record.parts.length) {
        // `listsOnly` - of the whole site, or of some of its pages (GitHub's lists, 2026-12-14).
        let quiet = false;
        try { quiet = typeof adapter.listsOnly === "function" ? Boolean(adapter.listsOnly(url)) : Boolean(adapter.listsOnly); }
        catch (_err) { quiet = false; }
        fellBack = quiet ? "" : adapter.name;      // it read nothing: said, and the main text read
        record = null;
      }
    }
    const own = Boolean(record);
    if (!record) record = generic(doc);
    // WHAT WAS CHOSEN ON IT (choicesOf; the user, 2026-12-08) - a reader that says it itself (Google Forms) aside.
    let chosen = [];
    if (!(record && record.ownChoices)) {
      try { chosen = choicesOf(doc); } catch (_err) { chosen = []; }
    }
    if (!record && chosen.length) record = { kind: "page", key: "", title: doc.title, fields: {}, parts: [] };
    if (!record) return null;
    if (chosen.length) record.parts = record.parts.concat(chosen);
    delete record.ownChoices;
    record.parts = record.parts.slice(0, MOST_PARTS);
    record.adapter = own ? adapter.name : "generic";
    record.fell_back = fellBack || (record.missed ? adapter.name : "");
    record.site = host;
    record.url = url;
    record.title = scrub(record.title || doc.title || "");
    if (typeof record.view !== "string") {                  // a reader's own (the video sites'): kept as it said
      try { record.view = viewOf(doc, own ? record.roots : null); } catch (_err) { record.view = ""; }
    }
    delete record.alone;
    delete record.missed;
    delete record.roots;                                       // the page's own elements: never sent
    return record;
  }

  /* ONLY WHAT CHANGED: each record's parts already sent, by fingerprint. */
  const COVER_AGAIN_MS = 600000;
  function Sender() {
    const sent = new Map();          // record key -> fingerprints sent
    return function delta(record) {
      const key = `${record.kind}:${record.site}:${record.key || record.url}`;
      const had = sent.get(key) || { prints: new Set(), title: "", fields: "", view: "", at: 0 };
      const fresh = [];
      let size = 0;
      for (const one of record.parts) {
        const mark = fingerprint(one.text);
        if (had.prints.has(mark) || size > MOST_TEXT) continue;
        had.prints.add(mark);
        size += one.text.length;
        fresh.push(one);
      }
      const titleChanged = record.title && record.title !== had.title;
      had.title = record.title;
      // Its fields changed (0.0.10: Overleaf's file open, a document's outline): sent though no part is new.
      const fields = JSON.stringify(record.fields || {});
      const fieldsChanged = Boolean(had.fields) && fields !== had.fields;
      had.fields = fields;
      // What is in view changed (0.0.13): sent though no part is new - the agent keeps only what is new of it.
      const view = record.view ? fingerprint(record.view) : "";
      const viewChanged = Boolean(view) && view !== had.view;
      had.view = view || had.view;
      sent.set(key, had);
      // COVERED (the video sites): said again every ten minutes though nothing changed - the agent leaves its window
      // to the extension only while it hears of it (common/web_covered.py, half an hour).
      const again = Boolean(record.covered) && Date.now() - had.at > COVER_AGAIN_MS;
      if (!fresh.length && !titleChanged && !fieldsChanged && !viewChanged && !again) return null;
      had.at = Date.now();
      return Object.assign({}, record, { parts: fresh });
    };
  }

  if (TEST) {
    globalThis.__watermelonCapture = { ADAPTERS, readNow, generic, scrub, fingerprint, financeHost, financePage,
                                       asksPrivate, textOf, viewOf, Sender, gdocId, docParts, withDocText,
                                       noteInteraction, choicesOf, readerFor };
    return;
  }

  // -- in the page ------------------------------------------------------------------------------------------------
  const delta = Sender();
  // ON A FEED, A POST ACTED ON (FEED_POSTS): looked at again once it has settled.
  const onFeed = () => {
    const at = readerFor(hostOf(location.href), location.href);
    return Boolean(at && at.isFeed && at.isFeed(location.href));
  };
  const acted = (event) => { if (onFeed() && noteInteraction(event.target)) { changed = true; soon(SETTLE_MS); } };
  document.addEventListener("click", acted, true);
  document.addEventListener("focusin", acted, true);
  let visibleSince = document.hidden ? 0 : Date.now(), seenMs = 0, waiting = 0, changed = true, firstDone = false;

  /* THE AGENT IN PRIVATE MODE (the user, 2026-11-23: "只记录title/网址，不记录具体内容"): told so in the answer, this
     page reads nothing more for a while - only where it is and its title, sent once. */
  const PRIVATE_PAUSE_MS = 60000;
  let pausedUntil = 0;
  function send(record) {
    const heard = (said) => { if (said && said.private) pausedUntil = Date.now() + PRIVATE_PAUSE_MS; };
    try {
      if (globalThis.browser) {
        globalThis.browser.runtime.sendMessage({ type: "capture", capture: record }).then(heard, () => {});
      } else {
        ext.runtime.sendMessage({ type: "capture", capture: record }, (said) => { void ext.runtime.lastError; heard(said); });
      }
    } catch (_err) { /* the extension was updated under this page */ }
  }

  function look() {
    waiting = 0;
    if (!changed) return;
    if (Date.now() < pausedUntil) {                            // private: nothing read till it is asked again
      changed = true;
      soon(PRIVATE_PAUSE_MS);
      return;
    }
    const record = readNow(document, location.href);
    if (!record || record.never) return;
    if (record.busy) { soon(ANSWER_SETTLE_MS); return; }      // an answer still being written: once it has ended
    changed = false;
    if (record.export) { lookDoc(record); return; }
    const fresh = delta(record);
    if (fresh) send(fresh);
  }

  /* A GOOGLE DOC'S WORDS (0.0.10; the user, 2026-11-24): its plain-text download, asked of background.js - at once,
     then at most every three minutes while the document changes; between, its name and outline with the words last
     given. Nothing asked in private mode (the page paused) or once the agent said it is private. */
  const DOC_TEXT_EVERY_MS = 180000;
  let docSaid = null, docAskedAt = 0, docAsking = false, docAgain = 0, docOf = "";
  function lookDoc(record) {
    if (docOf !== record.export) { docOf = record.export; docSaid = null; docAskedAt = 0; }   // another document
    const wait = docAskedAt + DOC_TEXT_EVERY_MS - Date.now();
    const sendNow = (said) => {
      const fresh = delta(withDocText(record, said));
      if (fresh) send(fresh);
    };
    if (docAsking) return;
    if (wait > 0) {
      sendNow(docSaid);
      if (!docAgain) docAgain = setTimeout(() => { docAgain = 0; changed = true; look(); }, wait);
      return;
    }
    docAsking = true;
    docAskedAt = Date.now();
    const id = record.export;
    const heard = (said) => {
      docAsking = false;
      if (said && said.private) { pausedUntil = Date.now() + PRIVATE_PAUSE_MS; return; }
      if (id !== docOf) return;                                // the tab moved on to another document meanwhile
      docSaid = said || { error: "the extension did not answer" };
      sendNow(docSaid);
    };
    try {
      if (globalThis.browser) {
        globalThis.browser.runtime.sendMessage({ type: "doc-text", id }).then(heard, () => heard(null));
      } else {
        ext.runtime.sendMessage({ type: "doc-text", id }, (said) => { void ext.runtime.lastError; heard(said); });
      }
    } catch (_err) { heard(null); }
  }

  /* A PAGE THAT NEVER STANDS STILL IS STILL READ (0.0.14; the user, 2026-12-04: "页面一直变时，最多等 10 秒也读一次...可以的"):
     each change put the look off again till the page had been still for a while - a video's comments and bullet
     text, a game, moving several times a second, were never looked at. Put off at most MOST_WAIT_MS from the first
     change waited on; an answer still being written is waited for as before (`look`'s busy). */
  const MOST_WAIT_MS = 10000;
  let waitingSince = 0;
  function soon(ms) {
    const now = Date.now();
    if (!waiting) waitingSince = now;
    clearTimeout(waiting);
    waiting = setTimeout(() => { waitingSince = 0; look(); }, Math.max(0, Math.min(ms, waitingSince + MOST_WAIT_MS - now)));
  }

  const host = hostOf(location.href);
  const reader = readerFor(host, location.href);
  const adapted = Boolean(reader && (!reader.mine || reader.mine(location.href)));
  // ANY OTHER PAGE: after ten seconds on it (the time it was in view, summed); then what changes, as it changes.
  function tick() {
    if (!document.hidden && visibleSince) { seenMs += Date.now() - visibleSince; visibleSince = Date.now(); }
    if (!firstDone && (adapted || seenMs >= GENERIC_AFTER_MS)) {
      firstDone = true;
      soon(adapted ? SETTLE_MS : 0);
    }
  }
  /* A PAGE AFTER NEXT OR SUBMIT, LEFT AT ONCE, STILL READ (the user, 2026-12-08: "换页、提交之后的新页面，就算你很快切走，也
     补读一次" - a form's "Your response has been recorded" was on the screen two seconds): a page reached from a page of
     its own site, shown a second at least, read as it is left - hidden, or gone from the tab - though its ten seconds
     never came; never one that was not shown. */
  const SHOWN_MS = 1000;
  const cameFromItsSite = (() => { try { return Boolean(document.referrer) && hostOf(document.referrer) === host; }
                                   catch (_err) { return false; } })();
  let answered = false;                                         // a choice made on it (`chose`)
  function readAsLeft() {
    tick();
    if (!firstDone) {
      if (!(answered || (cameFromItsSite && seenMs >= SHOWN_MS))) return;
      firstDone = true;
      changed = true;
    }
    if (!changed) return;                                       // read already as it stands
    clearTimeout(waiting);
    waiting = 0;
    try { look(); } catch (_err) { /* the page going: nothing more to do */ }
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { readAsLeft(); visibleSince = 0; } else visibleSince = Date.now();
  });
  window.addEventListener("pagehide", readAsLeft);
  /* A CHOICE MADE (choicesOf): the page looked at once it has settled - an option chosen changes no words of it, so
     nothing else would say it; the page then read whatever its ten seconds. */
  const CHOICE_SETTLE_MS = 800;
  const chose = (event) => {
    const target = event.target && event.target.closest ? event.target : null;
    if (!target) return;
    const select = target.closest("select");
    if (select && event.type === "change") CHOSEN_SELECTS.add(select);
    // (a label pressed changes its input, which says so itself)
    if (!select && !target.closest(`${CHOICE_ROLES}, input[type=radio], input[type=checkbox]`)) return;
    answered = true;
    firstDone = true;
    changed = true;
    soon(CHOICE_SETTLE_MS);
  };
  document.addEventListener("change", chose, true);
  document.addEventListener("click", chose, true);
  document.addEventListener("keyup", (event) => { if ([" ", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]
    .includes(event.key)) chose(event); }, true);
  setInterval(tick, LOOK_EVERY_MS);
  let lastUrl = location.href;
  new MutationObserver(() => {
    changed = true;
    if (location.href !== lastUrl) lastUrl = location.href;   // a new thread or conversation in the same page
    if (firstDone) soon(adapted && /ai_chat/.test(String((reader || {}).kind))
      ? ANSWER_SETTLE_MS : SETTLE_MS);
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  // SCROLLED, OR THE WINDOW RESIZED (0.0.13): what is in view is looked at again once it has settled.
  const moved = () => { changed = true; if (firstDone) soon(SETTLE_MS); };
  window.addEventListener("scroll", moved, { passive: true });
  window.addEventListener("resize", moved, { passive: true });
  tick();
})();
