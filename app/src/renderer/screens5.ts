// Increment C: Sources (register, report), Providers (Settings), Runs.
// Paths and run starts never come from the renderer: main opens the file dialogs and builds the bodies.

const RIGHTS = ["reusable", "quote-limited", "identifiers-only", "private", "unknown"];
const AUTHORITIES = ["primary", "secondary", "tertiary", "internal"];
const SECRET_NAME: Record<string, string> = { claude: "anthropic", openai: "openai", google: "google", omlx: "omlx" };

// ------------------------------------------------------------------ Sources
let srcData: any = null;
let importsData: any = null;
let inventory: any = null;
let regLast: any = null;
const regForm: any = { rights: "unknown", confidential: false, authority: "primary", url: "", lead: false };

screenLoaders.sources = async () => {
  inventory = null;
  if (!proj) { srcData = null; importsData = null; return; }
  srcData = await call("GET", "/api/sources");
  importsData = await call("GET", "/api/imports");
};
async function showInventory(id: string): Promise<void> {
  const r = await call("GET", `/api/imports/${encodeURIComponent(id)}/inventory`);
  if (!r) return;
  inventory = r;
  await renderScreen();
}
async function doRegister(kind: "file" | "folder" | "url"): Promise<void> {
  setError(null); setNotice(null);
  const opts = { kind, rights: regForm.rights, confidential: !!regForm.confidential, authority: regForm.authority, url: regForm.url, lead: !!regForm.lead };
  const done = async (r: any): Promise<void> => {
    if (isErr(r)) { setError(r); return; }
    if (r.cancelled) return;
    regLast = r;
    await showScreen("sources", true);
  };
  const r = await window.obai.registerSource(opts);
  if (!askAnyway(r, done)) await done(r);
}
async function doConfirmMove(src: string): Promise<void> {
  setError(null);
  const r = await window.obai.confirmSourceMove({ source: src });
  if (isErr(r)) { setError(r); return; }
  regLast = r;
  setNotice(`${t("sources.moved_confirmed")} ${src}`);
  await showScreen("sources", true);
}

// Correct the authority recorded for a source (BACKLOG 92). Nothing is signed. The old value stays in the source's note.
function openAuthority(r: any): void {
  setError(null);
  const revision = proj?.revision; // what is shown: a change made elsewhere since then is refused
  const known = AUTHORITIES.includes(r.authority);
  const st = { value: known ? String(r.authority) : "" }; // another value is never replaced by the first choice
  const sel = el("select", { id: "authority-value", "aria-label": t("fixauth.value"), onchange: () => { st.value = sel.value; } },
    ...(known ? [] : [el("option", { value: "" }, t("fixauth.choose"))]),
    ...AUTHORITIES.map((x) => el("option", { value: x, selected: x === st.value }, tv("authority.", x))));
  const problem = el("p", { class: "bad", role: "alert", id: "authority-error" });
  const body = el("div", { class: "form" }, el("p", {}, el("b", {}, `${r.source_id} ${r.title}`)),
    el("p", { id: "authority-now" }, `${t("fixauth.now")} ${tv("authority.", r.authority) || "—"} (r${r.revision})`),
    el("p", { class: "muted" }, t("fixauth.note")),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("fixauth.value")), sel), problem);
  let sending = false;
  const dlg = openDialog("fixauth.title", body, [btn("fixauth.save", () => { void (async () => {
    if (sending) return; // a double click
    setError(null); problem.textContent = "";
    if (!st.value) { problem.textContent = t("fixauth.missing"); return; }
    sending = true;
    const res = await sendForm(`/api/sources/${r.source_id}/authority`, { authority: st.value, request_id: uid(), expected_revision: revision });
    if (isErr(res)) {
      sending = false;
      if (res.error === "stale_revision") showRefusal(dlg, problem, res, t("fixauth.stale")); else showRefusal(dlg, problem, res);
      return;
    }
    setNotice(res.status === "unchanged" ? t("fixauth.unchanged") : `${t("fixauth.done")} ${res.source} (${tv("authority.", res.authority)})`);
    await showScreen("sources", true); // before closing: a window opened on the old data would be refused
    dlg.close();
    document.getElementById("authority-" + r.source_id)?.focus(); // the list is drawn again: stay on this source
  })(); }, { primary: true, id: "btn-do-authority" })], "dlg-authority");
  sel.focus();
}
function authorityCell(r: any): HTMLElement {
  const value = tv("authority.", r.authority) || "—";
  return el("button", { type: "button", class: "linklike", id: "authority-" + r.source_id, "aria-label": `${value}. ${t("fixauth.open")} ${r.source_id}`,
    onclick: () => openAuthority(r) }, value);
}

function guideFor(group: string, item: any): { c: string; a: string } | null {
  const k = (c: string, a: string) => ({ c: t(c), a: t(a) });
  if (group === "needs_attention") {
    const st = String(item.status);
    if (has("src.c." + st)) return k("src.c." + st, "src.a." + st);
    return k("src.c.attention", "src.a.attention");
  }
  if (group === "stale_evidence") return k("src.c.stale", "src.a.stale");
  if (has("src.c." + group)) return k("src.c." + group, "src.a." + group);
  return null;
}

function itemLine(group: string, it: any): HTMLElement {
  if (group === "stale_evidence") return el("li", {}, `${it.proposal}: ${it.source} r${it.cited_revision} → r${it.latest_revision}`);
  const bits = [it.source, `r${it.revision}`, it.title, it.format, it.status];
  if (it.duplicate_of) bits.push(`= ${it.duplicate_of}`);
  if (it.note) bits.push(it.note);
  return el("li", {}, bits.filter((x) => x !== undefined && x !== "").join(" · "));
}

const srcDetail = (r: any): string => r.status === "possible-move" ? `${t("sources.move_detail")}${r.previous_name ? ` (${r.previous_name})` : ""}` : String(r.detail);

function regResultCard(): HTMLElement | null {
  const r = regLast;
  if (!r) return null;
  const c = card("sources.result");
  if (r.files) {
    c.append(el("p", {}, `${t("sources.folder")}: ${r.root}`),
      el("p", {}, Object.entries(r.summary ?? {}).map(([k, v]) => `${tv("src.st.", k)}: ${v}`).join(" · ")),
      table(["sources.file", "src.status"], r.files.map((f: any) => [f.file, `${tv("src.st.", f.status)}${f.detail ? " — " + srcDetail(f) : ""}`])));
    const moves = r.files.filter((f: any) => f.status === "possible-move");
    if (moves.length) c.append(el("p", { class: "warn" }, t("sources.folder_moves")));
    return c;
  }
  c.append(el("p", {}, `${r.source ?? ""} · `, pill(r.status === "possible-move" ? "in_review" : "approved", tv("src.st.", r.status)),
    r.normalization ? el("span", { class: "muted" }, ` · ${r.normalization}`) : null));
  if (r.detail) c.append(el("p", { class: r.status === "possible-move" ? "warn" : "muted" }, srcDetail(r)));
  if (r.status === "possible-move") {
    c.append(btn("btn.confirm_move", () => { void doConfirmMove(r.source); }, { id: "btn-confirm-move", primary: true, suffix: " " + r.source }));
  }
  if (r.affected_proposals && r.affected_proposals.length) c.append(el("p", { class: "warn" }, `${t("sources.affected")}: ${r.affected_proposals.join(", ")}`));
  return c;
}

screenRenderers.sources = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  // register
  const rightsSel = el("select", { id: "reg-rights", "aria-label": t("sources.rights"), onchange: () => { regForm.rights = rightsSel.value; } },
    ...RIGHTS.map((x) => el("option", { value: x, selected: regForm.rights === x }, tv("rights.", x))));
  const authSel = el("select", { id: "reg-authority", "aria-label": t("sources.authority"), onchange: () => { regForm.authority = authSel.value; } },
    ...AUTHORITIES.map((x) => el("option", { value: x, selected: regForm.authority === x }, tv("authority.", x))));
  const urlIn = el("input", { type: "text", id: "reg-url", value: regForm.url, placeholder: "https://", "aria-label": t("sources.url"), oninput: () => { regForm.url = urlIn.value; } });
  const rc = card("sources.add",
    el("p", { class: "muted" }, t("sources.rights_note")),
    el("div", { class: "row" },
      el("label", { class: "field" }, el("span", { class: "flabel" }, t("sources.rights")), rightsSel),
      el("label", { class: "field" }, el("span", { class: "flabel" }, t("sources.authority")), authSel),
      el("label", { class: "field check" }, el("input", { type: "checkbox", id: "reg-conf", checked: !!regForm.confidential, onchange: (ev: Event) => { regForm.confidential = (ev.target as HTMLInputElement).checked; } }), t("sources.confidential"))),
    el("div", { class: "actions" }, btn("btn.add_file", () => { void doRegister("file"); }, { id: "btn-add-file", primary: true }), btn("btn.add_folder", () => { void doRegister("folder"); }, { id: "btn-add-folder" })),
    el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("sources.url")), urlIn),
      el("label", { class: "field check" }, el("input", { type: "checkbox", id: "reg-lead", checked: !!regForm.lead, onchange: (ev: Event) => { regForm.lead = (ev.target as HTMLInputElement).checked; } }), t("sources.lead_only")),
      btn("btn.add_url", () => { void doRegister("url"); }, { id: "btn-add-url" })));
  main.append(rc);
  const res = regResultCard();
  if (res) main.append(res);
  // table
  const rows: any[] = srcData?.sources ?? [];
  const sc = card("sources.title", el("p", { class: "muted" }, `${t("sources.registered")}: ${rows.length}`));
  const focusNote = srcFocus ? el("p", { class: "focusnote", id: "src-focus-note" }, `${t("sources.focus")}: ${srcFocus.source} · ${t("sources.locator")}: ${JSON.stringify(srcFocus.locator ?? {})}`) : null;
  if (focusNote) sc.append(focusNote);
  if (rows.length) sc.append(el("p", { class: "muted" }, t("fixauth.hint")));
  sc.append(rows.length ? table(["sources.id", "orsd.revision", "sources.name", "sources.authority", "sources.type", "sources.format", "src.status", "sources.rights", "sources.confidential",
    "perm.retain", "perm.quote", "perm.transmit", "perm.redistribute", "sources.duplicate", "sources.note", "sources.language"],
    rows.map((r) => [r.source_id, String(r.revision), r.title, authorityCell(r), r.type, r.format, tv("src.st.", r.status), r.rights, r.confidential, r.perm_retain, r.perm_quote, r.perm_transmit, r.perm_redistribute, r.duplicate_of || "—", r.note || "", r.language || ""]), "wide")
    : el("p", { class: "muted" }, t("sources.none")));
  if (srcFocus) {
    const want = srcFocus.source;
    sc.querySelectorAll("tbody tr").forEach((tr) => { if ((tr.firstElementChild?.textContent ?? "") === want) { tr.classList.add("focusrow"); tr.setAttribute("id", "src-focus-row"); } });
    srcFocus = null;
  }
  main.append(sc);
  const fr = document.getElementById("src-focus-row"); if (fr) window.setTimeout(() => fr.scrollIntoView({ block: "center" }), 0);
  // report groups
  const rep = srcData?.report ?? {};
  const gc = card("sources.report");
  for (const g of ["available", "changed_or_missing", "leads", "inaccessible", "revised", "duplicates", "moved", "needs_attention", "stale_evidence"]) {
    const items: any[] = rep[g] ?? [];
    const bad = items.length > 0 && g !== "available";
    const guide0 = guideFor(g, items[0] ?? {});
    gc.append(el("div", { class: "group" + (bad ? " attention" : "") },
      el("h3", {}, `${t("rep." + g)} (${items.length})`),
      items.length ? el("ul", { class: "findings" }, ...items.map((it) => {
        const li = itemLine(g, it);
        const gd = guideFor(g, it);
        if (gd && g !== "available") li.append(el("div", { class: "muted" }, `${t("findings.consequence")}: ${gd.c} — ${t("findings.action")}: ${gd.a}`));
        return li;
      })) : el("p", { class: "muted" }, t("findings.none")),
      items.length && guide0 && g === "available" ? el("p", { class: "muted" }, guide0.c) : null));
  }
  main.append(gc);
  // imports and baselines (increment B)
  const lock: any[] = importsData?.lock ?? [];
  const ic = card("imports.title", el("div", { class: "actions" }, btn("import.open", () => { void openImport(); }, { id: "btn-import" })));
  ic.id = "imports-card";
  if (!lock.length) ic.append(el("p", { class: "muted" }, t("imports.none")));
  else ic.append(table(["imports.id", "imports.version", "imports.role", "imports.sha", "imports.licence", ""], lock.map((e) => [
    e.id, String(e.version), String(e.role), mono(short(e.sha256, 12)), String(e.license ?? e.licence ?? "—"),
    btn("btn.inventory", () => { void showInventory(e.id); }, { ghost: true, id: "btn-inv-" + e.id }),
  ])));
  const warned: string[] = importsData?.warnings ?? [];
  if (warned.length) ic.append(el("h3", {}, t("imports.warnings")), el("ul", { class: "findings", id: "imports-warnings" }, ...warned.map((w) => el("li", { class: "warn" }, w))));
  const probs: any[] = importsData?.problems ?? [];
  ic.append(el("h3", {}, t("imports.problems")));
  ic.append(probs.length ? el("ul", { class: "findings" }, ...probs.map((p) => el("li", { class: "bad" }, typeof p === "string" ? p : JSON.stringify(p)))) : el("p", { class: "muted" }, t("findings.none")));
  main.append(ic);
  if (inventory) {
    const v = inventory;
    const c = card("inventory.title", el("p", {}, `${v.id} ${v.version} · ${v.role} · `, el("span", { class: "muted" }, String(v.ownership ?? ""))),
      table(["inventory.kind", "inventory.count"], Object.entries(v.counts ?? {}).map(([k, n]) => [k, String(n)])));
    c.append(el("h3", {}, t("inventory.unsupported")));
    c.append((v.unsupported_constructs ?? []).length ? el("ul", { class: "findings" }, ...v.unsupported_constructs.map((u: string) => el("li", { class: "warn" }, u))) : el("p", { class: "muted" }, t("findings.none")));
    c.append(el("h3", {}, t("inventory.downstream")));
    c.append((v.downstream_queries ?? []).length ? el("ul", {}, ...v.downstream_queries.map((q: string) => el("li", { class: "mono" }, q))) : el("p", { class: "muted" }, t("findings.none")));
    main.append(c);
  }
};

// ------------------------------------------------------------------ Providers
let provData: any = null;
let probeResults: Record<string, any> = {};
const provEdit: Record<string, { model: string; base_url: string }> = {};
const defForm: { mode: string; pinned: string } = { mode: "last_used", pinned: "" };

async function loadProviders(): Promise<void> {
  provData = await call("GET", "/api/providers");
  if (provData) {
    for (const p of provData.providers) if (!provEdit[p.id]) provEdit[p.id] = { model: p.model ?? "", base_url: p.base_url ?? "" };
    defForm.mode = provData.default_mode ?? "last_used";
    defForm.pinned = provData.pinned ?? (provData.providers[0]?.id ?? "");
  }
}
screenLoaders.settings = loadProviders;

async function saveProvider(id: string): Promise<void> {
  setError(null);
  const e = provEdit[id];
  const r = await call("POST", `/api/providers/${id}/configure`, { model: e.model || null, base_url: e.base_url || null });
  if (!r) return;
  setNotice(`${t("prov.saved")} ${id}`);
  delete provEdit[id];
  await showScreen("settings", true);
}
async function probeProvider(id: string): Promise<void> {
  setError(null);
  probeResults[id] = { pending: true };
  await renderScreen();
  const r = await window.obai.api("GET", `/api/providers/${id}/probe`);
  probeResults[id] = isErr(r) ? { error: r.message } : r;
  await renderScreen();
}
async function saveDefault(): Promise<void> {
  setError(null);
  const r = await call("POST", "/api/providers/default", { mode: defForm.mode, pinned: defForm.mode === "pinned" ? defForm.pinned : null });
  if (!r) return;
  setNotice(t("prov.default_saved"));
  await showScreen("settings", true);
}

function providersCard(): HTMLElement {
  const c = card("prov.title", el("p", { class: "muted" }, t("prov.note")));
  if (!provData) return c;
  // default
  const modeLast = el("input", { type: "radio", name: "defmode", id: "def-last", checked: defForm.mode === "last_used", onchange: () => { defForm.mode = "last_used"; } });
  const modePin = el("input", { type: "radio", name: "defmode", id: "def-pin", checked: defForm.mode === "pinned", onchange: () => { defForm.mode = "pinned"; } });
  const pinSel = el("select", { id: "def-pinned", "aria-label": t("prov.pinned"), onchange: () => { defForm.pinned = pinSel.value; defForm.mode = "pinned"; modePin.checked = true; } },
    ...provData.providers.map((p: any) => el("option", { value: p.id, selected: defForm.pinned === p.id }, p.label)));
  c.append(el("fieldset", {}, el("legend", {}, t("prov.default")),
    el("label", { class: "field check" }, modeLast, `${t("prov.last_used")}: ${provData.last_used ?? t("owner.none")}`),
    el("label", { class: "field check" }, modePin, `${t("prov.pinned")}: `, pinSel),
    el("p", { class: "muted" }, `${t("prov.effective")}: ${provData.default ?? t("owner.none")}`),
    btn("btn.save", () => { void saveDefault(); }, { id: "btn-save-default" })));
  for (const p of provData.providers) {
    const e = provEdit[p.id] ?? (provEdit[p.id] = { model: p.model ?? "", base_url: p.base_url ?? "" });
    const model = el("input", { type: "text", value: e.model, "aria-label": `${p.label} ${t("prov.model")}`, oninput: () => { e.model = model.value; } });
    const base = el("input", { type: "text", value: e.base_url, "aria-label": `${p.label} ${t("prov.base_url")}`, oninput: () => { e.base_url = base.value; } });
    const secret = SECRET_NAME[p.id];
    const pr = probeResults[p.id];
    c.append(el("div", { class: "subcard", id: "prov-" + p.id },
      el("h3", {}, p.label, " ", el("span", { class: "kindbadge " + p.kind }, p.kind === "cloud" ? t("prov.cloud") : t("prov.local"))),
      el("div", { class: "row" },
        el("label", { class: "field" }, el("span", { class: "flabel" }, t("prov.model")), model),
        el("label", { class: "field" }, el("span", { class: "flabel" }, t("prov.base_url")), base)),
      p.needs_key ? (p.key_present
        ? el("p", { class: "ok" }, t("prov.key_present"))
        : el("p", { class: "warn" }, `${t("prov.key_missing")} `, el("code", {}, `${provData.command} secrets set ${secret ?? p.id}`))) : el("p", { class: "muted" }, t("prov.no_key")),
      el("div", { class: "actions" }, btn("btn.save", () => { void saveProvider(p.id); }, { id: "btn-save-" + p.id }), btn("btn.probe", () => { void probeProvider(p.id); }, { ghost: true, id: "btn-probe-" + p.id })),
      pr ? probeView(pr) : null));
  }
  return c;
}
function probeView(r: any): HTMLElement {
  if (r.pending) return el("p", { class: "muted" }, t("msg.loading"));
  if (r.error && r.reachable === undefined) return el("p", { class: "bad" }, `${t("prov.probe_error")}: ${r.error}`);
  const models: string[] = r.models ?? [];
  return el("div", { class: "probe" },
    el("p", {}, `${t("prov.reachable")}: `, el("b", {}, r.reachable === true ? t("prov.yes") : r.reachable === false ? t("prov.no") : t("prov.unknown")),
      ` · ${t("prov.auth")}: `, el("b", {}, r.auth === true ? t("prov.yes") : r.auth === false ? t("prov.no") : t("prov.unknown")),
      r.model_available !== undefined ? ` · ${t("prov.model_available")}: ${r.model_available ? t("prov.yes") : t("prov.no")}` : ""),
    r.error ? el("p", { class: "bad" }, String(r.error)) : null,
    models.length ? el("details", {}, el("summary", {}, `${t("prov.models")} (${models.length})`), el("p", { class: "mono" }, models.join(", "))) : null);
}
const settingsBase = screenRenderers.settings;
screenRenderers.settings = async () => {
  await settingsBase();
  $("screen").append(providersCard());
};

// ------------------------------------------------------------------ Runs
const runForm: any = { provider: "", model: "", budget: "", priceIn: "", priceOut: "" };
let runPlan: any = null;
let runJobState: any = null;
let runResult: any = null;
let runsList: any[] = [];
let compareList: any[] = [];
let promptList: any[] = [];

screenLoaders.runs = async () => {
  if (!proj) return;
  await loadProviders();
  if (!runForm.provider) {
    runForm.provider = provData?.default ?? "recorded";
    const p = provData?.providers.find((x: any) => x.id === runForm.provider);
    runForm.model = p?.model ?? "";
  }
  runsList = (await call("GET", "/api/runs")) ?? [];
  compareList = (await call("GET", "/api/reports/compare")) ?? [];
  promptList = (await call("GET", "/api/prompts")) ?? [];
};

const isCloud = (id: string): boolean => provData?.providers.find((x: any) => x.id === id)?.kind === "cloud";
function runBody(): any | null {
  const body: any = { provider: runForm.provider };
  if (runForm.provider !== "recorded" && runForm.model) body.model = runForm.model;
  if (runForm.budget !== "") {
    const b = Number(runForm.budget);
    if (!(b > 0)) { setError({ error: "invalid_budget", message: t("runs.budget_bad") }); return null; }
    body.budget_usd = b;
  }
  if (isCloud(runForm.provider) && body.budget_usd === undefined) { setError({ error: "invalid_budget", message: t("runs.budget_required") }); return null; }
  if (runForm.priceIn !== "" || runForm.priceOut !== "") {
    const pi = Number(runForm.priceIn), po = Number(runForm.priceOut);
    if (!(pi >= 0) || !(po >= 0) || runForm.priceIn === "" || runForm.priceOut === "") { setError({ error: "invalid_price", message: t("runs.price_bad") }); return null; }
    body.price = { input: pi, output: po };
  }
  return body;
}

async function doPlan(): Promise<void> {
  setError(null); setNotice(null);
  const body = runBody();
  if (!body) return;
  const r = await call("POST", "/api/runs/plan", body);
  if (!r) { runPlan = null; await renderScreen(); return; }
  runPlan = r; runResult = null;
  await renderScreen();
}

async function pollRunJob(job: string): Promise<void> {
  runJobState = { id: job, state: "running", progress: { done: 0, total: null } };
  runResult = null;
  await renderScreen();
  for (;;) {
    await new Promise((r) => setTimeout(r, 300));
    const j = await call("GET", "/api/jobs/" + job);
    if (!j) { runJobState = null; await renderScreen(); return; }
    runJobState = j;
    if (j.state !== "running") break;
    await renderScreen();
  }
  runResult = runJobState.state === "done" ? runJobState.result : { error_job: runJobState.error };
  if (runJobState.state === "failed" && runJobState.error) setError(runJobState.error);
  runJobState = null;
  await showScreen("runs", true);
}

async function doRun(resume?: string): Promise<void> {
  setError(null); setNotice(null);
  const body = runBody();
  if (!body) return;
  if (resume) body.resume = resume;
  const r = await window.obai.startRun(body); // main re-plans; a paid cloud run first needs the owner's signature
  if (isErr(r)) { setError(r); return; }
  runPlan = r.plan ?? runPlan;
  await pollRunJob(r.job);
}
async function doCancel(): Promise<void> {
  setError(null);
  const rid = runJobState?.run;  // the job knows its run; no guessing
  if (!rid) { setNotice(t("runs.nothing_running")); return; }
  await call("POST", `/api/runs/${rid}/cancel`, {});
  setNotice(t("runs.cancel_requested"));
}

function planView(p: any): HTMLElement {
  const prov = p.provider ?? {};
  const withheld: any[] = p.withheld ?? [];
  const c = card("runs.plan");
  c.append(el("p", {}, el("b", {}, `${prov.label ?? prov.provider} · ${prov.model ?? ""}`), " ", el("span", { class: "kindbadge " + (prov.local ? "local" : "cloud") }, prov.local ? t("prov.local") : t("prov.cloud")),
    prov.recorded ? el("span", { class: "muted" }, ` · ${t("runs.recorded_note")}`) : el("span", { class: "muted" }, ` · ${t("runs.endpoint")}: ${prov.endpoint}`)));
  if (prov.custom_endpoint) c.append(el("p", { class: "warn" }, t("runs.non_official")));
  c.append(el("div", { class: "bignums" },
    el("div", {}, el("span", { class: "big" }, String(p.passages?.planned ?? 0)), t("runs.planned")),
    el("div", { class: withheld.length ? "withheld-n" : "" }, el("span", { class: "big" }, String(p.passages?.withheld ?? 0)), t("runs.withheld"))));
  c.append(el("div", { class: "group" + (withheld.length ? " attention" : "") }, el("h3", {}, t("runs.withheld_title")),
    withheld.length ? table(["sources.id", "runs.block", "runs.reason"], withheld.map((w) => [w.source, String(w.block), w.reason])) : el("p", { class: "muted" }, t("runs.none_withheld"))));
  c.append(el("div", { class: "group" }, el("h3", {}, t("runs.data_classes")),
    (p.data_classes_sent ?? []).length ? el("p", {}, ...(p.data_classes_sent as string[]).map((d) => el("span", { class: "chip" }, d))) : el("p", { class: "muted" }, t("findings.none"))));
  c.append(el("p", {}, `${t("runs.estimate")}: `, el("b", {}, `US$ ${p.estimate?.amount_usd ?? 0}`), el("span", { class: "muted" }, ` — ${p.estimate?.basis ?? ""}`)),
    el("p", {}, `${t("runs.budget")}: `, el("b", {}, p.budget_usd === null || p.budget_usd === undefined ? "—" : `US$ ${p.budget_usd}`),
      p.price ? el("span", { class: "muted" }, ` · ${t("runs.price")}: ${p.price.input}/${p.price.output} US$/Mtok (${p.price.source})`) : null),
    el("p", { class: "muted" }, `${t("runs.prompt")}: ${p.prompt?.version} ${short(p.prompt?.sha256, 12)} · ${t("runs.plan_digest")}: ${short(p.plan_digest, 12)}`));
  if (p.price) c.append(el("p", { class: "warn" }, t("runs.cloud_needs_owner")));
  return c;
}

function resultView(r: any): HTMLElement {
  const c = card("runs.result");
  if (r.error_job) { c.append(el("p", { class: "bad" }, `${r.error_job.error} — ${r.error_job.message}`)); return c; }
  const ps = r.passages ?? {};
  c.append(el("p", {}, `${r.run ?? ""} · ${t("pipeline.col.status")}: `, pill(r.status === "merged" ? "approved" : "in_review", tv("runstatus.", r.status))));
  c.append(el("p", {}, `${t("runs.planned")}: ${ps.planned ?? 0} · ${t("runs.done")}: ${ps.done ?? 0} · ${t("runs.failed")}: ${ps.failed ?? 0} · ${t("runs.withheld")}: ${ps.withheld ?? 0}`));
  if (r.usage) c.append(el("p", {}, `${t("runs.usage")}: ${r.usage.input_tokens} in / ${r.usage.output_tokens} out · ${r.usage.calls} ${t("runs.calls")} · ${r.usage.latency_ms} ms`));
  if (r.cost) c.append(el("p", {}, `${t("runs.cost")}: `, el("b", {}, `US$ ${r.cost.actual_usd}`), el("span", { class: "muted" }, ` — ${r.cost.basis}${r.cost.price ? " · " + r.cost.price.source : ""}`)));
  if (r.stop_detail) c.append(el("p", { class: "warn" }, r.stop_detail));
  const s = r.summary ?? r.merged;
  if (r.summary) c.append(el("p", {}, `${t("runs.created")}: ${r.summary.created ?? 0} · ${t("runs.revised")}: ${r.summary.revised ?? 0} · ${t("runs.reused")}: ${r.summary.reused ?? 0} · ${t("runs.unresolved")}: ${r.summary.unresolved ?? 0}`));
  void s;
  const fails: any[] = r.failures ?? [];
  c.append(el("h3", {}, t("runs.failures")), fails.length ? table(["sources.id", "runs.block", "runs.error", "runs.message"], fails.map((f) => [f.source, String(f.block), f.error, f.message])) : el("p", { class: "muted" }, t("findings.none")));
  const find = r.summary?.findings ?? [];
  c.append(el("h3", {}, t("orsd.findings")), findingsList(Array.isArray(find) ? find : []));
  return c;
}

const originLabel = (o: unknown): string => {
  const s = String(o ?? "");
  if (s.startsWith("recorded")) return t("runs.origin.recorded");
  if (s.startsWith("live local")) return t("runs.origin.local");
  if (s.startsWith("live cloud")) return t("runs.origin.cloud") + (s.includes("non-official") ? " (" + t("runs.origin.stub") + ")" : "");
  return s || "—";
};

screenRenderers.runs = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  main.append(el("p", { class: "banner-note" }, t("runs.note")));
  // form
  const provSel = el("select", { id: "run-provider", "aria-label": t("runs.provider"), onchange: () => {
    runForm.provider = provSel.value;
    const p = provData?.providers.find((x: any) => x.id === runForm.provider);
    runForm.model = p?.model ?? ""; runPlan = null; void renderScreen();
  } }, el("option", { value: "recorded", selected: runForm.provider === "recorded" }, t("runs.recorded")),
    ...(provData?.providers ?? []).map((p: any) => el("option", { value: p.id, selected: runForm.provider === p.id }, `${p.label} [${p.kind === "cloud" ? t("prov.cloud") : t("prov.local")}]`)));
  const num = (id: string, key: string, labelKey: string) => {
    const i = el("input", { type: "number", step: "any", min: "0", id, value: runForm[key], "aria-label": t(labelKey), oninput: () => { runForm[key] = i.value; } });
    return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), i);
  };
  const modelIn = el("input", { type: "text", id: "run-model", value: runForm.model, disabled: runForm.provider === "recorded", "aria-label": t("runs.model"), oninput: () => { runForm.model = modelIn.value; } });
  const cloud = isCloud(runForm.provider);
  const fc = card("runs.new", el("div", { class: "row" },
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("runs.provider")), provSel),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("runs.model")), modelIn),
    num("run-budget", "budget", cloud ? "runs.budget_required_label" : "runs.budget_optional")),
    cloud ? el("div", { class: "row" }, num("run-price-in", "priceIn", "runs.price_in"), num("run-price-out", "priceOut", "runs.price_out"), el("p", { class: "muted" }, t("runs.price_note"))) : null,
    el("div", { class: "actions" }, btn("btn.plan", () => { void doPlan(); }, { id: "btn-plan" }),
      btn(cloud ? "btn.run_cloud" : "btn.run", () => { void doRun(); }, { id: "btn-run", primary: true, disabled: !!runJobState }),
      btn("btn.cancel_run", () => { void doCancel(); }, { id: "btn-cancel-run", ghost: true, disabled: !runJobState })));
  main.append(fc);
  if (runPlan) main.append(planView(runPlan));
  if (runJobState) {
    const pr = runJobState.progress ?? {};
    main.append(card("runs.progress", el("p", {}, `${pr.done ?? 0} / ${pr.total ?? "?"}`), el("progress", { max: pr.total ?? 1, value: pr.done ?? 0 })));
  }
  if (runResult) main.append(resultView(runResult));
  // history
  const hc = card("runs.history");
  hc.append(runsList.length ? table(["runs.run", "runs.origin", "runs.provider", "runs.passages", "runs.cost", ""], runsList.map((r) => [
    r.id, r.origin ? originLabel(r.origin) : tv("runstatus.", r.status),
    r.provider ? `${r.provider.provider ?? ""} ${r.provider.model ?? ""}`.trim() : "—",
    r.passages ? `${r.passages.done}/${r.passages.planned} (${t("runs.failed")} ${r.passages.failed}, ${t("runs.withheld")} ${r.passages.withheld})` : (r.failures ? `${t("runs.failed")} ${r.failures.length}` : "—"),
    r.cost ? `US$ ${r.cost.actual_usd}` : r.spent_usd !== undefined ? `US$ ${r.spent_usd}` : "—",
    r.status === "cancelled" || r.status === "budget_stopped" ? btn("btn.resume", () => { void doRun(r.id); }, { ghost: true, id: "btn-resume-" + r.id }) : "",
  ])) : el("p", { class: "muted" }, t("runs.none")));
  if (runsList.some((r) => r.status === "cancelled" || r.status === "budget_stopped")) hc.append(el("p", { class: "muted" }, t("runs.resume_note")));
  main.append(hc);
  // comparison
  const cc = card("runs.compare", el("p", { class: "muted" }, t("runs.compare_note")));
  if (!compareList.length) cc.append(el("p", { class: "muted" }, t("runs.none_compare")));
  for (const rep of compareList) {
    cc.append(el("div", { class: "subcard" },
      table(["runs.run", "runs.provider", "runs.failure_rate", "runs.candidates", "runs.grounded", "runs.latency", "runs.cost"], (rep.results ?? []).map((x: any) => [
        x.run, `${x.provider?.provider ?? ""} ${x.provider?.model ?? ""}`, String(x.failure_rate), String(x.candidates), String(x.grounded_candidates),
        `${x.latency_ms_total} ms`, `US$ ${x.cost?.actual_usd ?? 0} (${x.cost?.basis ?? ""})`])),
      el("p", {}, `${t("runs.agreement")}: ${rep.agreement_jaccard ?? "—"} · ${t("runs.precision")}: ${t("runs.precision_pending")}`)));
  }
  main.append(cc);
  // prompts
  main.append(card("runs.prompts", promptList.length ? table(["runs.prompt_version", "runs.prompt_origin", "runs.sha"], promptList.map((p) => [p.version, p.origin, mono(short(p.sha256, 12))])) : el("p", { class: "muted" }, t("findings.none"))));
};
