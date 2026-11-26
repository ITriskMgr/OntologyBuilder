// Quality, Publish.
let qualityData: any = null;
let traceData: any = null;
screenLoaders.quality = async () => {
  qualityData = proj ? await call("GET", "/api/quality") : null;
  traceData = proj ? await call("GET", "/api/trace") : null;
};
screenRenderers.quality = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  const q = qualityData;
  const gate = q?.gate;
  const gc = card("quality.gate");
  if (!gate) gc.append(el("p", { class: "muted" }, q?.note ? `${t("quality.not_run")} (${q.note})` : t("quality.not_run")));
  else {
    gc.append(el("p", {}, `${t("quality.overall")}: `, el("span", { class: gate.ok ? "ok" : "bad" }, gate.ok ? t("pipeline.ok") : t("pipeline.not_ok"))));
    if ((gate.blocking ?? []).length) gc.append(el("p", { class: "blocking", role: "alert" }, `${t("quality.blocking")}: ${gate.blocking.join(", ")}`));
    gc.append(table(["quality.id", "quality.title", "quality.severity", "pipeline.col.status", "quality.items"],
      gate.checks.map((c: any) => [c.id, c.title, c.severity, el("span", { class: c.status === "pass" ? "ok" : c.status === "not_applicable" ? "muted" : "bad" }, String(c.status)),
        (c.items ?? []).length ? el("ul", { class: "findings" }, ...c.items.map((i: string) => el("li", {}, i))) : String(c.detail ?? "")])));
  }
  main.append(gc);
  const sc = card("quality.cqs");
  const rows: (Node | string)[][] = [];
  for (const c of q?.cqs ?? []) for (const s of c.scenarios) rows.push([`${c.cq} r${c.revision ?? ""}`, s.scenario, String(s.role ?? ""), String(s.expected_status), el("span", { class: s.check_ok ? "ok" : "bad" }, String(s.status)), s.rows === null || s.rows === undefined ? "—" : JSON.stringify(s.rows)]);
  sc.append(rows.length ? table(["cq.id", "pipeline.col.scenario", "quality.role", "pipeline.col.expected", "pipeline.col.status", "pipeline.col.rows"], rows) : el("p", { class: "muted" }, t("quality.not_run")));
  main.append(sc);
  const tc = card("trace.title");
  if (traceData) {
    tc.append(el("p", { class: "muted" }, `ORSD r${traceData.orsd_revision ?? "—"} (${t("trace.accepted")}: ${traceData.orsd_accepted ?? "—"}) · ${t("nav.design")}: ${traceData.design ?? "—"} (${tv("design.status.", traceData.design_status ?? "")})`));
    tc.append(table(["trace.requirement", "trace.use_cases", "trace.decisions", "trace.tests", "trace.accepted"], (traceData.rows ?? []).map((r: any) => [
      `${r.requirement} (${r.priority ?? ""})`, (r.use_cases ?? []).join(", ") || "—", (r.decisions ?? []).join(", ") || "—",
      Object.entries(r.tests ?? {}).map(([k, v]) => `${k}: ${v}`).join("; ") || "—",
      Object.entries(r.accepted ?? {}).map(([k, v]) => `${k}: ${v ? t("trace.yes") : t("trace.no")}`).join("; ") || "—",
    ])));
    tc.append(el("h3", {}, t("trace.findings")), findingsList(traceData.findings ?? []));
  }
  main.append(tc);
};

let releasesData: any[] = [];
screenLoaders.publish = async () => {
  releasesData = proj ? ((await call("GET", "/api/releases")) ?? []) : [];
};
const changeText = (c: any): string => (typeof c === "string" ? c : `${c.class ?? ""} ${c.change ?? ""} ${c.term ?? ""}${c.property ? " " + c.property : ""}`.trim());
screenRenderers.publish = () => {
  const main = $("screen");
  main.append(pipelineCard());
  if (!proj) return;
  const rc = card("releases.title");
  if (!releasesData.length) rc.append(el("p", { class: "muted" }, t("releases.none")));
  for (const r of [...releasesData].reverse()) {
    const comp = r.compatibility ?? {};
    const a = r.approvals ?? {};
    const q = Object.entries(r.quality ?? {});
    rc.append(el("div", { class: "subcard" },
      el("h3", {}, `${t("releases.version")} ${r.version}`, "  ", el("span", { class: "muted" }, `${t("releases.parent")}: ${r.parent ?? "—"}`)),
      el("p", {}, `${t("releases.compat")}: `, el("b", {}, String(comp.classification ?? "—")), ` (${comp.changes ?? (r.changes ?? []).length} ${t("releases.changes")})`),
      (r.changes ?? []).length ? el("ul", { class: "findings" }, ...r.changes.map((c: any) => el("li", {}, changeText(c)))) : null,
      el("p", {}, `${t("releases.quality")}: `, ...q.map(([k, v]) => el("span", { class: "chip " + (v === "pass" ? "ok" : v === "not_applicable" ? "muted" : "bad") }, `${k}: ${v}`))),
      el("p", {}, `${t("releases.approvals")}: ${(a.authorities ?? []).join(", ") || "—"} · ${t("releases.signed")}: ${a.signed ?? 0} · ${t("releases.terms")}: ${a.approved_terms ?? "—"}`),
      a.owner_key_fingerprint ? el("p", {}, `${t("owner.enrolled")}: `, mono(a.owner_key_fingerprint)) : null,
      a.notice ? el("p", { class: "warn" }, `${t("pipeline.approvals_notice")}: ${a.notice}`) : null));
  }
  main.append(rc);
};
