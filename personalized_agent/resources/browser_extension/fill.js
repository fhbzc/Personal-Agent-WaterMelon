/* A PAGE'S BOXES FILLED - NOTHING PRESSED (the user, 2026-11-08: "extension可以做到fill in一个浏览器页面的
   表格"; "提交、发送、删除这类按钮，是始终都由你自己点 ... 这个要由代码保证").

   When this page has just been opened by the user's own agent for a form it handed over, the agent
   left a one-time order for it (platform_layer/browser_extension.py, `leave_fill_order`): asked
   once the page is still, through this extension's line to the agent on this computer. Each box is
   found by its label, its accessible name, its hint or its name; filled; outlined; and said in a
   note at the top of the page - with what found no box, to copy.

   WHAT THIS SCRIPT CAN DO IS ONLY THIS: give a box its words, and say so to the page with an
   "input" and a "change" event. It presses nothing - no button, no key, no link - submits nothing,
   goes nowhere and sends nothing: tests/test_extension_fill.py holds it to that, word by word.
   For a few seconds after, any submit the user did not make themselves is stopped. Never a
   password, a card, an id number or a code; never over what the user wrote; never in a private
   window (the manifest's "incognito").

   FROM THE CHAT (0.0.9; the user, 2026-11-23: "包括要支持在线填报之类的"; "Multi-page Next: 可以的"): the form in
   front READ for the agent (`readForm`: each box's label, type, options, whether required, its hint; page N of M),
   and FILLED as it drafted it - text, choices, radios, checkboxes, dates, rich text, and a local file the user named
   attached; what was filled, what is missing and what is unsure listed at the top. With "next", NEXT/CONTINUE IS
   PRESSED between its pages (`pressNext`) - a button whose words say Next and nothing final: NEVER the final submit,
   send, pay or delete (FINAL, looked at first, every time; tests/test_web_capture.py holds it). */
(() => {
  const ext = globalThis.browser || globalThis.chrome;
  const TEST = globalThis.__watermelonTest === true;
  if (!TEST && window.top !== window) return;      // the page itself, not its frames
  // A SITE'S PRIVATE MODE (agent-private-mode): its pages are never operated - nothing filled.
  try {
    if (document.documentElement.dataset.agentPrivateMode === "on"
      || !!document.querySelector('meta[name="agent-private-mode" i][content="on" i]')) return;
  } catch (_err) { /* read as not asking */ }
  const GUARD_MS = 6000, ASK_AFTER_MS = 900, OUTLINE = "2px solid #e8b400";
  const NEVER = /pass(word|code)?|pwd|card|cvv|cvc|csc|security code|ssn|social security|passport|iban|routing|account (number|no)|bank|pin\b|otp|one[- ]time|verification code|captcha|验证码|密码|卡号|身份证|护照|银行/i;
  let filling = false, userAt = 0, guardUntil = 0, nextAt = 0;

  // A real press or key of the user's own: what may submit.
  for (const name of ["pointerdown", "keydown"]) {
    document.addEventListener(name, (event) => { if (event.isTrusted) userAt = Date.now(); }, true);
  }
  // THE PAGE'S OWN SUBMIT STOPPED while it is filled and a moment after - unless the user made it.
  document.addEventListener("submit", (event) => {
    // Next/Continue, pressed by `pressNext` a moment ago, goes on to the next page: that is no final submit.
    if (Date.now() - nextAt < 1500) return;
    if ((filling || Date.now() < guardUntil) && Date.now() - userAt > 1500) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  // In the browser's language where the extension has it (its _locales), else as written here.
  const word = (key, fallback) => {
    try { return (ext && ext.i18n && ext.i18n.getMessage(key)) || fallback; } catch (_err) { return fallback; }
  };
  const norm = (text) => String(text || "").toLowerCase().replace(/[*:：]/g, " ").replace(/\s+/g, " ").trim();

  function labelOf(box) {
    const said = [];
    if (box.id) {
      for (const one of document.querySelectorAll("label")) {
        if (one.htmlFor === box.id) said.push(one.textContent);
      }
    }
    const around = box.closest("label");
    if (around) said.push(around.textContent);
    said.push(box.getAttribute("aria-label") || "");
    for (const id of (box.getAttribute("aria-labelledby") || "").split(/\s+/)) {
      const one = id && document.getElementById(id);
      if (one) said.push(one.textContent);
    }
    said.push(box.getAttribute("placeholder") || "", box.getAttribute("name") || "",
              box.id || "", box.getAttribute("title") || "");
    // The words just before it, where a page writes them as a heading of its own.
    let before = box.previousElementSibling;
    if (!before && box.parentElement) before = box.parentElement.previousElementSibling;
    if (before && before.textContent && before.textContent.length < 120) said.push(before.textContent);
    return said.map(norm).filter(Boolean);
  }

  function never(box, labels) {
    const type = String(box.getAttribute("type") || "").toLowerCase();
    if (["password", "file", "hidden", "submit", "button", "reset", "image", "checkbox", "radio"].includes(type)) return true;
    if (/^cc-|one-time-code|new-password|current-password/.test(String(box.getAttribute("autocomplete") || ""))) return true;
    return labels.some((one) => NEVER.test(one));
  }

  function boxes() {
    return Array.from(document.querySelectorAll(
      "input, textarea, select, [contenteditable=''], [contenteditable='true']"))
      .filter((box) => !box.disabled && !box.readOnly && box.getClientRects().length > 0);
  }

  function score(field, labels) {
    const want = norm(field);
    if (!want) return 0;
    let best = 0;
    for (const one of labels) {
      if (one === want) return 1;
      if (one.includes(want) || want.includes(one)) best = Math.max(best, 0.8);
      const a = new Set(want.split(" ")), b = new Set(one.split(" "));
      const shared = [...a].filter((word) => word.length > 1 && b.has(word)).length;
      if (shared) best = Math.max(best, 0.6 * shared / Math.max(a.size, 1));
    }
    return best;
  }

  const wait = (ms) => new Promise((done) => setTimeout(done, ms));

  /* CHOSEN - AN OPTION OF A LIST, A RADIO OF A GROUP, NOTHING ELSE (the user, 2026-11-13: "可以动单选和网页自制
     的下拉框"; "只选选项，绝不按按钮"): what it is is looked at here, every time - never a button, a link, a
     submit, nor anything inside one. The one place a press is made. */
  function choose(el) {
    const role = String(el.getAttribute("role") || "").toLowerCase();
    const radio = el.tagName === "INPUT" && String(el.getAttribute("type") || "").toLowerCase() === "radio";
    if (!radio && role !== "option" && role !== "radio") return false;
    if (el.closest("a, button, [type=submit], [role=button], [role=link]")) return false;
    for (const name of ["mousedown", "mouseup", "click"]) {
      el.dispatchEvent(new MouseEvent(name, { bubbles: true, cancelable: true, view: window }));
    }
    if (radio && !el.checked) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "checked").set;
      setter.call(el, true);
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
    return true;
  }

  // A LIST OF THE PAGE'S OWN MAKING: typed into, it offers its options.
  function isList(box) {
    const role = String(box.getAttribute("role") || "").toLowerCase();
    const listed = String(box.getAttribute("aria-autocomplete") || "").toLowerCase();
    return box.tagName === "INPUT" && (role === "combobox" || listed === "list" || listed === "both");
  }

  async function pick(box, text) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    setter.call(box, text);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    const owned = (box.getAttribute("aria-controls") || box.getAttribute("aria-owns") || "").split(/\s+/)
      .map((id) => id && document.getElementById(id)).filter(Boolean);
    const want = norm(text);
    for (let tries = 0; tries < 15; tries += 1) {
      await wait(100);
      const options = (owned.length ? owned.flatMap((one) => Array.from(one.querySelectorAll("[role=option]")))
        : Array.from(document.querySelectorAll("[role=option]")))
        .filter((one) => one.getClientRects().length > 0 && one.getAttribute("aria-disabled") !== "true");
      if (!options.length) continue;
      const best = options.find((one) => norm(one.textContent) === want)
        || options.find((one) => norm(one.textContent).startsWith(want))
        || options.find((one) => norm(one.textContent).includes(want));
      if (best && choose(best)) {
        box.style.outline = OUTLINE;
        box.dataset.watermelonFilled = "1";
        return true;
      }
      break;
    }
    setter.call(box, "");                        // its words taken back: nothing chosen
    box.dispatchEvent(new Event("input", { bubbles: true }));
    return false;
  }

  // THE PAGE'S RADIO GROUPS, each with what it asks.
  function radioGroups() {
    const groups = new Map();
    for (const one of document.querySelectorAll("input[type=radio]")) {
      if (one.disabled || one.getClientRects().length === 0) continue;
      const key = one.name || (one.closest("[role=radiogroup], fieldset") || one.parentElement);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(one);
    }
    return Array.from(groups.values()).map((radios) => {
      const holder = radios[0].closest("[role=radiogroup], fieldset");
      const said = [];
      if (holder) {
        const legend = holder.querySelector("legend");
        if (legend) said.push(legend.textContent);
        said.push(holder.getAttribute("aria-label") || "");
        for (const id of (holder.getAttribute("aria-labelledby") || "").split(/\s+/)) {
          const one = id && document.getElementById(id);
          if (one) said.push(one.textContent);
        }
      }
      const around = (holder || radios[0].parentElement);
      const before = around && around.previousElementSibling;
      if (before && before.textContent && before.textContent.length < 200) said.push(before.textContent);
      return { radios, labels: said.map(norm).filter(Boolean) };
    }).filter((group) => group.labels.length);
  }

  function give(box, text) {
    if (box.isContentEditable) {
      box.textContent = text;
    } else if (box.tagName === "SELECT") {
      const want = norm(text);
      const option = Array.from(box.options).find((one) => norm(one.textContent) === want || norm(one.value) === want)
        || Array.from(box.options).find((one) => norm(one.textContent).includes(want));
      if (!option) return false;
      box.value = option.value;
    } else {
      // The page's own setter, so that a page built with a framework sees the words too.
      const kind = box.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
      const setter = Object.getOwnPropertyDescriptor(kind.prototype, "value").set;
      setter.call(box, text);
    }
    box.dispatchEvent(new Event("input", { bubbles: true }));
    box.dispatchEvent(new Event("change", { bubbles: true }));
    box.style.outline = OUTLINE;
    box.dataset.watermelonFilled = "1";
    return true;
  }

  // SHOWN ONLY WHEN THERE IS SOMETHING TO DO BY HAND (the user, 2026-12-22: "这个提示能不能不要弹出"): a box not
  // filled, a file to attach, a box it was unsure of. The boxes filled are outlined on the page; nothing more is said.
  function note(filled, missed, attach, unsure) {
    if (!(missed || []).length && !(attach || []).length && !(unsure || []).length) return;
    const box = document.createElement("div");
    box.setAttribute("role", "status");
    box.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;max-width:380px;"
      + "background:#1f2430;color:#fff;font:13px/1.45 system-ui,sans-serif;padding:12px 14px;"
      + "border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.35);border-left:4px solid #e8b400";
    const head = document.createElement("div");
    head.style.cssText = "font-weight:600;margin-bottom:4px";
    head.textContent = word("fill_head", "Filled by your agent: {n} boxes, outlined. Check them, then "
      + "submit it yourself.").replace("{n}", String(filled));
    box.append(head);
    for (const one of missed) {
      const row = document.createElement("div");
      row.style.cssText = "display:flex;gap:8px;align-items:center;margin-top:6px";
      const words = document.createElement("span");
      words.style.cssText = "flex:1;opacity:.85";
      words.textContent = word("fill_missed", "Not filled - {field}").replace("{field}", one.field)
        + (one.why ? ` (${one.why})` : "");
      const copy = document.createElement("button");
      copy.type = "button";
      copy.textContent = word("fill_copy", "Copy");
      copy.style.cssText = "background:#4b91ff;color:#fff;border:0;border-radius:6px;padding:2px 10px;cursor:pointer";
      copy.addEventListener("pointerup", () => {
        navigator.clipboard.writeText(one.text).then(() => { copy.textContent = word("fill_copied", "Copied"); },
                                                     () => {});
      });
      row.append(words, copy);
      box.append(row);
    }
    for (const field of unsure || []) {
      const row = document.createElement("div");
      row.style.cssText = "margin-top:6px;opacity:.9";
      row.textContent = word("fill_unsure", "Unsure - check it: {field}").replace("{field}", field);
      box.append(row);
    }
    // ITS FILES, TOLD - NEVER UPLOADED (the user, 2026-11-13: "所有附件不上传，但是instruction告诉我传什么"): which goes
    // where, its place on this computer to copy into the page's own file box.
    if ((attach || []).length) {
      const head2 = document.createElement("div");
      head2.style.cssText = "font-weight:600;margin-top:10px";
      head2.textContent = word("fill_attach_head", "Attach these yourself:");
      box.append(head2);
    }
    for (const one of attach || []) {
      const row = document.createElement("div");
      row.style.cssText = "display:flex;gap:8px;align-items:center;margin-top:6px";
      const words = document.createElement("span");
      words.style.cssText = "flex:1;opacity:.85";
      words.textContent = `${one.field || ""}: ${one.name || one.path || ""}`;
      const copy = document.createElement("button");
      copy.type = "button";
      copy.textContent = word("fill_copy_path", "Copy where it is");
      copy.style.cssText = "background:#4b91ff;color:#fff;border:0;border-radius:6px;padding:2px 10px;cursor:pointer";
      copy.addEventListener("pointerup", () => {
        navigator.clipboard.writeText(one.path || "").then(() => { copy.textContent = word("fill_copied", "Copied"); },
                                                           () => {});
      });
      row.append(words, copy);
      box.append(row);
    }
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "×";
    close.setAttribute("aria-label", word("fill_close", "Close"));
    close.style.cssText = "position:absolute;top:4px;right:8px;background:none;border:0;color:#fff;font-size:18px;cursor:pointer";
    close.addEventListener("pointerup", () => box.remove());
    box.append(close);
    document.documentElement.append(box);
  }

  async function fill(order) {
    filling = true;
    const free = boxes();
    const used = new Set();
    const groups = radioGroups();
    const lists = [];                               // the page's own lists: chosen after the rest
    let filled = 0;
    const missed = [];
    for (const part of (order.parts || []).slice(0, 500)) {
      const field = String(part.field || ""), text = String(part.text || "");
      if (!field || !text) continue;
      // A QUESTION OF RADIOS: its option chosen - none already chosen by the user.
      let group = null, groupScore = 0;
      for (const one of groups) {
        if (one.used) continue;
        const s = score(field, one.labels);
        if (s > groupScore) { group = one; groupScore = s; }
      }
      if (group && groupScore >= 0.5) {
        group.used = true;
        if (group.radios.some((one) => one.checked && !one.dataset.watermelonFilled && !one.defaultChecked)) {
          missed.push({ field, text, why: word("fill_why_yours", "it has your own words in it") });
          continue;
        }
        let radio = null, radioScore = 0;
        for (const one of group.radios) {
          const s = score(text, labelOf(one));
          if (s > radioScore) { radio = one; radioScore = s; }
        }
        if (radio && radioScore >= 0.5 && choose(radio)) {
          radio.dataset.watermelonFilled = "1";
          (radio.closest("label") || radio).style.outline = OUTLINE;
          filled += 1;
        } else {
          missed.push({ field, text, why: word("fill_why_choice", "no such choice") });
        }
        continue;
      }
      let best = null, bestScore = 0, held = "";
      for (const box of free) {
        if (used.has(box)) continue;
        const labels = labelOf(box);
        const s = score(field, labels);
        if (s <= bestScore) continue;
        if (never(box, labels)) { held = word("fill_why_never", "a box this never fills"); continue; }
        best = box; bestScore = s;
      }
      if (!best || bestScore < 0.5) {
        missed.push({ field, text, why: held || word("fill_why_none", "no box found") });
        continue;
      }
      // A choice still as the page set it is no word of the user's; a box written in is.
      const untouched = best.tagName === "SELECT"
        ? best.selectedIndex <= 0 || Array.from(best.selectedOptions).every((one) => one.defaultSelected)
        : !String((best.isContentEditable ? best.textContent : best.value) || "").trim();
      if (!untouched && !best.dataset.watermelonFilled) {
        missed.push({ field, text, why: word("fill_why_yours", "it has your own words in it") });
        continue;
      }
      used.add(best);
      if (isList(best)) { lists.push({ box: best, field, text }); continue; }
      if (give(best, text)) filled += 1;
      else missed.push({ field, text, why: word("fill_why_choice", "no such choice") });
    }
    // THE PAGE'S OWN LISTS, one at a time: typed into, its option chosen.
    for (const one of lists) {
      if (await pick(one.box, one.text)) filled += 1;
      else missed.push({ field: one.field, text: one.text, why: word("fill_why_choice", "no such choice") });
    }
    filling = false;
    guardUntil = Date.now() + GUARD_MS;
    // NOT ONE BOX OF IT HERE - a sign-in page the site sent first (a side agent's note, 2026-11-08):
    // nothing said, and the order kept for the form after it.
    if (order.quiet) return { filled, missed: missed.length, missedParts: missed.map((one) => one.field) };
    if (!filled) return { filled, missed: missed.length };
    note(filled, missed, order.attach || []);
    try { ext.runtime.sendMessage({ type: "fill-done", id: String(order.id || "") }); } catch (_err) { /* kept */ }
    return { filled, missed: missed.length };
  }


  /* ---- FROM THE CHAT (0.0.9) ------------------------------------------------------------------------------------ */
  /* THE FINAL STEP - NEVER PRESSED: a submit, a send, a payment, a delete, an order, a sign-up, in the languages the
     agent speaks. Looked at before anything is pressed. */
  const FINAL = /submit|send|pay|purchase|buy|order|checkout|check out|confirm|finish|done|complete|delete|remove|sign up|register|apply|post|publish|upload|提交|发送|發送|发表|發表|支付|付款|购买|購買|下单|下單|确认|確認|完成|删除|刪除|注册|註冊|申请|申請|发布|發佈|上传|送信|送出|購入|支払|削除|登録|応募|제출|전송|결제|구매|삭제|등록|senden|absenden|bezahlen|kaufen|löschen|envoyer|payer|acheter|supprimer|enviar|pagar|comprar|eliminar|invia|paga|acquista|elimina/i;
  /* NEXT: a button whose words are Next or Continue, and no more. */
  const NEXT = /^(next|next page|next step|continue|proceed|save and continue|save & continue|save and next|go on|继续|繼續|下一步|下一页|下一頁|次へ|次に進む|続ける|다음|계속|weiter|suivant|continuer|siguiente|continuar|avanti|próximo|далее|продолжить)\s*[>›→»]*$/i;
  const MOST_PAGES = 15;

  const wordsOfButton = (el) => norm([el.textContent, el.getAttribute("value"), el.getAttribute("aria-label"),
    el.getAttribute("title")].filter(Boolean).join(" "));

  /* The page's Next button, if it has one that is nothing but Next - never one whose words are final. */
  function nextButton(doc) {
    const candidates = Array.from((doc || document).querySelectorAll(
      "button, [role=button], input[type=submit], input[type=button], a[role=button]"));
    for (const el of candidates) {
      if (el.disabled || el.getAttribute("aria-disabled") === "true") continue;
      if (el.getClientRects && el.getClientRects().length === 0) continue;
      const said = wordsOfButton(el);
      if (!said || said.length > 40 || FINAL.test(said)) continue;
      if (NEXT.test(said)) return el;
    }
    return null;
  }
  /* Whether the page's last step is here: a final button and no Next. */
  function finalHere(doc) {
    return Array.from((doc || document).querySelectorAll("button, [role=button], input[type=submit]"))
      .some((el) => FINAL.test(wordsOfButton(el)));
  }

  /* NEXT PRESSED - THE ONE PRESS OF A BUTTON THIS SCRIPT MAKES, and only of a button `nextButton` found: its words
     looked at again here, FINAL first. */
  function pressNext(el) {
    if (!el) return false;
    const said = wordsOfButton(el);
    if (FINAL.test(said)) return false;
    if (!NEXT.test(said)) return false;
    nextAt = Date.now();
    for (const name of ["mousedown", "mouseup", "click"]) {
      el.dispatchEvent(new MouseEvent(name, { bubbles: true, cancelable: true, view: globalThis.window }));
    }
    return true;
  }

  /* Which page of how many, where the page says it ("Page 2 of 5", "第 2 页，共 5 页", a progress bar). */
  function pageOf(doc) {
    const text = norm((doc.body && doc.body.textContent) || "").slice(0, 20000);
    let found = text.match(/page\s*(\d+)\s*(?:of|\/)\s*(\d+)/i) || text.match(/第\s*(\d+)\s*页\s*[，,]?\s*共\s*(\d+)\s*页/)
      || text.match(/step\s*(\d+)\s*(?:of|\/)\s*(\d+)/i) || text.match(/(\d+)\s*\/\s*(\d+)\s*(?:页|頁|page)/i);
    if (found) return { n: Number(found[1]), of: Number(found[2]) };
    const bar = doc.querySelector("[role=progressbar][aria-valuenow][aria-valuemax]");
    if (bar) return { n: Number(bar.getAttribute("aria-valuenow")), of: Number(bar.getAttribute("aria-valuemax")) };
    return null;
  }

  /* THE FORM IN FRONT, AS THE AGENT IS TOLD OF IT - labels, never what a secret box holds. */
  function readForm(doc) {
    doc = doc || document;
    const fields = [];
    const seenGroups = new Set();
    for (const box of Array.from(doc.querySelectorAll("input, textarea, select, [contenteditable=''], [contenteditable='true']"))) {
      const type = String(box.getAttribute("type") || (box.tagName === "SELECT" ? "select" : box.tagName === "TEXTAREA"
        ? "textarea" : box.tagName === "INPUT" ? "text" : "rich text")).toLowerCase();
      if (["hidden", "submit", "button", "reset", "image"].includes(type)) continue;
      if (box.disabled || (box.getClientRects && box.getClientRects().length === 0)) continue;
      const labels = labelOf(box);
      const label = labels[0] || "";
      if (type === "radio") {
        const key = box.getAttribute("name") || label;
        if (seenGroups.has(key)) continue;
        seenGroups.add(key);
        const group = radioGroups().find((one) => one.radios.includes(box));
        fields.push({ label: group ? group.labels[0] : label, type: "radio",
                      options: (group ? group.radios : [box]).map((one) => labelOf(one)[0] || one.value),
                      required: !!(group ? group.radios : [box]).some((one) => one.required) });
        continue;
      }
      const secret = never(box, labels) && !["checkbox", "file"].includes(type);
      const field = { label, type, required: !!box.required || box.getAttribute("aria-required") === "true",
                      hint: String(box.getAttribute("placeholder") || box.getAttribute("title") || "").slice(0, 200) };
      if (box.tagName === "SELECT") field.options = Array.from(box.options).map((one) => one.textContent.trim()).slice(0, 100);
      if (secret) field.never = "a password, card, id number or code: never filled";
      else field.filled = type === "checkbox" ? !!box.checked
        : !!String((box.isContentEditable ? box.textContent : box.value) || "").trim();
      fields.push(field);
    }
    return { title: doc.title, url: String((globalThis.location && location.href) || ""), page: pageOf(doc),
             fields, next: !!nextButton(doc), final_here: finalHere(doc) };
  }

  /* A CHECKBOX, ticked or not as the agent said - its own state set, nothing pressed. */
  function tick(box, text) {
    const want = /^(yes|true|on|1|x|checked|tick|是|对|勾选|選択|예)$/i.test(String(text).trim());
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "checked").set;
    setter.call(box, want);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    box.dispatchEvent(new Event("change", { bubbles: true }));
    box.style.outline = OUTLINE;
    box.dataset.watermelonFilled = "1";
    return true;
  }

  /* A FILE THE USER NAMED, attached to its box (the agent read it on this computer and handed its bytes over). */
  function attachFile(box, file) {
    try {
      const bytes = Uint8Array.from(atob(String(file.data || "")), (ch) => ch.charCodeAt(0));
      const carried = new DataTransfer();
      carried.items.add(new File([bytes], String(file.name || "file"), { type: "" }));
      box.files = carried.files;
      box.dispatchEvent(new Event("change", { bubbles: true }));
      box.style.outline = OUTLINE;
      box.dataset.watermelonFilled = "1";
      return true;
    } catch (_err) { return false; }
  }

  /* ONE PAGE FILLED FROM THE CHAT: its text boxes as `fill` does, then its checkboxes and its file boxes. */
  async function fillPage(order) {
    const done = { filled: 0, missing: [], unsure: [], attached: [] };
    const textParts = [], ticks = [];
    for (const part of order.parts || []) {
      const field = String(part.field || "");
      const box = Array.from(document.querySelectorAll("input[type=checkbox]")).find((one) =>
        one.getClientRects().length && score(field, labelOf(one)) >= 0.5);
      (box ? ticks : textParts).push(part);
    }
    const result = textParts.length ? await fill({ id: order.id, parts: textParts, attach: [], quiet: true })
      : { filled: 0, missedParts: [] };
    done.filled += result.filled || 0;
    done.missing.push(...(result.missedParts || []));
    for (const part of ticks) {
      const box = Array.from(document.querySelectorAll("input[type=checkbox]")).find((one) =>
        score(String(part.field || ""), labelOf(one)) >= 0.5);
      if (box && tick(box, part.text)) done.filled += 1;
    }
    for (const file of order.files || []) {
      const box = Array.from(document.querySelectorAll("input[type=file]")).find((one) =>
        !one.disabled && score(String(file.field || ""), labelOf(one)) >= 0.5);
      if (box && attachFile(box, file)) done.attached.push(file.name);
    }
    for (const part of order.parts || []) if (part.unsure) done.unsure.push(String(part.field || ""));
    // REQUIRED AND EMPTY: said, and no Next pressed past it.
    for (const field of readForm(document).fields) {
      if (field.required && !field.filled && !field.never && !done.missing.includes(field.label)) {
        done.missing.push(field.label);
      }
    }
    return done;
  }

  /* The list at the top of the page: only what is missing and what is unsure - none when there is neither (the pages
     pressed through, the files attached and the last page are not told: the user, 2026-12-22). */
  function chatNote(pages, done, last) {
    const missed = done.missing.map((field) => ({ field, text: "", why: word("fill_why_none", "no box found") }));
    note(done.filled, missed, [], done.unsure);
  }

  const settle = () => new Promise((done) => {
    let quietSince = Date.now();
    const watch = new MutationObserver(() => { quietSince = Date.now(); });
    watch.observe(document.documentElement, { childList: true, subtree: true });
    const look = setInterval(() => {
      if (Date.now() - quietSince > 800) { clearInterval(look); watch.disconnect(); done(); }
    }, 200);
    setTimeout(() => { clearInterval(look); watch.disconnect(); done(); }, 8000);
  });

  /* THE FORM FILLED FROM THE CHAT, page after page while "next" was asked - Next pressed only when nothing required
     is left empty; stopped at the last page, its final submit the user's. */
  async function fillFromChat(order) {
    const out = { pages: [], next_pressed: 0, stopped: "" };
    let left = { parts: (order.parts || []).slice(), files: (order.files || []).slice() };
    for (let page = 1; page <= MOST_PAGES; page += 1) {
      const done = await fillPage({ id: order.id, parts: left.parts, files: left.files });
      out.pages.push(Object.assign({ page, at: pageOf(document) }, done));
      // What found no box here may be on the next page.
      left = { parts: left.parts.filter((part) => done.missing.includes(String(part.field || ""))),
               files: left.files.filter((file) => !done.attached.includes(file.name)) };
      const button = order.next ? nextButton(document) : null;
      const blocked = done.missing.some((field) => readForm(document).fields.some((one) => one.required && one.label === field));
      chatNote(page, done, !button && finalHere(document));
      if (!order.next) { out.stopped = "next was not asked"; break; }
      if (!button) { out.stopped = finalHere(document) ? "the last page - its submit is the user's" : "no Next on this page"; break; }
      if (blocked) { out.stopped = "a required box is empty - Next not pressed"; break; }
      if (!left.parts.length && !left.files.length && finalHere(document)) { out.stopped = "everything filled"; break; }
      // THE NEXT PAGE MAY BE A NEW ONE: what is left handed on for it (fill-carry) only if this page is left - a
      // page that changes in place is filled on here, and nothing is left behind for a later visit.
      const carry = () => {
        try { ext.runtime.sendMessage({ type: "fill-carry", url: location.href, parts: left.parts, next: true }); }
        catch (_err) { /* filled here only */ }
      };
      addEventListener("pagehide", carry, { once: true });
      if (!pressNext(button)) { removeEventListener("pagehide", carry); out.stopped = "Next could not be pressed"; break; }
      out.next_pressed += 1;
      await settle();
      removeEventListener("pagehide", carry);
    }
    return out;
  }

  if (TEST) {
    globalThis.__watermelonFill = { FINAL, NEXT, nextButton, pressNext, finalHere, readForm, pageOf };
    return;
  }

  // THE CHAT'S ASKS (background.js `onPush`): the form read, or filled - only from this extension itself.
  if (ext && ext.runtime && ext.runtime.onMessage) {
    ext.runtime.onMessage.addListener((message, sender, answer) => {
      if (sender && sender.tab) return false;                 // from the extension, never from a page
      if (message && message.type === "form-read") { answer(readForm(document)); return false; }
      if (message && message.type === "form-fill" && message.order) {
        fillFromChat(message.order).then(answer, (err) => answer({ error: String(err).slice(0, 200) }));
        return true;
      }
      return false;
    });
  }

  function ask() {
    if (!ext || !ext.runtime) return;
    try {
      ext.runtime.sendMessage({ type: "fill-ask", url: location.href }, (said) => {
        if (ext.runtime.lastError) return;
        if (said && said.order && Array.isArray(said.order.parts)) {
          if (said.order.next) {
            // A FORM'S NEXT PAGE, carried from the one before (fill-carry): filled, and on.
            fillFromChat(said.order).then(() => {
              try { ext.runtime.sendMessage({ type: "fill-done", id: String(said.order.id || "") }); } catch (_err) { /* kept */ }
            });
          } else fill(said.order);
        }
      });
    } catch (_err) { /* the extension reloaded: nothing to fill */ }
  }
  if (!TEST) setTimeout(ask, ASK_AFTER_MS);
})();
