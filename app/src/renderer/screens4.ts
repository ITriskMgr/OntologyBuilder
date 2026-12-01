// Quality, Publish.
let qualityData: any = null;
let traceData: any = null;
let safeData: any = null;

// Everything the owner's one signature covers, with what changed since the last one (BACKLOG 18, 19, 31).
function safeguardsCard(): HTMLElement {
  const c = card("quality.safeguards");
  c.id = "safeguards-card";
  const s = safeData;
  if (!s) return c;
  c.append(el("p", { class: "muted" }, t("quality.safeguards_note")),
    el("p", { id: "safeguards-state" }, el("span", { class: s.ok ? "ok" : "bad" },
      s.ok ? (s.event ? `${t("quality.safeguards_ok")} (${s.event})` : t("quality.safeguards_empty"))
        : s.event ? `${t("quality.safeguards_changed")} (${s.event})` : t("quality.safeguards_never"))));
  const changes: Record<string, any> = {};
  for (const p of ["rights", "shapes", "notes"]) for (const x of s.parts[p].changes) changes[x.item] = x;
  const what = (item: string): string => {
    const x = changes[item];
    if (!x || !s.event) return "";
    return `${t(`quality.safeguards_${x.change}`)}${x.fields.length ? ": " + x.fields.join(", ") : ""}`;
  };
  const rights = Object.entries(s.state.rights as Record<string, any>);
  if (rights.length) c.append(el("h3", {}, t("quality.safeguards_rights")),
    table(["sources.id", "quality.safeguards_source", "quality.safeguards_hash", "quality.safeguards_flags", "quality.safeguards_use", "quality.safeguards_diff"],
      rights.map(([id, r]) => [id, r.title, mono(String(r.sha256).slice(0, 8)),
        `${r.rights}${r.confidential === "yes" ? ` · ${t("quality.safeguards_confidential")}` : ""}`,
        `${t("quality.safeguards_keep")}: ${r.perm_retain} · ${t("quality.safeguards_quote")}: ${r.perm_quote} · ${t("quality.safeguards_send")}: ${r.perm_transmit} · ${t("quality.safeguards_publish")}: ${r.perm_redistribute}`,
        what(id)])));
  const files = [...Object.entries(s.state.shapes), ...Object.entries(s.state.notes)];
  if (files.length) c.append(el("h3", {}, t("quality.safeguards_files")),
    table(["conflict.file", "quality.safeguards_hash", "quality.safeguards_diff"], files.map(([f, h]) => [f, mono(String(h).slice(0, 8)), what(f)])));
  const gone = Object.values(changes).filter((x) => x.change === "removed").map((x) => x.item as string);
  if (gone.length) c.append(el("p", { class: "warn" }, `${t("quality.safeguards_removed")}: ${gone.join(", ")}`));
  if (!s.ok) c.append(el("div", { class: "actions" }, btn("btn.sign_safeguards", () => { void (async () => {
    setError(null);
    const r = await window.obai.acceptSafeguards({ digest: s.digest });
    if (isErr(r)) setError(r); else setNotice(t("touchid.approved"));
    await showScreen("quality", true);
  })(); }, { primary: true, disabled: !canApprove(), id: "btn-sign-safeguards" })), approveHint() ?? "");
  return c;
}
screenLoaders.quality = async () => {
  qualityData = proj ? await call("GET", "/api/quality") : null;
  traceData = proj ? await call("GET", "/api/trace") : null;
  safeData = proj ? await call("GET", "/api/safeguards") : null;
};
screenRenderers.quality = () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  main.append(safeguardsCard());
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
const changeText = (c: any): string => (typeof c === "string" ? c : `${tv("compat.", c.class)} ${c.change ?? ""} ${c.term ?? ""}${c.property ? " " + c.property : ""}`.trim());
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
      el("p", {}, `${t("releases.compat")}: `, el("b", {}, tv("compat.", comp.classification ?? "—")), ` (${comp.changes ?? (r.changes ?? []).length} ${t("releases.changes")})`),
      (r.changes ?? []).length ? el("ul", { class: "findings" }, ...r.changes.map((c: any) => el("li", {}, changeText(c)))) : null,
      el("p", {}, `${t("releases.quality")}: `, ...q.map(([k, v]) => el("span", { class: "chip " + (v === "pass" ? "ok" : v === "not_applicable" ? "muted" : "bad") }, `${k}: ${v}`))),
      el("p", {}, `${t("releases.approvals")}: ${(a.authorities ?? []).join(", ") || "—"} · ${t("releases.signed")}: ${a.signed ?? 0} · ${t("releases.terms")}: ${a.approved_terms ?? "—"}`),
      a.owner_key_fingerprint ? el("p", {}, `${t("owner.enrolled")}: `, mono(a.owner_key_fingerprint)) : null,
      a.notice ? el("p", { class: "warn" }, `${t("pipeline.approvals_notice")}: ${a.notice}`) : null));
  }
  main.append(rc);
};
