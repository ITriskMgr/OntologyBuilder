// Increment D: Build / Review workflow (inbox, detail, notes, split/merge, diffs, graph, tree, workbooks),
// conflict recovery, backup and restore. No business rules here: the engine decides, the renderer shows.

type ReviewView = "list" | "graph" | "tree" | "pending" | "workbooks";
const rv: {
  view: ReviewView;
  f: { status: string; group: string; kind: string; q: string; changes: boolean; sort: string };
  offset: number; limit: number;
  data: any; sel: Set<string>; unticked: number; cur: number;
  detailId: string | null; detail: any; detailMissing: boolean; notes: any[];
  edit: { labels: Record<string, string>; definitions: Record<string, string>; orig: { labels: Record<string, string>; definitions: Record<string, string> } } | null;
  diff: any; showHelp: boolean; focusList: boolean;
  scope: string; graph: any; tree: any; pending: any; release: any;
  imports: any[]; imp: any; wbResult: any; wbAudience: string; wbGroup: string;
} = {
  view: "list", f: { status: "", group: "", kind: "", q: "", changes: false, sort: "id" }, offset: 0, limit: 50,
  data: null, sel: new Set(), unticked: 0, cur: 0, detailId: null, detail: null, detailMissing: false, notes: [], edit: null,
  diff: null, showHelp: false, focusList: false, scope: "preview", graph: null, tree: null, pending: null, release: null,
  imports: [], imp: null, wbResult: null, wbAudience: "internal", wbGroup: "",
};
const STATUSES = ["proposed", "approved", "changed-after-approval", "rejected", "superseded", "deprecated"];
const NOTE_TYPES = ["comment", "grade", "request_changes", "recommend"];
const GRADES = ["exact", "defensible", "wrong", "missing", "ambiguous", "out-of-scope"];

function inboxPath(): string {
  const p = new URLSearchParams();
  if (rv.f.status) p.set("status", rv.f.status);
  if (rv.f.group) p.set("group", rv.f.group);
  if (rv.f.kind) p.set("kind", rv.f.kind);
  if (rv.f.q) p.set("q", rv.f.q);
  if (rv.f.changes) p.set("changes_requested", "true");
  p.set("sort", rv.f.sort); p.set("offset", String(rv.offset)); p.set("limit", String(rv.limit));
  return "/api/inbox?" + p.toString();
}
async function loadInbox(): Promise<void> {
  const r = await call("GET", inboxPath());
  if (r) {
    rv.data = r;
    if (rv.cur >= r.items.length) rv.cur = Math.max(0, r.items.length - 1);
    for (const id of [...rv.sel]) { // a filter, another page or a change took the row away: what is not seen is not ticked
      if (!r.items.some((i: any) => i.id === id)) { rv.sel.delete(id); rv.unticked += 1; }
    }
  }
}
const items = (): any[] => rv.data?.items ?? [];
const curItem = (): any | null => items()[rv.cur] ?? null;
// Ticked and in the list (BACKLOG 89). Always use this, not rv.sel: an old row can still be ticked while a new list loads.
const ticked = (): string[] => items().filter((i) => rv.sel.has(i.id)).map((i) => i.id);
const tickText = (): string => `${t("review.selected")}: ${ticked().length}${rv.unticked ? ` — ${t("review.unticked")}: ${rv.unticked}` : ""}`;
// Updates what depends on the ticks and draws nothing again: a note being typed, the focus and the list's position are kept.
function setTick(id: string, on: boolean): void {
  if (on) rv.sel.add(id); else rv.sel.delete(id);
  rv.unticked = 0;
  const box = document.querySelector(`#row-${id} input[type=checkbox]`) as HTMLInputElement | null;
  if (box) box.checked = on;
  const count = document.getElementById("tick-count");
  if (count) count.textContent = tickText();
  const n = ticked().length;
  for (const [button, off] of [["btn-merge-top", n < 2], ["btn-merge", n < 2], ["btn-reject-top", !canApprove() || (!n && !curItem())]] as const) {
    const b = document.getElementById(button) as HTMLButtonElement | null;
    if (b) b.disabled = off;
  }
}

screenLoaders.review = async () => {
  if (!proj) return;
  await loadInbox();
  if (rv.detailId) await loadDetail(rv.detailId, false);
  if (rv.view === "graph") await loadGraph();
  if (rv.view === "tree") await loadTree();
  if (rv.view === "pending") await loadPending();
  if (rv.view === "workbooks") await loadImports();
};

// ------------------------------------------------------------------ detail
async function loadDetail(pid: string, rerender = true): Promise<void> {
  // while another term loads, nothing of the one before can be drawn under its name
  if (rv.detailId !== pid) { rv.detailId = pid; rv.detail = null; rv.edit = null; rv.notes = []; rv.diff = null; }
  const [p, n] = await Promise.all([window.obai.api("GET", `/api/proposals/${pid}`), window.obai.api("GET", `/api/proposals/${pid}/notes`)]);
  if (rv.detailId !== pid) return; // another term was opened meanwhile, or this one was closed
  rv.detail = p && !isErr(p) && Array.isArray(p.revisions) ? p : null;
  rv.detailMissing = !rv.detail;
  rv.notes = n && !isErr(n) ? n.notes ?? [] : [];
  let item = items().find((i) => i.id === pid);
  if (!item) {
    const f = await window.obai.api("GET", `/api/inbox?q=${encodeURIComponent(pid)}&limit=5`);
    if (rv.detailId !== pid) return;
    item = !isErr(f) ? (f.items ?? []).find((i: any) => i.id === pid) : null;
  }
  const last = rv.detail ? rv.detail.revisions[rv.detail.revisions.length - 1] : null;
  const labels = clone(last?.payload?.labels ?? { en: item?.label_en ?? "", fr: item?.label_fr ?? "" });
  const defs = clone(last?.payload?.definitions ?? { en: "", fr: "" });
  for (const k of ["en", "fr"]) { labels[k] = labels[k] ?? ""; defs[k] = defs[k] ?? ""; }
  rv.edit = { labels, definitions: defs, orig: { labels: clone(labels), definitions: clone(defs) } };
  rv.diff = null;
  if (rerender) await renderScreen();
}

// What the open detail shows. It does not depend on the list: a filter, another page or the cursor can be elsewhere.
// A button in the detail keeps the term that it was drawn with (BACKLOG 88).
function shownTerm(): any {
  const s = rv.detail?.state;
  if (s) return { id: rv.detail.id, name: s.name, status: s.status, kind: s.kind, group: s.group, term_id: s.term_id, label_en: s.labels?.en, label_fr: s.labels?.fr };
  return items().find((i) => i.id === rv.detailId) ?? { id: rv.detailId, name: "", status: "", kind: "", group: "" };
}

async function saveEdit(id: string, edit: NonNullable<typeof rv.edit>): Promise<void> {
  setError(null);
  const ch: any = {};
  for (const field of ["labels", "definitions"] as const) {
    const part: Record<string, string> = {};
    for (const l of ["en", "fr"]) if (edit[field][l] !== edit.orig[field][l]) part[l] = edit[field][l];
    if (Object.keys(part).length) ch[field] = part;
  }
  if (!Object.keys(ch).length) { setNotice(t("review.nothing_changed")); return; }
  const r = await call("POST", `/api/proposals/${id}/revise`, { changes: ch, request_id: uid(), expected_revision: rv.data?.revision });
  if (!r) return;
  setNotice(r.status === "unchanged" ? t("orsd.unchanged") : `${t("review.revised")} ${r.proposal} r${r.revision}`);
  await showScreen("review", true);
  await loadDetail(id);
}

async function addNote(type: string, value: string, text: string, id = rv.detailId): Promise<void> {
  if (!id) return;
  setError(null);
  const rn = reviewerName();
  if (!rn) { setError({ error: "schema_validation", message: t("review.reviewer_needed") }); return; }
  const r = await call("POST", `/api/proposals/${id}/notes`, { type, value, text, reviewer: rn, request_id: uid(), expected_revision: rv.data?.revision });
  if (!r) return;
  setNotice(`${t("review.note_added")} ${r.note}`);
  await showScreen("review", true);
  await loadDetail(id);
}

async function runDiff2(id: string, a: number, b: number): Promise<void> {
  const r = await call("GET", `/api/proposals/${id}/diff?a=${a}&b=${b}`);
  if (!r || rv.detailId !== id) return;
  rv.diff = r;
  await renderScreen();
}

// ------------------------------------------------------------------ dialogs
function partEditor(part: any, onRemove: (() => void) | null): HTMLElement {
  part.labels = part.labels ?? { en: "", fr: "" }; part.definitions = part.definitions ?? { en: "", fr: "" };
  return el("div", { class: "subcard" }, el("div", { class: "row" }, textField("review.part_name", part, "name"), onRemove ? btn("btn.remove", onRemove, { ghost: true }) : null),
    biField("review.label", part, "labels"), biField("review.definition", part, "definitions", true, 2));
}

function openSplit(it: any = curItem()): void {
  if (!it) return;
  const rn = reviewerField();
  const rat = { text: "" };
  const parts: any[] = [{ name: "", labels: { en: it.label_en ?? "", fr: it.label_fr ?? "" }, definitions: { en: "", fr: "" } }, { name: "", labels: { en: "", fr: "" }, definitions: { en: "", fr: "" } }];
  const holder = el("div", {});
  const draw = (): void => {
    holder.replaceChildren(...parts.map((p, i) => partEditor(p, parts.length > 2 ? () => { parts.splice(i, 1); draw(); } : null)),
      btn("btn.add", () => { parts.push({ name: "", labels: { en: "", fr: "" }, definitions: { en: "", fr: "" } }); draw(); }, { ghost: true }));
  };
  draw();
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, `${t("review.split_note")} ${it.id} (${it.name})`), rn.node, holder,
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.rationale")), (() => { const ta = el("textarea", { rows: 2, oninput: () => { rat.text = ta.value; } }); return ta; })()));
  const dlg = openDialog("review.split_title", body, [btn("btn.split", () => { void (async () => {
    setError(null);
    const r = await window.obai.api("POST", `/api/proposals/${it.id}/split`, { parts, reviewer: rn.get(), rationale: rat.text, request_id: uid(), expected_revision: rv.data?.revision });
    if (isErr(r)) { setError(r); return; }
    dlg.close(); setNotice(`${t("review.split_done")} ${(r.into ?? []).join(", ")}`);
    rv.detailId = null; await showScreen("review", true);
  })(); }, { primary: true, id: "btn-do-split" })], "dlg-split");
}

function openMerge(): void {
  const chosen = items().filter((i) => ticked().includes(i.id));
  if (chosen.length < 2) { setError({ error: "invalid_request", message: t("review.merge_need_two") }); return; }
  const rn = reviewerField();
  const state = { into: chosen[0].id, rationale: "" };
  const sel = el("select", { id: "merge-into", "aria-label": t("review.merge_into"), onchange: () => { state.into = sel.value; } }, ...chosen.map((c) => el("option", { value: c.id }, `${c.id} ${c.name}`)));
  const ta = el("textarea", { rows: 2, oninput: () => { state.rationale = ta.value; } });
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("review.merge_note")), el("p", {}, chosen.map((c) => `${c.id} ${c.name}`).join(" · ")),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.merge_into")), sel), rn.node,
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.rationale")), ta));
  const dlg = openDialog("review.merge_title", body, [btn("btn.merge", () => { void (async () => {
    setError(null);
    const r = await window.obai.api("POST", "/api/proposals/merge", { pids: chosen.map((c) => c.id), into: state.into, reviewer: rn.get(), rationale: state.rationale, request_id: uid(), expected_revision: rv.data?.revision });
    if (isErr(r)) { setError(r); return; }
    dlg.close(); setNotice(`${t("review.merge_done")} ${r.into}`);
    rv.sel.clear(); rv.detailId = null; await showScreen("review", true);
  })(); }, { primary: true, id: "btn-do-merge" })], "dlg-merge");
}

// From a detail: that term only. From the list bar or the `r` key: the ticked rows in the list, or else the row with the cursor.
async function openReject(only?: string): Promise<void> {
  const ids: string[] = only ? [only] : ticked().length ? ticked() : curItem() ? [curItem().id] : [];
  if (!ids.length) return;
  const states = await call("GET", "/api/proposals"); // fresh revision and hash: the owner signs exactly what is shown
  if (!states) return;
  const members = ids.map((id) => states.find((s: any) => s.proposal === id)).filter(Boolean)
    .map((s: any) => ({ proposal: s.proposal, revision: s.latest_revision, hash: s.latest_hash, name: s.name, status: s.status }));
  const reason = { text: "" };
  const ta = el("textarea", { id: "reject-reason", rows: 3, "aria-label": t("review.reason"), oninput: () => { reason.text = ta.value; } });
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("review.reject_note")),
    el("ul", {}, ...members.map((m) => el("li", {}, `${m.proposal} r${m.revision} ${m.name} (${tv("pstatus.", m.status)})`))),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.reason")), ta), approveHint() ?? "");
  const dlg = openDialog("review.reject_title", body, [btn("btn.reject", () => { void (async () => {
    setError(null);
    if (!reason.text.trim()) { setError({ error: "schema_validation", message: t("review.reason_needed") }); return; }
    const r = await window.obai.rejectProposals({ members: members.map((m) => ({ proposal: m.proposal, revision: m.revision, hash: m.hash })), reason: reason.text });
    if (isErr(r)) { setError(r); return; }
    dlg.close(); setNotice(`${t("review.rejected")} ${(r.rejected ?? []).join(", ")}`);
    ids.forEach((id) => rv.sel.delete(id)); await showScreen("review", true);
  })(); }, { primary: true, id: "btn-do-reject", disabled: !canApprove() })], "dlg-reject");
}

async function openDeprecate(it: any = curItem()): Promise<void> {
  if (!it) return;
  if (it.status !== "approved" || !it.term_id) { setError({ error: "invalid_request", message: t("review.deprecate_only_approved") }); return; }
  const appr = await call("GET", "/api/inbox?status=approved&limit=200");
  if (!appr) return;
  const others = (appr.items ?? []).filter((i: any) => i.term_id && i.term_id !== it.term_id);
  const st = { replacement: "", note: "" };
  const sel = el("select", { id: "dep-replacement", "aria-label": t("review.replacement"), onchange: () => { st.replacement = sel.value; } },
    el("option", { value: "" }, t("review.no_replacement")), ...others.map((o: any) => el("option", { value: o.term_id }, `${o.term_id} ${o.name}`)));
  // BACKLOG 106: an address in the note blocks every later release if it is ever registered as a source
  const address = el("p", { class: "warn", id: "dep-address", hidden: true }, t("review.dep_address"));
  const ta = el("textarea", { id: "dep-note", rows: 3, "aria-label": t("review.dep_note"), oninput: () => {
    st.note = ta.value; address.hidden = !/(https?:|file:|www\.|\/Users\/|~\/)/i.test(ta.value);
  } });
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("review.deprecate_note")), el("p", {}, `${it.term_id} · ${it.name}`),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.replacement")), sel),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.dep_note")), ta), address, approveHint() ?? "");
  const dlg = openDialog("review.deprecate_title", body, [btn("btn.deprecate", () => { void (async () => {
    setError(null);
    if (!st.note.trim()) { setError({ error: "schema_validation", message: t("review.note_needed") }); return; }
    const r = await window.obai.deprecateTerm({ term: it.term_id, replacement: st.replacement || null, note: st.note });
    if (isErr(r)) { setError(r); return; }
    dlg.close(); setNotice(`${t("review.deprecated")} ${it.term_id}`); await showScreen("review", true);
  })(); }, { primary: true, id: "btn-do-deprecate", disabled: !canApprove() })], "dlg-deprecate");
}

function openHelp(): void {
  const keys: [string, string][] = [["j / ↓", "kb.next"], ["k / ↑", "kb.prev"], ["Enter", "kb.open"], ["x", "kb.select"], ["c", "kb.comment"], ["e", "kb.edit"], ["r", "kb.reject"], ["?", "kb.help"]];
  openDialog("kb.title", el("table", {}, el("tbody", {}, ...keys.map(([k, d]) => el("tr", {}, el("td", {}, el("kbd", {}, k)), el("td", {}, t(d)))))), [], "dlg-help");
}

// ------------------------------------------------------------------ keyboard
function typing(target: EventTarget | null): boolean {
  const n = target as HTMLElement | null;
  if (!n || !n.tagName) return false;
  return ["INPUT", "TEXTAREA", "SELECT"].includes(n.tagName) || n.isContentEditable;
}
document.addEventListener("keydown", (ev) => {
  if (currentScreen !== "review" || rv.view !== "list" || dialogOpen() || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (typing(ev.target)) return;
  const tgt = ev.target as HTMLElement;
  const inNav = !!tgt.closest && !!tgt.closest("#nav");
  const onBody = tgt === document.body || tgt.id === "inbox-list" || !!(tgt.closest && tgt.closest("#inbox-list"));
  const k = ev.key;
  const move = (d: number): void => {
    ev.preventDefault();
    const n = items().length;
    if (!n) return;
    rv.cur = Math.max(0, Math.min(n - 1, rv.cur + d)); rv.focusList = true; void renderScreen();
  };
  if (k === "?" ) { ev.preventDefault(); openHelp(); return; }
  if (inNav) return;
  if (k === "j" || (k === "ArrowDown" && onBody)) return move(1);
  if (k === "k" || (k === "ArrowUp" && onBody)) return move(-1);
  const it = curItem();
  if (!it) return;
  if (k === "Enter" && onBody) { ev.preventDefault(); rv.focusList = true; void loadDetail(it.id); return; }
  if (k === "x") { ev.preventDefault(); setTick(it.id, !rv.sel.has(it.id)); return; }
  if (k === "c") { ev.preventDefault(); void (async () => { if (rv.detailId !== it.id) await loadDetail(it.id); (document.getElementById("note-text") as HTMLElement | null)?.focus(); })(); return; }
  if (k === "e") { ev.preventDefault(); void (async () => { if (rv.detailId !== it.id) await loadDetail(it.id); (document.getElementById("edit-label-en") as HTMLElement | null)?.focus(); })(); return; }
  if (k === "r") { ev.preventDefault(); void openReject(); return; }
});

// ------------------------------------------------------------------ views
function viewTabs(): HTMLElement {
  const mk = (v: ReviewView, key: string) => el("button", { type: "button", id: "rvtab-" + v, class: "tab" + (rv.view === v ? " current" : ""), "aria-pressed": rv.view === v ? "true" : "false",
    onclick: () => { void setReviewView(v); } }, t(key));
  return el("div", { class: "tabs", role: "group", "aria-label": t("review.views") }, mk("list", "review.tab.list"), mk("graph", "review.tab.graph"), mk("tree", "review.tab.tree"), mk("pending", "review.tab.pending"), mk("workbooks", "review.tab.workbooks"));
}
async function setReviewView(v: ReviewView): Promise<void> {
  rv.view = v;
  await showScreen("review", true);
}

function filtersBar(): HTMLElement {
  const sel = (id: string, labelKey: string, key: "status" | "kind" | "sort", opts: string[], prefix: string) => {
    const s = el("select", { id, "aria-label": t(labelKey), onchange: () => { (rv.f as any)[key] = s.value; rv.offset = 0; rv.cur = 0; void showScreen("review", true); } },
      ...(key === "sort" ? [] : [el("option", { value: "" }, t("review.any"))]),
      ...opts.map((o) => el("option", { value: o, selected: (rv.f as any)[key] === o }, prefix ? tv(prefix, o) : o)));
    return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), s);
  };
  const q = el("input", { type: "text", id: "f-q", value: rv.f.q, "aria-label": t("review.search"), onchange: () => { rv.f.q = q.value; rv.offset = 0; rv.cur = 0; void showScreen("review", true); } });
  const g = el("input", { type: "text", id: "f-group", value: rv.f.group, placeholder: "terms/core", "aria-label": t("review.group"), onchange: () => { rv.f.group = g.value.trim(); rv.offset = 0; rv.cur = 0; void showScreen("review", true); } });
  const ch = el("input", { type: "checkbox", id: "f-changes", checked: rv.f.changes, onchange: () => { rv.f.changes = ch.checked; rv.offset = 0; rv.cur = 0; void showScreen("review", true); } });
  return el("div", { class: "row filters" }, sel("f-status", "review.status", "status", STATUSES, "pstatus."), sel("f-kind", "review.kind", "kind", ["class", "object_property"], ""),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.group")), g), el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.search")), q),
    el("label", { class: "field check" }, ch, t("review.changes_requested")), sel("f-sort", "review.sort", "sort", ["id", "name", "status", "group"], "sort."));
}

function countsBar(): HTMLElement {
  const c = rv.data?.counts ?? {};
  return el("p", { class: "counts", id: "inbox-counts" }, ...STATUSES.map((s) => el("span", { class: "chip" }, `${tv("pstatus.", s)}: ${c[s] ?? 0}`)));
}

function pager(): HTMLElement {
  const d = rv.data;
  const total = d?.total ?? 0;
  const from = total ? rv.offset + 1 : 0, to = Math.min(total, rv.offset + (d?.items?.length ?? 0));
  const page = (off: number) => { rv.offset = Math.max(0, off); rv.cur = 0; void showScreen("review", true); };
  return el("div", { class: "pager" }, btn("btn.prev_page", () => page(rv.offset - rv.limit), { id: "btn-prev-page", ghost: true, disabled: rv.offset <= 0 }),
    el("span", { id: "page-info" }, `${from}–${to} / ${total}`),
    btn("btn.next_page", () => page(rv.offset + rv.limit), { id: "btn-next-page", ghost: true, disabled: rv.offset + rv.limit >= total }));
}

function inboxList(): HTMLElement {
  const its = items();
  const list = el("div", { id: "inbox-list", class: "inbox", tabindex: "0", role: "group", "aria-label": t("review.inbox") });
  if (!its.length) { list.append(el("p", { class: "muted" }, t("review.none"))); return list; }
  list.append(el("table", {}, el("thead", {}, el("tr", {}, ...["", "review.col.proposal", "review.col.name", "review.col.kind", "review.status", "review.group", "review.col.en", "review.col.fr", "review.notes"].map((k) => el("th", { scope: "col" }, k ? t(k) : t("review.select"))))),
    el("tbody", {}, ...its.map((i, idx) => {
      const tr = el("tr", { id: "row-" + i.id, "aria-current": idx === rv.cur ? "true" : null, class: (idx === rv.cur ? "cur " : "") + (rv.detailId === i.id ? "open" : ""), onclick: () => { rv.cur = idx; rv.focusList = true; void loadDetail(i.id); } },
        el("td", {}, el("input", { type: "checkbox", checked: rv.sel.has(i.id), "aria-label": `${t("review.select")} ${i.id}`, onclick: (ev: Event) => { ev.stopPropagation(); setTick(i.id, (ev.target as HTMLInputElement).checked); } })),
        el("td", { class: "mono" }, i.id), el("td", {}, i.name), el("td", {}, i.kind), el("td", {}, pill(i.status === "approved" ? "approved" : i.status === "proposed" ? "in_review" : "draft", tv("pstatus.", i.status))),
        el("td", {}, i.group), el("td", {}, i.label_en ?? ""), el("td", {}, i.label_fr ?? ""),
        el("td", {}, `${i.notes}`, i.changes_requested ? el("span", { class: "chip bad" }, t("review.changes_flag")) : null, ...(i.recommended ?? []).map((r: string) => el("span", { class: "chip" }, tv("rec.", r)))));
      return tr;
    }))));
  return list;
}

function detailPane(): HTMLElement | null {
  if (!rv.detailId || !rv.edit) return null;
  const it = shownTerm();
  const c = card("review.detail");
  c.id = "detail";
  c.setAttribute("aria-label", `${t("review.detail")} ${it.id} ${it.name ?? ""}`);
  const last = rv.detail ? rv.detail.revisions[rv.detail.revisions.length - 1] : null;
  c.append(el("p", {}, el("b", {}, `${it.id} ${it.name ?? ""}`), ` · ${it.kind ?? ""} · `, pill("in_review", tv("pstatus.", it.status ?? "")), ` · ${it.group ?? ""}`, it.term_id ? ` · ${it.term_id}` : "",
    last ? ` · r${last.revision}` : it.latest_revision ? ` · r${it.latest_revision}` : ""));
  if (rv.detailMissing) c.append(el("p", { class: "warn", id: "detail-missing" }, t("review.detail_unavailable")));
  // edit (EN | FR side by side, independent of the UI language)
  const e = rv.edit;
  const mk = (field: "labels" | "definitions", lang: "en" | "fr", multiline: boolean, id: string): HTMLElement => {
    const common = { id, lang, "aria-label": `${t(field === "labels" ? "review.label" : "review.definition")} (${lang.toUpperCase()})` };
    if (multiline) { const ta = el("textarea", { ...common, rows: 3, oninput: () => { e[field][lang] = ta.value; } }); ta.value = e[field][lang]; return ta; }
    const inp = el("input", { ...common, type: "text", value: e[field][lang], oninput: () => { e[field][lang] = inp.value; } });
    return inp;
  };
  const col = (lang: "en" | "fr") => el("div", {}, el("span", { class: "lang" }, lang.toUpperCase()), mk("labels", lang, false, `edit-label-${lang}`), mk("definitions", lang, true, `edit-def-${lang}`));
  c.append(el("div", { class: "bi" }, el("div", { class: "flabel" }, `${t("review.label")} / ${t("review.definition")}`), el("div", { class: "bicols" }, col("en"), col("fr"))),
    el("div", { class: "actions" }, btn("btn.save_revision", () => { void saveEdit(it.id, e); }, { id: "btn-save-revision", primary: true }),
      btn("btn.split", () => openSplit(it), { id: "btn-split", ghost: true }), btn("btn.merge", openMerge, { id: "btn-merge", ghost: true, disabled: ticked().length < 2 }),
      btn("btn.reject", () => { void openReject(it.id); }, { id: "btn-reject", ghost: true, disabled: !canApprove() }),
      btn("btn.deprecate", () => { void openDeprecate(it); }, { id: "btn-deprecate", ghost: true, disabled: !canApprove() || it.status !== "approved" })));
  // evidence: each anchor opens the source and its locator
  c.append(el("h3", {}, t("review.evidence")));
  const ev: any[] = last?.evidence ?? [];
  c.append(ev.length ? el("ul", { class: "evidence" }, ...ev.map((x, i) => {
    const a = x.anchor ?? {};
    return el("li", {}, pill(x.relation === "supports" ? "approved" : "draft", tv("rel.", x.relation)), " ",
      el("button", { type: "button", class: "linklike", id: "ev-" + i, onclick: () => { void whenIdle("screen", () => { srcFocus = { source: a.source, locator: a.locator }; void showScreen("sources"); }); } }, `${a.source}@${a.revision} ${JSON.stringify(a.locator ?? {})}`),
      a.language ? el("span", { class: "muted" }, ` (${a.language})`) : null);
  })) : el("p", { class: "muted" }, rv.detailMissing ? t("review.evidence_unavailable") : t("findings.none")));
  if (rv.detail && LIVE_STATUSES.includes(rv.detail.state?.status)) {
    c.append(el("div", { class: "actions" }, btn("addev.open", () => { void openAddEvidence(it.id, it.name ?? ""); }, { id: "btn-add-evidence", ghost: true }),
      btn("links.open", () => { void openLinks(it.id); }, { id: "btn-links", ghost: true })));
  }
  // notes
  c.append(el("h3", {}, t("review.notes")), notesPanel(it.id));
  // revision diff
  const nrev = rv.detail ? rv.detail.revisions.length : 1;
  if (nrev > 1) {
    const a = { v: Math.max(1, nrev - 1) }, b = { v: nrev };
    const opts = (cur: number) => Array.from({ length: nrev }, (_, i) => i + 1).map((n) => el("option", { value: String(n), selected: n === cur }, `r${n}`));
    const sa = el("select", { id: "diff-a", "aria-label": t("diff.a"), onchange: () => { a.v = Number(sa.value); } }, ...opts(a.v));
    const sb = el("select", { id: "diff-b", "aria-label": t("diff.b"), onchange: () => { b.v = Number(sb.value); } }, ...opts(b.v));
    c.append(el("h3", {}, t("review.revdiff")), el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("diff.a")), sa), el("label", { class: "field" }, el("span", { class: "flabel" }, t("diff.b")), sb),
      btn("btn.diff", () => { void runDiff2(it.id, a.v, b.v); }, { id: "btn-rev-diff" })));
  }
  if (rv.diff) c.append(diffView(rv.diff));
  return c;
}

function diffView(d: any): HTMLElement {
  const box = el("div", { class: "group", id: "rev-diff" }, el("p", {}, `${d.proposal} r${d.from} → r${d.to}`));
  const ch: any[] = d.changes ?? [];
  box.append(ch.length ? table(["review.field", "review.before", "review.after"], ch.map((c) => [c.field, JSON.stringify(c.before ?? null), JSON.stringify(c.after ?? null)])) : el("p", { class: "muted" }, t("diff.no_change")));
  if ((d.evidence_added ?? []).length) box.append(el("p", { class: "ok" }, `+ ${t("review.evidence")}: ${d.evidence_added.join("; ")}`));
  if ((d.evidence_removed ?? []).length) box.append(el("p", { class: "bad" }, `− ${t("review.evidence")}: ${d.evidence_removed.join("; ")}`));
  return box;
}

function notesPanel(id: string): HTMLElement {
  const wrap = el("div", { id: "notes-panel" });
  wrap.append(rv.notes.length ? el("ul", { class: "notes" }, ...rv.notes.map((n) => el("li", {},
    el("b", {}, tv("note.", n.type)), n.value ? ` · ${tv("grade.", n.value) || n.value}` : "", n.text ? ` — ${n.text}` : "",
    el("div", { class: "muted" }, `${n.reviewer?.name ?? ""} (${t("review.unverified")}) · r${n.revision} · ${n.time ?? ""}`)))) : el("p", { class: "muted" }, t("review.no_notes")));
  const st = { type: "comment", value: "", text: "" };
  const typeSel = el("select", { id: "note-type", "aria-label": t("review.note_type"), onchange: () => { st.type = typeSel.value; st.value = st.type === "grade" ? GRADES[0] : st.type === "recommend" ? "approve" : ""; drawValue(); } },
    ...NOTE_TYPES.map((x) => el("option", { value: x }, tv("note.", x))));
  const valueHolder = el("span", {});
  const drawValue = (): void => {
    const opts = st.type === "grade" ? GRADES : st.type === "recommend" ? ["approve", "reject"] : [];
    if (!opts.length) { valueHolder.replaceChildren(); return; }
    const vs = el("select", { id: "note-value", "aria-label": t("review.note_value"), onchange: () => { st.value = vs.value; } }, ...opts.map((o) => el("option", { value: o, selected: o === st.value }, st.type === "grade" ? tv("grade.", o) : tv("rec.", o))));
    valueHolder.replaceChildren(el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.note_value")), vs));
  };
  const ta = el("textarea", { id: "note-text", rows: 2, "aria-label": t("review.note_text"), oninput: () => { st.text = ta.value; } });
  const rn = reviewerField();
  wrap.append(el("div", { class: "form" }, el("p", { class: "muted" }, t("review.unsigned_note")), el("div", { class: "row" }, rn.node, el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.note_type")), typeSel), valueHolder),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.note_text")), ta),
    btn("btn.add_note", () => { void addNote(st.type, st.value, st.text, id); }, { id: "btn-add-note", primary: true })));
  return wrap;
}

// ---- list view: inbox + approve group (as before)
function listView(main: HTMLElement): void {
  const c = card("review.inbox", filtersBar(), countsBar(), inboxList(), pager(),
    el("div", { class: "actions" }, btn("addterm.open", () => { void openAddTerm(); }, { id: "btn-add-term", primary: true }),
      el("button", { type: "button", id: "btn-help", class: "ghost", onclick: openHelp }, t("kb.hint")),
      btn("btn.merge", openMerge, { id: "btn-merge-top", ghost: true, disabled: ticked().length < 2 }),
      btn("btn.reject", () => { void openReject(); }, { id: "btn-reject-top", ghost: true, disabled: !canApprove() || (!ticked().length && !curItem()) }),
      el("span", { class: "muted", id: "tick-count", role: "status" }, tickText())));
  main.append(c);
  const d = detailPane();
  if (d) main.append(d);
  // group approval (the whole pending group, exactly as shown)
  const gv = card("review.title");
  if (review && review.items && review.items.length) {
    gv.append(table(["review.col.proposal", "review.col.revision", "review.col.kind", "review.col.name", "review.col.en", "review.col.fr", "review.col.hash"],
      review.items.map((i: any) => [i.proposal, String(i.revision), String(i.kind), String(i.name), String(i.labels?.en ?? ""), String(i.labels?.fr ?? ""), mono(short(i.hash))])));
    const problems: any[] = review.problems ?? [];
    if (problems.length) gv.append(problemList(problems));
    if (versionReleased()) gv.append(el("p", { class: "warn", id: "group-version" }, `${t("nextver.review")} (${proj.version})`),
      btn("btn.goto_version", () => goTo("publish", "next-version", "version-input"), { id: "btn-review-version", ghost: true }));
    gv.append(el("p", { id: "group-digest" }, `${t("review.digest")}: `, mono(short(review.approval_digest))));
    gv.append(btn("btn.approve_group", () => { void (async () => {
      setError(null);
      if (!review || !review.design) { setError({ error: "missing_dependency", message: t("review.need_design") }); return; }
      const r = await window.obai.approveGroup({ group: review.group, members: review.members, design_digest: review.design.digest, expected_revision: proj?.revision });
      if (isErr(r)) setError(r); else setNotice(t("touchid.approved"));
      await showScreen("review", true);
    })(); }, { primary: true, id: "btn-approve-group", disabled: !canApprove() || problems.length > 0 }), approveHint() ?? "");
  } else gv.append(el("p", { class: "muted" }, t("review.none")));
  main.append(gv);
}

// ---- graph and tree
async function loadGraph(): Promise<void> { rv.graph = await call("GET", `/api/graph?scope=${rv.scope}`); }
async function loadTree(): Promise<void> { rv.tree = await call("GET", `/api/tree?scope=${rv.scope}`); }
async function loadPending(): Promise<void> { rv.pending = await call("GET", "/api/diff/pending"); }

function showOnly(id: string): void { // clears every other filter: each of them could hide the term
  rv.view = "list"; rv.f = { status: "", group: "", kind: "", q: id, changes: false, sort: rv.f.sort }; rv.offset = 0; rv.cur = 0;
}
// The list bar and the keyboard act on the row with the cursor, so it follows a term that a button opens.
function cursorOn(id: string): void { rv.cur = Math.max(0, items().findIndex((i) => i.id === id)); }
// Moves the page and the focus to a part that was drawn again, or to a text field in it (BACKLOG 91). Never to a
// button: a key that is still held down would press it, and could remove another link or ask for Touch ID.
function moveTo(part: string, field = ""): void {
  const p = document.getElementById(part), f = field ? document.getElementById(field) : null;
  if (!p) return;
  p.scrollIntoView({ block: "start" });
  if (f) { f.focus({ preventScroll: true }); f.scrollIntoView({ block: "nearest" }); return; }
  p.tabIndex = -1; // only while it has the focus: otherwise a click in it would take the arrow keys from the list
  p.addEventListener("blur", () => p.removeAttribute("tabindex"), { once: true });
  p.focus({ preventScroll: true });
}
function openTerm(id: string, field = ""): void {
  showOnly(id);
  void (async () => {
    await showScreen("review", true); cursorOn(id); await loadDetail(id);
    if (rv.detailId === id) moveTo("detail", field); // unless another term was opened meanwhile
  })();
}

function scopeBar(): HTMLElement {
  const s = el("select", { id: "scope", "aria-label": t("review.scope"), onchange: () => { rv.scope = s.value; void showScreen("review", true); } },
    el("option", { value: "preview", selected: rv.scope === "preview" }, t("review.scope.preview")), el("option", { value: "approved", selected: rv.scope === "approved" }, t("review.scope.approved")));
  return el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.scope")), s));
}

function graphView(main: HTMLElement): void {
  const g = rv.graph;
  const c = card("review.tab.graph", scopeBar());
  if (!g) { main.append(c); return; }
  if (g.truncated) c.append(el("p", { class: "warn" }, t("review.truncated")));
  const nodes: any[] = g.nodes ?? [], edges: any[] = g.edges ?? [];
  if (!nodes.length) { c.append(el("p", { class: "muted" }, t("review.none"))); main.append(c); return; }
  // layered layout: parents above children (subClassOf / subPropertyOf); properties without a parent go in a band below
  const parentOf = new Map<string, string[]>();
  for (const e of edges) if (e.type === "subClassOf" || e.type === "subPropertyOf") parentOf.set(e.from, [...(parentOf.get(e.from) ?? []), e.to]);
  const depth = new Map<string, number>();
  const depthOf = (id: string, seen: Set<string>): number => {
    if (depth.has(id)) return depth.get(id)!;
    if (seen.has(id)) return 0;
    const ps = parentOf.get(id) ?? [];
    const d = ps.length ? 1 + Math.max(...ps.map((p) => depthOf(p, new Set([...seen, id])))) : 0;
    depth.set(id, d);
    return d;
  };
  nodes.forEach((n) => depthOf(n.id, new Set()));
  const classMax = Math.max(0, ...nodes.filter((n) => n.kind !== "object_property").map((n) => depth.get(n.id) ?? 0));
  const layerOf = (n: any): number => (n.kind === "object_property" && !(parentOf.get(n.id) ?? []).length ? classMax + 1 : (depth.get(n.id) ?? 0));
  const layers = new Map<number, any[]>();
  for (const n of nodes) layers.set(layerOf(n), [...(layers.get(layerOf(n)) ?? []), n]);
  const W = 170, H = 84, NW = 150, NH = 40;
  const pos = new Map<string, { x: number; y: number }>();
  let maxCount = 1;
  for (const [l, ns] of layers) {
    ns.sort((a, b) => String(a.name).localeCompare(String(b.name)));
    maxCount = Math.max(maxCount, ns.length);
    ns.forEach((n, i) => pos.set(n.id, { x: 20 + i * W, y: 20 + l * H }));
  }
  const nl = Math.max(...layers.keys()) + 1;
  const width = 40 + maxCount * W, height = 40 + nl * H;
  const NS = "http://www.w3.org/2000/svg";
  const svgEl = (tag: string, attrs: Record<string, string>, ...kids: (Node | string)[]): SVGElement => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    for (const k of kids) n.append(k);
    return n as SVGElement;
  };
  const svg = svgEl("svg", { id: "graph-svg", viewBox: `0 0 ${width} ${height}`, width: String(width * rvZoom), height: String(height * rvZoom), role: "group", "aria-label": t("review.tab.graph") });
  svg.append(svgEl("defs", {}, svgEl("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "9", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" }, svgEl("path", { d: "M0 0L10 5L0 10z", class: "arrowhead" }))));
  for (const e of edges) {
    const a = pos.get(e.from), b = pos.get(e.to);
    if (!a || !b) continue;
    const line = svgEl("line", { x1: String(a.x + NW / 2), y1: String(a.y + (a.y < b.y ? NH : 0)), x2: String(b.x + NW / 2), y2: String(b.y + (a.y < b.y ? 0 : NH)), class: "edge " + e.type, "marker-end": "url(#arrow)" });
    line.append(svgEl("title", {}, `${e.from} ${e.type} ${e.to}`));
    svg.append(line);
  }
  for (const n of nodes) {
    const p = pos.get(n.id)!;
    const label = (LANG === "fr" ? n.label?.fr : n.label?.en) || n.label?.en || n.name || n.id;
    const shown = String(label).slice(0, 22), sub = n.kind === "external" ? t("review.external") : tv("pstatus.", n.status);
    const g1 = svgEl("g", { class: `node ${n.kind} st-${n.status}`, tabindex: "0", role: "button", "data-id": n.id },
      svgEl("rect", { x: String(p.x), y: String(p.y), width: String(NW), height: String(NH), rx: n.kind === "object_property" ? "20" : "4" }),
      svgEl("text", { id: `gn-${n.id}-a`, x: String(p.x + 8), y: String(p.y + 17) }, shown),
      svgEl("text", { id: `gn-${n.id}-b`, x: String(p.x + 8), y: String(p.y + 32), class: "sub" }, sub));
    g1.append(svgEl("title", {}, `${n.id} ${n.name ?? ""}`));
    if (n.kind !== "external") {
      g1.addEventListener("click", () => openTerm(n.id));
      g1.addEventListener("keydown", (ev) => { if ((ev as KeyboardEvent).key === "Enter" || (ev as KeyboardEvent).key === " ") { ev.preventDefault(); openTerm(n.id); } });
    }
    svg.append(g1);
  }
  c.append(el("div", { class: "actions" }, btn("btn.zoom_in", () => { rvZoom = Math.min(2.5, rvZoom + 0.25); void renderScreen(); }, { ghost: true, id: "btn-zoom-in" }),
    btn("btn.zoom_out", () => { rvZoom = Math.max(0.5, rvZoom - 0.25); void renderScreen(); }, { ghost: true, id: "btn-zoom-out" }),
    el("span", { class: "legend" }, ...["proposed", "approved", "changed-after-approval", "deprecated"].map((s) => el("span", { class: "chip st-" + s }, tv("pstatus.", s))), el("span", { class: "chip ext" }, t("review.external")))),
    el("div", { class: "graphwrap" }, svg));
  main.append(c);
}
let rvZoom = 1;

function treeNode(n: any): HTMLElement {
  const label = (LANG === "fr" ? n.label?.fr : n.label?.en) || n.label?.en || n.id;
  const head = el("button", { type: "button", class: "linklike", onclick: () => { if (n.kind !== "external") openTerm(n.id); } }, `${label} `, el("span", { class: "muted" }, `${n.id}${n.status ? " · " + tv("pstatus.", n.status) : ""}`));
  if (n.cycle) return el("li", {}, head, " ", el("span", { class: "warn" }, t("review.cycle")));
  const kids: any[] = n.children ?? [];
  if (!kids.length) return el("li", { class: "leaf" }, head);
  return el("li", {}, el("details", { open: "" }, el("summary", {}, `${label} (${kids.length})`), el("div", {}, head), el("ul", {}, ...kids.map(treeNode))));
}
function treeView(main: HTMLElement): void {
  const c = card("review.tab.tree", scopeBar());
  const tr = rv.tree;
  if (tr) {
    c.append(el("h3", {}, t("review.classes")), (tr.classes ?? []).length ? el("ul", { class: "tree", id: "tree-classes" }, ...tr.classes.map(treeNode)) : el("p", { class: "muted" }, t("review.none")),
      el("h3", {}, t("review.properties")), (tr.properties ?? []).length ? el("ul", { class: "tree" }, ...tr.properties.map(treeNode)) : el("p", { class: "muted" }, t("findings.none")));
  }
  main.append(c);
}

function pendingView(main: HTMLElement): void {
  const c = card("review.tab.pending", el("p", { class: "muted" }, t("review.pending_note")));
  const items2: any[] = rv.pending?.pending ?? [];
  c.append(items2.length ? el("ul", { class: "findings", id: "pending-list" }, ...items2.map((p) => el("li", {},
    el("b", {}, p.proposal), ` ${p.change === "new" ? t("review.pending_new") + " " + (p.name ?? "") : t("review.pending_changed") + " " + (p.term ?? "")}`,
    p.changes && p.changes.length ? table(["review.field", "review.before", "review.after"], p.changes.map((x: any) => [x.field, JSON.stringify(x.before ?? null), JSON.stringify(x.after ?? null)])) : null))) : el("p", { class: "muted" }, t("findings.none")));
  c.append(btn("btn.release_diff", () => { void (async () => {
    setError(null);
    rv.release = await call("GET", "/api/diff/release");
    await renderScreen();
  })(); }, { id: "btn-release-diff", ghost: true }));
  if (rv.release) {
    const r = rv.release;
    c.append(el("div", { class: "group", id: "release-diff" }, el("p", {}, `${t("releases.version")} ${r.release} · ${t("releases.compat")}: `, el("b", {}, tv("compat.", r.classification)), ` (${(r.changes ?? []).length} ${t("releases.changes")})`),
      (r.changes ?? []).length ? el("ul", { class: "findings" }, ...r.changes.map((x: any) => el("li", {}, changeText(x)))) : null));
  }
  main.append(c);
}

// ---- workbooks
async function loadImports(): Promise<void> {
  const r = await call("GET", "/api/workbooks/imports");
  rv.imports = r?.imports ?? [];
}
async function showImport(id: string): Promise<void> {
  const r = await call("GET", `/api/workbooks/imports/${id}`);
  if (!r) return;
  rv.imp = r;
  await renderScreen();
}
async function doExport(): Promise<void> {
  setError(null);
  const r = await window.obai.exportWorkbook({ group: rv.wbGroup || undefined, audience: rv.wbAudience as "internal" | "external" });
  if (isErr(r)) { setError(r); return; }
  if (r.cancelled) return;
  rv.wbResult = { kind: "export", ...r };
  setNotice(`${t("wb.exported")} ${r.workbook} (${r.rows})`);
  await showScreen("review", true);
}
async function doImport(): Promise<void> {
  setError(null);
  const r = await window.obai.importWorkbook();
  if (isErr(r)) { setError(r); return; }
  if (r.cancelled) return;
  rv.wbResult = { kind: "import", ...r };
  await showScreen("review", true);
  if (r.import) await showImport(r.import);
}
function openApply(): void {
  const imp = rv.imp;
  if (!imp) return;
  const valid: any[] = (imp.rows ?? []).filter((r: any) => r.outcome === "valid");
  const chosen = new Set<number>(valid.map((r) => r.sheet_row));
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("wb.apply_note")),
    el("ul", { class: "checks" }, ...valid.map((r) => el("li", {}, el("label", { class: "field check" },
      el("input", { type: "checkbox", checked: true, "data-row": String(r.sheet_row), onchange: (ev: Event) => { const on = (ev.target as HTMLInputElement).checked; if (on) chosen.add(r.sheet_row); else chosen.delete(r.sheet_row); } }),
      `${r.proposal} · ${tv("wb.action.", r.action)} · ${r.reviewer}${r.comment ? " — " + r.comment : ""}`)))), approveHint() ?? "");
  const dlg = openDialog("wb.apply_title", body, [btn("btn.apply", () => { void (async () => {
    setError(null);
    if (!chosen.size) { setError({ error: "invalid_request", message: t("wb.pick_rows") }); return; }
    const all = chosen.size === valid.length;
    const r = await window.obai.applyImport(all ? { import: imp.id } : { import: imp.id, rows: [...chosen].sort((a, b) => a - b) });
    if (isErr(r)) { setError(r); return; }
    dlg.close(); setNotice(`${t("wb.applied")} ${imp.id}: ${r.applied}`);
    await showScreen("review", true); await showImport(imp.id);
  })(); }, { primary: true, id: "btn-do-apply", disabled: !canApprove() })], "dlg-apply");
}

function workbooksView(main: HTMLElement): void {
  const grp = el("input", { type: "text", id: "wb-group", value: rv.wbGroup, placeholder: "terms/core", "aria-label": t("review.group"), oninput: () => { rv.wbGroup = grp.value.trim(); } });
  const radio = (v: string, key: string) => el("label", { class: "field check" }, el("input", { type: "radio", name: "aud", id: "aud-" + v, checked: rv.wbAudience === v, onchange: () => { rv.wbAudience = v; void renderScreen(); } }), t(key));
  const ex = card("wb.export", el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("review.group")), grp), radio("internal", "wb.internal"), radio("external", "wb.external")),
    el("p", { class: "muted", id: "aud-note" }, rv.wbAudience === "external" ? t("wb.external_note") : t("wb.internal_note")),
    el("div", { class: "actions" }, btn("btn.export", () => { void doExport(); }, { id: "btn-export", primary: true }), btn("btn.import", () => { void doImport(); }, { id: "btn-import" })));
  const wr = rv.wbResult;
  if (wr) {
    if (wr.kind === "export") ex.append(el("p", { id: "wb-result" }, `${t("wb.exported")} ${wr.workbook} · ${wr.rows} · ${tv("wb.", wr.audience)}${wr.path ? " · " : ""}`, wr.path ? mono(wr.path) : null));
    else ex.append(el("p", { id: "wb-result" }, wr.duplicate ? t("wb.duplicate") : `${t("wb.imported")} ${wr.import}`, " · ", summaryChips(wr.summary)));
  }
  main.append(ex);
  const lc = card("wb.imports");
  lc.append(rv.imports.length ? table(["wb.id", "wb.summary", "wb.applied_by", ""], rv.imports.map((i) => [i.id, summaryChips(i.summary), i.applied_by ?? "—", btn("btn.open", () => { void showImport(i.id); }, { ghost: true, id: "btn-imp-" + i.id })])) : el("p", { class: "muted" }, t("wb.none")));
  main.append(lc);
  if (rv.imp) {
    const imp = rv.imp;
    const rc = card("wb.rows", el("p", {}, `${imp.id} · `, summaryChips(imp.summary), imp.applied_by ? el("span", { class: "ok" }, ` · ${t("wb.applied_by")} ${imp.applied_by}`) : null));
    rc.id = "import-rows";
    rc.append((imp.rows ?? []).length ? table(["wb.sheet_row", "review.col.proposal", "wb.action", "wb.outcome", "wb.why", "wb.reviewer", "wb.grade", "review.note_text"],
      imp.rows.map((r: any) => [String(r.sheet_row), r.proposal, tv("wb.action.", r.action), el("span", { class: "outcome " + r.outcome }, tv("wb.o.", r.outcome)), r.why ?? "", r.reviewer ?? "", r.grade ?? "", r.comment ?? ""])) : el("p", { class: "muted" }, t("findings.none")));
    const nvalid = (imp.rows ?? []).filter((r: any) => r.outcome === "valid").length;
    rc.append(btn("btn.apply_valid", openApply, { id: "btn-apply-valid", primary: true, disabled: !nvalid || !!imp.applied_by || !canApprove() }), approveHint() ?? "");
    main.append(rc);
  }
}
function summaryChips(s: any): HTMLElement {
  return el("span", {}, ...["valid", "stale", "duplicate", "invalid", "no-action"].map((k) => el("span", { class: "chip outcome " + k }, `${tv("wb.o.", k)}: ${s?.[k] ?? 0}`)));
}

screenRenderers.review = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  main.append(viewTabs());
  if (rv.view === "list") listView(main);
  else if (rv.view === "graph") graphView(main);
  else if (rv.view === "tree") treeView(main);
  else if (rv.view === "pending") pendingView(main);
  else workbooksView(main);
  if (rv.focusList) { rv.focusList = false; window.setTimeout(() => document.getElementById("inbox-list")?.focus(), 0); }
};

// ------------------------------------------------------------------ conflict recovery
async function openReconcile(): Promise<void> {
  const p = await call("GET", "/api/reconcile");
  if (!p) return;
  const files: any[] = p.external_changes ?? [];
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("conflict.preview_note")),
    files.length ? table(["conflict.file", "conflict.change", "conflict.parses", "conflict.hashes"], files.map((f) => [f.file, f.change, f.parses === undefined ? "—" : f.parses ? t("prov.yes") : t("prov.no"), f.proposal_hashes_ok === undefined ? "—" : f.proposal_hashes_ok ? t("prov.yes") : t("prov.no")])) : el("p", { class: "muted" }, t("conflict.none")),
    ...files.filter((f) => f.diff !== undefined).map((f) => el("details", { class: "reconcile-diff" },
      el("summary", {}, `${t("conflict.diff")} ${f.file}`),
      f.diff_note ? el("p", { class: "muted" }, t(`conflict.note_${f.diff_note}`)) : null,
      f.diff ? el("pre", { class: "md", tabindex: "0", "aria-label": `${t("conflict.diff")} ${f.file}` }, f.diff) : null)),
    (p.event_problems ?? []).length ? el("div", {}, el("h3", {}, t("owner.problem")), el("ul", { class: "findings" }, ...p.event_problems.map((x: any) => el("li", { class: "warn" }, typeof x === "string" ? x : JSON.stringify(x))))) : null,
    p.can_accept ? null : el("p", { class: "bad", id: "reconcile-blocked" }, t("conflict.cannot_accept")));
  const dlg = openDialog("conflict.dialog", body, [btn("btn.accept_changes", () => { void (async () => {
    setError(null);
    const r = await call("POST", "/api/reconcile", { request_id: uid() });
    if (!r) return;
    dlg.close(); conflictFiles = null; renderConflictBanner();
    setNotice(`${t("conflict.accepted")} ${r.reconciled ?? 0}`);
    await showScreen(currentScreen, true);
  })(); }, { primary: true, id: "btn-accept-reconcile", disabled: !p.can_accept || !files.length })], "dlg-reconcile");
}

// ------------------------------------------------------------------ settings: backup and restore
const settingsBase2 = screenRenderers.settings;
let backupPrivate = false;
let backupResult: any = null;
let restoreResult: any = null;
screenRenderers.settings = async () => {
  await settingsBase2();
  const main = $("screen");
  const cb = el("input", { type: "checkbox", id: "bk-private", checked: backupPrivate, onchange: () => { backupPrivate = cb.checked; void renderScreen(); } });
  const c = card("backup.title", el("p", { class: "muted" }, t("backup.note")),
    el("label", { class: "field check" }, cb, t("backup.include_private")),
    backupPrivate ? el("p", { class: "warn", id: "bk-warn" }, t("backup.private_warning")) : null,
    el("div", { class: "actions" }, btn("btn.backup", () => { void whenIdle("files", () => warnThen("trust.backup_title", "trust.backup", () => { void (async () => {
      setError(null);
      const done = async (r: any): Promise<void> => {
        if (isErr(r)) { setError(r); return; }
        if (r.cancelled) return;
        backupResult = r; await renderScreen();
      };
      const r = await window.obai.backupProject({ include_private: backupPrivate });
      if (!askAnyway(r, done)) await done(r);
    })(); })); }, { id: "btn-backup", primary: true, disabled: !proj }),
      btn("btn.restore", () => warnThen("trust.restore_title", "trust.restore", () => { void (async () => {
        setError(null);
        const r = await window.obai.restoreProject();
        if (isErr(r)) { setError(r); return; }
        if (r.cancelled) return;
        restoreResult = r; await renderScreen();
      })(); }), { id: "btn-restore" })));
  if (backupResult) c.append(el("p", { id: "bk-result" }, `${t("backup.done")}: `, mono(backupResult.backup), ` · ${backupResult.files} ${t("backup.files")} · ${t("backup.private_skipped")}: ${backupResult.private_skipped}`));
  if (restoreResult) {
    c.append(el("p", { id: "rs-result" }, `${t("backup.restored")}: `, mono(restoreResult.restored), ` · ${restoreResult.files} ${t("backup.files")}`),
      (restoreResult.event_problems ?? []).length ? el("p", { class: "warn" }, `${t("owner.problem")}: ${restoreResult.event_problems.length}`) : "",
      btn("btn.open_restored", () => leaveThen(() => window.obai.openRestored({ lang: LANG })), { id: "btn-open-restored", primary: true }));
  }
  main.append(c);
};
