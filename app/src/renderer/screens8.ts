// Add a term by hand (BACKLOG 78). The engine checks every rule (engine/obai/terms.py); this form explains the usual
// omissions in the interface language. The term is only proposed: nothing is signed here.
type TermKind = "class" | "object_property";
type EvidenceItem = { source: string; block: number; relation: string };
type TermDraft = {
  kind: TermKind; name: string; labels: { en: string; fr: string }; definitions: { en: string; fr: string };
  parent: string; domain: string; range: string; evidence: EvidenceItem[];
};
const emptyTerm = (): TermDraft => ({ kind: "class", name: "", labels: { en: "", fr: "" }, definitions: { en: "", fr: "" }, parent: "", domain: "", range: "", evidence: [] });
let termDraft = emptyTerm(); // kept when the form is closed; opening another project reloads the page, which clears it
// Until the answer is handled; a term that was added empties the draft. `here`: the user had not gone on to something else.
let termSending: Promise<{ refusal: any; here: boolean }> | null = null;
const PASSAGES = 10;
const LIVE_STATUSES = ["proposed", "approved", "changed-after-approval"];

// A list of this project's live terms of one kind. A choice that is no longer possible is cleared.
function termSelect(labelKey: string, key: "parent" | "domain" | "range", kind: TermKind, states: any[]): HTMLElement {
  const possible = states.filter((s) => s.kind === kind && LIVE_STATUSES.includes(s.status));
  if (!possible.some((s) => s.proposal === termDraft[key])) termDraft[key] = "";
  const sel = el("select", { id: "term-" + key, "aria-label": t(labelKey), onchange: () => { termDraft[key] = sel.value; } },
    el("option", { value: "" }, t("addterm.nothing")),
    ...possible.map((s) => el("option", { value: s.proposal, selected: termDraft[key] === s.proposal },
      `${s.proposal} ${s.name} (${tv("pstatus.", s.status)})`)));
  return el("label", { class: "field" }, el("span", { class: "flabel" }, t(labelKey)), sel);
}

// Passages chosen as evidence, and the list to choose from. Where a source may not be quoted, the engine sends only
// the numbers that say where each passage is.
function evidencePicker(sources: any[], into: { evidence: EvidenceItem[] }, noteKey: string): HTMLElement {
  const st = { source: "", offset: 0, q: "", asked: 0 };
  const chosen = el("ul", { class: "evidence", id: "term-evidence" });
  const list = el("div", { id: "term-passages" });
  let page: any = null;
  const where = (i: any): string => Object.entries(i.locator ?? {}).map(([k, v]) => `${k} ${v}`).join(", ");
  const drawChosen = (): void => {
    chosen.replaceChildren(...(into.evidence.length ? into.evidence.map((ev) => {
      const name = `${ev.source}, ${t("addterm.passage")} ${ev.block}`;
      const rel = el("select", { "aria-label": `${t("addterm.relation")} (${name})`, onchange: () => { ev.relation = rel.value; } },
        ...["supports", "contradicts", "context"].map((r) => el("option", { value: r, selected: ev.relation === r }, tv("rel.", r))));
      return el("li", {}, el("div", { class: "row" }, el("b", {}, name), rel,
        el("button", { type: "button", class: "ghost", "aria-label": `${t("btn.remove")} (${name})`, onclick: () => {
          into.evidence = into.evidence.filter((x) => x !== ev); drawChosen(); drawList();
        } }, t("btn.remove"))));
    }) : [el("li", { class: "muted" }, t("addterm.none_chosen"))]));
  };
  const drawList = (): void => {
    if (!page) { list.replaceChildren(); return; }
    if (isErr(page)) { list.replaceChildren(el("p", { class: "bad", role: "alert" }, `${page.error} — ${page.message}`)); return; }
    const to = Math.min(page.total, page.offset + page.items.length);
    const go = (offset: number): void => { st.offset = Math.max(0, offset); void load(); };
    const search = el("input", { type: "text", id: "term-search", value: st.q, "aria-label": t("addterm.search"), oninput: () => { st.q = search.value; } });
    search.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(0); } });
    list.replaceChildren(
      page.quotable ? el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("addterm.search")), search),
        btn("btn.search", () => go(0), { id: "btn-term-search", ghost: true }))
        : el("p", { class: "warn", id: "term-not-quotable" }, t("addterm.not_quotable")),
      page.items.length ? el("ul", { class: "evidence" }, ...page.items.map((i: any) => {
        const used = into.evidence.some((ev) => ev.source === page.source && ev.block === i.block);
        const name = `${t("addterm.passage")} ${i.block}`;
        return el("li", {}, el("div", {}, el("b", {}, name), i.heading ? ` · ${i.heading}` : "", el("span", { class: "muted" }, ` · ${where(i)}${i.language ? ` · ${i.language}` : ""}`)),
          i.text ? el("p", { class: "passage", lang: i.language || null }, i.text + (i.cut ? " …" : "")) : "",
          el("button", { type: "button", class: "ghost", "data-block": String(i.block), disabled: used, "aria-label": `${t(used ? "addterm.chosen" : "addterm.choose")} (${name})`, onclick: () => {
            into.evidence.push({ source: page.source, block: i.block, relation: "supports" }); drawChosen(); drawList();
          } }, t(used ? "addterm.chosen" : "addterm.choose")));
      })) : el("p", { class: "muted" }, t("addterm.no_passage")),
      el("div", { class: "pager" }, btn("btn.prev_page", () => go(page.offset - PASSAGES), { id: "btn-term-prev", ghost: true, disabled: page.offset <= 0 }),
        el("span", { id: "term-page" }, `${page.total ? page.offset + 1 : 0}–${to} / ${page.total}`),
        btn("btn.next_page", () => go(page.offset + PASSAGES), { id: "btn-term-next", ghost: true, disabled: to >= page.total })));
  };
  const load = async (): Promise<void> => {
    const n = ++st.asked;
    const r = st.source ? await window.obai.api("GET", `/api/sources/${st.source}/passages?offset=${st.offset}&limit=${PASSAGES}&q=${encodeURIComponent(st.q.slice(0, 100))}`) : null;
    if (n !== st.asked) return; // a newer choice was made meanwhile
    page = r; drawList();
  };
  const sel = el("select", { id: "term-source", "aria-label": t("addterm.source"), onchange: () => { st.source = sel.value; st.offset = 0; st.q = ""; void load(); } },
    el("option", { value: "" }, t("addterm.choose_source")),
    ...sources.map((s) => el("option", { value: s.source_id }, `${s.source_id} ${s.title}`)));
  drawChosen();
  return el("div", {}, el("h3", {}, t("addterm.evidence")), el("p", { class: "muted" }, t(noteKey)), chosen,
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("addterm.source")), sel), list);
}

// Without a source, say so and lead to the Sources screen. `leave` closes the form first.
function evidenceOrSources(sources: any[], into: { evidence: EvidenceItem[] }, noteKey: string, leave: () => void): HTMLElement {
  return sources.length ? evidencePicker(sources, into, noteKey) : el("div", {}, el("h3", {}, t("addterm.evidence")),
    el("p", { class: "warn", id: "term-no-source" }, t("addterm.no_source")),
    btn("addterm.go_sources", () => { void whenIdle("screen", () => { leave(); void showScreen("sources"); }); }, { id: "btn-term-sources", ghost: true }));
}
async function usableSources(): Promise<any[] | null> {
  const src = await call("GET", "/api/sources");
  return src ? (src.sources ?? []).filter((s: any) => s.format) : null; // a lead has no content yet
}

function missingInTerm(d: TermDraft): string[] {
  const out: string[] = [];
  if (!d.name.trim()) out.push(t("addterm.name"));
  for (const [field, key] of [["labels", "review.label"], ["definitions", "review.definition"]] as const) {
    for (const l of ["en", "fr"] as const) if (!d[field][l].trim()) out.push(`${t(key)} (${l.toUpperCase()})`);
  }
  if (!d.evidence.some((e) => e.relation === "supports")) out.push(t("addterm.supporting"));
  return out;
}

async function openAddTerm(): Promise<void> {
  setError(null);
  let refusal: any = null;
  if (termSending) { // the form was closed before the answer: one opened now would keep the old draft (BACKLOG 98)
    setNotice(t("addterm.wait"));
    const late = await termSending;
    refusal = late.refusal;
    if (refusal) setNotice(null);
    if (!late.here) return;
  }
  const [states, sources] = await Promise.all([call("GET", "/api/proposals"), usableSources()]);
  if (!states || !sources) return;
  const problem = el("p", { class: "bad", role: "alert", id: "add-term-error" });
  const links = el("div", { id: "term-links" });
  const drawLinks = (): void => {
    const property = termDraft.kind === "object_property";
    if (!property) { termDraft.domain = ""; termDraft.range = ""; }
    links.replaceChildren(termSelect("addterm.parent", "parent", termDraft.kind, states),
      ...(property ? [termSelect("addterm.domain", "domain", "class", states), termSelect("addterm.range", "range", "class", states)] : []));
  };
  const kind = el("select", { id: "term-kind", "aria-label": t("addterm.kind"), onchange: () => {
    termDraft.kind = kind.value === "object_property" ? "object_property" : "class"; drawLinks();
  } }, ...["class", "object_property"].map((k) => el("option", { value: k, selected: termDraft.kind === k }, t("addterm.kind." + k))));
  drawLinks();
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("addterm.note")),
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("addterm.kind")), kind),
    textField("addterm.name", termDraft, "name"), el("p", { class: "muted" }, t("addterm.name_note")),
    biField("review.label", termDraft, "labels"), biField("review.definition", termDraft, "definitions", true, 3),
    el("h3", {}, t("addterm.links")), el("p", { class: "muted" }, t("addterm.links_note")), links,
    evidenceOrSources(sources, termDraft, "addterm.evidence_note", () => dlg.close()));
  const dlg = openDialog("addterm.title", body, [btn("addterm.add", () => {
    if (termSending) return; // a double click adds one term
    setError(null); problem.textContent = "";
    const missing = missingInTerm(termDraft);
    if (missing.length) { problem.textContent = `${t("addterm.missing")} ${missing.join(", ")}.`; return; }
    const d = termDraft, payload: Record<string, unknown> = { kind: d.kind, name: d.name, labels: d.labels, definitions: d.definitions };
    for (const ref of ["parent", "domain", "range"] as const) if (d[ref]) payload[ref] = d[ref];
    termSending = (async () => {
      const r = await sendForm("/api/terms", { payload, evidence: d.evidence, request_id: uid() }).catch((e) => ({ error: "internal", message: String(e) }));
      const here = (): boolean => currentScreen === "review" && !dialogOpen();
      if (isErr(r)) { showRefusal(dlg, problem, r); return { refusal: r, here: here() }; }
      termDraft = emptyTerm();
      dlg.close();
      setNotice(`${t("addterm.done")} ${r.proposal}`);
      const was = here(); // before openTerm shows the Review screen
      openTerm(r.proposal); // also when a filter would have hidden it
      return { refusal: null, here: was };
    })().finally(() => { termSending = null; });
  }, { primary: true, id: "btn-do-add-term" })], "dlg-add-term");
  if (refusal) showRefusal(dlg, problem, refusal);
  fitDialog(dlg, problem);
  document.getElementById("term-kind")?.focus();
}

// Shows a term again after a change to it. If it was already open, text typed there and not saved yet is kept.
// After a change made from the list of problems, the page stays at what is left there; otherwise it shows the term.
async function reopenTerm(pid: string, fromList: boolean): Promise<void> {
  const typed = rv.detailId === pid ? rv.edit : null;
  await showScreen("review", true);
  if (!items().some((i) => i.id === pid)) { showOnly(pid); await showScreen("review", true); }
  cursorOn(pid);
  await loadDetail(pid, false);
  if (rv.detailId !== pid) return; // another term was opened meanwhile: the text is not for that one
  for (const field of ["labels", "definitions"] as const) {
    for (const l of ["en", "fr"]) if (typed && rv.edit && typed[field][l] !== typed.orig[field][l]) rv.edit[field][l] = typed[field][l];
  }
  await renderScreen();
  moveTo(!fromList ? "detail" : document.getElementById("group-problems") ? "group-problems" : "group-digest");
}

// Add passages to an existing proposal (BACKLOG 87). It makes a new revision; nothing is signed here.
async function openAddEvidence(pid: string, name: string, fromList = false): Promise<void> {
  setError(null);
  const sources = await usableSources();
  if (!sources) return;
  const into: { evidence: EvidenceItem[] } = { evidence: [] };
  const problem = el("p", { class: "bad", role: "alert", id: "add-evidence-error" });
  const body = el("div", { class: "form" }, el("p", {}, el("b", {}, `${pid} ${name}`)), el("p", { class: "muted" }, t("addev.note")),
    evidenceOrSources(sources, into, "addev.choose_note", () => dlg.close()));
  let sending = false;
  const dlg = openDialog("addev.title", body, [btn("addev.add", () => { void (async () => {
    if (sending) return; // a double click
    setError(null); problem.textContent = "";
    if (!into.evidence.length) { problem.textContent = t("addev.none"); return; }
    sending = true;
    const r = await sendForm(`/api/proposals/${pid}/evidence`, { evidence: into.evidence, request_id: uid() });
    sending = false;
    if (isErr(r)) { showRefusal(dlg, problem, r); return; }
    dlg.close();
    setNotice(r.status === "unchanged" ? t("addev.unchanged") : `${t("addev.done")} ${r.proposal} r${r.revision}`);
    await reopenTerm(pid, fromList);
  })(); }, { primary: true, id: "btn-do-add-evidence" })], "dlg-add-evidence");
  fitDialog(dlg, problem);
  document.getElementById("term-source")?.focus();
}

// Why the group cannot be approved yet (BACKLOG 87): each problem, with a button for its way out when the app has one.
// Rejecting the proposal is always possible.
function problemList(problems: any[]): HTMLElement {
  const FIELD: Record<string, string> = { name: "addterm.name", evidence: "addterm.evidence", kind: "addterm.kind",
    parent: "addterm.parent", domain: "addterm.domain", range: "addterm.range" };
  const fieldName = (f: string): string => {
    const [what, lang] = f.split(".");
    return lang ? `${t(what === "labels" ? "review.label" : "review.definition")} (${lang.toUpperCase()})` : has(FIELD[f] ?? "") ? t(FIELD[f]) : f;
  };
  let removing = false;
  const removeLink = async (p: any): Promise<void> => {
    if (removing) return; // a double click
    removing = true;
    setError(null);
    const r = await call("POST", `/api/proposals/${p.proposal}/revise`, { changes: { [p.field]: null }, request_id: uid(), expected_revision: rv.data?.revision });
    if (!r) { removing = false; return; } // after a success, the list is drawn again
    setNotice(`${t("problem.link_removed")} ${r.proposal} r${r.revision}`);
    await reopenTerm(p.proposal, true);
  };
  const wayOut = (p: any, i: number): HTMLElement | string => {
    const more = { id: "fix-" + i, ghost: true, suffix: ` (${p.proposal})` };
    if (["not_for_class", "unknown", "wrong_kind", "undeclared", "not_approved"].includes(p.code)) return btn("problem.remove_link", () => { void removeLink(p); }, more);
    if (p.field === "evidence") return btn("addev.open", () => { void openAddEvidence(p.proposal, p.name, true); }, more);
    const text = /^(labels|definitions)\.(en|fr)$/.exec(p.field); // open it at the text to complete
    if (text) return btn("problem.open", () => openTerm(p.proposal, `edit-${text[1] === "labels" ? "label" : "def"}-${text[2]}`), more);
    return el("span", { class: "row" }, el("span", { class: "muted" }, t("problem.reject_only")), btn("problem.see", () => openTerm(p.proposal), more));
  };
  return el("div", { id: "group-problems", role: "status" }, el("p", { class: "warn" }, t("problem.title")),
    el("ul", { class: "evidence" }, ...problems.map((p, i) => el("li", {}, el("div", { class: "row" },
      el("span", {}, el("b", {}, `${p.proposal} ${p.name}`), ` · ${tv("problem.code.", p.code)} ${fieldName(p.field)}${p.target ? ` (${p.target})` : ""}`),
      wayOut(p, i))))),
    el("p", { class: "muted" }, t("problem.reject")));
}
