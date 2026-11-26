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
      window.obai.api("GET", "/api/design/../owner/key/1"),
      window.obai.api("POST", "/api/runs", { provider: "claude" }), window.obai.api("POST", "/api/sources/file", { path: "/etc/hosts" }),
      window.obai.api("POST", "/api/sources/root", { path: "/" }), window.obai.api("POST", "/api/sources/url", { url: "https://example.org" }),
      window.obai.api("GET", "/api/providers/evil/probe"), window.obai.api("POST", "/api/providers/evil/configure", {}), window.obai.api("GET", "/api/imports/../owner/key/inventory"),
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
    // providers, plan and a recorded run through the dedicated startRun path (no network, no signature)
    const prov = await window.obai.api("GET", "/api/providers");
    out.providers_listed = isErr(prov) ? 0 : prov.providers.length;
    const plan = await window.obai.api("POST", "/api/runs/plan", { provider: "recorded" });
    out.run_plan = isErr(plan) ? { error: plan.error, message: plan.message } : { planned: plan.passages.planned, withheld: plan.passages.withheld, local: plan.provider.local };
    const started = await window.obai.startRun({ provider: "recorded" });
    if (isErr(started)) out.run_result = { error: started.error, message: started.message };
    else {
      let j: any = null;
      for (let i = 0; i < 100; i++) {
        j = await window.obai.api("GET", "/api/jobs/" + started.job);
        if (isErr(j) || j.state !== "running") break;
        await new Promise((r) => setTimeout(r, 200));
      }
      out.run_result = isErr(j) ? { error: j.error } : { state: j.state, status: j.result?.status, passages: j.result?.passages, error: j.error };
    }
    if (skipDraft) {
      // a new ORSD draft would move the accepted-ORSD basis the example design was built on, which the approvals chain needs
      out.draft_roundtrip = { skipped: "approvals chain", ok: true };
    } else {
      // Through the form, as the owner does: type into the decision's FR field, click Save draft.
      await showScreen("requirements");
      const fr = $("screen").querySelector('textarea[lang="fr"], input[lang="fr"]') as HTMLTextAreaElement | null;
      const marker = " (brouillon smoke)";
      if (fr) {
        fr.value = fr.value + marker;
        fr.dispatchEvent(new Event("input", { bubbles: true }));
      }
      (document.getElementById("btn-save-orsd") as HTMLButtonElement | null)?.click();
      let after: any = null;
      for (let i = 0; i < 50; i++) {
        await new Promise((res) => setTimeout(res, 100));
        after = await window.obai.api("GET", "/api/orsd");
        if (after?.revisions?.length > 1) break;
      }
      const last = after?.revisions?.[after.revisions.length - 1];
      const stored = after?.latest?.decision?.fr ?? "";
      out.draft_roundtrip = {
        via: "form", field_found: !!fr, listed_status: last?.status, listed_revision: last?.revision,
        fr_saved: String(stored).endsWith(marker),
        ok: !!fr && last?.status === "draft" && last?.revision === 2 && String(stored).endsWith(marker),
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
