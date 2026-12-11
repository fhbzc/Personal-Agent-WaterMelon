/* A SMALL MADE-UP DOM FOR NODE (tests/test_web_capture.py): enough of a page for the extension's readers
   (capture.js) and its form's reading and its Next (fill.js) to run on saved, made-up HTML - no browser is started.
   Usage: node web_capture_dom.js <script.js> <page.html> <url> <what to run, as JavaScript> */
"use strict";
const fs = require("fs");

const VOID = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]);
const RAW = new Set(["script", "style", "textarea", "title"]);

class Node {
  constructor(type) { this.nodeType = type; this.childNodes = []; this.parentNode = null; }
  get parentElement() { return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null; }
  get textContent() {
    if (this.nodeType === 3) return this.nodeValue;
    return this.childNodes.map((one) => one.textContent).join("");
  }
  set textContent(value) { this.childNodes = [text(String(value), this)]; }
  contains(other) { for (let at = other; at; at = at.parentNode) if (at === this) return true; return false; }
  append(...nodes) { for (const one of nodes) { one.parentNode = this; this.childNodes.push(one); } }
}
function text(value, parent) { const one = new Node(3); one.nodeValue = value; one.parentNode = parent || null; return one; }

class Element extends Node {
  constructor(tag) {
    super(1); this.localName = tag.toLowerCase(); this.tagName = tag.toUpperCase(); this.attributes = new Map();
    this.style = {}; this.events = [];
    const self = this;
    this.dataset = new Proxy({}, {
      get: (_t, key) => self.getAttribute("data-" + String(key).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())) ?? undefined,
      set: (_t, key, value) => { self.setAttribute("data-" + String(key).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase()), value); return true; },
    });
  }
  get children() { return this.childNodes.filter((one) => one.nodeType === 1); }
  getAttribute(name) { const v = this.attributes.get(String(name).toLowerCase()); return v === undefined ? null : v; }
  hasAttribute(name) { return this.attributes.has(String(name).toLowerCase()); }
  setAttribute(name, value) { this.attributes.set(String(name).toLowerCase(), String(value)); }
  get id() { return this.getAttribute("id") || ""; }
  get className() { return this.getAttribute("class") || ""; }
  get htmlFor() { return this.getAttribute("for") || ""; }
  get name() { return this.getAttribute("name") || ""; }
  get disabled() { return this.hasAttribute("disabled"); }
  get readOnly() { return this.hasAttribute("readonly"); }
  get required() { return this.hasAttribute("required"); }
  get value() { return this._value !== undefined ? this._value : (this.tagName === "TEXTAREA" ? this.textContent : (this.getAttribute("value") || "")); }
  set value(v) { this._value = String(v); }
  get checked() { return this._checked !== undefined ? this._checked : this.hasAttribute("checked"); }
  set checked(v) { this._checked = !!v; }
  get options() { return this.querySelectorAll("option"); }
  get isContentEditable() { const v = this.getAttribute("contenteditable"); return v === "" || v === "true"; }
  get previousElementSibling() {
    if (!this.parentNode) return null;
    const kids = this.parentNode.children; const at = kids.indexOf(this); return at > 0 ? kids[at - 1] : null;
  }
  getClientRects() {
    for (let at = this; at && at.nodeType === 1; at = at.parentNode) {
      if (at.hasAttribute("hidden") || /display\s*:\s*none/.test(at.getAttribute("style") || "")) return [];
    }
    return [{ width: 10, height: 10 }];
  }
  /* Where it is drawn: its own data-top, else its nearest ancestor's, else the top of the window (capture.js viewOf). */
  getBoundingClientRect() {
    let top = 0;
    for (let at = this; at && at.nodeType === 1; at = at.parentNode) {
      if (at.hasAttribute("data-top")) { top = Number(at.getAttribute("data-top")); break; }
    }
    return { top, bottom: top + 20, left: 0, right: 100, width: 100, height: 20 };
  }
  addEventListener() {}
  removeEventListener() {}
  dispatchEvent(event) { this.events.push(event.type); if (this.ownerDocument) this.ownerDocument.pressed.push([this, event.type]); return true; }
  querySelectorAll(selector) { return select(this, selector); }
  querySelector(selector) { return select(this, selector)[0] || null; }
  closest(selector) { for (let at = this; at && at.nodeType === 1; at = at.parentNode) if (matches(at, selector)) return at; return null; }
  matches(selector) { return matches(this, selector); }
}

function parse(html) {
  const doc = new Element("#document"); doc.nodeType = 9;
  const stack = [doc];
  const top = () => stack[stack.length - 1];
  const re = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+|<)/gi;
  let m;
  while ((m = re.exec(html))) {
    if (m[1]) {
      const tag = m[1].toLowerCase();
      for (let i = stack.length - 1; i > 0; i -= 1) if (stack[i].localName === tag) { stack.length = i; break; }
    } else if (m[2]) {
      const el = new Element(m[2]);
      const attrs = /([^\s=>\/]+)(?:\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
      let a;
      while ((a = attrs.exec(m[3] || ""))) el.setAttribute(a[1], a[3] ?? a[4] ?? a[5] ?? "");
      top().append(el);
      if (RAW.has(el.localName) && !m[4]) {
        const end = html.toLowerCase().indexOf(`</${el.localName}`, re.lastIndex);
        const body = html.slice(re.lastIndex, end < 0 ? html.length : end);
        if (body) el.append(text(decode(body), el));
        re.lastIndex = end < 0 ? html.length : html.indexOf(">", end) + 1;
      } else if (!VOID.has(el.localName) && !m[4]) stack.push(el);
    } else if (m[5] !== undefined && !/^<!/.test(m[0])) {
      top().append(text(decode(m[5]), top()));
    }
  }
  return doc;
}
function decode(s) { return s.replace(/&nbsp;/g, " ").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&"); }

/* SELECTORS: tag, #id, .class, [a], [a=v], [a^=v], [a*=v], [a$=v], descendant and child, comma lists. */
function compile(selector) {
  return splitTop(selector, ",").map((one) => {
    const steps = []; let comb = " ";
    const tokens = one.trim().match(/\[[^\]]*\]|[^\s>\[]+|>|\s+/g) || [];
    let current = "";
    const flush = () => { if (current) { steps.push({ comb, test: compound(current) }); comb = " "; current = ""; } };
    for (const t of tokens) {
      if (t === ">") { flush(); comb = ">"; } else if (/^\s+$/.test(t)) { flush(); } else current += t;
    }
    flush();
    return steps;
  });
}
function splitTop(s, sep) {
  const out = []; let depth = 0, quote = "", cur = "";
  for (const ch of s) {
    if (quote) { if (ch === quote) quote = ""; cur += ch; continue; }
    if (ch === '"' || ch === "'") { quote = ch; cur += ch; continue; }
    if (ch === "[" || ch === "(") depth += 1; if (ch === "]" || ch === ")") depth -= 1;
    if (ch === sep && depth === 0) { out.push(cur); cur = ""; } else cur += ch;
  }
  out.push(cur); return out;
}
function compound(s) {
  const parts = s.match(/\[[^\]]*\]|[#.]?[^#.\[]+/g) || [];
  const tests = parts.map((p) => {
    if (p[0] === "#") return (el) => el.id === p.slice(1);
    if (p[0] === ".") return (el) => el.className.split(/\s+/).includes(p.slice(1));
    if (p[0] === "[") {
      const m = p.match(/^\[\s*([^\s~^$*|=\]]+)\s*(?:([~^$*|]?=)\s*("([^"]*)"|'([^']*)'|([^\]\s]+)))?\s*\]$/);
      if (!m) throw new Error("selector not known here: " + p);
      const name = m[1], op = m[2], want = m[4] ?? m[5] ?? m[6] ?? "";
      return (el) => {
        const v = el.getAttribute(name);
        if (v === null) return false;
        if (!op) return true;
        if (op === "=") return v === want;
        if (op === "^=") return v.startsWith(want);
        if (op === "$=") return v.endsWith(want);
        if (op === "*=") return v.includes(want);
        if (op === "~=") return v.split(/\s+/).includes(want);
        return false;
      };
    }
    if (p === "*") return () => true;
    if (/:/.test(p)) throw new Error("selector not known here: " + p);
    return (el) => el.localName === p.toLowerCase();
  });
  return (el) => el.nodeType === 1 && tests.every((t) => t(el));
}
function matchSteps(el, steps, i) {
  if (!steps[i].test(el)) return false;
  if (i === 0) return true;
  const comb = steps[i].comb;
  for (let at = el.parentNode; at && at.nodeType === 1; at = at.parentNode) {
    if (matchSteps(at, steps, i - 1)) return true;
    if (comb === ">") return false;
  }
  return false;
}
function matches(el, selector) { return compile(selector).some((steps) => matchSteps(el, steps, steps.length - 1)); }
function select(root, selector) {
  const groups = compile(selector); const out = [];
  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.nodeType !== 1) continue;
      if (groups.some((steps) => matchSteps(child, steps, steps.length - 1))) out.push(child);
      walk(child);
    }
  };
  walk(root); return out;
}

function own(doc) {
  const all = (n) => { if (n.nodeType === 1) n.ownerDocument = doc; n.childNodes.forEach(all); };
  all(doc);
  doc.pressed = [];
  doc.documentElement = doc.children.find((one) => one.localName === "html") || doc;
  doc.body = doc.querySelector("body") || doc.documentElement;
  const t = doc.querySelector("title");
  doc.title = t ? t.textContent.trim() : "";
  doc.hidden = false;
  doc.getElementById = (id) => doc.querySelector(`[id="${id}"]`);
  doc.createElement = (tag) => { const el = new Element(tag); el.ownerDocument = doc; return el; };
  return doc;
}

class Event { constructor(type, init) { this.type = type; Object.assign(this, init || {}); } }
class MouseEvent extends Event {}

const [, , script, page, url, run] = process.argv;
const doc = own(parse(fs.readFileSync(page, "utf8")));
globalThis.__watermelonTest = true;
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.innerHeight = 800;
globalThis.innerWidth = 1200;
globalThis.location = new URL(url);
globalThis.Event = Event;
globalThis.MouseEvent = MouseEvent;
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.chrome = { runtime: { sendMessage() {}, lastError: null }, i18n: { getMessage: () => "" } };
// eslint-disable-next-line no-eval
(0, eval)(fs.readFileSync(script, "utf8"));
const said = (0, eval)(run);
process.stdout.write(JSON.stringify(said === undefined ? null : said));
