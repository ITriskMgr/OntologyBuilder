// Plain script (no imports/exports). Talks only to window.obai; never touches the engine directly.
type Dict = Record<string, string>;
let LANG: "en" | "fr" = "en";
let STR: { en: Dict; fr: Dict } = { en: {}, fr: {} };
let shellVersion = "";
let ownerInfo: any = null;
let proj: any = null;
let designs: any[] = [];
let review: any = null;
let pipelineJob: any = null;
let pipelineVerify: any = null;
let lastError: { error: string; message: string } | null = null;

const $ = (id: string): HTMLElement => document.getElementById(id)!;
const t = (k: string): string => STR[LANG][k] ?? k;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, props: Record<string, any> = {}, ...kids: (Node | string | null)[]): HTMLElementTagNameMap[K] {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k === "onclick") n.addEventListener("click", v);
    else if (k === "disabled") (n as any).disabled = !!v;
    else n.setAttribute(k, String(v));
  }
  for (const c of kids) if (c !== null) n.append(c);
  return n;
}

function setError(e: any): void {
  lastError = e && e.error ? { error: String(e.error), message: String(e.message ?? "") } : null;
  const box = $("error-box");
  box.hidden = !lastError;
  box.textContent = lastError ? `${t("error.label")}: ${lastError.error} — ${lastError.message}` : "";
}
const isErr = (r: any): boolean => r && typeof r === "object" && !Array.isArray(r) && typeof r.error === "string";
const short = (s: unknown, n = 8): string => String(s ?? "").slice(0, n);

async function refresh(): Promise<void> {
  const h = await window.obai.api("GET", "/api/health");
  if (isErr(h)) return setError(h);
  ownerInfo = await window.obai.ownerKeyInfo();
  if (isErr(ownerInfo)) { setError(ownerInfo); ownerInfo = null; }
  if (!h.project) {
    proj = null; designs = []; review = null;
    return render();
  }
  const [s, d, r] = await Promise.all([
    window.obai.api("GET", "/api/status"),
    window.obai.api("GET", "/api/design"),
    window.obai.api("GET", "/api/review/terms/core"),
  ]);
  for (const x of [s, d, r]) if (isErr(x)) { setError(x); return; }
  proj = s; designs = d; review = r;
  render();
}

function renderStatic(): void {
  document.documentElement.lang = LANG;
  $("app-title").textContent = t("app.title");
  $("app-version").textContent = `${t("app.version")} ${shellVersion}`;
  $("lang-toggle").textContent = t("lang.switch");
  $("btn-open").textContent = t("btn.open_example");
  $("btn-refresh").textContent = t("btn.refresh");
}

function render(): void {
  renderStatic();
  // origin banner + fixture badge
  const origin = $("origin-banner");
  origin.replaceChildren(el("b", {}, t("origin.label")), proj ? String(proj.data_origin ?? "?") : t("origin.none"));
  const fx = $("fixture-badge");
  fx.hidden = !(proj && proj.fixture === true);
  fx.textContent = "⚠ " + t("fixture.warning");

  // progress
  const p = $("progress");
  p.replaceChildren(el("h2", {}, t("progress.title")));
  if (proj) {
    const ul = el("ul", { class: "checklist" });
    for (const s of proj.steps) ul.append(el("li", { class: s.done ? "done" : "" }, t("step." + s.step)));
    const counts = Object.entries(proj.proposals ?? {}).map(([k, v]) => `${k}: ${v}`).join(", ") || t("progress.none");
    const cq = (proj.cq_coverage ?? []).map((c: any) => `${c.cq} ${c.source_coverage}`).join("; ") || t("progress.none");
    const orsd = Array.isArray(proj.orsd_findings) ? (proj.orsd_findings.length ? proj.orsd_findings.map((f: any) => typeof f === "string" ? f : JSON.stringify(f)).join("; ") : t("progress.none")) : JSON.stringify(proj.orsd_findings);
    const dl = el("dl", { class: "facts" },
      el("dt", {}, t("progress.revision")), el("dd", {}, String(proj.revision)),
      el("dt", {}, t("progress.proposals")), el("dd", {}, counts),
      el("dt", {}, t("progress.cq")), el("dd", {}, cq),
      el("dt", {}, t("progress.orsd")), el("dd", {}, orsd));
    p.append(ul, dl);
  } else p.append(el("p", { class: "muted" }, t("origin.none")));

  // owner key
  const ok = $("owner");
  ok.replaceChildren(el("h2", {}, t("owner.title")));
  if (ownerInfo) {
    const oi = ownerInfo;
    const matchTxt = oi.match ? t("owner.match.yes") : oi.local && oi.enrolled ? t("owner.match.no") : t("owner.match.na");
    ok.append(el("dl", { class: "facts" },
      el("dt", {}, t("owner.enrolled")), el("dd", {}, oi.enrolled ? oi.enrolled.fingerprint : t("owner.none")),
      el("dt", {}, t("owner.local")), el("dd", {}, oi.local ? oi.local.fingerprint : t("owner.none")),
      el("dt", {}, t("owner.match")), el("dd", { class: oi.match ? "ok" : oi.local && oi.enrolled ? "bad" : "muted" }, matchTxt)));
    if (!oi.helper_present) ok.append(el("p", { class: "bad" }, t("owner.helper_missing")));
    for (const pr of oi.event_problems ?? []) ok.append(el("p", { class: "warn" }, "⚠ " + t("owner.problem") + ": " + (typeof pr === "string" ? pr : JSON.stringify(pr))));
    const row = el("div", { class: "actions" });
    if (!oi.local) row.append(el("button", { type: "button", id: "btn-create-key", disabled: !oi.helper_present, onclick: createOwnerKey }, t("btn.create_key")));
    if (oi.local && oi.project_open && !oi.enrolled) row.append(el("button", { type: "button", id: "btn-enrol", class: "primary", onclick: enrollOwnerKey }, t("btn.enrol_key")));
    ok.append(row);
  }
  const canApprove = !!(ownerInfo && ownerInfo.match);
  const hint = (): HTMLElement | null => canApprove ? null : el("p", { class: "muted", id: "approve-hint" }, t("owner.hint"));

  // design
  const dz = $("design");
  dz.replaceChildren(el("h2", {}, t("design.title")));
  const latest = designs.length ? designs[designs.length - 1] : null;
  if (latest) {
    dz.append(el("p", {}, `${latest.design} r${latest.revision} · ${t("design.digest")} `,
      el("span", { class: "digest" }, short(latest.digest)), ` · ${t("design.status")} `,
      el("span", { class: "pill " + latest.status }, t("design.status." + latest.status))));
    if (latest.status === "in_review") {
      dz.append(el("button", { type: "button", id: "btn-approve-design", class: "primary", disabled: !canApprove, onclick: () => approveDesign(latest) }, t("btn.approve_design")), hint() ?? "");
    }
  } else dz.append(el("p", { class: "muted" }, t("design.none")));

  // review
  const rv = $("review");
  rv.replaceChildren(el("h2", {}, t("review.title")));
  if (review && review.items && review.items.length) {
    const head = el("tr", {}, ...["proposal", "revision", "kind", "name", "en", "fr", "hash"].map((c) => el("th", {}, t("review.col." + c))));
    const body = review.items.map((i: any) => el("tr", {},
      el("td", { class: "mono" }, i.proposal), el("td", {}, String(i.revision)), el("td", {}, String(i.kind)),
      el("td", {}, String(i.name)), el("td", {}, String(i.labels?.en ?? "")), el("td", {}, String(i.labels?.fr ?? "")),
      el("td", { class: "mono" }, short(i.hash))));
    rv.append(el("table", {}, el("thead", {}, head), el("tbody", {}, ...body)));
    rv.append(el("p", {}, `${t("review.digest")}: `, el("span", { class: "digest" }, short(review.approval_digest))), " ");
    rv.append(el("button", { type: "button", id: "btn-approve-group", class: "primary", disabled: !canApprove, onclick: approveGroup }, t("btn.approve_group")), hint() ?? "");
  } else rv.append(el("p", { class: "muted" }, review ? t("review.none") : t("origin.none")));

  // pipeline
  const pl = $("pipeline");
  pl.replaceChildren(el("h2", {}, t("pipeline.title")));
  pl.append(el("button", { type: "button", id: "btn-pipeline", class: "primary", disabled: !proj || (pipelineJob && pipelineJob.state === "running"), onclick: runPipeline }, t("btn.pipeline")));
  if (pipelineJob) {
    pl.append(el("div", { class: "steps" }, ...pipelineJob.steps.map((s: any) => el("span", { class: "step " + s.status }, `${s.name}: ${s.status}`))));
    if (pipelineJob.error) pl.append(el("p", { class: "bad" }, `${pipelineJob.error.error} — ${pipelineJob.error.message}`));
  }
  if (pipelineVerify) {
    const v = pipelineVerify;
    pl.append(el("p", {}, `${t("pipeline.verify_ok")}: `, el("span", { class: v.ok ? "ok" : "bad" }, v.ok ? t("pipeline.ok") : t("pipeline.not_ok"))));
    if (v.release_path) pl.append(el("p", {}, `${t("pipeline.release_path")}: `, el("span", { class: "digest" }, v.release_path)));
    if (v.approvals_notice) pl.append(el("p", { class: "fixture-note" }, `${t("pipeline.approvals_notice")}: ${v.approvals_notice}`));
    if (v.problems && v.problems.length) pl.append(el("p", { class: "bad" }, `${t("pipeline.problems")}: ${v.problems.join("; ")}`));
    const head = el("tr", {}, ...["scenario", "expected", "status", "rows"].map((c) => el("th", {}, t("pipeline.col." + c))));
    const rows = (v.scenarios ?? []).map((s: any) => el("tr", {},
      el("td", {}, `${s.cq}/${s.scenario}`), el("td", {}, String(s.expected_status)),
      el("td", { class: s.ok ? "ok" : "bad" }, String(s.status)), el("td", {}, s.rows === null || s.rows === undefined ? "—" : String(s.rows))));
    pl.append(el("table", {}, el("thead", {}, head), el("tbody", {}, ...rows)));
  }
}

async function openExample(): Promise<void> {
  setError(null);
  const r = await window.obai.api("POST", "/api/example/open", {});
  if (isErr(r)) return setError(r);
  pipelineJob = null; pipelineVerify = null;
  await refresh();
}

async function createOwnerKey(): Promise<void> {
  setError(null);
  const r = await window.obai.createOwnerKey();
  if (isErr(r)) setError(r);
  await refresh();
}

async function enrollOwnerKey(): Promise<void> {
  setError(null);
  const r = await window.obai.enrollOwnerKey();
  if (isErr(r)) setError(r);
  await refresh();
}

async function approveDesign(d: any): Promise<void> {
  setError(null);
  const r = await window.obai.approveDesign({ design: d.design, revision: d.revision, digest: d.digest, expected_revision: proj?.revision });
  if (isErr(r)) setError(r);
  await refresh();
}

async function approveGroup(): Promise<void> {
  setError(null);
  if (!review || !review.design) { setError({ error: "missing_dependency", message: "approve a design revision before approving terms" }); return; }
  // members exactly as displayed
  const r = await window.obai.approveGroup({ group: review.group, members: review.members, design_digest: review.design.digest, expected_revision: proj?.revision });
  if (isErr(r)) setError(r);
  await refresh();
}

async function runPipeline(): Promise<void> {
  setError(null);
  pipelineVerify = null;
  const started = await window.obai.api("POST", "/api/jobs/pipeline", {});
  if (isErr(started)) return setError(started);
  pipelineJob = { id: started.job, state: "running", steps: [] };
  render();
  for (;;) {
    await new Promise((r) => setTimeout(r, 300));
    const j = await window.obai.api("GET", "/api/jobs/" + started.job);
    if (isErr(j)) return setError(j);
    pipelineJob = j;
    if (j.state !== "running") break;
    render();
  }
  if (pipelineJob.state === "done") {
    const verify = pipelineJob.steps.find((s: any) => s.name === "verify")?.result;
    const release = pipelineJob.steps.find((s: any) => s.name === "release")?.result;
    pipelineVerify = { ...verify, release_path: release?.path };
  }
  render();
  await refresh();
}

// ---- smoke mode: exercised through the same bridge a user session would use
async function smoke(): Promise<void> {
  const out: Record<string, any> = {};
  try {
    const h = await window.obai.api("GET", "/api/health");
    out.engine_version = h.version;
    const ex = await window.obai.api("POST", "/api/example/open", {});
    out.example_opened = !isErr(ex) && ex.project !== undefined;
    const rv = await window.obai.api("GET", "/api/review/terms/core");
    out.review_items = isErr(rv) ? -1 : rv.items.length;
    out.renderer_has_node = typeof (window as any).require !== "undefined" || typeof (window as any).process !== "undefined";
    const refused = await window.obai.api("POST", "/api/owner/design/approve", {});
    const refused2 = await window.obai.api("POST", "/api/owner/enroll", {});
    out.disallowed_path_refused = [refused, refused2].every((x) => isErr(x) && x.error === "path_not_allowed");
    const oki = await window.obai.ownerKeyInfo();
    out.owner_key_info_ok = !isErr(oki) && oki.local === null && oki.enrolled === null;
  } catch (e) {
    out.renderer_error = String(e);
  }
  await window.obai.smokeReport(out);
}

async function boot(): Promise<void> {
  const [info, strings] = await Promise.all([window.obai.info(), window.obai.i18n()]);
  STR = strings; shellVersion = info.shellVersion; 
  $("btn-open").addEventListener("click", openExample);
  $("btn-refresh").addEventListener("click", () => { setError(null); void refresh(); });
  $("lang-toggle").addEventListener("click", () => { LANG = LANG === "en" ? "fr" : "en"; if (lastError) setError(lastError); render(); });
  render();
  if (info.smoke) { await smoke(); return; }
  await refresh();
}
void boot();
