/* A PASSAGE CHANGED IN A BOX OF THE PAGE IN FRONT - NOTHING SENT (0.0.12; the user, 2026-11-30: "我现在是有extension的，
   为什么不能借用extension直接edit text换呢" - "改"): the chat's agent names the words to change and what they become; the
   one box on the page that holds them - an email draft, a comment box, any text box or rich-text box - has them
   replaced as if typed there, so the page (Gmail's draft too) keeps its lines and formatting, saves it as its own, and
   Ctrl+Z takes it back.

   WHAT THIS SCRIPT CAN DO IS ONLY THIS: select the words in that one box and have the browser type the new ones over
   them (`document.execCommand("insertText")` - its one command; tests/test_extension_edit.py holds it to that). It
   presses nothing - no button, no key, no link - submits nothing, goes nowhere and sends nothing. Never a password
   box; never in a private window (the manifest's "incognito"), nor on a site in its private mode. Words found in no
   box, in more than one, or more than once in one: nothing is changed, and the agent is told why. */
(() => {
  const ext = globalThis.browser || globalThis.chrome;
  const TEST = globalThis.__watermelonTest === true;
  if (!TEST && window.top !== window) return;      // the page itself, not its frames
  // A SITE'S PRIVATE MODE (agent-private-mode): its pages are never operated - nothing changed.
  try {
    if (document.documentElement.dataset.agentPrivateMode === "on"
      || !!document.querySelector('meta[name="agent-private-mode" i][content="on" i]')) return;
  } catch (_err) { /* read as not private */ }

  const OUTLINE = "2px solid #4b91ff";
  const EDITABLE = "textarea, input, [contenteditable=''], [contenteditable='true'], [contenteditable='plaintext-only']";
  const TEXT_INPUTS = /^(text|search|email|url|)$/i;

  function writable(box) {
    if (!box || box.disabled || box.readOnly) return false;
    if (box.tagName === "INPUT") return TEXT_INPUTS.test(box.type || "");      // never a password, a card's number
    return box.tagName === "TEXTAREA" || box.isContentEditable;
  }
  function seen(box) {
    const rect = box.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }
  /* The boxes of the page that may be written in: the outermost of a rich-text box (its insides are editable too). */
  function boxes(doc) {
    return Array.from(doc.querySelectorAll(EDITABLE)).filter((box) => writable(box) && seen(box)
      && !(box.parentElement && box.parentElement.closest(EDITABLE.replace(/textarea, input, /, ""))));
  }
  function labelOf(box) {
    return String(box.getAttribute("aria-label") || box.getAttribute("placeholder") || box.getAttribute("name")
      || box.id || (box.isContentEditable ? "rich text" : box.tagName.toLowerCase())).trim().slice(0, 80);
  }

  /* THE WORDS AS READ: runs of white space as one space, a no-break space as a space - each kept letter mapped to
     where it is (a text node and its offset; or an index in a value). */
  function mapped(pieces) {
    let text = "";
    const where = [];
    let space = false;
    for (const piece of pieces) {
      for (let at = 0; at < piece.text.length; at += 1) {
        const letter = piece.text[at];
        if (/\s| /.test(letter)) {
          if (space) continue;
          space = true;
          text += " ";
        } else {
          space = false;
          text += letter;
        }
        where.push({ node: piece.node, at: piece.from + at });
      }
    }
    return { text, where };
  }
  function said(words) {
    return String(words || "").replace(/[\s ]+/g, " ").trim();
  }
  function piecesOf(box) {
    if (!box.isContentEditable) return [{ node: null, from: 0, text: String(box.value || "") }];
    const out = [];
    const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) out.push({ node, from: 0, text: node.data });
    return out;
  }
  function hits(text, find) {
    const out = [];
    for (let at = text.indexOf(find); at >= 0; at = text.indexOf(find, at + 1)) out.push(at);
    return out;
  }
  function around(box, words) {
    const text = said(box.isContentEditable ? box.textContent : box.value);
    const at = text.indexOf(said(words));
    return at < 0 ? "" : text.slice(Math.max(0, at - 60), at + said(words).length + 60);
  }

  function editText(order) {
    const find = said(order && order.find);
    const replace = String((order && order.replace) || "");
    const field = said(order && order.field).toLowerCase();
    if (!find) return { error: "no words to find" };
    let found = boxes(document).map((box) => {
      const read = mapped(piecesOf(box));
      return { box, read, at: hits(read.text, find) };
    });
    const all = found;
    if (field) {
      const named = found.filter((one) => labelOf(one.box).toLowerCase().includes(field));
      if (named.length) found = named;
    }
    found = found.filter((one) => one.at.length);
    if (!found.length) {
      return { error: "those words are in no box on the page in front", boxes: all.map((one) => labelOf(one.box)).slice(0, 8) };
    }
    if (found.length > 1) {
      return { error: `those words are in ${found.length} boxes - say which (field)`,
               boxes: found.map((one) => labelOf(one.box)).slice(0, 8) };
    }
    const one = found[0];
    if (one.at.length > 1) {
      return { error: `those words are ${one.at.length} times in "${labelOf(one.box)}" - give more of the words around them` };
    }
    const first = one.read.where[one.at[0]];
    const last = one.read.where[one.at[0] + find.length - 1];
    const box = one.box;
    box.focus();                                       // the one box changed - the browser types only where it is
    let typed = false;
    if (box.isContentEditable) {
      const range = document.createRange();
      range.setStart(first.node, first.at);
      range.setEnd(last.node, last.at + 1);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      typed = document.execCommand("insertText", false, replace);
      if (!typed) {
        range.deleteContents();
        range.insertNode(document.createTextNode(replace));
        box.dispatchEvent(new Event("input", { bubbles: true }));
      }
    } else {
      box.setSelectionRange(first.at, last.at + 1);
      typed = document.execCommand("insertText", false, replace);
      if (!typed) {
        const kind = box.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
        const value = String(box.value || "");
        Object.getOwnPropertyDescriptor(kind.prototype, "value").set.call(
          box, value.slice(0, first.at) + replace + value.slice(last.at + 1));
        box.dispatchEvent(new Event("input", { bubbles: true }));
        box.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    box.style.outline = OUTLINE;
    setTimeout(() => { box.style.outline = ""; }, 4000);
    const now = around(box, replace);
    return { replaced: true, box: labelOf(box), as_typed: typed, now: now || undefined,
             ...(now ? {} : { unsure: "the new words could not be found in the box after - look at it" }) };
  }

  if (TEST) {
    globalThis.__watermelonEdit = { editText, boxes, mapped };
    return;
  }

  // THE CHAT'S ASK (background.js `onPush`) - only from this extension itself.
  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((message, sender, answer) => {
      if (sender && sender.tab) return false;                 // from the extension, never from a page
      if (message && message.type === "text-edit" && message.order) {
        try { answer(editText(message.order)); } catch (err) { answer({ error: String(err).slice(0, 200) }); }
        return false;
      }
      return false;
    });
  }
})();
