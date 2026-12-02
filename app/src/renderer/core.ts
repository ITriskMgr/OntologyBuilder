// Plain scripts (no imports/exports), loaded in order by index.html. They share one global scope and
// talk only to window.obai; the renderer never touches the engine, a token or a key.
type Dict = Record<string, string>;
let LANG: "en" | "fr" = "en";
let STR: { en: Dict; fr: Dict } = { en: {}, fr: {} };
let shellVersion = "";
let engineVersion = "";
const SCREENS = ["overview", "requirements", "sources", "design", "review", "runs", "quality", "publish", "settings"] as const;
type ScreenName = (typeof SCREENS)[number];
let currentScreen: ScreenName = "overview";
let lastError: { error: string; message: string } | null = null;
// shared state
let ownerInfo: any = null;
let proj: any = null; // /api/status
let projPath = ""; // folder of the open project
let designs: any[] = [];
let review: any = null;
let pipelineJob: any = null;
let pipelineVerify: any = null;
let srcFocus: { source: string; locator: any } | null = null; // set by an evidence link, read by Sources
const screenRenderers: Record<string, () => Promise<void> | void> = {};
const screenLoaders: Record<string, () => Promise<void>> = {}; // fetch what the screen needs (optional)

const $ = (id: string): HTMLElement => document.getElementById(id)!;
const t = (k: string): string => STR[LANG][k] ?? k;
const has = (k: string): boolean => STR[LANG][k] !== undefined;
// translate a value through a key prefix when a string exists, else show the raw value
const tv = (prefix: string, v: unknown): string => (has(prefix + String(v)) ? t(prefix + String(v)) : String(v ?? ""));
const short = (s: unknown, n = 8): string => String(s ?? "").slice(0, n);
const isErr = (r: any): boolean => r && typeof r === "object" && !Array.isArray(r) && typeof r.error === "string";
const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x ?? null));
const uid = (): string =>
  "ui-" + (typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Record<string, any> = {},
  ...kids: (Node | string | null | undefined | false)[]
): HTMLElementTagNameMap[K] {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "onclick") n.addEventListener("click", v);
    else if (k === "oninput") n.addEventListener("input", v);
    else if (k === "onchange") n.addEventListener("change", v);
    else if (k === "disabled" || k === "checked" || k === "value" || k === "selected") (n as any)[k] = v;
    else n.setAttribute(k, String(v));
  }
  for (const c of kids) if (c !== null && c !== undefined && c !== false) n.append(c);
  return n;
}

let conflictFiles: any[] | null = null; // external_changes from the last conflict
// Called after each change to a message, and at once: no observer or timer, so what comes next has the right height.
function layoutMessages(): void {
  document.documentElement.style.setProperty("--messages", `${$("messages").offsetHeight}px`);
}
window.addEventListener("resize", layoutMessages);
function showMessage(kind: "notice" | "error", text: string): void {
  $(`${kind}-box`).textContent = text;
  for (const part of ["box", "bar"]) $(`${kind}-${part}`).hidden = !text;
  layoutMessages();
}
// The engine's messages are in English. These are the ones the app can say in the interface language (BACKLOG 69).
function errorText(e: any): string {
  if (e.error === "owner_cancelled") return t("errtext.owner_cancelled");
  if (e.error === "file_error" && Array.isArray(e.details?.files)) {
    return `${t("errtext.file_error")} ${e.details.files.join(" → ")} (${e.details.reason}). ${t("errtext.file_check")}${e.details.refused ? " " + t("errtext.file_refused") : ""}`;
  }
  return String(e.message ?? "");
}
// A requirements finding, from its ID; any other finding keeps the engine's text.
function findingText(f: any): string {
  if (f.id === "ORSD-F-CONSUMER") return t("orsd.f.consumer");
  const uc = /^ORSD-F-(.+)-CQ$/.exec(String(f.id ?? ""));
  return uc ? `${uc[1]} : ${t("orsd.f.no_cq")}` : String(f.consequence ?? f.message ?? "");
}
// setError(null) is how an action starts: what an earlier action said must not stand next to its result.
function setError(e: any): void {
  lastError = e && e.error ? { error: String(e.error), message: errorText(e) } : null;
  const text = lastError ? `${t("error.label")}: ${lastError.error} — ${lastError.message}` : "";
  showMessage("error", text);
  if (lastError) $("messages").scrollTop = 0; // the error comes first
  else showMessage("notice", "");
  dialogMessage(text);
  // conflict recovery: files edited outside the app, or a second writer
  const ext = e && e.error === "conflict" && e.details && Array.isArray(e.details.external_changes) ? e.details.external_changes : null;
  if (ext) conflictFiles = ext;
  renderConflictBanner();
  if (e && e.error === "stale_revision") {
    setNotice(t("stale.reloaded"));
    window.setTimeout(() => { void showScreen(currentScreen, true); }, 0);
  }
}
function renderConflictBanner(): void {
  const b = $("conflict-box");
  b.hidden = !conflictFiles;
  if (!conflictFiles) { b.replaceChildren(); layoutMessages(); return; }
  b.replaceChildren(el("b", {}, t("conflict.title")), " ", t("conflict.text"),
    el("ul", {}, ...conflictFiles.slice(0, 8).map((f: any) => el("li", { class: "mono" }, `${f.change}: ${f.file}`)),
      conflictFiles.length > 8 ? el("li", {}, `+${conflictFiles.length - 8}`) : null),
    el("button", { type: "button", id: "btn-reconcile", class: "primary", onclick: () => { void whenIdle("files", () => { void openReconcile(); }); } }, t("conflict.review")));
  layoutMessages();
}
// ---- activity: a run or a build at work, and who else uses the project (BACKLOG 83 and 84). The banner stays in view.
type Activity = { working: boolean; also_used_by: string[] };
let readActivity = async (): Promise<Activity> => {
  const h = await window.obai.api("GET", "/api/health");
  return { working: !isErr(h) && h.working === true, also_used_by: !isErr(h) && Array.isArray(h.also_used_by) ? h.also_used_by : [] };
};
let activity: Activity = { working: false, also_used_by: [] };
const workAccepted = new Set<string>(); // "continue anyway" is asked once for each kind, until the work ends
async function checkActivity(): Promise<void> {
  activity = await readActivity();
  if (!activity.working) workAccepted.clear();
  renderActivity();
}
function renderActivity(): void {
  const lines = [
    activity.also_used_by.length ? `⚠ ${t("shared.title")} ${activity.also_used_by.map((k) => tv("shared.", k)).join(", ")}. ${t("shared.text")}` : "",
    activity.working ? `⚠ ${t("work.title")}. ${t("work.text")}` : ""].filter(Boolean);
  const box = $("activity-box");
  if (box.dataset.shown === lines.join("\n")) return; // an unchanged alert is not announced again
  box.dataset.shown = lines.join("\n");
  box.hidden = !lines.length;
  box.replaceChildren(...lines.map((x) => el("p", {}, x)));
  layoutMessages();
}
// Ask before an action that can show wrong information while a run or a build is at work. Close has the focus.
async function whenIdle(kind: "screen" | "files", go: () => void): Promise<void> {
  await checkActivity();
  if (!activity.working || workAccepted.has(kind)) { go(); return; }
  const dlg = openDialog("work.title", el("div", { class: "form" }, el("p", { class: "warn" }, t(kind === "screen" ? "work.screen" : "work.files"))),
    [btn("btn.continue_anyway", () => { workAccepted.add(kind); dlg.close(); go(); }, { id: "btn-do-continue" })], "dlg-work");
  document.getElementById("dlg-work-close")?.focus();
}
// A warning to read before a native dialog opens. Close has the focus.
function warnThen(titleKey: string, textKey: string, go: () => void): void {
  const dlg = openDialog(titleKey, el("div", { class: "form" }, el("p", { class: "warn" }, t(textKey))),
    [btn("btn.continue", () => { dlg.close(); go(); }, { id: "btn-do-warned" })], "dlg-warn");
  document.getElementById("dlg-warn-close")?.focus();
}
// The term, evidence and authority forms send through this, so that the smoke check can hold an answer back (BACKLOG 98).
let sendForm = (path: string, body: unknown): Promise<any> => window.obai.api("POST", path, body);
// A form's refusal: in its window, or on the page when that window was closed before the answer (BACKLOG 98).
function showRefusal(dlg: HTMLDialogElement, problem: HTMLElement, r: any, text = `${r.error} — ${errorText(r)}`): void {
  if (dlg.open && dlg.isConnected) problem.textContent = text;
  else setError(r);
}
function setNotice(msg: string | null): void { showMessage("notice", msg ?? ""); }
// A warning from the engine (BACKLOG 106, 70, 108): the owner reads what it causes, then closes the window (nothing is
// done) or continues. `then` handles the answer, as for the first try. False: `r` was not such a warning.
let continueAnyway = (a: { warning: string }): Promise<any> => window.obai.continueAnyway(a); // a stand-in in the smoke check
function askAnyway(r: any, then: (answer: any) => Promise<void> | void): boolean {
  const kind = isErr(r) && r.details && typeof r.details.warning === "string" ? String(r.details.warning) : "";
  if (!kind) return false;
  setError(null);
  let sending = false;
  const dlg = openDialog("anyway.title", el("div", { class: "form" }, el("p", { class: "warn", id: "anyway-text" }, String(r.message ?? "")),
    has("anyway." + kind) ? el("p", {}, t("anyway." + kind)) : "", el("p", { class: "muted" }, t("anyway.note"))),
  [btn("btn.continue_anyway", () => { void (async () => {
    if (sending) return; // a double click
    sending = true;
    const again = await continueAnyway({ warning: kind });
    dlg.close();
    await then(again);
  })(); }, { id: "btn-do-anyway" })], "dlg-anyway");
  document.getElementById("dlg-anyway-close")?.focus(); // Close first: Enter does nothing
  return true;
}
// Close a notice or an error. A conflict and a warning about work in progress stay for as long as they are true.
function closeMessage(kind: "notice" | "error"): void {
  if (kind === "error") lastError = null;
  showMessage(kind, "");
  document.getElementById("screen-title")?.focus({ preventScroll: true }); // the button is gone
}

// engine call through the narrow bridge; shows an error and returns null on failure
async function call(method: string, path: string, body?: unknown): Promise<any | null> {
  const r = await window.obai.api(method, path, body);
  if (isErr(r)) {
    setError(r);
    return null;
  }
  return r;
}

// ---- layout helpers
function card(titleKey: string, ...kids: (Node | string | null | false)[]): HTMLElement {
  return el("section", { class: "card" }, el("h2", {}, t(titleKey)), ...kids);
}
// A table wider than its card scrolls inside it (BACKLOG 68). Only then can it be reached with Tab, to scroll it with
// the arrow keys.
function tableFocus(wrap: Element): void {
  if (wrap.scrollWidth > wrap.clientWidth) {
    for (const [k, v] of [["tabindex", "0"], ["role", "group"], ["aria-label", t("table.scroll")]]) wrap.setAttribute(k, v);
  } else for (const k of ["tabindex", "role", "aria-label"]) wrap.removeAttribute(k);
}
const tableSizes = new ResizeObserver((entries) => {
  for (const e of entries) { const w = e.target.closest(".tablewrap"); if (w) tableFocus(w); }
});
function table(headKeys: string[], rows: (Node | string)[][], cls = ""): HTMLElement {
  const wrap = el("div", { class: "tablewrap" }, el("table", { class: cls },
    el("thead", {}, el("tr", {}, ...headKeys.map((k) => el("th", { scope: "col" }, k ? (has(k) ? t(k) : k) : el("span", { class: "sr-only" }, t("table.actions")))))),
    el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c) => el("td", {}, c)))))));
  tableSizes.observe(wrap);
  tableSizes.observe(wrap.firstElementChild!);
  return wrap;
}
function btn(labelKey: string, onclick: () => void, opts: { primary?: boolean; disabled?: boolean; id?: string; ghost?: boolean; suffix?: string } = {}): HTMLButtonElement {
  return el("button", {
    type: "button", id: opts.id, class: opts.primary ? "primary" : opts.ghost ? "ghost" : "", disabled: opts.disabled, onclick,
  }, t(labelKey) + (opts.suffix ?? ""));
}
const mono = (s: unknown): HTMLElement => el("span", { class: "digest" }, String(s ?? ""));
const pill = (cls: string, text: string): HTMLElement => el("span", { class: "pill " + cls }, text);

// ---- form fields. Editors keep their working copy in plain objects; fields write straight into them.
function textField(labelKey: string, obj: any, key: string, opts: { type?: string; width?: string } = {}): HTMLElement {
  const input = el("input", { type: opts.type ?? "text", value: obj[key] ?? "", "aria-label": t(labelKey), oninput: () => {
    obj[key] = opts.type === "number" ? Number(input.value) : input.value;
  } });
  return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), input);
}
// comma-separated list <-> array
function listField(labelKey: string, obj: any, key: string): HTMLElement {
  const input = el("input", { type: "text", value: (obj[key] ?? []).join(", "), "aria-label": t(labelKey), oninput: () => {
    obj[key] = input.value.split(",").map((x) => x.trim()).filter(Boolean);
  } });
  return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), input);
}
// Side-by-side EN | FR editing, independent of the UI language.
function biField(labelKey: string, parent: any, key: string, multiline = false, rows = 2): HTMLElement {
  if (!parent[key] || typeof parent[key] !== "object") parent[key] = { en: String(parent[key] ?? ""), fr: "" };
  const obj = parent[key];
  const mk = (lang: "en" | "fr"): HTMLElement => {
    const common = { lang, "aria-label": `${t(labelKey)} (${lang.toUpperCase()})` };
    if (multiline) {
      const ta = el("textarea", { ...common, rows, oninput: () => { obj[lang] = ta.value; } });
      ta.value = obj[lang] ?? "";
      return ta;
    }
    const inp = el("input", { ...common, type: "text", value: obj[lang] ?? "", oninput: () => { obj[lang] = inp.value; } });
    return inp;
  };
  return el("div", { class: "bi" }, el("div", { class: "flabel" }, t(labelKey)),
    el("div", { class: "bicols" },
      el("div", {}, el("span", { class: "lang" }, "EN"), mk("en")),
      el("div", {}, el("span", { class: "lang" }, "FR"), mk("fr"))));
}
function jsonArea(labelKey: string, holder: { text: string }, rows = 8): HTMLElement {
  const ta = el("textarea", { class: "mono", rows, spellcheck: "false", "aria-label": t(labelKey), oninput: () => { holder.text = ta.value; } });
  ta.value = holder.text;
  return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), ta);
}
function parseJson(labelKey: string, holder: { text: string }, kind: "array" | "object"): any | null {
  try {
    const v = JSON.parse(holder.text);
    const okType = kind === "array" ? Array.isArray(v) : v !== null && typeof v === "object" && !Array.isArray(v);
    if (!okType) throw new Error(t(kind === "array" ? "json.need_array" : "json.need_object"));
    return v;
  } catch (e) {
    setError({ error: "invalid_json", message: `${t(labelKey)}: ${(e as Error).message}` });
    return null;
  }
}
const pretty = (v: unknown): string => JSON.stringify(v ?? null, null, 2);

function findingsList(findings: any[]): HTMLElement {
  if (!findings || !findings.length) return el("p", { class: "muted" }, t("findings.none"));
  return el("ul", { class: "findings" }, ...findings.map((f) => el("li", {},
    el("b", {}, String(f.item ?? f.id ?? "")), " — ", findingText(f),
    f.severity ? el("span", { class: "muted" }, ` [${f.severity}]`) : null,
    f.action ? el("div", { class: "muted" }, `${t("findings.action")}: ${f.action}`) : null)));
}

// ---- data shared by several screens
async function loadShared(): Promise<void> {
  const h = await call("GET", "/api/health");
  if (!h) return;
  engineVersion = String(h.version ?? "");
  ownerInfo = await window.obai.ownerKeyInfo();
  if (isErr(ownerInfo)) { setError(ownerInfo); ownerInfo = null; }
  projPath = String(h.project ?? "");
  if (!h.project) { proj = null; designs = []; review = null; return; }
  const [s, d, r] = await Promise.all([
    window.obai.api("GET", "/api/status"),
    window.obai.api("GET", "/api/design"),
    window.obai.api("GET", "/api/review/terms/core"),
  ]);
  for (const x of [s, d, r]) if (isErr(x)) { setError(x); return; }
  proj = s; designs = d; review = r;
}
const canApprove = (): boolean => !!(ownerInfo && ownerInfo.match);
const approveHint = (): HTMLElement | null => canApprove() ? null : el("p", { class: "muted", id: "approve-hint" }, t("owner.hint"));
const needProject = (): HTMLElement | null => proj ? null : el("p", { class: "muted" }, t("origin.none"));

function renderChrome(): void {
  document.documentElement.lang = LANG;
  $("app-title").textContent = t("app.title");
  $("app-version").textContent = `${t("app.version")} ${shellVersion}`;
  $("lang-toggle").textContent = t("lang.switch");
  $("btn-open").textContent = t("btn.open_example");
  $("btn-refresh").textContent = t("btn.refresh");
  $("nav").setAttribute("aria-label", t("nav.label"));
  const nav = $("nav");
  nav.replaceChildren(...SCREENS.map((s) => el("button", {
    type: "button", id: "nav-" + s, class: "navbtn" + (s === currentScreen ? " current" : ""),
    "aria-current": s === currentScreen ? "page" : null, onclick: () => { void whenIdle("screen", () => { void showScreen(s); }); },
  }, t("nav." + s))));
  for (const kind of ["notice", "error"] as const) {
    const b = $(`${kind}-close`) as HTMLButtonElement;
    b.textContent = t("btn.close"); b.setAttribute("aria-label", t("msg.close_" + kind)); b.onclick = () => closeMessage(kind);
  }
  renderActivity(); // in the language now shown
  const origin = $("origin-banner");
  // the open project is named on every screen, so a signature is never given in the wrong one
  origin.replaceChildren(...(proj ? [el("div", { id: "open-project" }, el("b", {}, t("project.title")), `${proj.project} · ${projPath}`)] : []),
    el("b", {}, t("origin.label")), proj ? String(proj.data_origin ?? "?") : t("origin.none"));
  const fx = $("fixture-badge");
  fx.hidden = !(proj && proj.fixture === true);
  fx.textContent = "⚠ " + t("fixture.warning");
}

// The header button and the Settings list: change the language and remember it. Nothing else saves it.
function chooseLang(lang: "en" | "fr"): void {
  LANG = lang;
  void window.obai.saveLang(lang);
  void renderScreen();
}

// Render the current screen from state (no refetch).
async function renderScreen(): Promise<void> {
  renderChrome();
  const main = $("screen");
  main.replaceChildren(el("h1", { class: "screen-title", tabindex: "-1", id: "screen-title" }, t("nav." + currentScreen)));
  await screenRenderers[currentScreen]();
  document.querySelectorAll(".tablewrap").forEach(tableFocus); // now, not only at the observer's next answer
}
// Switch screen: reload shared data, then render.
async function showScreen(name: ScreenName, keepNotice = false): Promise<void> {
  currentScreen = name;
  if (!keepNotice) { setError(null); setNotice(null); }
  await loadShared();
  if (screenLoaders[name]) await screenLoaders[name]();
  await renderScreen();
}

// roving focus with arrow keys in the navigation
function wireNav(): void {
  $("nav").addEventListener("keydown", (ev) => {
    const k = (ev as KeyboardEvent).key;
    if (k !== "ArrowDown" && k !== "ArrowUp") return;
    const btns = Array.from($("nav").querySelectorAll("button")) as HTMLButtonElement[];
    const i = btns.indexOf(document.activeElement as HTMLButtonElement);
    if (i < 0) return;
    ev.preventDefault();
    btns[(i + (k === "ArrowDown" ? 1 : btns.length - 1)) % btns.length].focus();
  });
}

function selectField(labelKey: string, obj: any, key: string, options: string[], optPrefix = ""): HTMLElement {
  const sel = el("select", { "aria-label": t(labelKey), onchange: () => { obj[key] = sel.value; } },
    ...options.map((o) => el("option", { value: o, selected: obj[key] === o }, optPrefix ? tv(optPrefix, o) : o)));
  return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), sel);
}

// ---- modal dialogs (native <dialog>: focus is trapped and Escape closes)
function openDialog(titleKey: string, body: HTMLElement, actions: HTMLElement[], id = "dlg"): HTMLDialogElement {
  document.querySelectorAll("dialog.app-dialog").forEach((d) => d.remove());
  const dlg = el("dialog", { class: "app-dialog", id, "aria-label": t(titleKey) },
    el("h2", {}, t(titleKey)), body,
    el("p", { class: "bad dialog-message", role: "alert", hidden: "" }),
    el("div", { class: "actions" }, ...actions, el("button", { type: "button", class: "ghost", id: id + "-close", onclick: () => dlg.close() }, t("btn.close"))));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  return dlg;
}
// An open window covers the page: show the error in it too, next to its buttons (a refusal, a cancelled Touch ID).
function dialogMessage(text: string): void {
  const p = document.querySelector("dialog.app-dialog[open] > .dialog-message") as HTMLElement | null;
  if (!p) return;
  p.hidden = !text;
  p.textContent = text;
  if (text) { // the error pushes the buttons down: show them, then the error above them
    p.parentElement!.querySelector(":scope > .actions")!.scrollIntoView({ block: "nearest" });
    p.scrollIntoView({ block: "nearest" });
  }
}
// A long form that signs nothing: only its fields scroll (styles.css), so its buttons and `problem` stay in view.
function fitDialog(dlg: HTMLDialogElement, problem: HTMLElement): void {
  dlg.classList.add("fit");
  dlg.querySelector(":scope > .actions")!.before(problem);
  // the browser may leave a large field partly hidden when it gets the focus
  dlg.querySelector(":scope > .form")!.addEventListener("focusin", (e) => (e.target as HTMLElement).scrollIntoView({ block: "nearest" }));
}
const dialogOpen = (): boolean => !!document.querySelector("dialog.app-dialog[open]");

// the reviewer name typed by the user is a per-user setting (never a credential, never signed)
let reviewerMem: string | null = null; // smoke only: keeps the name out of the real per-user setting
function reviewerName(): string {
  if (reviewerMem !== null) return reviewerMem;
  try { return localStorage.getItem("obai.reviewer") ?? ""; } catch { return ""; }
}
function setReviewerName(v: string): void {
  if (reviewerMem !== null) { reviewerMem = v; return; }
  try { localStorage.setItem("obai.reviewer", v); } catch { /* storage may be unavailable */ }
}
function reviewerField(): { node: HTMLElement; get: () => string } {
  const inp = el("input", { type: "text", id: "reviewer-name", maxlength: "80", value: reviewerName(), "aria-label": t("review.reviewer"), oninput: () => setReviewerName(inp.value.trim()) });
  return { node: el("label", { class: "field" }, el("span", { class: "flabel" }, `${t("review.reviewer")} (${t("review.unverified")})`), inp), get: () => inp.value.trim() };
}
