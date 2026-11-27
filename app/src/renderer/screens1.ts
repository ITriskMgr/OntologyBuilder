// Overview, Settings, shared owner-key card and pipeline blocks.

function ownerCard(): HTMLElement {
  const c = card("owner.title");
  if (!ownerInfo) return c;
  const oi = ownerInfo;
  const matchTxt = oi.match ? t("owner.match.yes") : oi.local && oi.enrolled ? t("owner.match.no") : t("owner.match.na");
  c.append(el("dl", { class: "facts" },
    el("dt", {}, t("owner.enrolled")), el("dd", {}, oi.enrolled ? oi.enrolled.fingerprint : t("owner.none")),
    el("dt", {}, t("owner.local")), el("dd", {}, oi.local ? oi.local.fingerprint : t("owner.none")),
    el("dt", {}, t("owner.match")), el("dd", { class: oi.match ? "ok" : oi.local && oi.enrolled ? "bad" : "muted" }, matchTxt)));
  if (!oi.helper_present) c.append(el("p", { class: "bad" }, t("owner.helper_missing")));
  for (const pr of oi.event_problems ?? []) {
    c.append(el("p", { class: "warn" }, "⚠ " + t("owner.problem") + ": " + (typeof pr === "string" ? pr : JSON.stringify(pr))));
  }
  const row = el("div", { class: "actions" });
  if (!oi.local) row.append(btn("btn.create_key", async () => { setError(null); const r = await window.obai.createOwnerKey(); if (isErr(r)) setError(r); await showScreen(currentScreen, true); }, { id: "btn-create-key", disabled: !oi.helper_present }));
  if (oi.local && oi.project_open && !oi.enrolled) row.append(btn("btn.enrol_key", async () => { setError(null); const r = await window.obai.enrollOwnerKey(); if (isErr(r)) setError(r); await showScreen(currentScreen, true); }, { id: "btn-enrol", primary: true }));
  c.append(row);
  return c;
}

async function pollPipeline(): Promise<void> {
  setError(null);
  pipelineVerify = null;
  const started = await call("POST", "/api/jobs/pipeline", {});
  if (!started) return;
  pipelineJob = { id: started.job, state: "running", steps: [] };
  await renderScreen();
  for (;;) {
    await new Promise((r) => setTimeout(r, 300));
    const j = await call("GET", "/api/jobs/" + started.job);
    if (!j) return;
    pipelineJob = j;
    if (j.state !== "running") break;
    await renderScreen();
  }
  if (pipelineJob.state === "done") {
    const verify = pipelineJob.steps.find((s: any) => s.name === "verify")?.result;
    const release = pipelineJob.steps.find((s: any) => s.name === "release")?.result;
    pipelineVerify = { ...verify, release_path: release?.path };
  }
  await showScreen(currentScreen, true);
}

function pipelineCard(): HTMLElement {
  const pl = card("pipeline.title");
  pl.append(btn("btn.pipeline", () => { void pollPipeline(); }, { id: "btn-pipeline", primary: true, disabled: !proj || (pipelineJob && pipelineJob.state === "running") }));
  if (pipelineJob) {
    pl.append(el("div", { class: "steps" }, ...pipelineJob.steps.map((s: any) => el("span", { class: "step " + s.status }, `${s.name}: ${s.status}`))));
    if (pipelineJob.error) {
      pl.append(el("p", { class: "bad" }, `${pipelineJob.error.error} — ${pipelineJob.error.message}`));
      // a release needs a licence and creators: link to the metadata form
      if (pipelineJob.error.error === "policy_denied") pl.append(btn("btn.goto_metadata", () => gotoMetadata(), { id: "btn-goto-metadata", ghost: true }));
    }
  }
  if (pipelineVerify) {
    const v = pipelineVerify;
    pl.append(el("p", {}, `${t("pipeline.verify_ok")}: `, el("span", { class: v.ok ? "ok" : "bad" }, v.ok ? t("pipeline.ok") : t("pipeline.not_ok"))));
    if (v.signatures) pl.append(el("p", {}, `${t("pipeline.signatures")}: ${v.signatures.checked} / ${v.signatures.valid}`));
    if (v.release_path) pl.append(el("p", {}, `${t("pipeline.release_path")}: `, mono(v.release_path)));
    if (v.approvals_notice) pl.append(el("p", { class: "warn" }, `${t("pipeline.approvals_notice")}: ${v.approvals_notice}`));
    if (v.problems && v.problems.length) pl.append(el("p", { class: "bad" }, `${t("pipeline.problems")}: ${v.problems.join("; ")}`));
    pl.append(table(["pipeline.col.scenario", "pipeline.col.expected", "pipeline.col.status", "pipeline.col.rows"],
      (v.scenarios ?? []).map((s: any) => [`${s.cq}/${s.scenario}`, String(s.expected_status),
        el("span", { class: s.ok ? "ok" : "bad" }, String(s.status)), s.rows === null || s.rows === undefined ? "—" : JSON.stringify(s.rows)])));
  }
  return pl;
}

screenRenderers.overview = () => {
  const main = $("screen");
  const p = card("progress.title");
  if (proj) {
    const counts = Object.entries(proj.proposals ?? {}).map(([k, v]) => `${k}: ${v}`).join(", ") || t("progress.none");
    const cq = (proj.cq_coverage ?? []).map((c: any) => `${c.cq}${c.accepted === false ? " (" + t("cq.draft_only") + ")" : ""} ${c.source_coverage}`).join("; ") || t("progress.none");
    const orsd = Array.isArray(proj.orsd_findings) && proj.orsd_findings.length ? proj.orsd_findings.map((f: any) => f.message ?? JSON.stringify(f)).join("; ") : t("progress.none");
    p.append(el("ul", { class: "checklist" }, ...proj.steps.map((s: any) => el("li", { class: s.done ? "done" : "" }, tv("step.", s.step)))),
      el("dl", { class: "facts" },
        el("dt", {}, t("progress.revision")), el("dd", {}, String(proj.revision)),
        el("dt", {}, t("progress.proposals")), el("dd", {}, counts),
        el("dt", {}, t("progress.cq")), el("dd", {}, cq),
        el("dt", {}, t("progress.orsd")), el("dd", {}, orsd)));
  } else p.append(el("p", { class: "muted" }, t("origin.none")));
  main.append(p, ownerCard(), pipelineCard());
};

screenRenderers.settings = () => {
  const main = $("screen");
  const sel = el("select", { id: "ui-lang", "aria-label": t("settings.language"), onchange: () => { LANG = sel.value as "en" | "fr"; void renderScreen(); } },
    el("option", { value: "en", selected: LANG === "en" }, "English"), el("option", { value: "fr", selected: LANG === "fr" }, "Français"));
  main.append(card("settings.title",
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("settings.language")), sel),
    el("p", { class: "muted" }, t("settings.language_note")),
    el("dl", { class: "facts" },
      el("dt", {}, t("settings.engine_version")), el("dd", {}, engineVersion || "?"),
      el("dt", {}, t("settings.shell_version")), el("dd", {}, shellVersion))),
    ownerCard());
};
