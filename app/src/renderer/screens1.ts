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

// Show a part of a screen. The focus goes to `field` if there is one, and never to a button (it could sign).
function goTo(screen: ScreenName, part: string, field = ""): void {
  const go = (): void => {
    document.getElementById(part)?.scrollIntoView({ block: "start" });
    (document.getElementById(field || "screen-title") as HTMLElement | null)?.focus({ preventScroll: true });
  };
  if (currentScreen === screen) { go(); return; }
  void whenIdle("screen", () => { void showScreen(screen, true).then(() => { if (currentScreen === screen) go(); }); });
}

function pipelineCard(): HTMLElement {
  const pl = card("pipeline.title");
  pl.append(btn("btn.pipeline", () => { void pollPipeline(); }, { id: "btn-pipeline", primary: true, disabled: !proj || (pipelineJob && pipelineJob.state === "running") }));
  if (pipelineJob) {
    pl.append(el("div", { class: "steps" }, ...pipelineJob.steps.map((s: any) => el("span", { class: "step " + s.status }, `${s.name}: ${s.status}`))));
    if (pipelineJob.error) {
      pl.append(el("p", { class: "bad" }, `${pipelineJob.error.error} — ${errorText(pipelineJob.error)}`));
      // where to put it right, from the cause that the engine gives, never from the code or the text (BACKLOG 101)
      const cause = pipelineJob.error.details ?? {};
      if (cause.metadata) pl.append(btn("btn.goto_metadata", () => goTo("publish", "pub-metadata", "pub-licence"), { id: "btn-goto-metadata", ghost: true }));
      if (cause.safeguards) pl.append(btn("btn.goto_safeguards", () => goTo("quality", "safeguards-card"), { id: "btn-goto-safeguards", ghost: true }));
      if (cause.version) pl.append(btn("btn.goto_version", () => goTo("publish", "next-version", "version-input"), { id: "btn-goto-version", ghost: true }));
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

// ---- projects: new, open, recent. A switch that works reloads the page (done by main), so only errors come back here.
let recents: { id: string; name: string; path: string; found: boolean }[] = [];
async function switchTo(open: () => Promise<any>): Promise<void> {
  setError(null);
  const r = await open();
  if (isErr(r)) { setError(r); return; }
  if (r.same) { setNotice(`${t("project.already_open")} ${r.opened}`); await showScreen(currentScreen, true); }
}
// Leaving a project loses what is not saved in it: ask first. Close has the focus, so Enter does not leave.
// `warning`: shown in the same dialog, also when no project is open.
function leaveThen(open: () => Promise<any>, warning = ""): void {
  if (!proj && !warning) { void switchTo(open); return; }
  const dlg = openDialog(proj ? "project.leave_title" : "trust.open_title", el("div", { class: "form" },
    ...(proj ? [el("p", {}, t("project.leave_text")), el("p", {}, el("b", {}, String(proj.project)))] : []),
    warning ? el("p", { class: "warn", id: "leave-warning" }, t(warning)) : ""),
    [btn(proj ? "btn.leave_project" : "btn.continue", () => { dlg.close(); void switchTo(open); }, { primary: true, id: "btn-do-leave" })], "dlg-leave");
  document.getElementById("dlg-leave-close")?.focus();
}

function openNewProject(): void {
  const f = { name: "", base_iri: "", owner: "", data_origin: "" };
  // in the dialog itself: the page's error box is behind it
  const problem = el("p", { class: "bad", role: "alert", id: "new-project-error" });
  const body = el("div", { class: "form" }, el("p", { class: "muted" }, t("project.new_note")),
    proj ? el("p", { class: "warn" }, `${t("project.leave_text")} (${proj.project})`) : "",
    textField("project.name", f, "name"), textField("project.base_iri", f, "base_iri"),
    el("p", { class: "muted" }, t("project.base_iri_note")),
    textField("project.owner", f, "owner"), textField("project.data_origin", f, "data_origin"),
    el("p", { class: "muted" }, t("project.folder_note")));
  const dlg = openDialog("project.new_title", body, [btn("btn.create_project", () => { void (async () => {
    setError(null); problem.textContent = "";
    if (!f.name.trim() || !f.base_iri.trim()) { problem.textContent = t("project.needed"); return; }
    const r = await window.obai.newProject({ ...f, lang: LANG });
    if (isErr(r)) showRefusal(dlg, problem, r);
  })(); }, { primary: true, id: "btn-do-new-project" })], "dlg-new-project");
  fitDialog(dlg, problem);
  dlg.querySelector("input")?.focus(); // when the fields scroll, the dialog does not focus the first one itself
}

function projectCard(): HTMLElement {
  const c = card("project.title");
  c.append(proj
    ? el("dl", { class: "facts" }, el("dt", {}, t("project.name")), el("dd", { id: "project-name" }, String(proj.project)),
      el("dt", {}, t("project.folder")), el("dd", {}, projPath))
    : el("p", { class: "muted" }, t("project.none")));
  c.append(el("div", { class: "actions" },
    btn("btn.new_project", () => openNewProject(), { id: "btn-new-project", primary: !proj }),
    btn("btn.open_project", () => leaveThen(() => window.obai.openProject({ lang: LANG }), "trust.open"), { id: "btn-open-project" })));
  const others = recents.filter((r) => r.path !== projPath);
  if (others.length) c.append(el("h3", {}, t("project.recent")), el("ul", { class: "recents", id: "recent-projects" }, ...others.map((r) => el("li", {},
    el("button", { type: "button", class: "ghost", disabled: !r.found, onclick: () => leaveThen(() => window.obai.openRecent({ id: r.id, lang: LANG })) }, r.name),
    el("span", { class: "muted" }, ` ${r.path}${r.found ? "" : ` (${t("project.missing")})`}`)))));
  return c;
}

screenLoaders.overview = async () => { recents = await window.obai.recentProjects(); };
screenRenderers.overview = () => {
  const main = $("screen");
  main.append(projectCard());
  const p = card("progress.title");
  if (proj) {
    const counts = Object.entries(proj.proposals ?? {}).map(([k, v]) => `${k}: ${v}`).join(", ") || t("progress.none");
    const cq = (proj.cq_coverage ?? []).map((c: any) => `${c.cq}${c.accepted === false ? " (" + t("cq.draft_only") + ")" : ""} ${c.source_coverage}`).join("; ") || t("progress.none");
    const orsd = Array.isArray(proj.orsd_findings) && proj.orsd_findings.length ? proj.orsd_findings.map((f: any) => findingText(f) || JSON.stringify(f)).join("; ") : t("progress.none");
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
  const sel = el("select", { id: "ui-lang", "aria-label": t("settings.language"), onchange: () => chooseLang(sel.value === "fr" ? "fr" : "en") },
    el("option", { value: "en", selected: LANG === "en" }, "English"), el("option", { value: "fr", selected: LANG === "fr" }, "Français"));
  main.append(card("settings.title",
    el("label", { class: "field" }, el("span", { class: "flabel" }, t("settings.language")), sel),
    el("p", { class: "muted" }, t("settings.language_note")),
    el("dl", { class: "facts" },
      el("dt", {}, t("settings.engine_version")), el("dd", {}, engineVersion || "?"),
      el("dt", {}, t("settings.shell_version")), el("dd", {}, shellVersion))),
    ownerCard());
};
