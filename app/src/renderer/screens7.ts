// Increment E: Publish screen - publication metadata, release docs, prepare / authorize / submit, remote panel, consumer verify.
// No business rules here: the engine decides what is publishable; the owner's signature authorizes each destination.

let pubMeta: any = null; // working copy of the metadata
let pubLicences: Record<string, { iri: string; name: string }> = {};
let pubMetaLoaded = false;
let pubVersion = "";
let pubRec: any = null; // GET /api/publications/{version}, null when not prepared
let pubLeaks: any[] | null = null;
let pubRules: string | null = null;
let pubVerify: any = null;
let pubBusy = false;
let lastSubmit: any = null;
let licenceChoice = ""; // preset id, "custom" or ""

const releaseVersions = (): string[] => [...((proj?.releases as string[]) ?? [])];

function blankMeta(): any {
  return { licence: "", creators: [{ name: "" }], title: { en: "", fr: "" }, description: { en: "", fr: "" }, keywords: [] };
}

async function loadPublish(): Promise<void> {
  if (!proj) { pubRec = null; return; }
  const m = await call("GET", "/api/publication/metadata");
  if (m) {
    pubLicences = m.licences ?? {};
    if (!pubMetaLoaded || m.metadata) {
      pubMeta = m.metadata ? clone(m.metadata) : pubMeta ?? blankMeta();
      pubMetaLoaded = true;
      const l = pubMeta.licence;
      licenceChoice = !l ? "" : typeof l === "string" ? l : (Object.entries(pubLicences).find(([, v]) => v.iri === l.iri)?.[0] ?? "custom");
      if (licenceChoice === "custom" && typeof l === "string") pubMeta.licence = { iri: "", name: "" };
    }
  }
  const vs = releaseVersions();
  if (!pubVersion || !vs.includes(pubVersion)) pubVersion = vs[vs.length - 1] ?? "";
  pubRec = null; pubRules = null;
  if (pubVersion) {
    const r = await window.obai.api("GET", `/api/publications/${pubVersion}`);
    pubRec = r && !isErr(r) && r.version ? r : null; // not prepared yet is not an error here
    if (pubRec) {
      const ru = await window.obai.api("GET", `/api/publications/${pubVersion}/rules`);
      pubRules = ru && !isErr(ru) ? String(ru.htaccess ?? "") : null;
    }
  }
}
screenLoaders.publish = async () => {
  releasesData = proj ? ((await call("GET", "/api/releases")) ?? []) : [];
  await loadPublish();
};

// ------------------------------------------------------------------ the next release's version (BACKLOG 100)
let nextVersion: { base: string; text: string } | null = null; // what is typed; base: the version it was typed for
const versionReleased = (): boolean => releaseVersions().includes(String(proj?.version));
// only a suggestion (the last number plus one): the engine decides which versions are accepted
function suggestedVersion(): string {
  const now = String(proj?.version ?? "");
  const m = /^([0-9]+\.[0-9]+\.)([0-9]+)$/.exec(now);
  return versionReleased() && m ? m[1] + (Number(m[2]) + 1) : now;
}
let versionSaving = false; // until the screen is drawn again: a flag in the card would be lost with it
async function saveVersion(): Promise<void> {
  if (versionSaving) return; // a double click
  versionSaving = true;
  try {
    setError(null);
    const r = await call("POST", "/api/version", { version: (nextVersion?.text ?? "").trim(), request_id: uid(), expected_revision: proj?.revision });
    if (!r) return;
    nextVersion = null;
    setNotice(`${t("nextver.done")} ${r.version}`);
    await showScreen("publish", true);
  } finally { versionSaving = false; }
}
function versionCard(): HTMLElement {
  const base = `${proj.version} ${versionReleased()}`;
  if (nextVersion?.base !== base) nextVersion = { base, text: suggestedVersion() };
  const c = card("nextver.title", el("p", { class: "muted" }, t("nextver.note")),
    el("p", { id: "version-now" }, `${t("nextver.now")}: `, mono(proj.version)),
    versionReleased() ? el("p", { class: "warn", id: "version-released" }, t("nextver.released")) : null,
    el("div", { class: "row" }, textField("nextver.field", nextVersion, "text"),
      btn("btn.set_version", () => { void saveVersion(); }, { id: "btn-set-version", primary: versionReleased(), disabled: pipelineJob?.state === "running" })));
  c.id = "next-version";
  c.querySelector("input")!.id = "version-input";
  return c;
}

// ------------------------------------------------------------------ metadata form
async function saveMetadata(): Promise<void> {
  setError(null);
  const md = clone(pubMeta);
  if (licenceChoice && licenceChoice !== "custom") md.licence = licenceChoice;
  md.creators = (md.creators ?? []).filter((c: any) => c.name && c.name.trim()).map((c: any) => {
    const o: any = { name: c.name.trim() };
    if (c.orcid && c.orcid.trim()) o.orcid = c.orcid.trim();
    if (c.affiliation && c.affiliation.trim()) o.affiliation = c.affiliation.trim();
    return o;
  });
  const r = await call("POST", "/api/publication/metadata", { metadata: md, request_id: uid(), expected_revision: proj?.revision });
  if (!r) return;
  setNotice(t("pub.meta_saved"));
  pubMetaLoaded = false;
  await showScreen("publish", true);
}

function metadataCard(): HTMLElement {
  const m = pubMeta ?? (pubMeta = blankMeta());
  m.creators = m.creators ?? []; m.keywords = m.keywords ?? [];
  const sel = el("select", { id: "pub-licence", "aria-label": t("pub.licence"), onchange: () => {
    licenceChoice = sel.value;
    if (licenceChoice === "custom") { if (typeof m.licence !== "object" || !m.licence) m.licence = { iri: "", name: "" }; } else m.licence = licenceChoice;
    void renderScreen();
  } }, el("option", { value: "", selected: licenceChoice === "" }, t("pub.choose")),
    ...Object.entries(pubLicences).map(([id, v]) => el("option", { value: id, selected: licenceChoice === id }, `${id} — ${v.name}`)),
    el("option", { value: "custom", selected: licenceChoice === "custom" }, t("pub.custom_licence")));
  const c = card("pub.metadata", el("p", { class: "muted" }, t("pub.meta_note")), el("label", { class: "field" }, el("span", { class: "flabel" }, t("pub.licence")), sel));
  c.id = "pub-metadata";
  if (licenceChoice === "custom" && m.licence && typeof m.licence === "object") c.append(el("div", { class: "row" }, textField("pub.licence_iri", m.licence, "iri"), textField("pub.licence_name", m.licence, "name")));
  const cr = el("fieldset", {}, el("legend", {}, t("pub.creators")));
  m.creators.forEach((x: any, i: number) => {
    cr.append(el("div", { class: "subcard" }, el("div", { class: "row" }, textField("pub.creator_name", x, "name"), textField("pub.creator_orcid", x, "orcid"), textField("pub.creator_affiliation", x, "affiliation"),
      btn("btn.remove", () => { m.creators.splice(i, 1); void renderScreen(); }, { ghost: true }))));
  });
  cr.append(btn("btn.add", () => { m.creators.push({ name: "" }); void renderScreen(); }, { ghost: true, id: "btn-add-creator" }));
  c.append(cr, biField("pub.title", m, "title"), biField("pub.description", m, "description", true, 3), listField("pub.keywords", m, "keywords"),
    el("div", { class: "actions" }, btn("btn.save", () => { void saveMetadata(); }, { id: "btn-save-metadata", primary: true })));
  return c;
}

// ------------------------------------------------------------------ release docs, prepare, destinations
async function doPrepare(): Promise<void> {
  if (!pubVersion) return;
  setError(null); pubLeaks = null;
  const r = await window.obai.api("POST", `/api/publications/${pubVersion}/prepare`, { request_id: uid(), expected_revision: proj?.revision });
  if (isErr(r)) {
    setError(r);
    if (r.error === "leak_detected" && Array.isArray(r.details)) pubLeaks = r.details;
    await renderScreen();
    return;
  }
  setNotice(`${t("pub.prepared")} ${pubVersion}`);
  await showScreen("publish", true);
}

async function doSubmit(authorization: string): Promise<boolean> {
  pubBusy = true;
  const r = await window.obai.api("POST", `/api/publications/${pubVersion}/submit`, { authorization, request_id: uid() });
  pubBusy = false;
  lastSubmit = r;
  if (isErr(r)) {
    setError(r);
    if (r.error === "conflict" && /no longer applies/.test(String(r.message))) setNotice(t("pub.reauthorize"));
    await showScreen("publish", true);
    return false;
  }
  setNotice(`${t("pub.state")}: ${tv("pubstate.", r.state)}`);
  await showScreen("publish", true);
  return r.state === "externally-verified";
}

// owner decision (Touch ID), then submit with the returned authorization event
async function doPublish(kind: "folder" | "git", tag: boolean): Promise<void> {
  if (!pubVersion) return;
  setError(null);
  const a = await window.obai.publishAuthorize({ version: pubVersion, kind, tag });
  if (isErr(a)) { setError(a); return; }
  if (a.cancelled) return;
  await doSubmit(a.event);
}

function receiptsTable(rs: any[]): HTMLElement {
  return table(["pub.step", "pub.ok", "pub.time", "pub.message"], (rs ?? []).map((r) => [String(r.step), el("span", { class: r.ok ? "ok" : "bad" }, r.ok ? t("prov.yes") : t("prov.no")), String(r.time ?? ""),
    [r.message, ...(r.problems ?? [])].filter(Boolean).join("; ")]));
}

let tagWanted = false;
function publicationCard(): HTMLElement {
  const vs = releaseVersions();
  const c = card("pub.publication");
  c.id = "pub-panel";
  if (!vs.length) { c.append(el("p", { class: "muted" }, t("pub.no_release"))); return c; }
  const sel = el("select", { id: "pub-version", "aria-label": t("pub.release"), onchange: () => { pubVersion = sel.value; pubLeaks = null; pubVerify = null; void showScreen("publish", true); } },
    ...vs.map((v) => el("option", { value: v, selected: v === pubVersion }, v)));
  c.append(el("div", { class: "row" }, el("label", { class: "field" }, el("span", { class: "flabel" }, t("pub.release")), sel),
    btn("btn.docs_en", () => { void openDocs("en"); }, { id: "btn-docs-en", ghost: true }), btn("btn.docs_fr", () => { void openDocs("fr"); }, { id: "btn-docs-fr", ghost: true }),
    btn("btn.prepare_pub", () => { void doPrepare(); }, { id: "btn-prepare", primary: true })));
  if (pubLeaks) {
    c.append(el("div", { class: "group attention", id: "pub-leaks" }, el("h3", {}, t("pub.leaks")),
      el("ul", { class: "findings" }, ...pubLeaks.map((l) => el("li", { class: "bad" }, `${l.file}: ${l.match}`)))));
  }
  if (!pubRec) { c.append(el("p", { class: "muted", id: "pub-not-prepared" }, t("pub.not_prepared"))); return c; }
  const r = pubRec;
  const files = Array.isArray(r.files) ? r.files.length : (r.files ?? 0);
  c.append(el("dl", { class: "facts" },
    el("dt", {}, t("pub.commit")), el("dd", {}, short(r.commit, 12)),
    el("dt", {}, t("pub.files")), el("dd", {}, String(files)),
    el("dt", {}, t("pub.digest")), el("dd", {}, short(r.publication_digest, 16)),
    el("dt", {}, t("pub.release_date")), el("dd", {}, String(r.release_date ?? "—"))));
  const wh: any[] = r.withheld ?? [];
  c.append(el("h3", {}, `${t("pub.withheld")} (${wh.length})`), wh.length ? el("ul", { class: "findings" }, ...wh.map((w) => el("li", {}, typeof w === "string" ? w : JSON.stringify(w)))) : el("p", { class: "muted" }, t("findings.none")));
  // destinations
  const tagBox = el("input", { type: "checkbox", id: "pub-tag", checked: tagWanted, onchange: () => { tagWanted = tagBox.checked; } });
  c.append(el("h3", {}, t("pub.destinations")), el("p", { class: "muted" }, t("pub.owner_note")),
    el("div", { class: "actions" }, btn("btn.publish_folder", () => { void doPublish("folder", false); }, { id: "btn-publish-folder", primary: true, disabled: !canApprove() || pubBusy }),
      btn("btn.publish_git", () => { void doPublish("git", tagWanted); }, { id: "btn-publish-git", disabled: !canApprove() || pubBusy }),
      el("label", { class: "field check" }, tagBox, t("pub.tag"))), approveHint() ?? "");
  const ds = Object.entries(r.destinations ?? {}) as [string, any][];
  if (!ds.length) c.append(el("p", { class: "muted" }, t("pub.no_destinations")));
  for (const [key, d] of ds) {
    const valid = d.authorization_valid !== false;
    c.append(el("div", { class: "subcard dest", "data-dest": key },
      el("p", {}, el("b", {}, `${d.destination?.kind ?? ""}: `), mono(d.destination?.target ?? key), " · ", pill(d.state === "externally-verified" ? "approved" : d.state === "failed" ? "draft" : "in_review", tv("pubstate.", d.state)),
        el("span", { class: "muted" }, ` · ${t("pub.authorization")} ${d.authorization ?? "—"}`)),
      valid ? null : el("p", { class: "warn", id: "needs-reauth" }, t("pub.needs_authorization")),
      receiptsTable(d.receipts ?? []),
      d.state !== "externally-verified" ? btn("btn.retry", () => { void doSubmit(d.authorization); }, { id: "btn-retry", ghost: true, disabled: !valid || !d.authorization || pubBusy }) : null));
  }
  return c;
}

async function openDocs(lang: "en" | "fr"): Promise<void> {
  setError(null);
  const r = await window.obai.openDocs({ version: pubVersion, lang });
  if (isErr(r)) setError(r); else setNotice(`${t("pub.docs_opened")}: ${r.path}`);
}

// ------------------------------------------------------------------ remote panel and rules
async function copyText(text: string): Promise<void> {
  try { await navigator.clipboard.writeText(text); setNotice(t("pub.copied")); return; } catch { /* fall through */ }
  const ta = el("textarea", {}); ta.value = text; document.body.append(ta); ta.select();
  try { document.execCommand("copy"); setNotice(t("pub.copied")); } catch { setError({ error: "copy_failed", message: t("pub.copy_failed") }); }
  ta.remove();
}

function remoteCard(): HTMLElement | null {
  if (!pubRec) return null;
  const rp = pubRec.remote_prepared ?? {};
  const rows = ["github", "zenodo", "w3id"].map((k) => {
    const x = rp[k];
    return [tv("remote.", k), x ? pill("in_review", tv("pubstate.", x.state)) : "—",
      x ? (x.artefacts ?? []).map((a: any) => typeof a === "string" ? a : a.path ?? a.name ?? JSON.stringify(a)).join(", ") || "—" : "—", x?.doi ?? "—", t("pub.submit_disabled")];
  });
  const c = card("pub.remote", el("p", { class: "muted" }, t("pub.remote_note")), table(["pub.target", "pub.state", "pub.artefacts", "pub.doi", ""], rows));
  c.id = "remote-panel";
  c.append(el("h3", {}, ".htaccess"), el("pre", { class: "md", id: "rules-text", tabindex: "0", "aria-label": ".htaccess" }, pubRules ?? t("pub.no_rules")),
    btn("btn.copy", () => { void copyText(pubRules ?? ""); }, { id: "btn-copy-rules", ghost: true, disabled: !pubRules }));
  return c;
}

// ------------------------------------------------------------------ consumer verify
async function doVerify(useLast: boolean): Promise<void> {
  setError(null);
  const r = await window.obai.verifyConsumer({ useLast });
  if (isErr(r)) { setError(r); return; }
  if (r.cancelled) return;
  pubVerify = r;
  await renderScreen();
}
function verifyCard(): HTMLElement {
  const c = card("pub.verify", el("p", { class: "muted" }, t("pub.verify_note")),
    el("div", { class: "actions" }, btn("btn.verify_folder", () => { void doVerify(false); }, { id: "btn-verify", primary: true }), btn("btn.verify_last", () => { void doVerify(true); }, { id: "btn-verify-last", ghost: true })));
  c.id = "verify-panel";
  if (pubVerify) {
    const v = pubVerify;
    c.append(el("p", { id: "verify-result" }, `${t("pipeline.verify_ok")}: `, el("span", { class: v.ok ? "ok" : "bad" }, v.ok ? t("pipeline.ok") : t("pipeline.not_ok")), " · ", mono(v.folder ?? "")),
      el("p", {}, `${t("pub.languages")}: ${(v.languages ?? []).join(", ")} · ${t("pub.formats")}: ${(v.formats ?? []).join(", ")}`));
    const pr: string[] = v.problems ?? [];
    c.append(pr.length ? el("ul", { class: "findings" }, ...pr.map((p) => el("li", { class: "bad" }, p))) : el("p", { class: "muted" }, t("findings.none")));
    c.append(table(["pipeline.col.scenario", "pipeline.col.expected", "pipeline.col.status"], (v.scenarios ?? []).map((s: any) => [`${s.cq}/${s.scenario}`, String(s.expected_status), el("span", { class: s.ok ? "ok" : "bad" }, String(s.status))])));
  }
  return c;
}

// ------------------------------------------------------------------ the screen
const publishBase = screenRenderers.publish;
screenRenderers.publish = async () => {
  const main = $("screen");
  if (!proj) { main.append(needProject()!); return; }
  main.append(versionCard(), metadataCard());
  await publishBase(); // pipeline and the releases list
  main.append(publicationCard());
  const rc = remoteCard();
  if (rc) main.append(rc);
  main.append(verifyCard());
};
