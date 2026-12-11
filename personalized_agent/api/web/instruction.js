/* A FEATURE'S "?" (agent/instruction/; the user, 2026-12-03: "点开之后是一个描述（用display language)"): its description
   from the manual, in the display language, wherever it stands - the main window and the side panel - and a place
   lit up when it is spoken of. NO PANEL OF ITS OWN ANY MORE (the user, 2026-12-06: "你把notification和instruction panel
   取消，就留一个chat" - "去掉面板，保留 ? 按钮和链接"): the Instruction tab and its conversation are gone; the "?" and
   the links to a place stay. Loaded after notes.js / app.js (their api, sideWords, toast); its names all begin "instr". */

/* In the side panel, or the main window. */
const INSTR_SIDE = Boolean(document.getElementById("side-chat-log"));
function instrWords(words) { return typeof sideWords === "function" ? sideWords(words) : words; }

/* A PLACE: "side|<selector>" here, "main:<tab>|<selector>" in the main window. */
function instrPlace(place) {
  const [where, selector] = String(place || "").split("|");
  const [win, tab] = String(where || "").split(":");
  return { win: (win || "").trim(), tab: (tab || "").trim(), selector: (selector || "").trim() };
}
function instrLight(element, words) {
  if (!element) return false;
  element.scrollIntoView({ block: "center", behavior: "smooth" });
  element.classList.add("instr-lit");
  if (words) element.dataset.instrWords = words;
  setTimeout(() => { element.classList.remove("instr-lit"); delete element.dataset.instrWords; }, 4200);
  return true;
}
/* LIT UP AS IT IS SPOKEN OF (the user chose 2026-12-03: "界面里高亮"): in this panel at once; in the main window -
   opened at its tab, the place lit there. */
function instrShowPlace(place, words = "") {
  const at = instrPlace(place);
  if (at.win === "side") {
    let element = null;
    try { element = document.querySelector(at.selector); } catch (_err) { element = null; }
    if (!instrLight(element, words) && typeof toast === "function") toast(instrWords("Open that part of the panel first - it is not on screen now."));
    return;
  }
  instrOpenMain(at, words);
}
function instrOpenMain(at, words = "") {
  if (!INSTR_SIDE && at.tab) {                       // the main window itself: here
    document.querySelector(`#tabs button[data-tab="${CSS.escape(at.tab)}"]`)?.click();
    setTimeout(() => { let element = null; try { element = document.querySelector(at.selector); } catch (_err) { /* none */ }
      instrLight(element, words); }, 400);
    return;
  }
  api.post("/api/instruction/open", { tab: at.tab, selector: at.selector, words: words || "" })
    .catch((err) => { if (typeof toast === "function") toast(err.message, "error"); });
}

/* A FEATURE'S "?". */
function instrHelpHtml(id) {
  return `<button type="button" class="instr-help" data-instr-help="${escapeHtml(id)}" title="${escapeHtml(instrWords("What is this?"))}"
    aria-label="${escapeHtml(instrWords("What is this?"))}">?</button>`;
}
async function instrHelpOpen(button) {
  // PRESSED AGAIN, PUT AWAY (the user, 2026-12-03: "再点击一次取消display").
  const shown = document.querySelector(".instr-help-pop");
  const again = shown && shown.dataset.from === button.dataset.instrHelp;
  document.querySelectorAll(".instr-help-pop").forEach((one) => one.remove());
  if (again) return;
  let said;
  try { said = await api.get(`/api/instruction/help?id=${encodeURIComponent(button.dataset.instrHelp)}`); } catch (err) {
    if (typeof toast === "function") toast(err.message, "error");
    return;
  }
  const pop = document.createElement("div");
  pop.className = "instr-help-pop";
  pop.dataset.from = button.dataset.instrHelp || "";
  // NO "CHAT ABOUT THIS" (2026-12-06): it opened the Instruction tab, gone.
  pop.innerHTML = `<strong>${escapeHtml(said.title)}</strong><p>${escapeHtml(said.summary)}</p>
    <div class="instr-buttons"><button type="button" class="small" data-instr-pop-close>${escapeHtml(instrWords("Close"))}</button></div>`;
  document.body.appendChild(pop);
  // AT THE "?"'S LOWER RIGHT, the "?" left in view (the user, 2026-12-09: "那个弹出的东西应该出现在问号的右下角"):
  // its top left corner at the "?"'s bottom right; moved left only as far as the window's edge needs, and put above the "?"
  // only when there is no room under it. Measured on the screen and put back in the page's own pixels: the side panel's page
  // is zoomed (its text size), the "?"'s place given zoomed, the popup's top and left taken unzoomed - its words had sat
  // over the "?".
  const zoom = Number(document.documentElement.currentCSSZoom || document.documentElement.style.zoom || 1) || 1;
  const rect = button.getBoundingClientRect();
  const high = pop.offsetHeight * zoom;
  const wide = pop.offsetWidth * zoom;
  const below = rect.bottom + 4;
  const top = below + high + 8 <= window.innerHeight ? below : rect.top - high - 4;
  pop.style.top = `${Math.max(8, top) / zoom}px`;
  pop.style.left = `${Math.max(8, Math.min(window.innerWidth - wide - 8, rect.right)) / zoom}px`;
}

document.addEventListener("click", (event) => {
  const target = event.target.closest ? event.target : null;
  if (!target) return;
  const help = target.closest("[data-instr-help]");
  if (help) { event.preventDefault(); event.stopPropagation(); instrHelpOpen(help); return; }
  if (target.closest("[data-instr-pop-close]")) { target.closest(".instr-help-pop")?.remove(); return; }
  const open = target.closest("[data-instr-open]");
  if (open) { event.preventDefault(); instrShowPlace(open.dataset.instrOpen); return; }
  if (!target.closest(".instr-help-pop")) document.querySelectorAll(".instr-help-pop").forEach((one) => one.remove());
});

/* EACH FEATURE'S "?" IN THE MAIN WINDOW, WHERE THE MANUAL SAYS IT IS: at the heading of the first of its places shown -
   put again as tabs are opened and their parts drawn; never twice. (In the side panel they are put by notes.js.) */
const INSTR_MAIN = { places: null, asked: false };
async function instrMainPlaces() {
  if (INSTR_SIDE) return;                            // the side panel
  if (!INSTR_MAIN.places && !INSTR_MAIN.asked) {
    INSTR_MAIN.asked = true;
    try { INSTR_MAIN.places = (await api.get("/api/instruction/places")).places || []; } catch (_err) { INSTR_MAIN.places = []; }
  }
  (INSTR_MAIN.places || []).forEach((one) => {
    if (document.querySelector(`[data-instr-help="${CSS.escape(one.id)}"]`)) return;
    for (const place of one.places || []) {
      const at = instrPlace(place);
      if (at.win !== "main") continue;
      let element = null;
      try { element = document.querySelector(at.selector); } catch (_err) { element = null; }
      if (!element || !element.offsetParent) continue;
      const heading = element.matches("h1, h2, h3, h4, legend") ? element : element.querySelector("h2, h3, h4, legend");
      if (!heading) continue;
      heading.insertAdjacentHTML("beforeend", instrHelpHtml(one.id));
      break;
    }
  });
}
if (!INSTR_SIDE) {
  setTimeout(instrMainPlaces, 800);
  document.addEventListener("click", (event) => {
    if (event.target.closest && event.target.closest("#tabs button, [data-settings-view], .settings-nav button")) {
      setTimeout(instrMainPlaces, 500);
    }
  });
}
