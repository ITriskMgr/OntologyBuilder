// Requirements: ORSD editor and CQ editor. Drafts are saved through the bridge; accepting is the owner's
// signed decision (dedicated IPC), never a generic API call.

let orsdData: any = null; // GET /api/orsd
let orsdDraft: any = null; // working copy being edited
let orsdDraftBase: number | null = null; // revision the working copy was loaded from
let cqList: any[] = [];
type CqEdit = {
  id: string; revision: number; status: string; digest: string; cq: any; query: string;
  fixtures: { name: string; text: string }[]; scen: { text: string }; bind: { text: string };
};
let cqEdit: CqEdit | null = null;

async function loadRequirements(): Promise<void> {
  if (!proj) { orsdData = null; orsdDraft = null; cqList = []; cqEdit = null; return; }
  const [o, c] = await Promise.all([window.obai.api("GET", "/api/orsd"), window.obai.api("GET", "/api/cqs")]);
  if (isErr(o)) { setError(o); return; }
  if (isErr(c)) { setError(c); return; }
  orsdData = o; cqList = c;
  const latestRev = o.latest ? o.latest.revision : null;
  // a new project has no ORSD yet: the form starts empty
  if (!orsdDraft || orsdDraftBase !== latestRev) { orsdDraft = clone(o.latest) ?? {}; orsdDraftBase = latestRev; }
}
screenLoaders.requirements = loadRequirements;

function removeBtn(onRemove: () => void): HTMLElement {
  return btn("btn.remove", () => { onRemove(); void renderScreen(); }, { ghost: true });
}

function orsdForm(d: any): HTMLElement {
  d.consumer = d.consumer ?? { id: "", name: { en: "", fr: "" } };
  d.use_cases = d.use_cases ?? [];
  d.requirements = d.requirements ?? [];
  d.excluded_questions = d.excluded_questions ?? [];
  d.languages = d.languages ?? ["en", "fr"];
  const f = el("div", { class: "form" });
  f.append(biField("orsd.decision", d, "decision", true, 2));
  f.append(el("fieldset", {}, el("legend", {}, t("orsd.consumer")),
    textField("orsd.consumer_id", d.consumer, "id"), biField("orsd.consumer_name", d.consumer, "name")));
  f.append(listField("orsd.languages", d, "languages"));

  const ucs = el("fieldset", {}, el("legend", {}, t("orsd.use_cases")));
  d.use_cases.forEach((u: any, i: number) => {
    u.requirements = u.requirements ?? []; u.cqs = u.cqs ?? [];
    ucs.append(el("div", { class: "subcard" },
      el("div", { class: "row" }, textField("orsd.uc_id", u, "id"), textField("orsd.uc_rank", u, "rank", { type: "number" }), removeBtn(() => d.use_cases.splice(i, 1))),
      biField("orsd.uc_text", u, "text", true, 2), listField("orsd.uc_requirements", u, "requirements"), listField("orsd.uc_cqs", u, "cqs")));
  });
  ucs.append(btn("btn.add", () => {
    const n = d.use_cases.length + 1;
    d.use_cases.push({ id: `UC-${String(n).padStart(3, "0")}`, rank: n, consumer: d.consumer.id, text: { en: "", fr: "" }, requirements: [], cqs: [] });
    void renderScreen();
  }, { ghost: true }));
  f.append(ucs);

  const rqs = el("fieldset", {}, el("legend", {}, t("orsd.requirements")));
  d.requirements.forEach((r: any, i: number) => {
    r.priority = r.priority ?? "must";
    rqs.append(el("div", { class: "subcard" },
      el("div", { class: "row" }, textField("orsd.req_id", r, "id"), selectField("orsd.req_priority", r, "priority", ["must", "should", "could"]),
        textField("orsd.req_acceptance", r, "acceptance"), removeBtn(() => d.requirements.splice(i, 1))),
      biField("orsd.req_text", r, "text", true, 2)));
  });
  rqs.append(btn("btn.add", () => {
    const n = d.requirements.length + 1;
    d.requirements.push({ id: `R-${String(n).padStart(3, "0")}`, priority: "must", acceptance: "", text: { en: "", fr: "" } });
    void renderScreen();
  }, { ghost: true }));
  f.append(rqs);

  const ex = el("fieldset", {}, el("legend", {}, t("orsd.excluded")));
  d.excluded_questions.forEach((q: any, i: number) => {
    ex.append(el("div", { class: "subcard" }, biField("orsd.excluded_q", d.excluded_questions, String(i), true, 2), removeBtn(() => d.excluded_questions.splice(i, 1))));
  });
  ex.append(btn("btn.add", () => { d.excluded_questions.push({ en: "", fr: "" }); void renderScreen(); }, { ghost: true }));
  f.append(ex);
  return f;
}

async function saveOrsdDraft(): Promise<void> {
  setError(null);
  const body = clone(orsdDraft);
  delete body.revision;
  const r = await call("POST", "/api/orsd", { orsd: body, request_id: uid() });
  if (!r) return;
  orsdDraftBase = null; // reload from the engine so the editor shows what was stored
  setNotice(r.status === "unchanged" ? t("orsd.unchanged") : `${t("orsd.saved")} ${r.orsd_revision} (${tv("status.", r.status)}). ${t("draft.note")}`);
  await showScreen("requirements", true);
}

async function acceptOrsdRev(rev: any): Promise<void> {
  setError(null);
  const r = await window.obai.acceptOrsd({ revision: rev.revision, digest: rev.digest });
  if (isErr(r)) setError(r); else setNotice(`${t("orsd.accepted")} ${rev.revision}`);
  await showScreen("requirements", true);
}

async function loadOrsdRevision(n: number): Promise<void> {
  const r = await call("GET", `/api/orsd/${n}`);
  if (!r) return;
  orsdDraft = clone(r.orsd); orsdDraftBase = n === orsdData?.latest?.revision ? n : -1;
  setNotice(`${t("orsd.loaded")} ${n}`);
  await renderScreen();
}

// ---- CQ editor
async function openCq(id: string, rev: number): Promise<void> {
  const r = await call("GET", `/api/cqs/${id}/${rev}`);
  if (!r) return;
  const cq = clone(r.cq);
  cq.oracle = cq.oracle ?? { kind: "rows", columns: [], ordered: false };
  cqEdit = {
    id, revision: r.revision, status: r.status, digest: r.digest, cq, query: r.query,
    fixtures: Object.entries(r.fixtures ?? {}).map(([name, text]) => ({ name, text: String(text) })),
    scen: { text: pretty(cq.scenarios ?? []) }, bind: { text: pretty(cq.bindings ?? {}) },
  };
  await renderScreen();
}

// A question that is not saved yet (revision 0), with the next free number.
async function newCq(): Promise<void> {
  const used = cqList.map((c) => Number(/^CQ-([0-9]+)$/.exec(c.cq)?.[1] ?? 0));
  const id = `CQ-${String(Math.max(0, ...used) + 1).padStart(3, "0")}`;
  cqEdit = {
    id, revision: 0, status: "draft", digest: "", query: "", fixtures: [], scen: { text: "[]" }, bind: { text: "{}" },
    cq: { id, question: { en: "", fr: "" }, use_cases: [], requirements: [], oracle: { kind: "rows", columns: [], ordered: false } },
  };
  await renderScreen();
}

async function saveCqDraft(): Promise<void> {
  if (!cqEdit) return;
  setError(null);
  const scen = parseJson("cq.scenarios", cqEdit.scen, "array");
  if (scen === null) return;
  const bind = parseJson("cq.bindings", cqEdit.bind, "object");
  if (bind === null) return;
  const names = cqEdit.fixtures.map((f) => f.name.trim());
  if (names.some((n) => !n || n.includes("/") || n.startsWith(".")) || new Set(names).size !== names.length) {
    setError({ error: "invalid_fixture_name", message: t("cq.fixture_name_bad") });
    return;
  }
  const cq = clone(cqEdit.cq);
  delete cq.revision;
  cq.id = cqEdit.id; cq.scenarios = scen; cq.bindings = bind;
  const fixtures: Record<string, string> = {};
  cqEdit.fixtures.forEach((f) => { fixtures[f.name.trim()] = f.text; });
  const r = await call("POST", "/api/cqs", { cq, query: cqEdit.query, fixtures, request_id: uid() });
  if (!r) return;
  setNotice(r.status === "unchanged" ? t("orsd.unchanged") : `${t("cq.saved")} ${r.cq} ${r.revision} (${tv("status.", r.status)}). ${t("draft.note")}`);
  const id = cqEdit.id;
  await showScreen("requirements", true);
  await openCq(id, r.revision);
}

async function acceptCqRev(): Promise<void> {
  if (!cqEdit) return;
  setError(null);
  const r = await window.obai.acceptCq({ cq: cqEdit.id, revision: cqEdit.revision, digest: cqEdit.digest });
  if (isErr(r)) setError(r); else setNotice(`${t("orsd.accepted")} ${cqEdit.id} ${cqEdit.revision}`);
  const id = cqEdit.id, rev = cqEdit.revision;
  await showScreen("requirements", true);
  await openCq(id, rev);
}

function cqForm(e: CqEdit): HTMLElement {
  const f = el("div", { class: "form" });
  f.append(e.revision ? el("p", {}, `${e.id} · ${t("orsd.revision")} ${e.revision} · `, pill(e.status, tv("status.", e.status)))
    : el("p", {}, `${e.id} · ${t("cq.not_saved")}`));
  if (e.status !== "accepted") f.append(el("p", { class: "warn" }, t("draft.note")));
  f.append(biField("cq.question", e.cq, "question", true, 2));
  f.append(el("div", { class: "row" }, listField("cq.use_cases", e.cq, "use_cases"), listField("cq.requirements", e.cq, "requirements")));
  const ta = el("textarea", { class: "mono", rows: 10, spellcheck: "false", "aria-label": t("cq.query"), oninput: () => { e.query = ta.value; } });
  ta.value = e.query;
  f.append(el("label", { class: "field" }, el("span", { class: "flabel" }, t("cq.query")), ta));
  f.append(el("fieldset", {}, el("legend", {}, t("cq.oracle")),
    el("div", { class: "row" }, selectField("cq.oracle_kind", e.cq.oracle, "kind", ["rows", "ask", "count"]),
      listField("cq.oracle_columns", e.cq.oracle, "columns"),
      el("label", { class: "field check" }, el("input", { type: "checkbox", checked: !!e.cq.oracle.ordered, onchange: (ev: Event) => { e.cq.oracle.ordered = (ev.target as HTMLInputElement).checked; } }), t("cq.oracle_ordered")))));
  f.append(jsonArea("cq.scenarios", e.scen, 12), jsonArea("cq.bindings", e.bind, 6));
  const fx = el("fieldset", {}, el("legend", {}, t("cq.fixtures")));
  e.fixtures.forEach((fxe, i) => {
    const area = el("textarea", { class: "mono", rows: 6, spellcheck: "false", "aria-label": `${t("cq.fixture")} ${fxe.name}`, oninput: () => { fxe.text = area.value; } });
    area.value = fxe.text;
    const name = el("input", { type: "text", value: fxe.name, "aria-label": t("cq.fixture_name"), oninput: () => { fxe.name = name.value; } });
    fx.append(el("div", { class: "subcard" }, el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("cq.fixture_name")), name), removeBtn(() => e.fixtures.splice(i, 1))), area));
  });
  fx.append(btn("btn.add_fixture", () => { e.fixtures.push({ name: `fixture-${e.fixtures.length + 1}.ttl`, text: "" }); void renderScreen(); }, { ghost: true }));
  f.append(fx);
  const row = el("div", { class: "actions" }, btn("btn.save_draft", () => { void saveCqDraft(); }, { primary: true, id: "btn-save-cq" }));
  if (e.revision && e.status !== "accepted") row.append(btn("btn.accept_revision_n", () => { void acceptCqRev(); }, { id: "btn-accept-cq", disabled: !canApprove(), suffix: " " + e.revision }));
  f.append(row, approveHint() ?? "");
  return f;
}

screenRenderers.requirements = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  main.append(el("p", { class: "banner-note" }, t("draft.note")));
  // (a) ORSD
  const oc = card("orsd.title");
  if (orsdDraft) oc.append(orsdForm(orsdDraft));
  oc.append(el("div", { class: "actions" }, btn("btn.save_draft", () => { void saveOrsdDraft(); }, { primary: true, id: "btn-save-orsd" })));
  main.append(oc);
  const revs = (orsdData?.revisions ?? []) as any[];
  const rc = card("orsd.revisions");
  rc.append(table(["orsd.revision", "design.status", "design.digest", ""], revs.map((r) => [
    String(r.revision), pill(r.status, tv("status.", r.status)), mono(short(r.digest)),
    el("span", { class: "actions" }, btn("btn.load", () => { void loadOrsdRevision(r.revision); }, { ghost: true }),
      r.status !== "accepted" ? btn("btn.accept_revision_n", () => { void acceptOrsdRev(r); }, { disabled: !canApprove(), id: "btn-accept-orsd-" + r.revision, suffix: " " + r.revision }) : ""),
  ])));
  rc.append(approveHint() ?? "", el("h3", {}, t("orsd.findings")), findingsList(orsdData?.findings ?? []));
  main.append(rc);
  // (b) CQs
  const cc = card("cq.title");
  cc.append(table(["cq.id", "cq.latest", "cq.accepted", "design.status", ""], cqList.map((c) => [
    c.cq, String(c.latest_revision), c.accepted_revision === null ? "—" : String(c.accepted_revision),
    c.pending_draft ? pill("in_review", t("cq.pending_draft")) : pill("approved", t("status.accepted")),
    btn("btn.edit", () => { void openCq(c.cq, c.latest_revision); }, { ghost: true, id: "btn-edit-" + c.cq }),
  ])));
  cc.append(el("div", { class: "actions" }, btn("btn.new_cq", () => { void newCq(); }, { id: "btn-new-cq" })));
  const pend = cqList.filter((c) => c.pending_draft);
  if (pend.length) cc.append(el("p", { class: "warn" }, t("cq.pending_note")));
  if (cqEdit) {
    const info = cqList.find((c) => c.cq === cqEdit!.id);
    const sel = el("select", { "aria-label": t("cq.revision_pick"), onchange: () => { void openCq(cqEdit!.id, Number(sel.value)); } },
      ...(info?.revisions ?? []).map((r: any) => el("option", { value: String(r.revision), selected: r.revision === cqEdit!.revision }, `${r.revision} (${tv("status.", r.status)})`)));
    if (cqEdit.revision) cc.append(el("label", { class: "field" }, el("span", { class: "flabel" }, t("cq.revision_pick")), sel));
    cc.append(cqForm(cqEdit));
  }
  main.append(cc);
};
