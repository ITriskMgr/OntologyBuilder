// Start-up and smoke mode. Runs last.

async function openExample(): Promise<void> {
  setError(null);
  const r = await call("POST", "/api/example/open", {});
  if (!r) return;
  pipelineJob = null; pipelineVerify = null;
  await showScreen(currentScreen);
}

// ---- smoke: drives the same bridge and the same screens a user session would
async function smoke(skipDraft: boolean): Promise<void> {
  const out: Record<string, any> = {};
  try {
    const h = await window.obai.api("GET", "/api/health");
    out.engine_version = h.version;
    const ex = await window.obai.api("POST", "/api/example/open", {});
    out.example_opened = !isErr(ex) && ex.project !== undefined;
    const rv = await window.obai.api("GET", "/api/review/terms/core");
    out.review_items = isErr(rv) ? -1 : rv.items.length;
    out.renderer_has_node = typeof (window as any).require !== "undefined" || typeof (window as any).process !== "undefined";
    const refusals = await Promise.all([
      window.obai.api("POST", "/api/owner/design/approve", {}), window.obai.api("POST", "/api/owner/enroll", {}),
      window.obai.api("POST", "/api/owner/decide", {}), window.obai.api("POST", "/api/owner/statement", {}),
      window.obai.api("GET", "/api/owner/statement"), window.obai.api("POST", "/api/cqs/../owner/decide", {}),
      window.obai.api("GET", "/api/design/../owner/key/1"), window.obai.api("GET", "/api/imports/../owner/key/inventory"),
    ]);
    out.disallowed_path_refused = refusals.every((x) => isErr(x) && x.error === "path_not_allowed");
    // every screen once
    const rendered: string[] = [];
    const renderErrors: string[] = [];
    for (const s of SCREENS) {
      try {
        await showScreen(s);
        const kids = $("screen").children.length;
        if (kids > 1 && !lastError) rendered.push(s);
        else renderErrors.push(`${s}: ${lastError ? lastError.error + " " + lastError.message : "empty"}`);
      } catch (e) {
        renderErrors.push(`${s}: ${String(e)}`);
      }
    }
    out.screens_rendered = rendered;
    out.render_errors = renderErrors;
    // draft round-trip: one new ORSD draft revision via the bridge (accepting stays the owner's signed decision)
    if (skipDraft) {
      // a new ORSD draft would move the accepted-ORSD basis the example design was built on, which the approvals chain needs
      out.draft_roundtrip = { skipped: "approvals chain", ok: true };
    } else {
      const before = await window.obai.api("GET", "/api/orsd");
      const body = clone(before.latest);
      delete body.revision;
      body.decision = { ...body.decision, en: String(body.decision.en) + " (smoke draft)" };
      const saved = await window.obai.api("POST", "/api/orsd", { orsd: body, request_id: uid() });
      const after = await window.obai.api("GET", "/api/orsd");
      const last = after.revisions[after.revisions.length - 1];
      out.draft_roundtrip = {
        saved_status: saved.status, saved_revision: saved.orsd_revision, listed_status: last?.status, listed_revision: last?.revision,
        ok: saved.status === "draft" && saved.orsd_revision === 2 && last?.status === "draft" && last?.revision === 2,
      };
    }
    // UI language switch re-renders in the other language without error
    LANG = "fr"; await showScreen("requirements"); LANG = "en";
    out.fr_rendered = $("nav-requirements").textContent === STR.fr["nav.requirements"];
    const oki = await window.obai.ownerKeyInfo();
    out.owner_key_info_ok = !isErr(oki) && oki.local === null && oki.enrolled === null;
  } catch (e) {
    out.renderer_error = String(e);
  }
  await window.obai.smokeReport(out);
}

// Smoke approvals only: main calls this after the signed chain and a pipeline run, so the screens that
// show releases, quality and trace are rendered with real data.
async function smokeRerender(): Promise<{ rendered: string[]; errors: string[]; texts: Record<string, number> }> {
  const rendered: string[] = [], errors: string[] = [], texts: Record<string, number> = {};
  for (const s of SCREENS) {
    try {
      await showScreen(s);
      texts[s] = $("screen").textContent!.length;
      if ($("screen").children.length > 1 && !lastError) rendered.push(s); else errors.push(`${s}: ${lastError ? lastError.message : "empty"}`);
    } catch (e) { errors.push(`${s}: ${String(e)}`); }
  }
  return { rendered, errors, texts };
}
(window as any).smokeRerender = smokeRerender;

async function boot(): Promise<void> {
  const [info, strings] = await Promise.all([window.obai.info(), window.obai.i18n()]);
  STR = strings; shellVersion = info.shellVersion;
  $("btn-open").addEventListener("click", () => { void openExample(); });
  $("btn-refresh").addEventListener("click", () => { void showScreen(currentScreen); });
  $("lang-toggle").addEventListener("click", () => { LANG = LANG === "en" ? "fr" : "en"; void renderScreen(); });
  wireNav();
  renderChrome();
  if (info.smoke) { await smoke(info.smokeApprovals); return; }
  await showScreen("overview");
}
void boot();
