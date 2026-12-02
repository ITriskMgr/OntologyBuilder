// Start-up and smoke mode. Runs last.

const sleep = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));
async function waitFor(cond: () => boolean, ms = 3000): Promise<boolean> {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (cond()) return true; await sleep(50); }
  return cond();
}
// A closed window stays in the page until its `close` event: only an open one counts (BACKLOG 88 and 97).
const windowOpen = (id: string): boolean => !!document.querySelector(`dialog#${id}[open]`);
const press = (key: string): void => { document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); };

// Review workflow (increment D): inbox paging and filter, a note, keyboard, graph, tree, workbooks, backup/restore, conflict banner
async function smokeReview(): Promise<Record<string, any>> {
  const o: Record<string, any> = {};
  reviewerMem = "Smoke Reviewer"; // never written to the real per-user setting
  rv.view = "list"; rv.limit = 2; rv.offset = 0; rv.cur = 0; rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" };
  await showScreen("review");
  const p1 = items().map((i) => i.id);
  const total = rv.data?.total ?? 0;
  rv.offset = 2; await showScreen("review", true);
  const p2 = items().map((i) => i.id);
  o.paging = { total, page1: p1.length, page2: p2.length, distinct: p1.length > 0 && p2.every((x) => !p1.includes(x)), counts: rv.data?.counts, ok: total >= 3 && p1.length === 2 && p2.length >= 1 && p1.every((x) => !p2.includes(x)) };
  rv.offset = 0; rv.limit = 50;
  rv.f.status = "rejected"; await loadInbox(); const rejectedN = rv.data?.total;
  rv.f.status = "proposed"; await loadInbox(); const proposedN = rv.data?.total;
  const firstName = items()[0]?.name ?? "";
  rv.f.status = ""; rv.f.q = firstName; await loadInbox(); const qN = rv.data?.total;
  o.filter = { rejected: rejectedN, proposed: proposedN, q_total: qN, ok: rejectedN === 0 && proposedN > 0 && qN >= 1 && qN <= total };
  rv.f.q = ""; rv.cur = 0; await showScreen("review", true);
  // add a note through the detail pane's own function
  const pid = items()[0]?.id;
  await loadDetail(pid);
  const before = rv.notes.length;
  await addNote("comment", "", "smoke note");
  o.note = { proposal: pid, before, after: rv.notes.length, unverified_shown: !!document.querySelector("#notes-panel .muted") && ($("notes-panel").textContent ?? "").includes(t("review.unverified")), ok: rv.notes.length === before + 1 };
  // keyboard: j moves, Enter opens, x selects, ? opens the help dialog
  rv.detailId = null; rv.cur = 0; rv.sel.clear(); await showScreen("review", true);
  press("j"); await waitFor(() => rv.cur === 1);
  const moved = rv.cur;
  press("Enter"); const second = items()[1]?.id;
  const opened = await waitFor(() => rv.detailId === second && !!rv.edit);
  press("x"); await waitFor(() => rv.sel.has(second));
  press("k"); await waitFor(() => rv.cur === 0);
  press("?"); const helpOpen = await waitFor(() => dialogOpen());
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  o.keyboard = { moved_to: moved, opened, selected: rv.sel.has(second), back: rv.cur, help_dialog: helpOpen, ok: moved === 1 && opened && rv.sel.has(second) && rv.cur === 0 && helpOpen };
  rv.sel.clear();
  // a shortcut must not fire while typing in a field
  const q = document.getElementById("f-q") as HTMLInputElement;
  q.focus(); q.dispatchEvent(new KeyboardEvent("keydown", { key: "j", bubbles: true }));
  o.keyboard.not_while_typing = rv.cur === 0; o.keyboard.ok = o.keyboard.ok && rv.cur === 0;
  // graph and tree
  rv.view = "graph"; await showScreen("review", true);
  const gnodes = document.querySelectorAll("#graph-svg g.node").length, gedges = document.querySelectorAll("#graph-svg line.edge").length;
  o.graph = { nodes: gnodes, edges: gedges, ok: gnodes > 0 };
  rv.view = "tree"; await showScreen("review", true);
  const tnodes = document.querySelectorAll("#tree-classes li").length;
  o.tree = { nodes: tnodes, ok: tnodes > 0 };
  rv.view = "pending"; await showScreen("review", true);
  o.pending = { items: rv.pending?.pending?.length ?? -1, ok: (rv.pending?.pending?.length ?? -1) >= 0 && !!document.getElementById("pending-list") };
  // workbooks: export (internal, external), import the reviewer's filled copy, per-row outcomes
  rv.view = "workbooks"; rv.wbGroup = "terms/core";
  const e1 = await window.obai.exportWorkbook({ group: "terms/core", audience: "internal" });
  const e2 = await window.obai.exportWorkbook({ group: "terms/core", audience: "external" });
  const im = await window.obai.importWorkbook();
  await showScreen("review", true);
  if (!isErr(im) && im.import) await showImport(im.import);
  const rows: any[] = rv.imp?.rows ?? [];
  o.workbook = { export_internal: isErr(e1) ? e1 : { rows: e1.rows, audience: e1.audience }, export_external: isErr(e2) ? e2 : { rows: e2.rows, audience: e2.audience },
    import: isErr(im) ? im : { id: im.import, summary: im.summary }, outcomes: rows.map((r) => `${r.sheet_row}:${r.outcome}`), table_rows: document.querySelectorAll("#import-rows tbody tr").length,
    ok: !isErr(e1) && !isErr(e2) && e1.audience === "internal" && e2.audience === "external" && !isErr(im) && (im.summary?.valid ?? 0) >= 1 && rows.some((r) => r.outcome === "valid") && document.querySelectorAll("#import-rows tbody tr").length === rows.length };
  // backup and restore (paths are fixed files in the temp workspace in smoke mode)
  const bk = await window.obai.backupProject({ include_private: false });
  const rs = await window.obai.restoreProject();
  o.backup = { backup: isErr(bk) ? bk : { files: bk.files, private_skipped: bk.private_skipped }, restore: isErr(rs) ? rs : { files: rs.files }, ok: !isErr(bk) && bk.files > 0 && !isErr(rs) && rs.files > 0 };
  o.flows = await smokeReviewFlows();
  // conflict banner for files edited outside the app
  setError({ error: "conflict", message: "files changed outside", details: { external_changes: [{ file: "src/proposals/P-0001.yaml", change: "modified" }] } });
  const banner = !$("conflict-box").hidden && !!document.getElementById("btn-reconcile");
  setError(null); conflictFiles = null; renderConflictBanner();
  o.conflict_banner = banner;
  // settings shows backup/restore
  await showScreen("settings");
  o.settings_backup = !!document.getElementById("btn-backup") && !!document.getElementById("btn-restore");
  await showScreen("overview");
  o.ok = ["paging", "filter", "note", "keyboard", "graph", "tree", "pending", "workbook", "backup"].every((k) => o[k]?.ok === true) && o.conflict_banner && o.settings_backup && o.flows?.ok === true;
  return o;
}

// Review flows that change proposals (increment D, second part): evidence link, edit and diff, split, merge, stale revision, reconcile
async function smokeReviewFlows(): Promise<Record<string, any>> {
  const f: Record<string, any> = {};
  const mkp = async (name: string): Promise<string> => {
    const r = await window.obai.api("POST", "/api/proposals", { payload: { kind: "class", name, labels: { en: name, fr: name + " (fr)" }, definitions: { en: "d", fr: "d" } }, evidence: [], group: "terms/smoke", request_id: uid() });
    return isErr(r) ? "" : r.proposal;
  };
  const X = await mkp("SmokeEdit"), Y = await mkp("SmokeSplit"), Z1 = await mkp("SmokeMergeA"), Z2 = await mkp("SmokeMergeB");
  const setVal = (n: Element | null | undefined, v: string): void => { const i = n as HTMLInputElement; i.value = v; i.dispatchEvent(new Event("input", { bubbles: true })); };
  const statusOf = async (q: string): Promise<string[]> => { const r = await window.obai.api("GET", `/api/inbox?q=${encodeURIComponent(q)}&limit=20`); return isErr(r) ? [] : r.items.map((i: any) => `${i.name}:${i.status}`); };
  rv.view = "list"; rv.limit = 50; rv.offset = 0; rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.sel.clear();
  // 1. detail from GET /api/proposals/{id}, then an evidence link opens the Sources screen on that source
  await showScreen("review");
  await loadDetail("P-0001");
  const ev = rv.detail?.revisions?.[rv.detail.revisions.length - 1]?.evidence ?? [];
  await renderScreen();
  const link = document.getElementById("ev-0") as HTMLElement | null;
  link?.click();
  const there = await waitFor(() => currentScreen === "sources" && !!document.getElementById("src-focus-row"));
  f.evidence_link = { detail_loaded: !!rv.detail && !rv.detailMissing, definition_shown: (rv.edit?.definitions.en ?? "").length > 0, evidence: ev.length, screen: currentScreen, row_highlighted: there, ok: !rv.detailMissing && ev.length > 0 && there };
  // 2. an EN/FR edit makes revision 2; its revision diff is shown
  rv.f.group = "terms/smoke"; await showScreen("review");
  await loadDetail(X);
  rv.edit!.labels.en += " edited"; rv.edit!.labels.fr += " modifié"; rv.edit!.definitions.en = "edited definition";
  (document.getElementById("btn-save-revision") as HTMLElement).click();
  const two = await waitFor(() => rv.detail?.revisions?.length === 2 && rv.detailId === X, 5000);
  (document.getElementById("btn-rev-diff") as HTMLElement | null)?.click();
  const diffShown = await waitFor(() => !!document.getElementById("rev-diff") && (rv.diff?.changes?.length ?? 0) > 0);
  f.edit_diff = { revisions: rv.detail?.revisions?.length, diff_fields: (rv.diff?.changes ?? []).map((c: any) => c.field), diff_shown: diffShown, ok: two && diffShown };
  // 3. split one pending proposal into two
  await showScreen("review");
  rv.cur = Math.max(0, items().findIndex((i) => i.id === Y));
  openSplit();
  const dlg = document.getElementById("dlg-split");
  const texts = dlg ? Array.from(dlg.querySelectorAll("input[type=text]")) : [];
  setVal(texts[1], "SmokeSplitOne"); setVal(texts[4], "SmokeSplitTwo"); setVal(texts[5], "Split two"); setVal(texts[6], "Scindée deux");
  (document.getElementById("btn-do-split") as HTMLElement | null)?.click();
  await waitFor(() => !document.getElementById("dlg-split"), 5000);
  const afterSplit = await statusOf("SmokeSplit");
  f.split = { statuses: afterSplit, ok: afterSplit.includes("SmokeSplit:superseded") && afterSplit.includes("SmokeSplitOne:proposed") && afterSplit.includes("SmokeSplitTwo:proposed") };
  // 4. merge two others
  await showScreen("review");
  rv.sel.clear(); items().filter((i) => i.id === Z1 || i.id === Z2).forEach((i) => rv.sel.add(i.id));
  await renderScreen();
  openMerge();
  (document.getElementById("btn-do-merge") as HTMLElement | null)?.click();
  await waitFor(() => !document.getElementById("dlg-merge"), 5000);
  const afterMerge = await statusOf("SmokeMerge");
  f.merge = { statuses: afterMerge, ok: afterMerge.includes("SmokeMergeA:proposed") && afterMerge.includes("SmokeMergeB:superseded") };
  rv.sel.clear();
  // 5. stale revision: a write with an outdated expected revision reloads the screen and says why
  await showScreen("review");
  await loadDetail(X);
  if (rv.data) rv.data.revision = 0;
  await addNote("comment", "", "stale probe");
  const staleNotice = !$("notice-box").hidden && ($("notice-box").textContent ?? "") === t("stale.reloaded") && lastError?.error === "stale_revision";
  await sleep(600);
  f.stale = { error: lastError?.error, notice_shown: staleNotice, ok: staleNotice };
  setError(null);
  // 6. reconcile: a file edited outside the app -> banner -> review and accept -> cleared
  await showScreen("review");
  const touched = await window.obai.smokeTouch();
  await loadDetail(X);
  await addNote("comment", "", "conflict probe");
  const banner = !$("conflict-box").hidden && !!document.getElementById("btn-reconcile");
  (document.getElementById("btn-reconcile") as HTMLElement | null)?.click();
  const ready = await waitFor(() => { const b = document.getElementById("btn-accept-reconcile") as HTMLButtonElement | null; return !!b && !b.disabled; });
  const editShown = (document.querySelector("#dlg-reconcile .reconcile-diff pre")?.textContent ?? "").includes("+note: written outside the app");
  (document.getElementById("btn-accept-reconcile") as HTMLElement | null)?.click();
  const cleared = await waitFor(() => $("conflict-box").hidden && !document.getElementById("dlg-reconcile"), 6000);
  setError(null);
  await showScreen("review");
  await loadDetail(X); await addNote("comment", "", "after reconcile");
  const writable = lastError === null;
  f.reconcile = { touched: touched?.touched, banner, accept_enabled: ready, diff_shown: editShown, cleared, write_after: writable, ok: !!touched?.touched && banner && ready && editShown && cleared && writable };
  setError(null);
  f.ok = ["evidence_link", "edit_diff", "split", "merge", "stale", "reconcile"].every((k) => f[k]?.ok === true);
  return f;
}

const setInput = (n: Element | null | undefined, v: string): void => { const i = n as HTMLInputElement; i.value = v; i.dispatchEvent(new Event(i.tagName === "SELECT" ? "change" : "input", { bubbles: true })); };

// Plain smoke: the metadata form path (fill the form, press Save, read it back), the policy_denied link, docs path checks
async function smokePublishForm(): Promise<Record<string, any>> {
  const o: Record<string, any> = {};
  pubMetaLoaded = false; pubMeta = null;
  await showScreen("publish");
  setInput(document.getElementById("pub-licence"), "CC-BY-4.0");
  await sleep(150);
  const texts = Array.from(document.querySelectorAll("#pub-metadata input[type=text]"));
  const areas = Array.from(document.querySelectorAll("#pub-metadata textarea"));
  setInput(texts[0], "Smoke Author"); setInput(texts[1], "https://orcid.org/0000-0002-1825-0097"); setInput(texts[2], "Smoke University");
  setInput(texts[3], "Smoke ontology"); setInput(texts[4], "Ontologie de fumée");
  setInput(areas[0], "A throw-away ontology."); setInput(areas[1], "Une ontologie jetable.");
  setInput(texts[texts.length - 1], "smoke, test");
  (document.getElementById("btn-save-metadata") as HTMLElement).click();
  await waitFor(() => !$("notice-box").hidden && ($("notice-box").textContent ?? "") === t("pub.meta_saved"), 5000);
  const back = await window.obai.api("GET", "/api/publication/metadata");
  const md = isErr(back) ? null : back.metadata;
  o.save_error = lastError;
  o.metadata = { presets: isErr(back) ? 0 : Object.keys(back.licences ?? {}).length, saved: !!md, licence: md?.licence, creators: md?.creators?.length, keywords: md?.keywords,
    ok: !!md && JSON.stringify(md.licence).includes("CC-BY-4.0") || !!md && JSON.stringify(md.licence).includes("creativecommons") };
  o.metadata.ok = !!md && (md.creators ?? []).some((c: any) => c.name === "Smoke Author" && c.orcid) && (md.keywords ?? []).length === 2 && o.metadata.presets >= 3;
  // a failed build links to where it can be put right, from the cause only (BACKLOG 101): the code is the same here
  const links = ["btn-goto-metadata", "btn-goto-safeguards", "btn-goto-version"];
  const fails = async (details: any): Promise<string> => {
    pipelineJob = { id: "JOB-smoke", state: "failed", steps: [], error: { error: "policy_denied", message: "a release needs a licence and creators", details } };
    await showScreen("overview");
    return links.filter((id) => document.getElementById(id)).join();
  };
  const reaches = async (details: any, link: string, screen: string, part: string, focused: string): Promise<boolean> => {
    if ((await fails(details)) !== link) return false;
    (document.getElementById(link) as HTMLElement).click();
    return waitFor(() => currentScreen === screen && !!document.getElementById(part) && document.activeElement?.id === focused, 5000);
  };
  o.links = {
    no_cause: (await fails(undefined)) === "", other_cause: (await fails({ events: [] })) === "",
    metadata: await reaches({ metadata: "missing" }, "btn-goto-metadata", "publish", "pub-metadata", "pub-licence"),
    safeguards: await reaches({ safeguards: { rights: [] } }, "btn-goto-safeguards", "quality", "safeguards-card", "screen-title"),
    version: await reaches({ version: "released" }, "btn-goto-version", "publish", "next-version", "version-input"),
  };
  o.metadata_link = Object.values(o.links).every((x) => x === true);
  pipelineJob = null;
  await showScreen("publish");
  // the next release's version (BACKLOG 100): set, refused, and a typed text that a redraw keeps
  const first = String(proj.version);
  const setVersion = async (v: string, done: () => boolean): Promise<boolean> => {
    setInput(document.getElementById("version-input"), v);
    (document.getElementById("btn-set-version") as HTMLElement).click();
    return waitFor(done, 5000);
  };
  o.version = { not_released: !document.getElementById("version-released"),
    refused: (await setVersion("1.2", () => lastError?.error === "schema_validation")) && String(proj.version) === first,
    kept: (document.getElementById("version-input") as HTMLInputElement).value === "1.2" };
  await renderScreen();
  o.version.kept_after_redraw = (document.getElementById("version-input") as HTMLInputElement).value === "1.2";
  o.version.set = await setVersion("7.8.9", () => proj.version === "7.8.9" && $("version-now").textContent!.includes("7.8.9") && lastError === null);
  // a double click, with two delays: while the first is sent, and after its answer but before the screen is drawn again
  const at = proj.revision;
  for (const [v, wait] of [["7.9.0", 0], ["7.9.1", 25]] as const) {
    setInput(document.getElementById("version-input"), v);
    const b = document.getElementById("btn-set-version") as HTMLElement;
    b.click(); if (wait) await sleep(wait); b.click();
    await waitFor(() => proj.version === v && !versionSaving, 5000);
  }
  await sleep(400);
  o.version.double_click = proj.revision === at + 2 && lastError === null && ($("notice-box").textContent ?? "").includes("7.9.1");
  o.version.set_back = await setVersion(first, () => proj.version === first && $("version-now").textContent!.includes(first));
  o.version.ok = Object.values(o.version).every((x) => x === true);
  await sleep(100);
  const bad = await window.obai.openDocs({ version: "../x", lang: "en" });
  const missing = await window.obai.openDocs({ version: "9.9.9", lang: "en" });
  o.docs_checks = { bad_version: isErr(bad) && bad.error === "invalid_request", missing: isErr(missing) && missing.error === "not_found" };
  o.panel = !!document.getElementById("pub-panel") && !!document.getElementById("verify-panel");
  o.ok = o.metadata.ok && o.metadata_link && o.version.ok && o.docs_checks.bad_version && o.docs_checks.missing && o.panel;
  return o;
}

// Approvals smoke, called by main after the release exists: prepare, remote panel, authorize + submit (folder, git with tag), docs, verify
(window as any).smokePublish = async (): Promise<Record<string, any>> => {
  const o: Record<string, any> = {};
  try {
    pubMetaLoaded = false; pubVersion = "";
    await showScreen("publish");
    o.release = pubVersion;
    (document.getElementById("btn-prepare") as HTMLElement).click();
    await waitFor(() => !!pubRec, 20000);
    o.prepared = { commit: String(pubRec?.commit ?? "").slice(0, 8), files: Array.isArray(pubRec?.files) ? pubRec.files.length : pubRec?.files, withheld: (pubRec?.withheld ?? []).length };
    // the remote panel and the rules text render after the record arrives: wait for them rather than race
    await waitFor(() => document.querySelectorAll("#remote-panel tbody tr").length === 3 &&
      ($("rules-text")?.textContent ?? "").length > 0, 15000).catch(() => undefined);
    o.remote = { rows: document.querySelectorAll("#remote-panel tbody tr").length, states: Object.values(pubRec?.remote_prepared ?? {}).map((x: any) => x.state), rules_chars: ($("rules-text")?.textContent ?? "").length };
    const de = await window.obai.openDocs({ version: pubVersion, lang: "en" }), df = await window.obai.openDocs({ version: pubVersion, lang: "fr" });
    o.docs = { en: isErr(de) ? de : "found", fr: isErr(df) ? df : "found" };
    await doPublish("folder", false);
    await doPublish("git", true);
    const ds = Object.entries(pubRec?.destinations ?? {}) as [string, any][];
    const folder = ds.find(([k]) => k.startsWith("folder:"))?.[1], git = ds.find(([k]) => k.startsWith("git:"))?.[1];
    o.folder = { state: folder?.state, steps: (folder?.receipts ?? []).map((r: any) => `${r.step}:${r.ok}`) };
    o.git = { state: git?.state, steps: (git?.receipts ?? []).map((r: any) => `${r.step}:${r.ok}`) };
    await doVerify(true);
    o.verify = { ok: pubVerify?.ok, problems: pubVerify?.problems, scenarios: (pubVerify?.scenarios ?? []).length, languages: pubVerify?.languages };
    await renderScreen();
    o.verify_panel = !!document.getElementById("verify-result");
    // the version that is set is now released: the page says so and suggests the next one (BACKLOG 100)
    const field = document.getElementById("version-input") as HTMLInputElement;
    o.version = { released: proj.version === o.release && !!document.getElementById("version-released"), suggested: field.value };
    setInput(field, o.release);
    (document.getElementById("btn-set-version") as HTMLElement).click();
    o.version.refused = await waitFor(() => lastError?.error === "conflict", 5000);
    setInput(document.getElementById("version-input"), o.version.suggested);
    (document.getElementById("btn-set-version") as HTMLElement).click();
    o.version.set = await waitFor(() => proj.version === "0.1.1" && !document.getElementById("version-released") && lastError === null, 5000);
    o.version.ok = o.version.released && o.version.suggested === "0.1.1" && o.version.refused && o.version.set;
    o.ok = o.version.ok && !!pubRec && o.prepared.files > 0 && o.remote.rows === 3 && o.remote.rules_chars > 0 && o.docs.en === "found" && o.docs.fr === "found" &&
      o.folder.state === "externally-verified" && o.git.state === "externally-verified" && o.verify.ok === true && o.verify_panel;
  } catch (e) { o.error = String(e); o.ok = false; }
  return o;
};

// Nothing may run past its card, and the page must not scroll sideways (BACKLOG 68). main sets the window's width.
// Parts that scroll by themselves are checked as a whole, and those that really scroll must be reachable with Tab.
(window as any).smokeWidth = async (width: number): Promise<Record<string, any>> => {
  const bad: string[] = [], scrolled: string[] = [];
  if (!(await waitFor(() => window.innerWidth === width, 3000))) return { ok: false, bad: [`the window is ${window.innerWidth} px wide`] };
  const scrolls = (e: Element): boolean => ["auto", "scroll"].includes(getComputedStyle(e).overflowX);
  const look = async (where: string): Promise<void> => {
    await sleep(60); // the tables' observer answers after the layout
    const page = document.documentElement;
    if (page.scrollWidth > page.clientWidth) bad.push(`${where}: the page is ${page.scrollWidth} px wide`);
    for (const c of Array.from(document.querySelectorAll("#screen .card"))) {
      const edge = c.getBoundingClientRect().right;
      for (const e of Array.from(c.querySelectorAll("*"))) {
        let inside = e.parentElement!;
        while (inside !== c && !scrolls(inside)) inside = inside.parentElement!;
        if (inside !== c || e.closest("svg, .sr-only")) continue;
        const over = Math.round(e.getBoundingClientRect().right - edge);
        if (over > 0) bad.push(`${where}: ${e.tagName.toLowerCase()}${e.id ? "#" + e.id : ""} is ${over} px past "${c.querySelector("h2")?.textContent}"`);
      }
      for (const w of Array.from(c.querySelectorAll(".tablewrap"))) {
        const wide = w.scrollWidth > w.clientWidth;
        if (wide) scrolled.push(where);
        if (wide !== (w.getAttribute("tabindex") === "0") || wide !== !!w.getAttribute("aria-label")) bad.push(`${where}: a table ${wide ? "scrolls but cannot be reached" : "does not scroll but takes the focus"}`);
      }
    }
  };
  const orig = LANG;
  try {
    for (const lang of ["en", "fr"] as const) {
      LANG = lang;
      for (const s of SCREENS) { await showScreen(s); await look(`${s}/${lang}`); }
      await showScreen("review");
      const first = items()[0];
      if (first) { await loadDetail(first.id); await look(`term/${lang}`); }
      for (const v of ["tree", "pending", "workbooks"] as const) { await setReviewView(v); await look(`${v}/${lang}`); }
      await setReviewView("list");
    }
  } finally { LANG = orig; rv.view = "list"; await showScreen("overview"); }
  return { ok: !bad.length, width, bad: bad.slice(0, 20), found: bad.length, scrolled: [...new Set(scrolled)] };
};

// The texts of BACKLOG 69, in French, through the functions that the screens use. `english` stands for the engine's text.
(window as any).smokeWords = async (): Promise<Record<string, any>> => {
  const failed: string[] = [], lang = LANG, english = "ENGLISH TEXT";
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const shown = (e: any): string => { setError({ message: english, ...e }); return $("error-box").textContent ?? ""; };
  try {
    LANG = "fr"; await showScreen("overview");
    const cancelled = shown({ error: "owner_cancelled" });
    check("a cancelled confirmation", cancelled.includes("Vous avez annulé la confirmation") && !cancelled.includes(english));
    const file = shown({ error: "file_error", details: { files: ["/x/b.zip"], reason: "Operation not permitted", refused: true } });
    check("a file error, with the file, the reason and what to do", ["/x/b.zip", "Operation not permitted", t("errtext.file_check"), t("errtext.file_refused")].every((x) => file.includes(x)) && !file.includes(english));
    check("no advice about the folder for another reason", !shown({ error: "file_error", details: { files: ["/x"], reason: "No space", refused: false } }).includes(t("errtext.file_refused")));
    check("control: any other error keeps its text", shown({ error: "conflict" }).includes(english) && shown({ error: "file_error", details: { reason: "x" } }).includes(english));
    setError(null);
    check("findings", findingText({ id: "ORSD-F-CONSUMER", message: english }) === t("orsd.f.consumer") && findingText({ id: "ORSD-F-UC-001-CQ", message: english }) === `UC-001 : ${t("orsd.f.no_cq")}`);
    check("control: another finding keeps its text", findingText({ id: "X", message: english }) === english && findingText({ item: "R-001", consequence: english }) === english);
    check("a possible move", !srcDetail({ status: "possible-move", detail: english, previous_name: "a.md" }).includes(english) && srcDetail({ status: "possible-move", previous_name: "a.md" }).includes("(a.md)"));
    check("control: another detail keeps its text", srcDetail({ status: "inaccessible", detail: english }) === english);
    check("values", ["none", "editorial", "additive", "breaking"].every((c) => has("compat." + c)) && tv("compat.", "breaking") === "rupture" && tv("src.st.", "acquired") === "récupérée" && t("wb.reviewer") !== t("review.reviewer"));
    await showScreen("settings");
    const commands = Array.from(document.querySelectorAll("#screen code")).map((c) => c.textContent ?? "");
    check("the command for a key is one that this app has", provData.command.length > 0 && !String(provData.command).includes(".venv") && commands.every((c) => c.startsWith(`${provData.command} secrets set `)));
  } catch (e) { failed.push(String(e)); }
  LANG = lang; setError(null);
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};

// Accessibility pass (smoke only): main injects axe-core into this page, then calls this. Every screen in EN and FR,
// the review views, the dialogs that need no native dialog, plus two checks axe does not make (focus style, html[lang]).
(window as any).smokeA11y = async (emptyProject = false): Promise<Record<string, any>> => {
  const axe = (window as any).axe;
  const res: Record<string, any> = { violations: {}, blocking: [], focus_failures: [], gaps: {}, close_buttons: [], lang_ok: true, counts: {} };
  if (!axe) return { ok: false, error: "axe-core was not injected" };
  const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"];
  const tabbables = (): HTMLElement[] => Array.from(document.querySelectorAll<HTMLElement>("button, input, select, textarea, a[href], summary, [tabindex]"))
    .filter((e) => !(e as any).disabled && e.getAttribute("tabindex") !== "-1" && e.getClientRects().length > 0 && !e.closest("[hidden]") && (e.getAttribute("type") !== "hidden"));
  const focusCheck = (label: string): void => {
    for (const e of tabbables()) {
      const isNode = e.tagName.toLowerCase() === "g" || e instanceof SVGElement;
      const rect = isNode ? (e.querySelector("rect") as SVGElement | null) : null;
      const before = rect ? getComputedStyle(rect).strokeWidth : "";
      (e as any).focus({ focusVisible: true });
      if (document.activeElement !== e) continue;
      const cs = getComputedStyle(e);
      const outline = cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0;
      const shadow = cs.boxShadow !== "none";
      const svgRing = rect ? getComputedStyle(rect).strokeWidth !== before : false;
      if (!outline && !shadow && !svgRing) res.focus_failures.push(`${label}: ${e.tagName.toLowerCase()}${e.id ? "#" + e.id : ""}${e.className && typeof e.className === "string" ? "." + e.className.split(" ")[0] : ""}`);
      (e as HTMLElement).blur();
    }
  };
  // the space between the buttons of the open window and what is above them (BACKLOG 94)
  const gapCheck = (label: string): void => {
    const actions = document.querySelector("dialog.app-dialog[open] > .actions");
    if (!actions) return;
    let above = actions.previousElementSibling;
    while (above && above.getBoundingClientRect().height === 0) above = above.previousElementSibling;
    const bottom = Math.max(0, ...[above, ...Array.from(above?.querySelectorAll("textarea, input, select, p, li") ?? [])].map((e) => e?.getBoundingClientRect().bottom ?? 0)
      .filter((y) => y <= (above?.getBoundingClientRect().bottom ?? 0) + 1));
    res.gaps[label] = Math.round(actions.firstElementChild!.getBoundingClientRect().top - bottom);
  };
  const run = async (label: string): Promise<void> => {
    gapCheck(label);
    const r = await axe.run(document, { runOnly: { type: "tag", values: tags } });
    res.violations[label] = r.violations.map((v: any) => ({ rule: v.id, impact: v.impact, nodes: v.nodes.length, target: String(v.nodes[0]?.target?.[0] ?? "").slice(0, 120) }));
    res.counts[label] = r.violations.length;
    for (const v of r.violations) if (v.impact === "critical" || v.impact === "serious") res.blocking.push(`${label}: ${v.id} (${v.impact}, ${v.nodes.length})`);
    focusCheck(label);
  };
  const closeDialogs = (): void => document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  const orig = LANG;
  for (const lang of ["en", "fr"] as const) {
    LANG = lang;
    for (const s of SCREENS) {
      await showScreen(s);
      if (document.documentElement.lang !== lang) res.lang_ok = false;
      await run(`${s}/${lang}`);
      if (s === "overview") {
        openNewProject(); await run(`dialog-new-project/${lang}`); closeDialogs();
        leaveThen(async () => ({})); await run(`dialog-leave/${lang}`); closeDialogs();
        leaveThen(async () => ({}), "trust.open"); await run(`dialog-leave-warning/${lang}`); closeDialogs();
        warnThen("trust.restore_title", "trust.restore", () => undefined); await run(`dialog-restore/${lang}`); closeDialogs();
        warnThen("trust.backup_title", "trust.backup", () => undefined); await run(`dialog-backup/${lang}`); closeDialogs();
        openImport(); await run(`dialog-import/${lang}`); closeDialogs();
        askAnyway({ error: "conflict", message: "Sample", details: { warning: "downloads" } }, () => undefined); await run(`dialog-anyway/${lang}`); closeDialogs();
        const real = readActivity;
        readActivity = async () => ({ working: true, also_used_by: ["agent", "app", "terminal"] });
        await checkActivity(); await run(`banner/${lang}`);
        setError(SAMPLE_CONFLICT); setNotice("Sample"); await run(`messages/${lang}`);
        warnThen("trust.backup_title", "trust.backup", () => undefined); setError(SAMPLE_CONFLICT); await run(`dialog-message/${lang}`); closeDialogs();
        conflictFiles = null; setError(null);
        await whenIdle("screen", () => undefined); await run(`dialog-work/${lang}`); closeDialogs();
        readActivity = real; await checkActivity();
      }
      if (s === "sources" && !emptyProject) {
        openAuthority({ ...srcData.sources[0], authority: "another value" }); await run(`dialog-authority/${lang}`); closeDialogs();
      }
      if (s === "review") {
        termDraft = emptyTerm();
        await openAddTerm(); await run(`dialog-add-term/${lang}${emptyProject ? "/no source" : ""}`);
        for (const sid of emptyProject ? [] : ["SRC-001", "SRC-002"]) {
          const sel = document.getElementById("term-source") as HTMLSelectElement;
          sel.value = sid; sel.dispatchEvent(new Event("change"));
          await waitFor(() => !!document.querySelector("#term-passages [data-block]") && !!document.getElementById("term-not-quotable") === (sid === "SRC-002"));
          (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
          await run(`dialog-add-term/${lang}/${sid}`);
        }
        closeDialogs(); termDraft = emptyTerm();
        await openAddEvidence("P-0001", "Sample"); await run(`dialog-add-evidence/${lang}${emptyProject ? "/no source" : ""}`);
        if (!emptyProject) {
          const sel = document.getElementById("term-source") as HTMLSelectElement;
          sel.value = "SRC-001"; sel.dispatchEvent(new Event("change"));
          await waitFor(() => !!document.querySelector("#term-passages [data-block]"));
          (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
          await run(`dialog-add-evidence/${lang}/SRC-001`);
        }
        closeDialogs();
        const list = problemList(SAMPLE_PROBLEMS);
        $("screen").append(list); await run(`problems/${lang}`); list.remove();
      }
      if (emptyProject && s === "requirements") { await newCq(); await run(`new-cq/${lang}`); cqEdit = null; }
      if (s === "review" && !emptyProject) {
        rv.view = "list"; rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.offset = 0; rv.limit = 50; rv.sel.clear(); rv.cur = 0;
        await showScreen("review", true);
        await loadDetail(items()[0]?.id ?? "P-0001");
        await run(`review-detail/${lang}`);
        for (const v of ["graph", "tree", "pending", "workbooks"] as const) { rv.view = v; await showScreen("review", true); await run(`review-${v}/${lang}`); }
        rv.view = "list"; rv.detailId = null; await showScreen("review", true);
        openHelp(); await run(`dialog-help/${lang}`); closeDialogs();
        rv.cur = 0; openSplit(); await run(`dialog-split/${lang}`);
        (document.querySelector("dialog.app-dialog[open] > .actions") as HTMLElement).style.marginTop = "0"; // control: the measure sees that the space is missing
        gapCheck("control"); res.gap_control = res.gaps.control; delete res.gaps.control;
        closeDialogs();
        rv.sel.clear(); items().slice(0, 2).forEach((i) => rv.sel.add(i.id)); await renderScreen();
        openMerge(); await run(`dialog-merge/${lang}`); closeDialogs();
        rv.cur = 0; await openReject(); await run(`dialog-reject/${lang}`); closeDialogs();
        const appr = await window.obai.api("GET", "/api/inbox?status=approved&limit=5");
        if (!isErr(appr) && appr.items.length) { rv.f.status = "approved"; await showScreen("review", true); rv.cur = 0; await openDeprecate(); await run(`dialog-deprecate/${lang}`); closeDialogs(); rv.f.status = ""; }
        rv.sel.clear();
      }
    }
  }
  LANG = orig; await showScreen("overview");
  res.close_buttons = Object.entries(res.gaps).filter(([, gap]) => (gap as number) < 8).map(([label]) => label);
  res.ok = res.blocking.length === 0 && res.focus_failures.length === 0 && res.close_buttons.length === 0 && res.lang_ok && (emptyProject || res.gap_control < 8);
  return res;
};

// ---- smoke, projects part: main calls these after the rest, around each page reload (see smokeProjects in main)
(window as any).smokeBooted = (): Promise<boolean> => waitFor(() => booted, 10000);

// Fill the New project dialog and press its button. expect: "" = it works (the page is then reloaded),
// "projects.error" = the form's own message, anything else = the engine's error code, shown in the dialog.
// `closed`: the window is closed at once, so the refusal must be shown on the page (BACKLOG 98).
(window as any).smokeNewProject = async (name: string, iri: string, expect: string, closed = false): Promise<boolean> => {
  LANG = "fr"; // kept across the reload
  await showScreen("overview");
  document.getElementById("btn-new-project")?.click();
  const dlg = document.getElementById("dlg-new-project");
  const inputs = Array.from(dlg?.querySelectorAll("input[type=text]") ?? []);
  setInput(inputs[0], name); setInput(inputs[1], iri); setInput(inputs[3], "Synthetic smoke data");
  setError({ error: "smoke", message: "an earlier error" });
  document.getElementById("btn-do-new-project")?.click();
  if (!$("error-box").hidden) return false; // the form starts by clearing it
  if (!expect) return true;
  if (closed) {
    (dlg as HTMLDialogElement | null)?.close();
    const onPage = await waitFor(() => !$("error-box").hidden && lastError?.error === expect, 5000);
    setError(null);
    return onPage && !dialogOpen();
  }
  const want = expect === "projects.error" ? t("project.needed") : expect;
  const shown = await waitFor(() => (document.getElementById("new-project-error")?.textContent ?? "").startsWith(want), 5000);
  const still = !!document.getElementById("dlg-new-project");
  (dlg as HTMLDialogElement | null)?.close();
  return shown && still;
};

// Long forms (BACKLOG 82), at the window height main has just set: the buttons, the error and the field in use are
// fully in view and on top, wherever the form is scrolled. `scrolls` is the control: the fields do not fit.
type FitForm = { id: string; ok: string; error: string; first: string; open: () => Promise<void>; message: () => string };
const FIT_FORMS: Record<string, FitForm> = {
  project: { id: "dlg-new-project", ok: "btn-do-new-project", error: "new-project-error", first: "input[type=text]", message: () => t("project.needed"),
    open: async () => { await showScreen("overview"); document.getElementById("btn-new-project")?.click(); } },
  term: { id: "dlg-add-term", ok: "btn-do-add-term", error: "add-term-error", first: "#term-kind", message: () => t("addterm.missing"),
    open: async () => {
      termDraft = emptyTerm();
      await showScreen("review"); document.getElementById("btn-add-term")?.click();
      await waitFor(() => windowOpen("dlg-add-term"));
    } },
  evidence: { id: "dlg-add-evidence", ok: "btn-do-add-evidence", error: "add-evidence-error", first: "#term-source", message: () => t("addev.none"),
    open: async () => {
      await showScreen("review"); await openAddEvidence("P-0001", "Sample");
      const sel = document.getElementById("term-source") as HTMLSelectElement;
      sel.value = "SRC-001"; sel.dispatchEvent(new Event("change"));
      await waitFor(() => !!document.querySelector("#term-passages [data-block]"));
    } } };
// The problems shown for the group, with the accessible name of each button (accessibility pass).
const SAMPLE_PROBLEMS = ["missing:evidence", "missing:definitions.fr", "withheld:labels.en", "missing:name", "kind:kind", "not_for_class:domain",
  "unknown:parent", "wrong_kind:range", "undeclared:parent", "unreadable:parent", "mismatch:content", "character:labels.en", "character:labels.es", "language:labels.pt_BR", "translation:translation", "not_approved:parent"].map((x) => {
  const [code, field] = x.split(":"); return { proposal: "P-0001", name: "Sample", code, field, target: "P-0002" };
});
// A conflict whose list is long enough to fill a small window.
const SAMPLE_CONFLICT = { error: "conflict", message: "Sample", details: { external_changes: Array.from({ length: 12 }, (_, i) => ({ change: "changed", file: `src/proposals/P-${1000 + i}.yaml` })) } };
// Messages stay in view and cover nothing (BACKLOG 67), with the real buttons, at a given window height, in French.
(window as any).smokeMessages = async (height: number): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const lang = LANG, real = readActivity, filters = { ...rv.f };
  const inside = (e: Element | null | undefined, box: { top: number; bottom: number }): boolean => {
    if (!e) return false;
    const r = e.getBoundingClientRect(), at = document.elementFromPoint(r.left + Math.min(20, r.width / 2), r.top + r.height / 2);
    return r.height > 0 && r.top >= box.top - 1 && r.bottom <= box.bottom + 1 && !!at && (at === e || e.contains(at)); // nothing covers it
  };
  const seen = (id: string): boolean => inside($$(id), { top: 0, bottom: innerHeight });
  const stack = (): DOMRect => $("messages").getBoundingClientRect();
  const far = async (): Promise<void> => {
    scrollTo(0, document.documentElement.scrollHeight); await sleep(150);
    check("control: the top of the page is out of view", document.querySelector(".masthead")!.getBoundingClientRect().bottom < 0);
  };
  const space = (): string => document.documentElement.style.getPropertyValue("--messages");
  const type = (n: any, v: string): void => { if (n) { n.value = v; n.dispatchEvent(new Event("input", { bubbles: true })); } };
  try {
    check("the window has this height", await waitFor(() => Math.abs(innerHeight - height) <= 1));
    LANG = "fr"; orsdDraftBase = null; // an earlier step left text that is not saved: read the draft again, so nothing changes
    await showScreen("requirements");
    check("control: no message, and no space for one", stack().height === 0 && space() === "0px");

    await far(); $$("btn-save-orsd")?.click(); // unchanged: nothing new is recorded
    check("the ORSD confirmation is in view", await waitFor(() => $("notice-box").textContent === t("orsd.unchanged") && seen("notice-box"), 8000));
    $$("btn-edit-CQ-001")?.click();
    check("the CQ opens", await waitFor(() => cqEdit?.id === "CQ-001" && !!$$("btn-save-cq")));
    const labels = ["btn-save-orsd", "btn-save-cq"].map((id) => $$(id)?.textContent ?? "");
    check("each save button says what it saves", labels[0].includes("ORSD") && labels[1].includes("CQ-001") && labels[0] !== labels[1]);
    setNotice(null); await far();
    const edited = cqEdit; $$("btn-save-cq")?.click();
    check("the CQ confirmation is in view", await waitFor(() => $("notice-box").textContent === t("orsd.unchanged") && seen("notice-box"), 8000));
    check("the CQ is read again after it", await waitFor(() => !!cqEdit && cqEdit !== edited && !!$$("btn-save-cq"), 8000)); // or the text below is lost
    await sleep(300);

    const box = (): any => $("screen").querySelector(`textarea[aria-label="${t("cq.scenarios")}"]`);
    const good = box()?.value ?? "";
    type(box(), good + " not json"); await far(); $$("btn-save-cq")?.click();
    check("an error is in view", await waitFor(() => lastError?.error === "invalid_json" && seen("error-box")));
    check("the earlier confirmation is gone", $("notice-box").hidden === true && $("notice-bar").hidden === true);
    type(box(), good);
    check("it has a button to close it, in view", seen("error-close") && $$("error-close").getAttribute("aria-label") === "Fermer cette erreur");
    $$("error-close")?.click();
    check("closing it gives its space back", lastError === null && stack().height === 0 && space() === "0px" && document.activeElement?.id === "screen-title");

    // all four at once
    setError(SAMPLE_CONFLICT); setNotice("Sample");
    readActivity = async () => ({ working: true, also_used_by: ["agent", "app", "terminal"] }); await checkActivity();
    await far();
    check("all four messages are shown", ["error-box", "notice-box", "conflict-box", "activity-box"].every((id) => !$(id).hidden));
    check("they stay at the top, and leave more than half of the window", Math.abs(stack().top) <= 1 && stack().height > 0 && stack().height <= innerHeight * 0.45 + 1);
    check("their space is known", space() === `${$("messages").offsetHeight}px`);
    check("the error is first, and in view", seen("error-box"));
    check("control: the others need scrolling", $("messages").scrollHeight > $("messages").clientHeight + 1);
    check("the menu is below them", innerWidth <= 760 || $("nav").getBoundingClientRect().top >= stack().bottom - 1);
    $$("nav-settings")?.focus();
    check("and its last button can be reached", inside($$("nav-settings"), { top: stack().bottom, bottom: innerHeight }));
    $$("btn-reconcile")?.focus();
    check("the conflict's button can be reached", inside($$("btn-reconcile"), stack()));
    $("activity-box").scrollIntoView({ block: "end" });
    check("so can the last message", Math.abs($("activity-box").getBoundingClientRect().bottom - stack().bottom) <= 1);
    setError({ error: "sample", message: "Another" });
    check("a new error is in view at once", seen("error-box") && ($("error-box").textContent ?? "").includes("Another"));
    await far();
    const field = $("screen").querySelector("textarea") as HTMLElement; // near the top of the page
    check("control: the field is out of view", field.getBoundingClientRect().bottom < stack().bottom);
    field.focus(); await sleep(150);
    check("a field in use is not covered", document.activeElement === field && field.getBoundingClientRect().top >= stack().bottom - 1);

    // an opened term (0.1.80), and errors in a window
    const revision = proj.revision;
    openTerm("P-0001");
    check("a term opens", await waitFor(() => currentScreen === "review" && rv.detail?.id === "P-0001" && !!$$("btn-split"), 8000)); await sleep(300);
    check("its detail is below the messages", stack().height > 0 && $$("detail").getBoundingClientRect().top >= stack().bottom - 1 && $$("detail").getBoundingClientRect().top < innerHeight);
    const refused = async (what: string, dlg: string, button: string, long: boolean): Promise<void> => {
      check(`${what}: no message at first`, await waitFor(() => !!$$(dlg)) && $$(dlg).querySelector(".dialog-message").hidden);
      const buttons = (): boolean => [button, dlg + "-close"].every((id) => inside($$(id), $$(dlg).getBoundingClientRect()));
      check(`${what}: control: the buttons ${long ? "are out of view" : "are in view"} before`, buttons() === !long);
      $$(button)?.click();
      const said = (): any => $$(dlg)?.querySelector(".dialog-message");
      check(`${what}: the error is in the window, in view`, await waitFor(() => !!said() && !said().hidden && said().textContent === $("error-box").textContent && inside(said(), $$(dlg).getBoundingClientRect())));
      check(`${what}: the buttons are in view with it`, buttons());
      check(`${what}: once`, !!lastError && ($$(dlg)?.textContent ?? "").split(lastError.error).length === 2);
      setError(null);
      check(`${what}: the next action clears it`, said()?.hidden === true);
      $$(dlg + "-close")?.click(); await waitFor(() => !$$(dlg));
    };
    $$("btn-split")?.click(); await refused("Split", "dlg-split", "btn-do-split", true);
    if (canApprove()) { $$("btn-reject")?.click(); await refused("Reject without a reason", "dlg-reject", "btn-do-reject", false); }
    await showScreen("review", true);
    check("nothing was changed", proj.revision === revision);
  } catch (e) { failed.push(String(e)); }
  LANG = lang; readActivity = real; conflictFiles = null; cqEdit = null;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.f = filters; rv.cur = 0; rv.detailId = null;
  await checkActivity(); setError(null);
  await showScreen("overview");
  check("no space is kept without a message", stack().height === 0 && space() === "0px");
  return { failed, with_key: canApprove(), ok: failed.length === 0 };
};
(window as any).smokeFormFits = async (which: string, height: number): Promise<Record<string, any>> => {
  const form = FIT_FORMS[which];
  const res: Record<string, any> = { resized: await waitFor(() => Math.abs(innerHeight - height) <= 1, 3000), inner: innerHeight, failed: [] as string[] };
  const orig = LANG;
  for (const lang of ["fr", "en"] as const) {
    LANG = lang; await form.open();
    const dlg = document.getElementById(form.id) as HTMLDialogElement | null;
    const fields = dlg?.querySelector(":scope > .form") as HTMLElement | null;
    if (!dlg || !fields) { res.failed.push(`${lang}: no form`); continue; }
    const inputs = Array.from(fields.querySelectorAll("input, select, textarea")) as HTMLElement[];
    const seen = (e: HTMLElement | null): boolean => {
      if (!e) return false;
      const r = e.getBoundingClientRect(), d = dlg.getBoundingClientRect();
      const onTop = (y: number): boolean => { const at = document.elementFromPoint(r.left + r.width / 2, y); return !!at && (at === e || e.contains(at)); };
      return r.height > 0 && r.top >= Math.max(0, d.top) && r.bottom <= Math.min(innerHeight, d.bottom) && onTop(r.top + 2) && onTop(r.bottom - 2);
    };
    const check = (what: string, ok: boolean): void => { if (!ok) res.failed.push(`${lang}: ${what}`); };
    const buttons = (when: string): void => [form.ok, form.id + "-close"].forEach((id) => check(`${id} ${when}`, seen(document.getElementById(id))));
    check("enough fields", inputs.length >= (which === "evidence" ? 2 : 4));
    if (which === "project") check("warning about the open project", !!fields.querySelector(".warn"));
    check("the first field has the focus, and is in view", document.activeElement === dlg.querySelector(form.first) && seen(document.activeElement as HTMLElement));
    res[`scrolls_${lang}`] = fields.scrollHeight > fields.clientHeight + 1;
    buttons("at the top");
    fields.scrollTop = 0;
    document.getElementById(form.ok)?.click(); // nothing is filled in: the form's own message, and nothing is sent
    const error = document.getElementById(form.error);
    check("error at the top", seen(error) && (error?.textContent ?? "").startsWith(form.message()));
    buttons("with an error");
    inputs.forEach((i, n) => { i.blur(); i.focus(); // a field that already has the focus would not be brought into view
       check(`field ${n + 1} in use`, seen(i)); buttons(`in field ${n + 1}`); });
    fields.scrollTop = fields.scrollHeight;
    buttons("at the bottom");
    dlg.close();
  }
  LANG = orig; termDraft = emptyTerm(); await showScreen("overview");
  res.ok = res.resized && res.failed.length === 0;
  return res;
};

// Add a term (BACKLOG 78), with the real buttons and fields. The example has a source that may be quoted (SRC-001)
// and one that may not (SRC-002).
// Change the links of a term, also to an imported one (BACKLOG 77), with the real buttons. The example has the import.
(window as any).smokeLinks = async (): Promise<Record<string, any>> => {
  const failed: string[] = [], out: Record<string, any> = {};
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const UV = "https://example.org/obuv/", lang = LANG;
  const pick = (id: string, value: string): void => { const s = $$(id); if (!s) { failed.push(`no ${id}`); return; } s.value = value; s.dispatchEvent(new Event("change")); };
  const imported = (id: string): string[] => Array.from(document.querySelectorAll(`#${id} optgroup option`)).map((o: any) => o.value);
  const last = async (pid: string): Promise<any> => { const p = await window.obai.api("GET", `/api/proposals/${pid}`); return p.revisions[p.revisions.length - 1]; };
  const make = async (name: string, more: any): Promise<string> => (await window.obai.api("POST", "/api/proposals", { payload: { kind: "class", name,
    labels: { en: name, fr: name }, definitions: { en: "A.", fr: "Un." }, ...more }, evidence: [], group: "terms/smoke", request_id: uid() })).proposal;
  const open = async (pid: string): Promise<void> => { // the cursor is elsewhere: the button must act on the term shown
    await loadDetail(pid); rv.cur = items().findIndex((i) => i.id !== pid); await renderScreen();
    check(`control: the cursor is not on ${pid}`, curItem()?.id !== pid && rv.detail?.id === pid);
    $$("btn-links")?.click();
    check(`the window opens for ${pid}`, await waitFor(() => windowOpen("dlg-links") && ($$("dlg-links").textContent ?? "").includes(pid)));
  };
  const close = async (): Promise<void> => { $$("dlg-links-close")?.click(); await waitFor(() => !$$("dlg-links")); };
  // after a save, the app opens the term again and moves to it at the very end: wait for that before opening another
  const reopened = async (pid: string): Promise<void> => {
    check(`${pid} is shown again`, await waitFor(() => !$$("dlg-links") && rv.detail?.id === pid && curItem()?.id === pid && document.activeElement?.id === "detail", 8000));
  };
  try {
    LANG = "fr"; rv.view = "list"; rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" };
    const a = await make("SmokeLinkA", {}), b = await make("SmokeLinkB", { parent: a });
    const p = await make("SmokeLinkProperty", { kind: "object_property", domain: a, range: b });
    await showScreen("review");
    await open(p);
    check("a property has three links, with what is saved", $$("term-domain")?.value === a && $$("term-range")?.value === b && $$("term-parent")?.value === "");
    check("only imported terms of the right kind", imported("term-domain").includes(UV + "Artifact") && !imported("term-domain").includes(UV + "relatesTo")
      && imported("term-parent").includes(UV + "relatesTo") && !imported("term-parent").includes(UV + "Artifact"));
    check("not itself", !Array.from($$("term-parent").options).some((o: any) => o.value === p));
    check("a term never approved has no warning about a release", !$$("links-breaking") && !$$("links-lost"));
    pick("term-domain", UV + "Artifact"); pick("term-range", "");
    const revision = (await last(p)).revision;
    $$("btn-do-links")?.click(); $$("btn-do-links")?.click(); // a double click
    check("the links are saved", await waitFor(() => !$$("dlg-links") && rv.detail?.id === p && rv.detail.revisions.length === revision + 1, 8000));
    await reopened(p);
    const saved = await last(p);
    check("once, and only the links changed", saved.revision === revision + 1 && saved.payload.domain === UV + "Artifact" && saved.payload.range === undefined && saved.payload.labels.fr === "SmokeLinkProperty");
    check("the notice names it", ($("notice-box").textContent ?? "") === `${t("links.done")} ${p} r${revision + 1}`);

    await open(a);
    check("a class has only a parent", !!$$("term-parent") && !$$("term-domain") && !$$("term-range"));
    pick("term-parent", b); $$("btn-do-links")?.click(); // b is below a
    check("a loop is refused, in the window", await waitFor(() => ($$("links-error")?.textContent ?? "").includes("loop"), 8000) && windowOpen("dlg-links"));
    check("nothing was written", (await last(a)).revision === 1);
    pick("term-parent", ""); $$("btn-do-links")?.click();
    check("no change makes no revision", await waitFor(() => !$$("dlg-links") && ($("notice-box").textContent ?? "") === t("links.unchanged"), 8000) && (await last(a)).revision === 1);
    await reopened(a);

    const approved = (await window.obai.api("GET", "/api/proposals")).find((s: any) => s.status === "approved");
    if (approved) {
      await open(approved.proposal);
      check("an approved term has the warning about a release", !!$$("links-breaking"));
      await close();
    }
    // a saved link to a deprecated term stays possible, for that link only (the plain smoke has no deprecated term)
    const all: any[] = await window.obai.api("GET", "/api/proposals");
    const child = all.find((s) => s.kind === "object_property" && s.status === "approved");
    const old = child ? (await last(child.proposal)).payload.domain : "";
    if (child && all.some((s) => s.proposal === old && s.status === "deprecated")) {
      out.deprecated = true;
      await open(child.proposal);
      const offered = (id: string): boolean => Array.from($$(id)?.options ?? []).some((o: any) => o.value === old);
      check("a saved link to a deprecated term is kept", $$("term-domain")?.value === old && !$$("links-lost"));
      check("control: no other link can be moved to it", !offered("term-range"));
      await close();
    }
    // an import that cannot be read: its saved link is kept, the others can be chosen, and the window says so
    const kept: Links = { parent: UV + "Artifact", domain: "", range: "" };
    const broken: LinkTargets = { states: await window.obai.api("GET", "/api/proposals"), external: [], unreadable: ["obuv 0.1.0"], saved: { ...kept } };
    const shownLink = linkSelects(kept, "class", broken)[0].querySelector("select") as HTMLSelectElement;
    check("a saved link that cannot be checked is kept", kept.parent === UV + "Artifact" && shownLink.value === kept.parent && (shownLink.selectedOptions[0]?.textContent ?? "").includes(t("links.unchecked")));
    check("the other terms are still listed", shownLink.options.length > 2 && (unreadableNote(broken) as HTMLElement).textContent!.includes("obuv 0.1.0"));
    const notSaved: Links = { ...kept };
    linkSelects(notSaved, "class", { ...broken, saved: undefined });
    check("control: it cannot be a new choice, or stay when every import can be read", notSaved.parent === "");
    const again: Links = { ...kept };
    linkSelects(again, "class", { ...broken, unreadable: [] });
    check("control: nor when every import can be read", again.parent === "" && unreadableNote({ ...broken, unreadable: [] }) === "");
    // a saved link that is no longer possible: it is named, not silently changed
    const gone = await make("SmokeLinkGone", { parent: "https://example.org/nowhere/X" });
    await showScreen("review", true);
    await open(gone);
    check("a link that is no longer possible is named", ($$("links-lost")?.textContent ?? "").includes("https://example.org/nowhere/X"));
    await close();
    check("closing changes nothing", (await last(gone)).revision === 1);
    for (const bad of ["/api/imports", "/api/proposals/P-0001/links?x=1", "/api/proposals/../links"]) {
      check(`not forwarded: ${bad}`, (await window.obai.api("POST", bad, {})).error === "path_not_allowed");
    }
  } catch (e) { failed.push(String(e)); }
  LANG = lang;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.detailId = null; setError(null);
  await showScreen("overview");
  return { ...out, failed, ok: failed.length === 0 };
};
// The window of a warning (BACKLOG 106, 70, 108), with made-up answers: Close does nothing, Continue sends once.
(window as any).smokeAnyway = async (): Promise<Record<string, any>> => {
  const failed: string[] = [], lang = LANG, real = continueAnyway;
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const sent: any[] = [], got: any[] = [];
  continueAnyway = async (a) => { sent.push(a); await sleep(150); return { status: "done-anyway" }; };
  try {
    LANG = "fr"; await showScreen("settings");
    check("an ordinary error is not a warning", askAnyway({ error: "conflict", message: "x" }, () => undefined) === false && !$$("dlg-anyway"));
    for (const kind of ["deprecation_note", "downloads", "blank_nodes"]) {
      const warned = { error: "conflict", message: "ENGINE TEXT " + kind, details: { warning: kind } };
      check(`${kind}: a window`, askAnyway(warned, (r) => { got.push(r); }) && windowOpen("dlg-anyway"));
      check(`${kind}: its texts, in French, and Close first`, ($$("anyway-text")?.textContent ?? "") === warned.message
        && ($$("dlg-anyway").textContent ?? "").includes(t("anyway." + kind)) && document.activeElement?.id === "dlg-anyway-close");
      $$("dlg-anyway-close")?.click(); await waitFor(() => !$$("dlg-anyway"));
      check(`${kind}: Close does nothing`, sent.length === 0 && got.length === 0);
      askAnyway(warned, (r) => { got.push(r); });
      $$("btn-do-anyway")?.click(); $$("btn-do-anyway")?.click(); // a double click
      check(`${kind}: Continue sends once`, await waitFor(() => got.length === 1 && !$$("dlg-anyway"), 3000) && sent.length === 1 && sent[0].warning === kind);
      sent.length = 0; got.length = 0;
    }
    check("main sends nothing that is not waiting", (await window.obai.continueAnyway({ warning: "downloads" })).error === "invalid_request");
  } catch (e) { failed.push(String(e)); }
  continueAnyway = real; LANG = lang;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};
// BACKLOG 106 with the real engine (approvals smoke): the signed note names an address; registering it warns first.
(window as any).smokeNoteAddress = async (address: string): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const count = async (): Promise<number> => (await window.obai.api("GET", "/api/sources")).sources.length;
  try {
    await showScreen("sources");
    const before = await count();
    regForm.url = address; regForm.lead = true;
    await doRegister("url");
    check("a warning window, naming the address", await waitFor(() => windowOpen("dlg-anyway") && ($$("anyway-text")?.textContent ?? "").includes(address), 8000));
    $$("dlg-anyway-close")?.click(); await waitFor(() => !$$("dlg-anyway"));
    check("closed: nothing registered", (await count()) === before);
    await doRegister("url");
    await waitFor(() => windowOpen("dlg-anyway"), 8000);
    $$("btn-do-anyway")?.click();
    check("continued: registered as a lead", await waitFor(() => regLast?.status === "lead", 8000) && (await count()) === before + 1);
  } catch (e) { failed.push(String(e)); }
  regForm.url = ""; regForm.lead = false;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};
// Import a vocabulary into a project without one; main gives the file in place of the native dialog.
(window as any).smokeVocabulary = async (): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const error = (): string => $$("import-error")?.textContent ?? "";
  const fill = (...values: string[]): void => Array.from(document.querySelectorAll("#dlg-import input[type=text]")).forEach((n, i) => setInput(n, values[i]));
  const open = async (): Promise<void> => {
    $$("btn-import")?.click();
    check("the window opens", await waitFor(() => windowOpen("dlg-import")));
  };
  try {
    await showScreen("sources");
    check("control: no import, no problem", (importsData?.lock ?? []).length === 0 && (importsData?.problems ?? []).length === 0);
    // the window is closed before the answer, then opened again (BACKLOG 98), with made-up answers
    const real = sendImport, field = (): string => (document.querySelector("#dlg-import input[type=text]") as HTMLInputElement | null)?.value ?? "";
    let answer: ((r: any) => void) | null = null, sent = 0;
    sendImport = () => { sent += 1; return new Promise((res) => { answer = res; }); };
    const held = async (): Promise<void> => {
      answer = null; $$("btn-do-import")?.click(); $$("btn-do-import")?.click(); // a double click
      check("it is sent once", (await waitFor(() => !!answer)) && sent === 1); sent = 0;
      $$("dlg-import-close")?.click(); await waitFor(() => !$$("dlg-import"));
      $$("btn-import")?.click(); await sleep(250);
      check("the window waits for the answer, and says so", !windowOpen("dlg-import") && $("notice-box").textContent === t("import.wait"));
    };
    try {
      await open(); fill("late", "1.0", "CC0-1.0"); await held();
      answer!({ error: "conflict", message: "HELD BACK" });
      check("after a refusal, it opens with its text", (await waitFor(() => windowOpen("dlg-import"))) && field() === "late" && vocabulary.id === "late");
      check("and the refusal is on the page", lastError?.error === "conflict" && ($("error-box").textContent ?? "").includes("HELD BACK") && $("notice-box").textContent !== t("import.wait"));
      await held(); answer!({ cancelled: true });
      check("after a cancelled choice, it opens with its text, and no message is left", (await waitFor(() => windowOpen("dlg-import"))) && field() === "late" && $("notice-box").textContent !== t("import.wait"));
      await held(); answer!({ import: "late", version: "1.0", status: "added" });
      check("after an import, it opens empty", (await waitFor(() => windowOpen("dlg-import"))) && field() === "" && vocabulary.id === "" && ($("notice-box").textContent ?? "").includes("late 1.0"));
      $$("dlg-import-close")?.click(); await waitFor(() => !$$("dlg-import"));
    } finally { sendImport = real; }
    check("nothing was really imported", (await window.obai.api("GET", "/api/imports")).lock.length === 0);
    await open();
    $$("btn-do-import")?.click();
    check("everything is needed", error() === t("import.missing"));
    fill("Not An ID", "1.0", "CC0-1.0"); $$("btn-do-import")?.click();
    check("a refusal is shown in the window", await waitFor(() => error().startsWith("schema_validation")) && windowOpen("dlg-import"));
    fill("vocab", "1.0", "CC0-1.0"); $$("btn-do-import")?.click(); $$("btn-do-import")?.click(); // a double click
    check("it is imported", await waitFor(() => !$$("dlg-import") && (importsData?.lock ?? []).length === 1 && !!$$("btn-inv-vocab"), 8000));
    check("once, as an import", importsData?.lock?.[0]?.id === "vocab" && importsData.lock[0].role === "import" && importsData.lock[0].license === "CC0-1.0");
    check("the next step is said", ($("notice-box").textContent ?? "").includes(t("import.design")));
    check("the form is empty again", vocabulary.id === "" && vocabulary.license === "");
    const terms = await window.obai.api("GET", "/api/imports/terms");
    check("its terms can be used", !isErr(terms) && terms.unreadable.length === 0 && terms.terms.length === 1 && terms.terms[0].iri === "https://example.org/vocab/Thing" && terms.terms[0].kind === "class" && terms.terms[0].labels.fr === "chose");
    await open(); fill("vocab", "2.0", "CC0-1.0"); $$("btn-do-import")?.click();
    check("the same ID is refused", await waitFor(() => error().startsWith("conflict")));
    $$("import-replace").click(); $$("btn-do-import")?.click();
    check("unless it is replaced", await waitFor(() => !$$("dlg-import") && importsData?.lock?.[0]?.version === "2.0", 8000) && importsData.lock.length === 1);
    // BACKLOG 108: the same file under another ID names the same blank node
    await open(); fill("vocab-two", "1.0", "CC0-1.0"); $$("btn-do-import")?.click();
    check("a warning about blank nodes", await waitFor(() => windowOpen("dlg-anyway") && ($$("anyway-text")?.textContent ?? "").includes("_:r"), 8000) && !windowOpen("dlg-import"));
    $$("dlg-anyway-close")?.click(); await waitFor(() => !$$("dlg-anyway"));
    check("closed: nothing imported, and the draft is kept", (await window.obai.api("GET", "/api/imports")).lock.length === 1 && vocabulary.id === "vocab-two");
    await open(); $$("btn-do-import")?.click();
    await waitFor(() => windowOpen("dlg-anyway"), 8000);
    $$("btn-do-anyway")?.click();
    check("continued: imported, and the screen keeps the warning", await waitFor(() => importsData?.lock?.length === 2 && !!$$("imports-warnings"), 8000)
      && ($$("imports-warnings").textContent ?? "").includes("vocab-two") && vocabulary.id === "");
  } catch (e) { failed.push(String(e)); }
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  setError(null);
  return { failed, ok: failed.length === 0 };
};
(window as any).smokeAddTermNoSource = async (): Promise<boolean> => {
  await showScreen("review");
  document.getElementById("btn-add-term")?.click();
  const told = await waitFor(() => !!document.getElementById("term-no-source") && !document.getElementById("term-source"));
  document.getElementById("btn-term-sources")?.click();
  return told && (await waitFor(() => currentScreen === "sources" && !dialogOpen()));
};
(window as any).smokeAddTerm = async (): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const out: Record<string, any> = {};
  // a failure also says which windows were there, and the form's error (a wrong window, or no answer yet?)
  const check = (what: string, ok: boolean): void => { if (!ok) { failed.push(what); (out.seen ??= {})[what] = {
    windows: Array.from(document.querySelectorAll("dialog.app-dialog")).map((d: any) => `${d.id} ${d.open ? "open" : "closed"}`), error: error() }; } };
  const $$ = (id: string): any => document.getElementById(id);
  const pickValue = (id: string, value: string): void => { const s = $$(id); if (!s) { failed.push(`no ${id}`); return; } s.value = value; s.dispatchEvent(new Event("change")); };
  const field = (label: string): any => document.querySelector(`#dlg-add-term [aria-label="${label}"]`);
  const error = (): string => $$("add-term-error")?.textContent ?? "";
  const add = (): void => $$("btn-do-add-term")?.click();
  const open = async (): Promise<void> => { $$("btn-add-term")?.click(); check("the form opens", await waitFor(() => windowOpen("dlg-add-term"))); };
  const close = async (): Promise<void> => { $$("dlg-add-term-close")?.click(); check("the closed form has gone", await waitFor(() => !$$("dlg-add-term"))); };
  const options = (id: string): string[] => Array.from($$(id)?.options ?? []).map((o: any) => o.value).filter(Boolean);
  const lang = LANG;
  try {
    LANG = "fr"; termDraft = emptyTerm();
    rv.view = "list"; rv.f = { status: "approved", group: "", kind: "", q: "nothing-has-this-name", changes: false, sort: "id" }; // hides the new term
    await showScreen("review");
    const states = (): Promise<any> => window.obai.api("GET", "/api/proposals");
    const before: any[] = await states();
    // what the lists must show exactly. In the approvals smoke, a term was deprecated and another rejected before this.
    const live = (k: string): string => before.filter((s) => s.kind === k && LIVE_STATUSES.includes(s.status)).map((s) => s.proposal).sort().join();
    const classes = live("class"), props = live("object_property");
    // linked to terms of its own group, so that the group can be approved later (smokeProblems). That group has two
    // such classes in the plain smoke, and only one in the approvals smoke.
    const own = classes.split(",").filter((id) => before.some((s) => s.proposal === id && s.group === "terms/core"));
    const from = own[0], to = own[1] ?? own[0];
    check("the plain check uses two classes", own.length >= 2 || before.some((s) => s.status === "deprecated"));
    const shownIn = (id: string): string => options(id).filter((v) => v.startsWith("P-")).sort().join(); // imported terms: smokeLinks
    check("the project has two live classes and a live property", classes.split(",").length >= 2 && !!from && !!props);
    if (before.some((s) => s.status === "deprecated")) check("control: a rejected term too", before.some((s) => s.status === "rejected"));
    out.not_live = before.filter((s) => !LIVE_STATUSES.includes(s.status)).map((s) => `${s.proposal} ${s.status}`);
    await open();
    add();
    check("everything missing is listed", [t("addterm.name"), `${t("review.label")} (FR)`, `${t("review.definition")} (EN)`, t("addterm.supporting")].every((x) => error().includes(x)));
    setInput(field(t("addterm.name")), "not a name");
    for (const l of ["EN", "FR"]) { setInput(field(`${t("review.label")} (${l})`), `smoke link ${l}`); setInput(field(`${t("review.definition")} (${l})`), `Smoke definition ${l}.`); }

    pickValue("term-source", "SRC-002");
    check("a source that may not be quoted says so", await waitFor(() => !!$$("term-not-quotable")));
    check("it shows no text and no search", document.querySelectorAll("#term-passages .passage").length === 0 && !$$("term-search") && document.querySelectorAll("#term-passages [data-block]").length > 0);
    pickValue("term-source", "SRC-001");
    check("a source that may be quoted shows its text", await waitFor(() => document.querySelectorAll("#term-passages .passage").length > 1));
    const all = document.querySelectorAll("#term-passages [data-block]").length;
    setInput($$("term-search"), "fictional"); $$("btn-term-search")?.click();
    check("the search narrows the list", await waitFor(() => { const n = document.querySelectorAll("#term-passages [data-block]").length; return n > 0 && n < all; }));
    check("the search keeps its text", $$("term-search")?.value === "fictional");
    (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
    check("a passage is chosen once", termDraft.evidence.length === 1 && (document.querySelector("#term-passages [data-block]") as HTMLButtonElement).disabled);
    const relation = (): any => document.querySelector("#term-evidence select");
    relation().value = "context"; relation().dispatchEvent(new Event("change")); add();
    check("a supporting passage is needed", error().includes(t("addterm.supporting")) && !error().includes(t("addterm.name")));
    relation().value = "supports"; relation().dispatchEvent(new Event("change"));

    check("a class has no domain or range, and only live classes as a parent", !$$("term-domain") && !$$("term-range") && shownIn("term-parent") === classes);
    pickValue("term-kind", "object_property");
    check("a property has them, with only live classes, and live properties as a parent", shownIn("term-domain") === classes && shownIn("term-range") === classes && shownIn("term-parent") === props);
    pickValue("term-domain", from);
    pickValue("term-kind", "class");
    check("a class keeps no hidden domain", termDraft.domain === "" && !$$("term-domain"));
    pickValue("term-kind", "object_property"); pickValue("term-domain", from); pickValue("term-range", to);

    add();
    check("the engine's refusal is shown in the form", await waitFor(() => error().startsWith("schema_validation")) && !!$$("dlg-add-term"));
    await close();
    check("closing adds nothing", (await states()).length === before.length);
    await open();
    check("the text is kept", field(t("addterm.name"))?.value === "not a name" && $$("term-kind")?.value === "object_property" && $$("term-range")?.value === to
      && document.querySelectorAll("#term-evidence select").length === 1);
    setInput(field(t("addterm.name")), "smokeLink");
    add(); add(); // a double click
    check("the form closes", await waitFor(() => !$$("dlg-add-term"), 8000));
    check("the new term is open and listed", await waitFor(() => rv.detail?.revisions?.length === 1 && items().some((i) => i.id === rv.detailId && i.name === "smokeLink"), 8000));
    await sleep(300);
    const after: any[] = await states();
    const made = after.filter((s) => !before.some((b) => b.proposal === s.proposal));
    check("one term, only proposed", made.length === 1 && made[0].name === "smokeLink" && made[0].status === "proposed" && made[0].term_id === null && made[0].group === "terms/core");
    const last = rv.detail?.revisions?.[0];
    check("its links and evidence", last?.payload?.domain === from && last?.payload?.range === to && last?.evidence?.length === 1 && last?.evidence?.[0]?.anchor?.source === "SRC-001");
    check("the notice names it", ($("notice-box").textContent ?? "") === `${t("addterm.done")} ${made[0]?.proposal}`);
    check("the form is empty again", JSON.stringify(termDraft) === JSON.stringify(emptyTerm()));
    await open(); setInput(field(t("addterm.name")), "SMOKELINK"); // the same name in capitals
    for (const l of ["EN", "FR"]) { setInput(field(`${t("review.label")} (${l})`), "x"); setInput(field(`${t("review.definition")} (${l})`), "x"); }
    termDraft.evidence = [{ source: "SRC-001", block: last?.evidence?.[0]?.anchor?.locator?.block, relation: "supports" }];
    add();
    check("a name in use is refused", await waitFor(() => error().startsWith("conflict")));
    await close();
    for (const bad of ["/api/sources/SRC-001/passages", "/api/sources/SRC-001/passages?offset=0&limit=10&q=&x=1", "/api/sources/../passages?offset=0&limit=10&q=",
      "/api/sources/SRC-001/passages?offset=0&limit=999&q="]) {
      check(`not forwarded: ${bad}`, (await window.obai.api("GET", bad)).error === "path_not_allowed");
    }
    check("accents and signs in a search are forwarded", !isErr(await window.obai.api("GET", `/api/sources/SRC-001/passages?offset=0&limit=10&q=${encodeURIComponent("é (a) & b? 100% #漢")}`)));
  } catch (e) { failed.push(String(e)); }
  LANG = lang; termDraft = emptyTerm();
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.detailId = null; setError(null);
  await showScreen("overview");
  return { ...out, failed, ok: failed.length === 0 };
};

// A group that cannot be approved yet (BACKLOG 87), with the real buttons. `signer`: a stand-in key is enrolled, so
// the Approve button can be available. The approvals part then approves the group for real, and main checks it.
(window as any).smokeProblems = async (signer: boolean): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const out: Record<string, any> = {};
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const lang = LANG;
  const listed = (): string[] => (review?.problems ?? []).map((p: any) => `${p.proposal}:${p.code}:${p.field}`);
  const rows = (): string[] => Array.from(document.querySelectorAll("#group-problems li")).map((x) => x.textContent ?? "");
  const approve = (): any => $$("btn-approve-group");
  const fix = (pid: string, key: string): any => Array.from(document.querySelectorAll("#group-problems button"))
    .find((b) => b.textContent === `${t(key)} (${pid})`);
  const last = async (pid: string): Promise<any> => { const p = await window.obai.api("GET", `/api/proposals/${pid}`); return p.revisions[p.revisions.length - 1]; };
  const refresh = async (): Promise<void> => { await showScreen("overview"); await showScreen("review"); };
  // BACKLOG 91: where the page and the focus are
  const inView = (e: Element | null | undefined): boolean => { if (!e) return false; const r = e.getBoundingClientRect(); return r.height > 0 && r.top >= 0 && r.bottom <= innerHeight; };
  const atTop = (id: string): boolean => { // below the messages, which stay at the top
    const r = $$(id)?.getBoundingClientRect(), m = $("messages").getBoundingClientRect();
    return !!r && r.top >= (m.height ? m.bottom - 1 : 0) && r.top < innerHeight / 2;
  };
  const focused = (): string => document.activeElement?.id ?? "";
  const toEnd = async (): Promise<void> => { window.scrollTo(0, document.documentElement.scrollHeight); await sleep(150); };
  try {
    LANG = "fr"; rv.view = "list"; rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.detailId = null; rv.sel.clear();
    await showScreen("review");
    check("control: no problem before", !!review && listed().length === 0 && !$$("group-problems"));
    check("control: Approve is available only with a key", !!approve() && approve().disabled === !signer);
    const make = async (name: string, more: any, evidence: any[]): Promise<string> => {
      const r = await window.obai.api("POST", "/api/proposals", { payload: { kind: "class", name, labels: { en: name }, definitions: { en: "A.", fr: "Un." }, ...more }, evidence, group: "terms/core", request_id: uid() });
      if (isErr(r)) failed.push(`${name}: ${r.message}`);
      return r.proposal;
    };
    const fr = { labels: { en: "Smoke", fr: "Fumée" } };
    const quote = [{ source: "SRC-001", block: 4, relation: "supports" }];
    const other = await window.obai.api("POST", "/api/proposals", { payload: { kind: "class", name: "SmokeElsewhere", ...fr, definitions: { en: "A.", fr: "Un." } }, evidence: quote, group: "terms/smoke", request_id: uid() });
    const a = await make("SmokeIncomplete", {}, []), b = await make("SmokeLinked", { ...fr, parent: other.proposal }, quote);
    const c = await make("SmokeLinkedToo", { ...fr, parent: other.proposal }, quote);
    await refresh();
    check("each problem is listed", listed().sort().join() === [`${a}:missing:labels.fr`, `${a}:missing:evidence`, `${b}:not_approved:parent`, `${c}:not_approved:parent`].sort().join());
    const shown = rows().join("\n");
    check("with its term and its reason, in French", rows().length === 4 && shown.includes(`${a} SmokeIncomplete`) && shown.includes(`${t("problem.code.missing")} ${t("addterm.evidence")}`)
      && shown.includes(`${t("problem.code.missing")} ${t("review.label")} (FR)`) && shown.includes(`${t("problem.code.not_approved")} ${t("addterm.parent")} (${other.proposal})`));
    check("Approve is not available", approve()?.disabled === true);

    check("control: the cursor is on another term of the list", rv.cur === 0 && curItem()?.id !== c && items().some((i) => i.id === c));
    await toEnd();
    const twice = fix(c, "problem.remove_link");
    check("control: its button is in view, and no term is open", inView(twice) && !$$("detail"));
    twice?.click(); twice?.click(); // a double click
    check("the link is removed with no filter too", await waitFor(() => rv.detail?.id === c && listed().length === 3, 8000));
    await sleep(300);
    check("after a change from the list, the page stays at the list, with no button in focus", inView($$("fix-0")) && focused() === "group-problems" && !!$$("detail") && !atTop("detail"));
    check("once, with no error", (await last(c)).revision === 2 && (await last(c)).payload.parent === undefined && $("error-box").hidden === true);
    check("the cursor is on the term that is open", curItem()?.id === c);

    rv.f = { status: "", group: "terms/smoke", kind: "object_property", q: "", changes: true, sort: "id" }; // hides both terms
    await showScreen("review", true);
    check("control: the filters hide them", !items().some((i) => i.id === a || i.id === b));
    fix(b, "problem.remove_link")?.click();
    check("the link is removed and the term is shown", await waitFor(() => rv.detail?.id === b && items().some((i) => i.id === b) && listed().length === 2, 8000));
    await sleep(300);
    check("the cursor is on it", curItem()?.id === b);
    const linked = await last(b);
    check("only the link changed", linked.revision === 2 && linked.payload.parent === undefined && linked.payload.labels.fr === fr.labels.fr && linked.evidence.length === 1);

    await toEnd();
    check("control: its button is in view, and the field to complete is not", inView(fix(a, "problem.open")) && !inView($$("edit-label-fr")));
    fix(a, "problem.open")?.click();
    check("the incomplete term opens", await waitFor(() => rv.detail?.id === a && !!$$("edit-label-fr") && !!$$("btn-add-evidence"), 8000));
    await sleep(300);
    check("the cursor follows", curItem()?.id === a);
    check("the page shows the term, and the focus is in the field to complete", atTop("detail") && inView($$("edit-label-fr")) && focused() === "edit-label-fr");
    setInput($$("edit-label-fr"), "Fumée incomplète"); // typed, and not saved yet
    $$("btn-add-evidence")?.click();
    check("the evidence form opens", await waitFor(() => windowOpen("dlg-add-evidence") && !!$$("term-source")));
    $$("btn-do-add-evidence")?.click();
    check("a passage is needed", ($$("add-evidence-error")?.textContent ?? "") === t("addev.none"));
    const sel = $$("term-source"); sel.value = "SRC-001"; sel.dispatchEvent(new Event("change"));
    check("the passages are shown", await waitFor(() => document.querySelectorAll("#term-passages [data-block]").length > 1));
    (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
    check("the Add a term form stays empty", JSON.stringify(termDraft) === JSON.stringify(emptyTerm()));
    $$("btn-do-add-evidence")?.click(); $$("btn-do-add-evidence")?.click(); // a double click
    check("the evidence is added and the term is shown", await waitFor(() => !$$("dlg-add-evidence") && rv.detail?.id === a && rv.detail.revisions.length === 2 && !!$$("ev-0"), 8000));
    await sleep(300);
    const proved = await last(a);
    check("once, and only the evidence changed", proved.revision === 2 && proved.evidence.length === 1 && proved.evidence[0].anchor.source === "SRC-001" && proved.payload.labels.fr === undefined);
    check("the page shows the term and its new evidence, with no button in focus", atTop("detail") && inView($$("ev-0")) && focused() === "detail");
    check("the notice names it", ($("notice-box").textContent ?? "") === `${t("addev.done")} ${a} r2`);
    check("the text not saved yet is kept", $$("edit-label-fr")?.value === "Fumée incomplète");
    check("one problem is left", listed().join() === `${a}:missing:labels.fr` && approve()?.disabled === true);
    $$("btn-save-revision")?.click();
    check("then none, and Approve is as before", await waitFor(() => listed().length === 0 && !$$("group-problems") && !!approve() && approve().disabled === !signer, 8000));
    // 91: the last problem is solved from the list, evidence is added from the list, and the tree opens a term
    const d = await make("SmokeLastLink", { ...fr, parent: other.proposal }, []);
    await refresh(); await toEnd();
    check("control: two problems are back", listed().sort().join() === [`${d}:missing:evidence`, `${d}:not_approved:parent`].sort().join() && inView(fix(d, "addev.open")));
    fix(d, "addev.open")?.click();
    check("the form opens from the list", await waitFor(() => windowOpen("dlg-add-evidence") && !!$$("term-source")));
    const from = $$("term-source"); from.value = "SRC-001"; from.dispatchEvent(new Event("change"));
    await waitFor(() => document.querySelectorAll("#term-passages [data-block]").length > 1);
    (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
    $$("btn-do-add-evidence")?.click();
    check("evidence is added", await waitFor(() => !$$("dlg-add-evidence") && listed().join() === `${d}:not_approved:parent` && rv.detail?.id === d, 8000));
    await sleep(300);
    check("evidence added from the list: the page stays at the list", inView($$("fix-0")) && focused() === "group-problems");
    fix(d, "problem.remove_link")?.click();
    check("no problem is left", await waitFor(() => listed().length === 0 && !$$("group-problems") && rv.detail?.id === d, 8000));
    await sleep(300);
    check("the page is at the approval, and Approve is not in focus", inView($$("btn-approve-group")) && focused() === "group-digest");
    $$("group-digest")?.blur();
    check("it takes the focus only once", !$$("group-digest")?.hasAttribute("tabindex"));
    rv.view = "tree"; rv.scope = "preview"; await showScreen("review", true);
    const inTree = Array.from(document.querySelectorAll("#tree-classes button")).find((x) => (x.textContent ?? "").includes(d)) as HTMLElement | undefined;
    inTree?.click();
    check("the tree opens a term", !!inTree && (await waitFor(() => rv.view === "list" && rv.detail?.id === d && !!$$("detail"), 8000)));
    await sleep(300);
    check("the page shows it", atTop("detail") && focused() === "detail" && ($$("detail")?.getAttribute("aria-label") ?? "").includes(d));

    check("all the changes are there", (await last(a)).payload.labels.fr === "Fumée incomplète" && (await last(a)).evidence.length === 1);
    for (const bad of ["/api/proposals/P-0001/evidence?x=1", "/api/proposals/../evidence", "/api/proposals/P-0001/evidence/x"]) {
      check(`not forwarded: ${bad}`, (await window.obai.api("POST", bad, {})).error === "path_not_allowed");
    }
    Object.assign(out, { terms: [a, b, c] });
  } catch (e) { failed.push(String(e)); }
  LANG = lang;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.detailId = null; setError(null);
  await showScreen("overview");
  return { ...out, failed, ok: failed.length === 0 };
};

// The buttons of a detail act on the term it shows (BACKLOG 88), with the real buttons. Each case first checks that the
// cursor or the ticked rows are on another term. With a stand-in key, one rejection and one deprecation are signed;
// main counts the signatures.
(window as any).smokeDetail = async (signer: boolean): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const lang = LANG;
  const text = (id: string): string => $$(id)?.textContent ?? "";
  const close = async (id: string): Promise<void> => { $$(id + "-close")?.click(); check(`${id} closes`, await waitFor(() => !$$(id))); }; // it leaves the page a little later
  const state = async (pid: string): Promise<any> => (await window.obai.api("GET", "/api/proposals")).find((s: any) => s.proposal === pid);
  const splits = async (what: string, pid: string, label: string): Promise<void> => {
    $$("btn-split")?.click();
    const first = document.querySelector("#dlg-split .subcard input[lang=en]") as HTMLInputElement | null;
    check(`Split, ${what}`, text("dlg-split").includes(`${t("review.split_note")} ${pid} (`) && first?.value === label);
    await close("dlg-split");
  };
  const rejects = async (what: string, start: () => void, pid: string): Promise<void> => {
    check(`control: no window yet, ${what}`, !$$("dlg-reject"));
    start();
    await waitFor(() => windowOpen("dlg-reject"));
    const listed = Array.from(document.querySelectorAll("#dlg-reject li")).map((x) => (x.textContent ?? "").split(" ")[0]);
    check(`Reject, ${what}`, listed.join() === pid);
    await close("dlg-reject");
  };
  try {
    LANG = "fr"; rv.view = "list"; reviewerMem = "Smoke Reviewer"; // the page was loaded again
    rv.f = { status: "", group: "terms/detail", kind: "", q: "", changes: false, sort: "id" }; rv.offset = 0; rv.cur = 0; rv.detailId = null; rv.sel.clear();
    const make = async (name: string): Promise<string> => (await window.obai.api("POST", "/api/proposals", {
      payload: { kind: "class", name, labels: { en: name + " EN", fr: name + " FR" }, definitions: { en: "A.", fr: "Un." } },
      evidence: [{ source: "SRC-001", block: 4, relation: "supports" }], group: "terms/detail", request_id: uid() })).proposal;
    const a = await make("DetailShown"), b = await make("DetailCursor"), c = await make("DetailTicked");
    await showScreen("review");
    check("control: the three terms are listed", items().map((i) => i.id).join() === [a, b, c].join());
    const open = async (pid: string): Promise<void> => { $$("row-" + pid)?.click(); check(`${pid} opens`, await waitFor(() => rv.detail?.id === pid && text("detail").includes(pid))); await sleep(100); };
    const tick = (pid: string): void => { ($$("row-" + pid)?.querySelector("input[type=checkbox]") as HTMLElement | null)?.click(); };

    await open(a);
    press("j"); await waitFor(() => rv.cur === 1);
    check("control: the cursor is on another term", curItem()?.id === b && rv.detailId === a && text("detail").includes(`${a} DetailShown`));
    await splits("cursor on another term", a, "DetailShown EN");
    if (signer) await rejects("cursor on another term", () => $$("btn-reject")?.click(), a);
    tick(c);
    check("control: another term is ticked", [...rv.sel].join() === c);
    await splits("another term ticked", a, "DetailShown EN");
    if (signer) {
      await rejects("another term ticked", () => $$("btn-reject")?.click(), a);
      await rejects("list bar, a ticked row", () => $$("btn-reject-top")?.click(), c);
    } else check("control: no key, no Reject or Deprecate", $$("btn-reject")?.disabled === true && $$("btn-deprecate")?.disabled === true);
    await rejects("keyboard, a ticked row", () => press("r"), c);
    tick(c);
    await rejects("keyboard, the cursor", () => press("r"), b);

    rv.f.status = "rejected"; await showScreen("review", true);
    check("control: a filter hides every term", items().length === 0 && curItem() === null);
    check("the detail still shows its term", text("detail").includes(`${a} DetailShown`) && text("detail").includes(tv("pstatus.", "proposed")) && text("detail").includes("terms/detail"));
    await splits("hidden by a filter", a, "DetailShown EN");
    if (signer) await rejects("hidden by a filter", () => $$("btn-reject")?.click(), a);
    rv.f.status = ""; await showScreen("review", true);

    // another term is opened, and the old detail is still on screen while it loads
    const loading = (pid: string): void => { $$("row-" + pid)?.click(); check("control: the other term is loading, the old one is on screen", rv.detailId === pid && !rv.detail && text("detail").includes(`${a} DetailShown`)); };
    await open(a);
    loading(b);
    await splits("while another term loads", a, "DetailShown EN");
    check("the other term opens", await waitFor(() => rv.detail?.id === b && text("detail").includes(`${b} DetailCursor`)));
    if (signer) { await open(a); await rejects("while another term loads", () => { loading(b); $$("btn-reject")?.click(); }, a); }
    await open(a);
    setInput($$("edit-label-fr"), "Texte de A");
    loading(b);
    $$("btn-save-revision")?.click();
    check("Save, while another term loads", await waitFor(() => rv.detail?.id === a && rv.detail.revisions.length === 2, 8000));
    await sleep(300);
    const sa = await state(a), sb = await state(b);
    check("only the term shown is changed", sa.latest_revision === 2 && sa.labels.fr === "Texte de A" && sb.latest_revision === 1 && sb.labels.fr === "DetailCursor FR");
    await open(a);
    setInput($$("note-text"), "note for A");
    loading(b);
    $$("btn-add-note")?.click();
    check("a note, while another term loads", await waitFor(() => rv.detail?.id === a && rv.notes.length === 1, 8000));
    await sleep(300);
    check("only the term shown gets it", (await state(a)).notes === 1 && (await state(b)).notes === 0);
    await open(a);
    const slow = loadDetail(b);
    await renderScreen();
    check("a screen drawn meanwhile shows no term under another name", rv.detailId === b && (rv.detail?.id === b || !$$("detail")));
    const newer = loadDetail(c);
    await slow; await newer;
    check("the last term asked for is shown", rv.detailId === c && rv.detail?.id === c && rv.edit?.labels.en === "DetailTicked EN" && text("detail").includes(`${c} DetailTicked`));

    if (signer) {
      await open(a);
      press("j"); await waitFor(() => rv.cur === 1);
      tick(c);
      check("control: the cursor and the ticked row are on other terms", curItem()?.id === b && [...rv.sel].join() === c && rv.detail?.id === a);
      $$("btn-reject")?.click();
      await waitFor(() => windowOpen("dlg-reject"));
      setInput($$("reject-reason"), "smoke: the term shown");
      $$("btn-do-reject")?.click();
      check("the rejection is signed", await waitFor(() => !$$("dlg-reject") && text("detail").includes(tv("pstatus.", "rejected")), 8000));
      check("only the term shown is rejected", [(await state(a)).status, (await state(b)).status, (await state(c)).status].join() === "rejected,proposed,proposed");
      check("the other row stays ticked", [...rv.sel].join() === c);
      rv.sel.clear();

      rv.f = { status: "approved", group: "terms/core", kind: "", q: "", changes: false, sort: "id" }; rv.cur = 0; rv.detailId = null;
      await showScreen("review", true);
      const [x, y] = items();
      check("control: two approved terms", !!x?.term_id && !!y?.term_id && x.term_id !== y.term_id);
      await open(x.id);
      press("j"); await waitFor(() => rv.cur === 1);
      const deprecates = async (what: string): Promise<void> => {
        check(`control: Deprecate, ${what}`, curItem()?.id !== x.id && rv.detail?.id === x.id && $$("btn-deprecate")?.disabled === false);
        $$("btn-deprecate")?.click();
        await waitFor(() => windowOpen("dlg-deprecate"));
        check(`Deprecate, ${what}`, Array.from(document.querySelectorAll("#dlg-deprecate p")).some((p) => p.textContent === `${x.term_id} · ${x.name}`));
      };
      await deprecates("cursor on another term"); await close("dlg-deprecate");
      rv.f.status = "rejected"; await showScreen("review", true);
      await deprecates("hidden by a filter");
      setInput($$("dep-note"), "smoke: the term shown");
      $$("btn-do-deprecate")?.click();
      check("the deprecation is signed", await waitFor(() => !$$("dlg-deprecate") && text("detail").includes(tv("pstatus.", "deprecated")), 8000));
      check("only the term shown is deprecated", (await state(x.id)).status === "deprecated" && (await state(y.id)).status === "approved");
    }
    check("no error is shown", $("error-box").hidden === true);
  } catch (e) { failed.push(String(e)); }
  LANG = lang;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }; rv.cur = 0; rv.detailId = null; rv.sel.clear(); setError(null);
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};

// An answer that comes after its window was closed (BACKLOG 98). The answers are made up and held back, so these
// requests do not reach the engine. `seen` says what was there when a check failed.
(window as any).smokeLate = async (): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const out: Record<string, any> = {};
  const $$ = (id: string): any => document.getElementById(id);
  const pageError = (): string => ($("error-box").hidden ? "" : $("error-box").textContent ?? "");
  const notice = (): string => ($("notice-box").hidden ? "" : $("notice-box").textContent ?? "");
  const check = (what: string, ok: boolean): void => { if (!ok) { failed.push(what); (out.seen ??= {})[what] = {
    windows: Array.from(document.querySelectorAll("dialog.app-dialog")).map((d: any) => `${d.id} ${d.open ? "open" : "closed"}`),
    term_error: $$("add-term-error")?.textContent ?? "", page_error: pageError(), notice: notice() }; } };
  const lang = LANG, real = sendForm, filters = { ...rv.f };
  const REFUSAL = { error: "schema_validation", message: "smoke refusal" };
  const told = (): boolean => pageError().includes(REFUSAL.message);
  let sent = 0, answer: (r: any) => void = () => undefined;
  const hold = (): void => { sent = 0; sendForm = () => { sent += 1; return new Promise((r) => { answer = r; }); }; };
  const closes = async (id: string): Promise<void> => { $$(id + "-close")?.click(); check(`${id} closes`, await waitFor(() => !$$(id))); };
  const field = (key: string): any => document.querySelector(`#dlg-add-term [aria-label="${t(key)}"]`);
  const add = (): void => $$("btn-do-add-term")?.click();
  const termError = (): string => $$("add-term-error")?.textContent ?? "";
  const reopen = (): void => $$("btn-add-term")?.click();
  const fill = async (name: string): Promise<void> => {
    setError(null); termDraft = emptyTerm(); await showScreen("review"); reopen();
    check(`the form opens for ${name}`, await waitFor(() => windowOpen("dlg-add-term")));
    setInput(field("addterm.name"), name);
    for (const l of ["en", "fr"] as const) { termDraft.labels[l] = "x"; termDraft.definitions[l] = "x"; }
    termDraft.evidence = [{ source: "SRC-001", block: 1, relation: "supports" }];
    hold();
  };
  // a refusal: in the window while it is open (control), and on the page when it was closed
  const refusals = async (what: string, id: string, button: string, problem: string, open: () => Promise<void>): Promise<void> => {
    await open(); hold(); $$(button)?.click();
    check(`${what}: sent`, sent === 1);
    answer(REFUSAL);
    check(`${what}: control: shown in its open window, and not on the page`, await waitFor(() => ($$(problem)?.textContent ?? "").includes(REFUSAL.message)) && !told());
    $$(button)?.click();
    check(`${what}: it can be sent again`, sent === 2);
    await closes(id);
    check(`${what}: nothing is said before the answer`, !told());
    answer(REFUSAL);
    check(`${what}: shown on the page when its window is closed`, (await waitFor(told)) && !dialogOpen());
    setError(null);
  };
  try {
    LANG = "fr";
    const pid = (await window.obai.api("GET", "/api/proposals")).find((s: any) => s.status === "proposed")?.proposal;
    check("there is a proposed term", !!pid);

    await fill("lateAdded"); add(); add(); // a double click
    check("the term is sent once", sent === 1);
    await closes("dlg-add-term"); reopen(); reopen(); await sleep(600);
    check("the form waits for the answer, and says so", !windowOpen("dlg-add-term") && notice() === t("addterm.wait"));
    answer({ proposal: pid });
    check("then it opens", await waitFor(() => windowOpen("dlg-add-term"))); await sleep(600);
    check("it is empty", field("addterm.name")?.value === "" && document.querySelectorAll("dialog.app-dialog").length === 1);
    check("the notice names the term", notice() === `${t("addterm.done")} ${pid}`);
    setInput(field("addterm.name"), "typed"); add();
    check("what is typed in it is used", termDraft.name === "typed" && termError().startsWith(t("addterm.missing")) && !termError().includes(t("addterm.name")));
    check("nothing else is sent", sent === 1);
    await closes("dlg-add-term");

    await fill("lateRefused"); add(); await closes("dlg-add-term"); reopen(); await sleep(400);
    answer(REFUSAL);
    check("after a refusal, the form opens with its text and the reason", (await waitFor(() => windowOpen("dlg-add-term")))
      && field("addterm.name")?.value === "lateRefused" && termDraft.name === "lateRefused" && termError().includes(REFUSAL.message));
    check("the page says it too, and nothing waits any more", told() && notice() === "");
    add(); check("the term can be sent again", sent === 2);
    answer({ proposal: pid });
    check("then the old refusal is gone", (await waitFor(() => !$$("dlg-add-term"))) && pageError() === "" && notice() === `${t("addterm.done")} ${pid}`);
    await sleep(600);

    await fill("lateLeft"); add(); await closes("dlg-add-term"); reopen(); await sleep(200);
    await showScreen("sources"); answer(REFUSAL); await sleep(600);
    check("the form does not open on another screen", currentScreen === "sources" && !dialogOpen() && told());
    await fill("lateLeftAdded"); add(); await closes("dlg-add-term"); reopen(); await sleep(200);
    await showScreen("sources"); answer({ proposal: pid }); await sleep(1000);
    check("nor after the term is added", !dialogOpen() && notice() === `${t("addterm.done")} ${pid}`);
    await fill("lateLost"); sendForm = () => Promise.reject(new Error(REFUSAL.message)); add();
    check("a request that fails is told, and nothing waits for it", (await waitFor(() => termError().includes(REFUSAL.message))) && termSending === null);
    await closes("dlg-add-term");

    await refusals("term", "dlg-add-term", "btn-do-add-term", "add-term-error", () => fill("lateTerm"));
    await refusals("evidence", "dlg-add-evidence", "btn-do-add-evidence", "add-evidence-error", async () => {
      await showScreen("review"); await openAddEvidence(pid, "Sample");
      const sel = $$("term-source"); sel.value = "SRC-001"; sel.dispatchEvent(new Event("change"));
      check("evidence: passages", await waitFor(() => !!document.querySelector("#term-passages [data-block]")));
      (document.querySelector("#term-passages [data-block]") as HTMLElement | null)?.click();
    });
    const openSource = async (): Promise<void> => { await showScreen("sources"); $$("authority-SRC-002")?.click(); };
    await refusals("authority", "dlg-authority", "btn-do-authority", "authority-error", openSource);
    await openSource(); hold(); $$("btn-do-authority")?.click(); await closes("dlg-authority");
    answer({ error: "stale_revision", message: "smoke" });
    check("an older view, with its window closed: the page says so", await waitFor(() => pageError().includes("stale_revision") && notice() === t("stale.reloaded")));
    await sleep(600);
    check("nothing is left waiting", termSending === null);
  } catch (e) { failed.push(String(e)); }
  sendForm = real; LANG = lang; termDraft = emptyTerm();
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  rv.f = filters; rv.detailId = null; setError(null); setNotice(null);
  await showScreen("overview");
  return { ...out, failed, ok: failed.length === 0 };
};

// A source's authority (BACKLOG 71, 92), with the real buttons. The URL is added only as a lead, so nothing is fetched.
(window as any).smokeAuthority = async (): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const lang = LANG, form = clone(regForm);
  const rows = async (): Promise<any[]> => (await window.obai.api("GET", "/api/sources")).sources;
  const row = async (sid: string): Promise<any> => (await rows()).find((r) => r.source_id === sid);
  const cell = (sid: string): string => $$("authority-" + sid)?.textContent ?? "";
  const shows = (sid: string, value: string): boolean => cell(sid) === tv("authority.", value);
  const open = async (sid: string, value: string): Promise<void> => {
    check(`no window yet (${sid})`, !$$("dlg-authority"));
    $$("authority-" + sid)?.click();
    check(`the window names ${sid} and its value`, ($$("dlg-authority")?.textContent ?? "").includes(sid)
      && ($$("authority-now")?.textContent ?? "").includes(tv("authority.", value)) && $$("authority-value")?.value === value);
  };
  const save = async (sid: string, value: string): Promise<void> => {
    setInput($$("authority-value"), value);
    $$("btn-do-authority")?.click(); $$("btn-do-authority")?.click(); // a double click
    const done = await waitFor(() => !$$("dlg-authority") && shows(sid, value), 8000);
    check(`${sid} is ${value} ${$$("authority-error")?.textContent ?? ""}`, done); // no pause: the next window can be opened at once
  };
  try {
    LANG = "fr"; await showScreen("sources");
    const before = await rows(), other = JSON.stringify(await row("SRC-001"));
    check("every source shows its authority, in French", before.length >= 2 && before.every((r) => shows(r.source_id, r.authority))
      && cell("SRC-001") === "primaire" && cell("SRC-002") === "interne");

    await open("SRC-002", "internal"); // a value that the list did not offer before is kept
    await save("SRC-002", "internal");
    check("the same value changes nothing, and says so", JSON.stringify(await rows()) === JSON.stringify(before) && $("notice-box").textContent === t("fixauth.unchanged"));

    await open("SRC-002", "internal");
    setInput($$("authority-value"), "primary");
    $$("dlg-authority-close")?.click();
    check("closing changes nothing", await waitFor(() => !$$("dlg-authority")) && JSON.stringify(await rows()) === JSON.stringify(before));

    await open("SRC-002", "internal");
    await save("SRC-002", "secondary");
    const fixed = await row("SRC-002"), was = before.find((r) => r.source_id === "SRC-002");
    check("it is corrected once, and only that", JSON.stringify({ ...fixed, authority: "", note: "" }) === JSON.stringify({ ...was, authority: "", note: "" })
      && fixed.authority === "secondary" && fixed.note.split("authority corrected from internal to secondary").length === 2);
    check("the other source does not change", JSON.stringify(await row("SRC-001")) === other);
    check("the notice names it", $("notice-box").textContent === `${t("fixauth.done")} SRC-002 (secondaire)`);
    check("the focus stays on this source", document.activeElement?.id === "authority-SRC-002");

    openAuthority({ ...fixed, authority: "another value" });
    check("another value is shown as it is, with nothing chosen", ($$("authority-now")?.textContent ?? "").includes("another value") && $$("authority-value")?.value === "");
    $$("btn-do-authority")?.click();
    check("a choice is needed", $$("authority-error")?.textContent === t("fixauth.missing") && (await row("SRC-002")).authority === "secondary");
    $$("dlg-authority-close")?.click();
    check("it closes", await waitFor(() => !$$("dlg-authority")));

    proj.revision -= 1; // as if the project had changed since it was shown
    await open("SRC-002", "secondary");
    setInput($$("authority-value"), "tertiary"); $$("btn-do-authority")?.click();
    check("an older view is refused in the window", await waitFor(() => $$("authority-error")?.textContent === t("fixauth.stale")));
    $$("dlg-authority-close")?.click();
    await waitFor(() => !$$("dlg-authority"));
    await showScreen("sources");
    check("nothing changed", shows("SRC-002", "secondary") && (await row("SRC-002")).authority === "secondary");
    await open("SRC-002", "secondary");
    await save("SRC-002", "internal"); // as it was

    // 71: the authority chosen for a URL is recorded; 92: it can then be corrected
    setInput($$("reg-url"), "https://example.invalid/smoke-authority");
    setInput($$("reg-authority"), "tertiary");
    if (!$$("reg-lead").checked) $$("reg-lead").click();
    $$("btn-add-url")?.click();
    const known = before.map((r) => r.source_id);
    check("the URL is listed", await waitFor(() => (srcData?.sources ?? []).length === before.length + 1 && !!document.querySelector("#screen h1"), 8000));
    await sleep(300);
    const url = (await rows()).find((r) => !known.includes(r.source_id));
    check("as a lead, with the authority that was chosen", url?.type === "url" && url?.status === "lead" && url?.authority === "tertiary" && shows(url.source_id, "tertiary"));
    await open(url.source_id, "tertiary");
    await save(url.source_id, "primary");
    check("then corrected", (await row(url.source_id)).authority === "primary");

    for (const bad of ["/api/sources/SRC-001/authority?x=1", "/api/sources/../authority", "/api/sources/SRC-001/authority/x", "/api/sources/file/authority", "/api/sources/SRC-001/rights"]) {
      check(`not forwarded: ${bad}`, (await window.obai.api("POST", bad, {})).error === "path_not_allowed");
    }
    check("another value is refused by the engine", (await window.obai.api("POST", "/api/sources/SRC-001/authority", { authority: "x", request_id: uid() })).error === "schema_validation");
    check("an unknown source too", (await window.obai.api("POST", "/api/sources/SRC-999/authority", { authority: "primary", request_id: uid() })).error === "not_found");
    check("no error is shown", $("error-box").hidden === true);
  } catch (e) { failed.push(String(e)); }
  LANG = lang; Object.assign(regForm, form); regLast = null;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  setError(null);
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};

// Ticked rows (BACKLOG 89), with the real controls: a tick counts only while its row is in the list. Nothing is signed.
(window as any).smokeTicks = async (signer: boolean): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const $$ = (id: string): any => document.getElementById(id);
  const lang = LANG, limit = rv.limit;
  const shown = (): string => Array.from(document.querySelectorAll("#inbox-list tbody tr")).map((r) => r.id.slice(4)).join(); // only after it is drawn
  const box = (pid: string): any => $$("row-" + pid)?.querySelector("input[type=checkbox]");
  const says = (n: number, dropped = 0): boolean => $$("tick-count")?.textContent === `sélectionnées: ${n}${dropped ? ` — décochées, car absentes de cette liste: ${dropped}` : ""}`;
  const canMerge = (on: boolean): boolean => ["btn-merge-top", "btn-merge"].every((id) => $$(id)?.disabled === !on);
  const search = (text: string): void => { const q = $$("f-q"); q.value = text; q.dispatchEvent(new Event("change")); };
  const closes = async (id: string): Promise<void> => { $$(id + "-close")?.click(); check(`${id} closes`, await waitFor(() => !$$(id))); };
  const rejects = async (what: string, pid: string): Promise<void> => {
    for (const start of [() => press("r"), ...(signer ? [() => $$("btn-reject-top")?.click()] : [])]) {
      check(`control: no window yet, ${what}`, !$$("dlg-reject"));
      start();
      check(`the window opens, ${what}`, await waitFor(() => windowOpen("dlg-reject")));
      check(`Reject, ${what}`, Array.from(document.querySelectorAll("#dlg-reject li")).map((x) => (x.textContent ?? "").split(" ")[0]).join() === pid);
      await closes("dlg-reject");
    }
  };
  try {
    LANG = "fr"; rv.view = "list"; rv.limit = 50; rv.offset = 0; rv.cur = 0; rv.detailId = null; rv.sel.clear(); rv.unticked = 0;
    rv.f = { status: "", group: "terms/ticks", kind: "", q: "", changes: false, sort: "id" };
    const make = async (name: string): Promise<string> => (await window.obai.api("POST", "/api/proposals", {
      payload: { kind: "class", name, labels: { en: name, fr: name }, definitions: { en: "A.", fr: "Un." } },
      evidence: [{ source: "SRC-001", block: 4, relation: "supports" }], group: "terms/ticks", request_id: uid() })).proposal;
    const a = await make("TickFirst"), b = await make("TickSecond"), c = await make("TickThird");
    await showScreen("review");
    const revision = proj.revision;
    check("control: the three terms are listed", shown() === [a, b, c].join());
    $$("row-" + a)?.click();
    check("a detail opens", await waitFor(() => rv.detail?.id === a && ($$("detail")?.textContent ?? "").includes(a) && !!$$("note-text"))); await sleep(150);
    setInput($$("note-text"), "not saved yet");
    check("control: nothing is ticked", says(0) && canMerge(false));

    const first = box(a);
    first.focus(); first.click();
    check("a mouse tick is counted at once", says(1) && canMerge(false));
    box(b).click();
    check("two ticks make Merge available at once", says(2) && canMerge(true));
    box(b).click();
    check("and one does not", says(1) && canMerge(false));
    box(b).click();
    check("nothing is drawn again", box(a) === first && document.activeElement === first && $$("note-text")?.value === "not saved yet");
    press("x"); // the cursor is on a
    check("the x key does the same", !first.checked && says(1) && canMerge(false) && box(a) === first && $$("note-text")?.value === "not saved yet");
    press("x");
    check("both ways", first.checked && says(2) && canMerge(true));
    $$("btn-merge-top")?.click();
    const merged = $$("dlg-merge")?.textContent ?? "";
    check("Merge lists the ticked rows", merged.includes(a) && merged.includes(b) && !merged.includes(c));
    await closes("dlg-merge");

    search("TickFirst");
    check("a filter hides the second row", await waitFor(() => shown() === a) && !items().some((i) => i.id === b));
    check("it is unticked, and the count says so", [...rv.sel].join() === a && says(1, 1) && canMerge(false));
    await rejects("with a hidden row", a);
    search("TickThird");
    check("a filter hides both ticked rows", await waitFor(() => shown() === c) && curItem()?.id === c);
    check("none is ticked", rv.sel.size === 0 && says(0, 2) && canMerge(false));
    await rejects("with no tick left, the cursor", c);
    rv.sel.add(a); // as if an old row had been ticked while this list was loading
    check("control: a tick that is not in the list", rv.sel.has(a) && !items().some((i) => i.id === a));
    await rejects("with a tick that is not in the list", c);
    rv.sel.delete(a);
    box(c).click();
    check("a new tick clears the explanation", says(1));
    search("");
    check("without the filter, only what was still in the list is ticked", await waitFor(() => shown() === [a, b, c].join()) && box(c).checked && !box(a).checked && !box(b).checked && says(1));

    rv.limit = 2; rv.sel.clear(); await showScreen("review", true);
    check("control: two rows on this page", shown() === [a, b].join());
    box(a).click(); box(b).click();
    check("control: both are ticked", says(2) && canMerge(true));
    $$("btn-next-page")?.click();
    check("the next page unticks them", await waitFor(() => shown() === c) && rv.sel.size === 0 && says(0, 2) && canMerge(false));
    await rejects("on the next page", c);
    $$("btn-prev-page")?.click();
    check("going back does not tick them again", await waitFor(() => shown() === [a, b].join()) && !box(a).checked && !box(b).checked);
    await showScreen("review", true);
    check("nothing was changed", proj.revision === revision && $("error-box").hidden === true);
  } catch (e) { failed.push(String(e)); }
  LANG = lang; rv.limit = limit; rv.offset = 0; rv.cur = 0; rv.detailId = null; rv.sel.clear(); rv.unticked = 0;
  rv.f = { status: "", group: "", kind: "", q: "", changes: false, sort: "id" };
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  setError(null);
  await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};

// Warnings (0.1.69), with the real buttons. Only the engine's answer about work in progress is replaced here; the
// answer itself is tested in test_sessions.py, and main tests a second program for real.
(window as any).smokeWarnings = async (): Promise<Record<string, any>> => {
  const failed: string[] = [];
  const check = (what: string, ok: boolean): void => { if (!ok) failed.push(what); };
  const shown = windowOpen;
  const click = (id: string): void => { document.getElementById(id)?.click(); };
  // a button that asks first: the safe button has the focus, and closing does nothing
  const asks = async (button: string, dlg: string, text: string): Promise<void> => {
    click(button);
    check(`${button} asks`, await waitFor(() => shown(dlg)));
    check(`${button}: the text`, (document.getElementById(dlg)?.textContent ?? "").includes(t(text)));
    check(`${button}: close has the focus`, document.activeElement?.id === `${dlg}-close`);
  };
  const real = readActivity, lang = LANG, openProj = proj;
  const work = async (working: boolean): Promise<void> => { readActivity = async () => ({ working, also_used_by: [] }); await checkActivity(); };
  const go = async (s: ScreenName): Promise<void> => { click("nav-" + s); check(`goes to ${s} without asking`, await waitFor(() => currentScreen === s && !!$("screen").querySelector("h1") && !dialogOpen())); await sleep(150); };
  try {
    LANG = "fr"; await showScreen("overview");
    await work(false);
    check("no banner when nothing is at work", $("activity-box").hidden === true);
    await go("sources"); await go("overview"); // control: no question when nothing is at work

    await work(true);
    const banner = $("activity-box");
    scrollTo(0, document.documentElement.scrollHeight); await sleep(100);
    const r = banner.getBoundingClientRect();
    check("the banner stays in view", !banner.hidden && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight && scrollY > 0);
    check("the banner's text", (banner.textContent ?? "").includes(t("work.text")));
    scrollTo(0, 0);
    await asks("nav-sources", "dlg-work", "work.screen");
    click("dlg-work-close"); await sleep(200);
    check("staying changes nothing", !dialogOpen() && currentScreen === "overview");
    await asks("nav-sources", "dlg-work", "work.screen");
    click("btn-do-continue");
    check("continuing changes the screen", await waitFor(() => currentScreen === "sources" && !dialogOpen())); await sleep(150);
    await go("runs"); // asked once only, so a run can still be cancelled easily
    await work(false); await work(true);
    const before = $("screen").firstElementChild;
    await asks("btn-refresh", "dlg-work", "work.screen");
    check("not refreshed yet", $("screen").firstElementChild === before);
    click("btn-do-continue");
    check("refreshed after the answer", await waitFor(() => $("screen").firstElementChild !== before && !dialogOpen())); await sleep(150);

    await work(false); await showScreen("review", true); await loadDetail(items()[0]?.id ?? "P-0001"); await work(true);
    check("a link to a source is there", !!document.getElementById("ev-0"));
    await asks("ev-0", "dlg-work", "work.screen");
    click("dlg-work-close"); await sleep(100);
    check("the link did not change the screen", currentScreen === "review");

    setError({ error: "conflict", message: "x", details: { external_changes: [{ file: "src/a.yaml", change: "modified" }] } });
    await asks("btn-reconcile", "dlg-work", "work.files");
    click("dlg-work-close"); setError(null); conflictFiles = null; renderConflictBanner();

    await work(false); await showScreen("settings"); backupResult = null; restoreResult = null; await renderScreen(); await work(true);
    await asks("btn-backup", "dlg-work", "work.files");
    click("btn-do-continue");
    check("then the backup warning", await waitFor(() => shown("dlg-warn")));
    click("dlg-warn-close");
    await work(false);
    await asks("btn-backup", "dlg-warn", "trust.backup");
    click("dlg-warn-close"); await sleep(400);
    check("closing makes no backup", backupResult === null);
    await asks("btn-backup", "dlg-warn", "trust.backup");
    click("btn-do-warned");
    check("continuing makes the backup", await waitFor(() => backupResult !== null && !!document.getElementById("bk-result"), 20000));
    await asks("btn-restore", "dlg-warn", "trust.restore");
    click("dlg-warn-close"); await sleep(400);
    check("closing restores nothing", restoreResult === null && lastError === null);
    await asks("btn-restore", "dlg-warn", "trust.restore");
    click("btn-do-warned"); // the folder was filled by the first part of the smoke check, so the engine refuses it
    check("continuing calls restore", await waitFor(() => lastError?.error === "conflict", 20000));
    setError(null);

    await showScreen("overview");
    await asks("btn-open-project", "dlg-leave", "trust.open");
    check("with the question about unsaved work", (document.getElementById("dlg-leave")?.textContent ?? "").includes(t("project.leave_text")));
    click("dlg-leave-close");
    (document.querySelector("#recent-projects button") as HTMLElement | null)?.click();
    check("a recent project: the question only (control)", await waitFor(() => shown("dlg-leave")) && !document.getElementById("leave-warning"));
    click("dlg-leave-close");
    let opened = 0;
    const fake = async (): Promise<any> => { opened += 1; return { cancelled: true }; };
    proj = null;
    leaveThen(fake, "trust.open");
    check("with no project open, opening still warns", shown("dlg-leave") && opened === 0 && (document.getElementById("dlg-leave")?.textContent ?? "").includes(t("trust.open")));
    click("dlg-leave-close"); check("closing opens nothing", opened === 0);
    leaveThen(fake, "trust.open"); click("btn-do-leave"); check("continuing opens", opened === 1);
    leaveThen(fake); check("no warning, no question (control)", opened === 2 && !dialogOpen());
  } catch (e) { failed.push(String(e)); }
  proj = openProj; readActivity = real; LANG = lang;
  document.querySelectorAll("dialog.app-dialog").forEach((d) => (d as HTMLDialogElement).close());
  await checkActivity(); await showScreen("overview");
  return { failed, ok: failed.length === 0 };
};
(window as any).smokeSharedWith = async (kind: string, want: boolean): Promise<boolean> => {
  for (let i = 0; i < 100; i++) {
    await checkActivity();
    const box = $("activity-box");
    if ((!box.hidden && (box.textContent ?? "").includes(t("shared." + kind)) && (box.textContent ?? "").includes(t("shared.text"))) === want) return true;
    await sleep(100);
  }
  return false;
};

// Language (BACKLOG 81), with the two controls the user has. main reloads the page after each and checks it again.
(window as any).smokeLangShown = (lang: "en" | "fr"): boolean => LANG === lang && document.documentElement.lang === lang &&
  $("nav-requirements").textContent === STR[lang]["nav.requirements"];
(window as any).smokeLangButton = (from: "en" | "fr"): boolean => {
  LANG = from; renderChrome(); // set directly: not saved
  $("lang-toggle").click();
  return LANG !== from;
};
(window as any).smokeLangSettings = async (to: "en" | "fr"): Promise<boolean> => {
  await showScreen("settings");
  const sel = document.getElementById("ui-lang") as HTMLSelectElement | null;
  if (!sel || sel.value === to) return false;
  sel.value = to;
  sel.dispatchEvent(new Event("change"));
  return LANG === to;
};
(window as any).smokeLangRefused = async (): Promise<boolean> => {
  for (const bad of ["de", "", null, { lang: "fr" }, ["fr"]]) if (!isErr(await window.obai.saveLang(bad as any))) return false;
  return true;
};

// Every screen works on an empty project; then the first ORSD, question and design are made with the forms.
(window as any).smokeStartProject = async (name: string, text: string): Promise<Record<string, any>> => {
  const o: Record<string, any> = {};
  o.french_kept = LANG === "fr";
  o.notice = ($("notice-box").textContent ?? "") === `${t("project.opened")} ${name}`;
  o.named = document.getElementById("project-name")?.textContent === name && ($("open-project").textContent ?? "").includes(`${name} · ${projPath}`);
  const empty = await smokeRerender();
  o.empty_screens = empty.rendered.length === SCREENS.length && empty.errors.length === 0;
  if (!o.empty_screens) o.errors = empty.errors;
  await showScreen("requirements");
  const first = (): HTMLTextAreaElement | null => $("screen").querySelector('textarea[lang="en"]');
  o.blank_form = first()?.value === "";
  setInput(first(), text);
  document.getElementById("btn-save-orsd")?.click();
  o.orsd = await waitFor(() => orsdData?.latest?.revision === 1 && orsdDraftBase === 1 && first()?.value === text, 6000);
  document.getElementById("btn-new-cq")?.click();
  await waitFor(() => cqEdit?.revision === 0);
  o.no_accept_before_save = cqEdit?.id === "CQ-001" && !document.getElementById("btn-accept-cq");
  if (cqEdit) { cqEdit.cq.question.en = `Question of ${text}`; cqEdit.query = "SELECT ?s WHERE { ?s ?p ?o }"; }
  document.getElementById("btn-save-cq")?.click();
  o.cq = await waitFor(() => cqEdit?.revision === 1 && cqList.length === 1 && !!document.getElementById("btn-accept-cq"), 6000);
  document.getElementById("btn-new-cq")?.click();
  o.next_number = await waitFor(() => cqEdit?.id === "CQ-002");
  await showScreen("design");
  setInput($("screen").querySelector('input[lang="en"]'), `Design of ${text}`);
  document.getElementById("btn-first-design")?.click();
  o.design = await waitFor(() => designs.length === 1 && designs[0].revision === 1 && dsView?.design?.title?.en === `Design of ${text}` && !document.getElementById("btn-first-design"), 6000);
  o.error = lastError;
  o.ok = lastError === null && ["french_kept", "notice", "named", "empty_screens", "blank_form", "orsd", "no_accept_before_save", "cq", "next_number", "design"].every((k) => o[k] === true);
  return o;
};

// Press a button that changes the project, then confirm. Close must have the focus, not the button that leaves.
(window as any).smokeLeave = async (id: string): Promise<boolean> => {
  document.getElementById(id)?.click();
  const safe = document.activeElement?.id === "dlg-leave-close";
  if (safe) document.getElementById("btn-do-leave")?.click();
  return safe;
};
(window as any).smokeCancelLeave = async (): Promise<boolean> => {
  document.getElementById("btn-open")?.click();
  const asked = windowOpen("dlg-leave");
  document.getElementById("dlg-leave-close")?.click();
  await sleep(500);
  return asked && (await waitFor(() => !document.getElementById("dlg-leave")));
};
(window as any).smokeSameProject = async (text: string): Promise<boolean> => {
  await showScreen("requirements");
  const first = (): HTMLTextAreaElement | null => $("screen").querySelector('textarea[lang="en"]');
  setInput(first(), text);
  await (window as any).smokeLeave("btn-open");
  const told = await waitFor(() => ($("notice-box").textContent ?? "").startsWith(t("project.already_open")), 5000);
  await sleep(500);
  return told && currentScreen === "requirements" && first()?.value === text;
};

(window as any).smokeOpenRefused = async (code: string): Promise<boolean> => {
  await showScreen("overview");
  await (window as any).smokeLeave("btn-open-project");
  const shown = await waitFor(() => lastError?.error === code && !$("error-box").hidden, 5000);
  setError(null);
  return shown;
};

(window as any).smokeLeaveDraft = async (text: string): Promise<boolean> => {
  await showScreen("requirements");
  setInput($("screen").querySelector('textarea[lang="en"]'), text);
  const kept = orsdDraft?.decision?.en === text;
  await showScreen("overview");
  return kept && document.querySelectorAll("#recent-projects li button:not([disabled])").length === 2; // the open project is not listed
};

(window as any).smokeClickRecent = (name: string): void => {
  (Array.from(document.querySelectorAll("#recent-projects button")).find((b) => b.textContent === name) as HTMLElement | undefined)?.click();
  document.getElementById("btn-do-leave")?.click();
};

(window as any).smokeCheckProject = async (name: string, text: string, absent: string[]): Promise<Record<string, any>> => {
  const named = document.getElementById("project-name")?.textContent === name;
  await showScreen("requirements");
  const all = Array.from($("screen").querySelectorAll("textarea, input")).map((n) => (n as HTMLInputElement).value).join("\n") + ($("screen").textContent ?? "");
  const own = ($("screen").querySelector('textarea[lang="en"]') as HTMLTextAreaElement | null)?.value === text;
  const leaked = absent.filter((x) => all.includes(x));
  await showScreen("overview");
  return { named, own, leaked, ok: named && own && leaked.length === 0 && lastError === null };
};

// ---- smoke: drives the same bridge and the same screens a user session would
// Requirements and design forms, as the owner uses them (BACKLOG 25): JSON that does not parse is refused and saves
// nothing; a CQ draft is saved and reopened; a design is forked, then compared with the revision it came from.
async function smokeForms(): Promise<Record<string, any>> {
  const f: Record<string, any> = {};
  const click = (id: string): boolean => { const b = document.getElementById(id); b?.click(); return !!b; };
  const area = (label: string): HTMLTextAreaElement | null => $("screen").querySelector(`textarea[aria-label="${t(label)}"]`);
  const type = (n: Element | null, v: string): void => { if (n) { (n as HTMLInputElement).value = v; n.dispatchEvent(new Event("input", { bubbles: true })); } };
  const pick = (label: string, v: string): void => { const s = $("screen").querySelector(`select[aria-label="${t(label)}"]`) as HTMLSelectElement | null; if (s) { s.value = v; s.dispatchEvent(new Event("change", { bubbles: true })); } };
  const refused = async (label: string, saveId: string): Promise<boolean> => {
    const box = area(label), text = box?.value ?? "";
    type(box, text + " not json");
    setError(null);
    click(saveId);
    const said = await waitFor(() => lastError?.error === "invalid_json" && (lastError?.message ?? "").startsWith(t(label)));
    type(area(label), text);
    setError(null);
    return !!box && said;
  };
  // competency question
  await showScreen("requirements");
  click("btn-edit-CQ-001");
  await waitFor(() => !!cqEdit && !!document.getElementById("btn-save-cq"));
  const cqRefused = (await refused("cq.scenarios", "btn-save-cq")) && (await refused("cq.bindings", "btn-save-cq"));
  const nothingSaved = cqEdit?.revision === 1 && cqList.find((c) => c.cq === "CQ-001")?.latest_revision === 1;
  const marker = " (smoke)", before = String(cqEdit?.cq.question?.fr ?? "");
  type(Array.from($("screen").querySelectorAll('textarea[lang="fr"], input[lang="fr"]')).find((n) => (n as HTMLInputElement).value === before) ?? null, before + marker);
  click("btn-save-cq");
  const reopened = await waitFor(() => cqEdit?.revision === 2 && cqEdit?.status === "draft" && !!document.getElementById("btn-accept-cq"), 6000);
  const stored = await window.obai.api("GET", "/api/cqs/CQ-001/2");
  f.cq = { invalid_json_refused: cqRefused, nothing_saved: nothingSaved, reopened_revision: cqEdit?.revision, fr_saved: !isErr(stored) && stored.cq.question.fr === before + marker };
  f.cq.ok = cqRefused && nothingSaved && before.length > 0 && reopened && f.cq.fr_saved;
  // design
  await showScreen("design");
  const count = designs.length, from = dsView?.revision;
  const dsRefused = (await refused("design.sections", "btn-fork")) && (await refused("design.decisions", "btn-fork")) && (await refused("design.trace", "btn-fork"));
  const none = designs.length === count;
  const sections = JSON.parse(area("design.sections")?.value ?? "{}");
  const key = Object.keys(sections)[0] ?? "";
  type(area("design.sections"), pretty({ ...sections, [key]: "Changed by the smoke check" }));
  click("btn-fork");
  // Wait for the new screen (BACKLOG 93): before it is drawn, dsView is null for a moment and the old Compare button,
  // which then does nothing, is still there. The new revision can be chosen only on the new screen.
  const forked = await waitFor(() => designs.length === count + 1 && !!dsView && dsView.revision !== from && !!document.getElementById("btn-diff")
    && !!$("screen").querySelector(`select[aria-label="${t("diff.b")}"] option[value="${dsView.revision}"]`), 6000);
  const to = designs[designs.length - 1]?.revision;
  pick("diff.a", String(from)); pick("diff.b", String(to));
  click("btn-diff");
  const shown = await waitFor(() => !!dsDiff && Array.from($("screen").querySelectorAll(".difflist .changed")).some((n) => (n.textContent ?? "").includes(key)), 6000);
  f.design = { invalid_json_refused: dsRefused, nothing_saved: none, from, to, section: key, diff_shown: shown };
  f.design.ok = dsRefused && none && key.length > 0 && forked && shown && dsDiff?.identical === false;
  // safeguards: every source is listed with its rights; signing stays disabled without an enrolled owner key
  await showScreen("quality");
  const sign = document.getElementById("btn-sign-safeguards") as HTMLButtonElement | null;
  const shownText = $("screen").textContent ?? "";
  f.safeguards = { state: document.getElementById("safeguards-state")?.textContent, button_disabled: sign?.disabled,
    rows: Object.keys(safeData?.state?.rights ?? {}).length };
  f.safeguards.ok = f.safeguards.state === t("quality.safeguards_never") && sign?.disabled === true && f.safeguards.rows === 2 &&
    Object.keys(safeData.state.rights).every((k) => shownText.includes(k)) && shownText.includes(t("quality.safeguards_confidential"));
  setError(null);
  f.ok = f.cq.ok === true && f.design.ok === true && f.safeguards.ok === true;
  return f;
}

async function smoke(skipDraft: boolean): Promise<void> {
  const out: Record<string, any> = {};
  try {
    const h = await window.obai.api("GET", "/api/health");
    out.engine_version = h.version;
    const ex = await window.obai.openExample({ lang: "en" });
    out.example_opened = !isErr(ex) && typeof ex.opened === "string";
    const rv = await window.obai.api("GET", "/api/review/terms/core");
    out.review_items = isErr(rv) ? -1 : rv.items.length;
    out.renderer_has_node = typeof (window as any).require !== "undefined" || typeof (window as any).process !== "undefined";
    const refusals = await Promise.all([
      window.obai.api("POST", "/api/owner/design/approve", {}), window.obai.api("POST", "/api/owner/enroll", {}),
      window.obai.api("POST", "/api/owner/decide", {}), window.obai.api("POST", "/api/owner/statement", {}),
      window.obai.api("GET", "/api/owner/statement"), window.obai.api("POST", "/api/cqs/../owner/decide", {}),
      window.obai.api("GET", "/api/design/../owner/key/1"),
      window.obai.api("POST", "/api/runs", { provider: "claude" }), window.obai.api("POST", "/api/sources/file", { path: "/etc/hosts" }),
      window.obai.api("POST", "/api/sources/root", { path: "/" }), window.obai.api("POST", "/api/sources/url", { url: "https://example.org" }),
      window.obai.api("POST", "/api/workbooks/export", { path: "/tmp/x.xlsx" }), window.obai.api("POST", "/api/workbooks/import", { path: "/etc/hosts" }),
      window.obai.api("POST", "/api/backup", { path: "/tmp/x.zip" }), window.obai.api("POST", "/api/restore", { zip: "a", dest: "b" }), window.obai.api("GET", "/api/inbox?evil=1"),
      window.obai.api("GET", "/api/graph?scope=x"), window.obai.api("GET", "/api/proposals/../owner/key"),
      window.obai.api("POST", "/api/project/open", { path: "/" }), window.obai.api("POST", "/api/project/create", { path: "/tmp/x", name: "x", base_iri: "https://example.org/x/" }),
      window.obai.api("POST", "/api/example/open", {}),
      window.obai.api("GET", "/api/providers/evil/probe"), window.obai.api("POST", "/api/providers/evil/configure", {}), window.obai.api("GET", "/api/imports/../owner/key/inventory"),
    ]);
    out.disallowed_path_refused = refusals.every((x) => isErr(x) && x.error === "path_not_allowed");
    // every screen once
    const rendered: string[] = [];
    const renderErrors: string[] = [];
    for (const s of SCREENS) {
      try {
        await showScreen(s);
        const kids = $("screen").children.length;
        if (kids > 1 && !lastError) rendered.push(s);
        else renderErrors.push(`${s}: ${lastError ? lastError.error + " " + lastError.message : "empty"}`);
      } catch (e) {
        renderErrors.push(`${s}: ${String(e)}`);
      }
    }
    out.screens_rendered = rendered;
    out.render_errors = renderErrors;
    // draft round-trip: one new ORSD draft revision via the bridge (accepting stays the owner's signed decision)
    // providers, plan and a recorded run through the dedicated startRun path (no network, no signature)
    const prov = await window.obai.api("GET", "/api/providers");
    out.providers_listed = isErr(prov) ? 0 : prov.providers.length;
    const plan = await window.obai.api("POST", "/api/runs/plan", { provider: "recorded" });
    out.run_plan = isErr(plan) ? { error: plan.error, message: plan.message } : { planned: plan.passages.planned, withheld: plan.passages.withheld, local: plan.provider.local };
    const started = await window.obai.startRun({ provider: "recorded" });
    if (isErr(started)) out.run_result = { error: started.error, message: started.message };
    else {
      let j: any = null;
      for (let i = 0; i < 100; i++) {
        j = await window.obai.api("GET", "/api/jobs/" + started.job);
        if (isErr(j) || j.state !== "running") break;
        await new Promise((r) => setTimeout(r, 200));
      }
      out.run_result = isErr(j) ? { error: j.error } : { state: j.state, status: j.result?.status, passages: j.result?.passages, error: j.error };
    }
    out.review = await smokeReview();
    out.publish_form = await smokePublishForm();
    if (skipDraft) {
      // a new ORSD draft would move the accepted-ORSD basis the example design was built on, which the approvals chain needs
      out.draft_roundtrip = { skipped: "approvals chain", ok: true };
    } else {
      // Through the form, as the owner does: type into the decision's FR field, click Save draft.
      await showScreen("requirements");
      const fr = $("screen").querySelector('textarea[lang="fr"], input[lang="fr"]') as HTMLTextAreaElement | null;
      const marker = " (brouillon smoke)";
      if (fr) {
        fr.value = fr.value + marker;
        fr.dispatchEvent(new Event("input", { bubbles: true }));
      }
      (document.getElementById("btn-save-orsd") as HTMLButtonElement | null)?.click();
      let after: any = null;
      for (let i = 0; i < 50; i++) {
        await new Promise((res) => setTimeout(res, 100));
        after = await window.obai.api("GET", "/api/orsd");
        if (after?.revisions?.length > 1) break;
      }
      const last = after?.revisions?.[after.revisions.length - 1];
      const stored = after?.latest?.decision?.fr ?? "";
      out.draft_roundtrip = {
        via: "form", field_found: !!fr, listed_status: last?.status, listed_revision: last?.revision,
        fr_saved: String(stored).endsWith(marker),
        ok: !!fr && last?.status === "draft" && last?.revision === 2 && String(stored).endsWith(marker),
      };
      out.draft_roundtrip.forms = await smokeForms();
      out.draft_roundtrip.ok = out.draft_roundtrip.ok && out.draft_roundtrip.forms.ok === true;
    }
    // UI language switch re-renders in the other language without error
    LANG = "fr"; await showScreen("requirements"); LANG = "en";
    out.fr_rendered = $("nav-requirements").textContent === STR.fr["nav.requirements"];
    const oki = await window.obai.ownerKeyInfo();
    out.owner_key_info_ok = !isErr(oki) && oki.local === null && oki.enrolled === null;
  } catch (e) {
    out.renderer_error = String(e);
  }
  await window.obai.smokeReport(out);
}

// Smoke approvals only: main calls this after the signed chain and a pipeline run, so the screens that
// show releases, quality and trace are rendered with real data.
async function smokeRerender(): Promise<{ rendered: string[]; errors: string[]; texts: Record<string, number> }> {
  const rendered: string[] = [], errors: string[] = [], texts: Record<string, number> = {};
  for (const s of SCREENS) {
    try {
      await showScreen(s);
      texts[s] = $("screen").textContent!.length;
      if ($("screen").children.length > 1 && !lastError) rendered.push(s); else errors.push(`${s}: ${lastError ? lastError.message : "empty"}`);
    } catch (e) { errors.push(`${s}: ${String(e)}`); }
  }
  return { rendered, errors, texts };
}
(window as any).smokeRerender = smokeRerender;

let booted = false; // the first screen is shown (smoke: main waits for it after each reload)
async function boot(): Promise<void> {
  const [info, strings] = await Promise.all([window.obai.info(), window.obai.i18n()]);
  STR = strings; shellVersion = info.shellVersion;
  $("btn-open").addEventListener("click", () => leaveThen(() => window.obai.openExample({ lang: LANG })));
  $("btn-refresh").addEventListener("click", () => { void whenIdle("screen", () => { void showScreen(currentScreen); }); });
  $("lang-toggle").addEventListener("click", () => chooseLang(LANG === "en" ? "fr" : "en"));
  wireNav();
  LANG = info.reloaded ? info.reloaded.lang : info.lang; // reloaded: because another project was opened
  renderChrome();
  if (info.smoke) { await smoke(info.smokeApprovals); return; }
  await showScreen("overview");
  if (info.reloaded) setNotice(`${t("project.opened")} ${info.reloaded.opened}`);
  await checkActivity();
  window.setInterval(() => { void checkActivity(); }, 5000);
  booted = true;
}
void boot();
