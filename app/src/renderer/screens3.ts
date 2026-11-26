// Sources, Design, Build/Review.

// ------------------------------------------------------------------ Design
let dsView: any = null; // GET /api/design/{id}/{rev} + id/revision
type Fork = { title: any; sections: { text: string }; decisions: { text: string }; trace: { text: string }; baseSectionKeys: string[] };
let dsFork: Fork | null = null;
let dsDiff: any = null;
let dsDiffA = 0;
let dsDiffB = 0;

async function viewDesign(id: string, rev: number): Promise<void> {
  const r = await call("GET", `/api/design/${encodeURIComponent(id)}/${rev}`);
  if (!r) return;
  dsView = { ...r, id, revision: rev };
  const d = r.design;
  dsFork = {
    title: clone(d.title ?? { en: "", fr: "" }), sections: { text: pretty(d.sections ?? {}) },
    decisions: { text: pretty(d.decisions ?? []) }, trace: { text: pretty(d.trace ?? []) },
    baseSectionKeys: Object.keys(d.sections ?? {}),
  };
  await renderScreen();
}
screenLoaders.design = async () => {
  dsDiff = null;
  if (!designs.length) { dsView = null; dsFork = null; return; }
  const last = designs[designs.length - 1];
  dsDiffA = dsDiffA || designs[0].revision; dsDiffB = dsDiffB || last.revision;
  if (!dsView || !designs.some((d) => d.design === dsView.id && d.revision === dsView.revision)) {
    const r = await call("GET", `/api/design/${encodeURIComponent(last.design)}/${last.revision}`);
    if (r) {
      dsView = { ...r, id: last.design, revision: last.revision };
      const d = r.design;
      dsFork = { title: clone(d.title ?? { en: "", fr: "" }), sections: { text: pretty(d.sections ?? {}) }, decisions: { text: pretty(d.decisions ?? []) }, trace: { text: pretty(d.trace ?? []) }, baseSectionKeys: Object.keys(d.sections ?? {}) };
    }
  }
};

async function saveFork(): Promise<void> {
  if (!dsView || !dsFork) return;
  setError(null);
  const sections = parseJson("design.sections", dsFork.sections, "object");
  if (sections === null) return;
  const decisions = parseJson("design.decisions", dsFork.decisions, "array");
  if (decisions === null) return;
  const trace = parseJson("design.trace", dsFork.trace, "array");
  if (trace === null) return;
  for (const k of dsFork.baseSectionKeys) if (!(k in sections)) sections[k] = null; // null removes a section in the engine's merge
  const r = await call("POST", "/api/design/fork", {
    design: dsView.id, from_revision: dsView.revision,
    patch: { title: dsFork.title, sections, decisions, trace }, request_id: uid(),
  });
  if (!r) return;
  setNotice(r.status === "unchanged" ? t("orsd.unchanged") : `${t("design.forked")} ${r.design ?? dsView.id} ${r.revision ?? ""}. ${t("design.fork_note")}`);
  dsView = null;
  await showScreen("design", true);
}

async function runDiff(): Promise<void> {
  if (!dsView) return;
  const r = await call("GET", `/api/design/${encodeURIComponent(dsView.id)}/diff?a=${dsDiffA}&b=${dsDiffB}`);
  if (!r) return;
  dsDiff = r;
  await renderScreen();
}

function diffArea(labelKey: string, a: any): HTMLElement {
  const items = (xs: any[]) => (xs ?? []).map((x) => (Array.isArray(x) ? x.join(" → ") : String(x)));
  const row = (cls: string, k: string, xs: any[]) => (xs && xs.length ? el("li", { class: cls }, `${t(k)}: `, items(xs).join(", ")) : null);
  const lines = [row("added", "diff.added", a.added), row("removed", "diff.removed", a.removed), row("changed", "diff.changed", a.changed)].filter(Boolean) as HTMLElement[];
  return el("div", {}, el("h3", {}, t(labelKey)), lines.length ? el("ul", { class: "difflist" }, ...lines) : el("p", { class: "muted" }, t("diff.no_change")));
}

screenRenderers.design = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  const rc = card("design.revisions");
  if (!designs.length) rc.append(el("p", { class: "muted" }, t("design.none")));
  else rc.append(table(["design.id", "design.revision", "design.digest", "design.status", ""], designs.map((d) => [
    d.design, String(d.revision), mono(short(d.digest)), pill(d.status, tv("design.status.", d.status)),
    el("span", { class: "actions" }, btn("btn.view", () => { void viewDesign(d.design, d.revision); }, { ghost: true, id: `btn-view-${d.design}-${d.revision}` }),
      d.status === "in_review" ? btn("btn.approve_design", () => { void (async () => {
        setError(null);
        const r = await window.obai.approveDesign({ design: d.design, revision: d.revision, digest: d.digest, expected_revision: proj?.revision });
        if (isErr(r)) setError(r); else setNotice(t("touchid.approved"));
        await showScreen("design", true);
      })(); }, { primary: true, disabled: !canApprove(), id: `btn-approve-design-${d.revision}` }) : ""),
  ])));
  rc.append(approveHint() ?? "");
  main.append(rc);
  if (dsView && dsFork) {
    const v = dsView;
    main.append(card("design.view", el("p", {}, `${v.id} r${v.revision} · ${t("design.digest")} `, mono(short(v.digest)), " · ", pill(v.status, tv("design.status.", v.status))),
      el("pre", { class: "md", tabindex: "0", "aria-label": t("design.rendered") }, v.markdown)));
    const fc = card("design.edit", el("p", { class: "muted" }, t("design.fork_note")), biField("design.title_field", dsFork, "title"),
      jsonArea("design.sections", dsFork.sections, 14), jsonArea("design.decisions", dsFork.decisions, 8), jsonArea("design.trace", dsFork.trace, 6),
      el("div", { class: "actions" }, btn("btn.fork", () => { void saveFork(); }, { primary: true, id: "btn-fork" })));
    main.append(fc);
    const opts = (cur: number) => designs.map((d) => el("option", { value: String(d.revision), selected: d.revision === cur }, `r${d.revision}`));
    const sa = el("select", { "aria-label": t("diff.a"), onchange: () => { dsDiffA = Number(sa.value); } }, ...opts(dsDiffA));
    const sb = el("select", { "aria-label": t("diff.b"), onchange: () => { dsDiffB = Number(sb.value); } }, ...opts(dsDiffB));
    const dc = card("diff.title", el("div", { class: "row" },
      el("label", { class: "field" }, el("span", { class: "flabel" }, t("diff.a")), sa),
      el("label", { class: "field" }, el("span", { class: "flabel" }, t("diff.b")), sb),
      btn("btn.diff", () => { void runDiff(); }, { id: "btn-diff" })));
    if (dsDiff) {
      const x = dsDiff;
      dc.append(el("p", {}, `${x.design} r${x.from} → r${x.to}`, x.identical ? el("span", { class: "ok" }, ` · ${t("diff.identical")}`) : null,
        x.orsd_changed ? el("span", { class: "warn" }, ` · ${t("diff.orsd_changed")}`) : null),
        diffArea("diff.sections", x.sections), diffArea("diff.signatures", x.signatures), diffArea("diff.decisions", x.decisions),
        diffArea("diff.cq_catalog", x.cq_catalog), diffArea("diff.trace", x.trace), diffArea("diff.imports", x.imports));
    }
    main.append(dc);
  }
};

// ------------------------------------------------------------------ Build / Review
let proposalsList: any[] = [];
screenLoaders.review = async () => {
  proposalsList = proj ? ((await call("GET", "/api/proposals")) ?? []) : [];
};
screenRenderers.review = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  const rv = card("review.title");
  if (review && review.items && review.items.length) {
    rv.append(table(["review.col.proposal", "review.col.revision", "review.col.kind", "review.col.name", "review.col.en", "review.col.fr", "review.col.hash"],
      review.items.map((i: any) => [i.proposal, String(i.revision), String(i.kind), String(i.name), String(i.labels?.en ?? ""), String(i.labels?.fr ?? ""), mono(short(i.hash))])));
    rv.append(el("p", {}, `${t("review.digest")}: `, mono(short(review.approval_digest))));
    rv.append(btn("btn.approve_group", () => { void (async () => {
      setError(null);
      if (!review || !review.design) { setError({ error: "missing_dependency", message: t("review.need_design") }); return; }
      const r = await window.obai.approveGroup({ group: review.group, members: review.members, design_digest: review.design.digest, expected_revision: proj?.revision });
      if (isErr(r)) setError(r); else setNotice(t("touchid.approved"));
      await showScreen("review", true);
    })(); }, { primary: true, id: "btn-approve-group", disabled: !canApprove() }), approveHint() ?? "");
  } else rv.append(el("p", { class: "muted" }, t("review.none")));
  main.append(rv);
  const pc = card("proposals.title");
  pc.append(proposalsList.length ? table(["review.col.proposal", "review.col.kind", "review.col.name", "proposals.group", "design.status", "proposals.term"],
    proposalsList.map((p) => [p.proposal, String(p.kind), String(p.name), String(p.group), pill(p.status === "approved" ? "approved" : "in_review", tv("pstatus.", p.status)), String(p.term_id ?? "—")]))
    : el("p", { class: "muted" }, t("proposals.none")));
  main.append(pc);
};
