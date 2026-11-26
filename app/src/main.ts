import { app, BrowserWindow, dialog, ipcMain, session } from "electron";
import { ChildProcess, spawn } from "node:child_process";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

const REPO = path.resolve(__dirname, "..", "..");
const SMOKE = process.env.OBAI_SMOKE === "1";
// Packaged (.app): the frozen engine, the owner-key helper and the example live in Resources.
// From source: the repo's .venv and examples/.
const PACKAGED = app.isPackaged;
const RES = process.resourcesPath;
// Smoke approvals only: a stand-in signer (software key, same protocol) replaces the Secure Enclave
// helper so the shell's approval chain can run without Touch ID. It grants nothing: the engine
// accepts only signatures that verify against the key enrolled in the project.
const SMOKE_APPROVALS = SMOKE && process.env.OBAI_SMOKE_APPROVALS === "1" && !!process.env.OBAI_OWNER_KEY_HELPER;
const HELPER = SMOKE_APPROVALS ? process.env.OBAI_OWNER_KEY_HELPER!
  : PACKAGED ? path.join(RES, "obai-owner-key") : path.join(REPO, ".venv", "bin", "obai-owner-key");

let engine: ChildProcess | null = null;
let enginePort = 0;
// The session token lives only in this module's memory; it is never sent to the renderer.
// The shell holds no owner secret: approvals are signatures made by the Secure Enclave helper.
const sessionToken = randomBytes(32).toString("hex");
let win: BrowserWindow | null = null;
let workspace = "";
let smokeTimer: NodeJS.Timeout | null = null;

function readVersion(): string {
  if (PACKAGED) return app.getVersion();
  try {
    return fs.readFileSync(path.join(REPO, "VERSION"), "utf8").trim();
  } catch {
    return "unknown";
  }
}

// ---------------------------------------------------------------- engine

function startEngine(): Promise<void> {
  return new Promise((resolve, reject) => {
    const serveArgs = ["serve", "--workspace", workspace, "--session-from-stdin"];
    const [cmd, args, cwd] = PACKAGED
      ? [path.join(RES, "obai-engine", "obai-engine"), serveArgs, RES]
      : [path.join(REPO, ".venv", "bin", "python"), ["-m", "obai.cli", ...serveArgs], path.join(REPO, "engine")];
    const env = { ...process.env };
    // smoke: provider settings never touch the real ~/Library settings
    if (SMOKE) env.OBAI_SETTINGS_FILE = path.join(workspace, "settings.json");
    if (PACKAGED) {
      env.OBAI_EXAMPLES_DIR = path.join(RES, "examples", "dependency-demo");
      env.OBAI_OWNER_KEY_HELPER = HELPER; // chooses the signer only; signatures are still verified
    }
    const child = spawn(cmd, args, { cwd, env, stdio: ["pipe", "pipe", "pipe"] });
    engine = child;
    // The credentials go over stdin only (not argv, not env).
    child.stdin!.write(JSON.stringify({ session_token: sessionToken }) + "\n");
    const timeout = setTimeout(() => reject(new Error("engine did not become ready in 30 s")), 30000);
    let buf = "";
    child.stdout!.on("data", (chunk: Buffer) => {
      buf += chunk.toString("utf8");
      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl);
        buf = buf.slice(nl + 1);
        if (line.startsWith("OBAI_READY ")) {
          const info = JSON.parse(line.slice("OBAI_READY ".length));
          enginePort = info.port;
          clearTimeout(timeout);
          resolve();
        }
      }
    });
    child.stderr!.on("data", (c: Buffer) => process.stderr.write("[engine] " + c.toString("utf8")));
    child.on("exit", (code) => {
      engine = null;
      clearTimeout(timeout);
      reject(new Error(`engine exited with code ${code}`));
    });
    child.on("error", (e) => {
      clearTimeout(timeout);
      reject(e);
    });
  });
}

function stopEngine(): void {
  if (engine && !engine.killed) {
    try {
      engine.kill("SIGTERM");
    } catch {
      /* already gone */
    }
  }
}

async function engineCall(method: string, p: string, body?: unknown): Promise<any> {
  try {
    const res = await fetch(`http://127.0.0.1:${enginePort}${p}`, {
      method,
      headers: {
        Authorization: `Bearer ${sessionToken}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    try {
      return JSON.parse(text);
    } catch {
      return { error: "bad_response", message: `engine answered ${res.status} with non-JSON` };
    }
  } catch (e) {
    return { error: "engine_unreachable", message: String((e as Error).message ?? e) };
  }
}

// ---------------------------------------------------------------- allowlist

const GET_EXACT = new Set([
  "/api/health", "/api/status", "/api/proposals", "/api/design", "/api/review/terms/core", "/api/owner/key",
  "/api/orsd", "/api/cqs", "/api/trace", "/api/quality", "/api/releases", "/api/imports",
  "/api/sources", "/api/providers", "/api/runs", "/api/prompts", "/api/reports/compare",
]);
const POST_EXACT = new Set(["/api/example/open", "/api/jobs/pipeline", "/api/orsd", "/api/cqs", "/api/design", "/api/design/fork",
  "/api/runs/plan", "/api/providers/default"]);
const PROVIDER_IDS = "(?:claude|openai|google|omlx|ollama|lmstudio)";
const ID = "[A-Za-z0-9][A-Za-z0-9_-]{0,39}";
const GET_PATTERNS = [
  /^\/api\/jobs\/JOB-[0-9a-f]{1,32}$/,
  /^\/api\/orsd\/[0-9]{1,6}$/,
  new RegExp(`^/api/cqs/CQ-[A-Za-z0-9_-]{1,36}/[0-9]{1,6}$`),
  new RegExp(`^/api/design/${ID}/[0-9]{1,6}$`),
  new RegExp(`^/api/design/${ID}/diff\\?a=[0-9]{1,6}&b=[0-9]{1,6}$`),
  /^\/api\/imports\/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\/inventory$/,
  new RegExp(`^/api/providers/${PROVIDER_IDS}/probe$`),
];
const POST_PATTERNS = [
  new RegExp(`^/api/providers/${PROVIDER_IDS}/configure$`),
  /^\/api\/runs\/RUN-[0-9]{1,6}\/cancel$/,
];
// Everything under /api/owner/ except the read-only key view stays refused: owner decisions go only
// through the dedicated IPC handlers below, which sign with the owner's key.

function allowed(method: string, p: string): boolean {
  if (method === "GET") return GET_EXACT.has(p) || GET_PATTERNS.some((re) => re.test(p));
  if (method === "POST") return POST_EXACT.has(p) || POST_PATTERNS.some((re) => re.test(p));
  return false;
}

// ---------------------------------------------------------------- owner key (Secure Enclave helper)

function keyFile(): string {
  if (SMOKE) return smokeKeyFile;
  return process.env.OBAI_OWNER_KEY_FILE || path.join(os.homedir(), "Library", "Application Support", "OntologyBuilder", "owner-key.json");
}
let smokeKeyFile = "";

function helperPresent(): boolean {
  try {
    fs.accessSync(HELPER, fs.constants.X_OK);
    return fs.statSync(HELPER).isFile();
  } catch {
    return false;
  }
}

type HelperResult = { ok: true; json: any } | { ok: false; error: { error: string; message: string } };

function runHelper(args: string[], stdin?: string): Promise<HelperResult> {
  return new Promise((resolve) => {
    if (!helperPresent()) {
      return resolve({ ok: false, error: { error: "owner_key_helper_missing", message: "run scripts/setup.sh" } });
    }
    const child = spawn(HELPER, args, { stdio: ["pipe", "pipe", "pipe"] });
    let out = "";
    let err = "";
    child.stdout.on("data", (c: Buffer) => (out += c.toString("utf8")));
    child.stderr.on("data", (c: Buffer) => (err += c.toString("utf8")));
    child.on("error", (e) => resolve({ ok: false, error: { error: "owner_key_helper_failed", message: String(e.message) } }));
    child.on("close", (code) => {
      if (code === 0) {
        try {
          return resolve({ ok: true, json: JSON.parse(out) });
        } catch {
          return resolve({ ok: false, error: { error: "owner_key_helper_failed", message: "helper printed non-JSON" } });
        }
      }
      let e: any = {};
      try {
        e = JSON.parse(err);
      } catch {
        e = { error: "owner_key_helper_failed", message: err.trim() };
      }
      if (code === 4 || e.error === "presence_denied") {
        return resolve({ ok: false, error: { error: "owner_cancelled", message: "the owner cancelled the confirmation; nothing was approved" } });
      }
      resolve({ ok: false, error: { error: String(e.error ?? "owner_key_helper_failed"), message: String(e.message ?? "") } });
    });
    child.stdin.on("error", () => undefined);
    child.stdin.end(stdin !== undefined ? Buffer.from(stdin, "utf8") : undefined);
  });
}

// Same as engine ownerkey.fingerprint: sha256 of the decoded public key, first 24 hex chars, groups of 4.
function fingerprint(publicKeyB64: string): string {
  const h = createHash("sha256").update(Buffer.from(publicKeyB64, "base64")).digest("hex").slice(0, 24);
  return h.match(/.{4}/g)!.join(":");
}

const isErr = (r: any): boolean => r && typeof r === "object" && !Array.isArray(r) && typeof r.error === "string";

async function ownerKeyInfo(): Promise<any> {
  const file = keyFile();
  const present = helperPresent();
  let local: { public_key: string; fingerprint: string } | null = null;
  if (present && fs.existsSync(file)) {
    const r = await runHelper(["public", "--key", file]);
    if (!r.ok) return { ...r.error, helper_present: present, key_file: file };
    local = { public_key: r.json.public_key, fingerprint: fingerprint(r.json.public_key) };
  }
  const health = await engineCall("GET", "/api/health");
  if (isErr(health)) return health;
  let enrolled: any = null;
  let problems: any[] = [];
  if (health.project) {
    const k = await engineCall("GET", "/api/owner/key");
    if (isErr(k)) return k;
    enrolled = k.enrolled ?? null;
    problems = k.event_problems ?? [];
  }
  return {
    helper_present: present,
    key_file: file,
    project_open: !!health.project,
    local: local ? { fingerprint: local.fingerprint } : null,
    enrolled: enrolled ? { fingerprint: enrolled.fingerprint, origin: enrolled.origin } : null,
    event_problems: problems,
    match: !!(local && enrolled && local.fingerprint === enrolled.fingerprint),
  };
}

async function createOwnerKey(): Promise<any> {
  const r = await runHelper(["create", "--key", keyFile()]);
  if (!r.ok) return r.error;
  return ownerKeyInfo();
}

async function localPublicKey(): Promise<{ key: string; origin: string } | { error: any }> {
  if (!fs.existsSync(keyFile())) return { error: { error: "no_local_key", message: "create the owner key first" } };
  const r = await runHelper(["public", "--key", keyFile()]);
  return r.ok ? { key: r.json.public_key, origin: String(r.json.origin ?? "undeclared") } : { error: r.error };
}

// statement (with chain head `prev`) -> helper signs (Touch ID / password prompt is the helper's own)
// -> POST /api/owner/decide, where the engine rebuilds the statement and verifies the signature.
async function ownerDecision(kind: string, params: Record<string, unknown>, reason: (sha: string) => string): Promise<any> {
  const st = await engineCall("POST", "/api/owner/statement", { kind, ...params });
  if (isErr(st)) return st;
  const sg = await runHelper(["sign", "--key", keyFile(), "--reason", reason(st.sha256)], st.statement);
  if (!sg.ok) return sg.error;
  return engineCall("POST", "/api/owner/decide", {
    kind,
    ...params,
    signature: sg.json.signature,
    prev: st.prev,
    request_id: "ui-" + randomUUID(),
  });
}

const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;

async function approveDesign(a: ObaiApproveDesignArgs): Promise<any> {
  if (!a || !isStr(a.design) || !Number.isInteger(a.revision) || !isStr(a.digest)) {
    return { error: "invalid_request", message: "design, revision and digest are required" };
  }
  return ownerDecision("design", { design: a.design, revision: a.revision, digest: a.digest }, () =>
    `OntologyBuilder: approve design ${a.design}@${a.revision} (${a.digest.slice(0, 8)})`);
}

async function approveGroup(a: ObaiApproveGroupArgs): Promise<any> {
  if (!a || !isStr(a.group) || !Array.isArray(a.members) || a.members.length === 0 || !isStr(a.design_digest)) {
    return { error: "invalid_request", message: "group, members and design_digest are required" };
  }
  // members: exactly what the screen displayed; the engine rebuilds the statement and rejects a stale view
  return ownerDecision("group", { group: a.group, members: a.members, design_digest: a.design_digest }, (sha) =>
    `OntologyBuilder: approve ${a.members.length} terms in ${a.group} (${sha.slice(0, 8)})`);
}

async function acceptOrsd(a: { revision: number; digest: string }): Promise<any> {
  if (!a || !Number.isInteger(a.revision) || !isStr(a.digest)) {
    return { error: "invalid_request", message: "revision and digest are required" };
  }
  return ownerDecision("orsd", { revision: a.revision, digest: a.digest }, () =>
    `OntologyBuilder: accept ORSD revision ${a.revision} (${a.digest.slice(0, 8)})`);
}

async function acceptCq(a: { cq: string; revision: number; digest: string }): Promise<any> {
  if (!a || !isStr(a.cq) || !Number.isInteger(a.revision) || !isStr(a.digest)) {
    return { error: "invalid_request", message: "cq, revision and digest are required" };
  }
  return ownerDecision("cq", { cq: a.cq, revision: a.revision, digest: a.digest }, () =>
    `OntologyBuilder: accept ${a.cq} revision ${a.revision} (${a.digest.slice(0, 8)})`);
}

// ---------------------------------------------------------------- sources (paths come from native dialogs only)

const RIGHTS = new Set(["reusable", "quote-limited", "identifiers-only", "private", "unknown"]);
// The file behind a possible-move result stays in main; the renderer only names the source ID to confirm.
let pendingMove: { source: string; path: string; rights: string; confidential: boolean; authority: string } | null = null;

async function registerSource(a: ObaiRegisterArgs): Promise<any> {
  if (!a || !RIGHTS.has(a.rights) || typeof a.confidential !== "boolean" || !/^[a-z-]{1,24}$/.test(String(a.authority))) {
    return { error: "invalid_request", message: "rights, confidential and authority are required" };
  }
  const common = { rights: a.rights, confidential: a.confidential, authority: a.authority, request_id: "ui-" + randomUUID() };
  pendingMove = null;
  if (a.kind === "url") {
    let u: URL;
    try { u = new URL(String(a.url)); } catch { return { error: "invalid_request", message: "not a valid URL" }; }
    if (u.protocol !== "http:" && u.protocol !== "https:") return { error: "invalid_request", message: "only http and https URLs" };
    return engineCall("POST", "/api/sources/url", { url: u.toString(), lead: a.lead === true, ...common });
  }
  if (a.kind !== "file" && a.kind !== "folder") return { error: "invalid_request", message: "kind must be file, folder or url" };
  const pick = await dialog.showOpenDialog(win!, { properties: [a.kind === "file" ? "openFile" : "openDirectory"] });
  if (pick.canceled || pick.filePaths.length === 0) return { cancelled: true };
  const chosen = pick.filePaths[0];
  const r = await engineCall("POST", a.kind === "file" ? "/api/sources/file" : "/api/sources/root", { path: chosen, ...common });
  if (a.kind === "file" && r && r.status === "possible-move") {
    pendingMove = { source: r.source, path: chosen, rights: a.rights, confidential: a.confidential, authority: a.authority };
  }
  return r;
}

async function confirmSourceMove(a: { source: string }): Promise<any> {
  if (!pendingMove || !a || a.source !== pendingMove.source) {
    return { error: "invalid_request", message: "no pending move for this source; add the file again" };
  }
  const m = pendingMove;
  pendingMove = null;
  return engineCall("POST", "/api/sources/file", {
    path: m.path, rights: m.rights, confidential: m.confidential, authority: m.authority,
    confirm_move: m.source, request_id: "ui-" + randomUUID(),
  });
}

// ---------------------------------------------------------------- runs

const RUN_PROVIDERS = new Set(["recorded", "claude", "openai", "google", "omlx", "ollama", "lmstudio"]);

// Every run start goes through here. Main re-plans; a plan with a price (paid cloud run) needs the owner's
// signed authorization of exactly this plan and budget, made in this same call. The renderer cannot start
// a run any other way (POST /api/runs is not forwarded by the generic bridge).
async function startRun(a: ObaiStartRunArgs): Promise<any> {
  if (!a || !RUN_PROVIDERS.has(a.provider)) return { error: "invalid_request", message: "unknown provider" };
  if (a.resume !== undefined && !/^RUN-[0-9]{1,6}$/.test(String(a.resume))) return { error: "invalid_request", message: "bad run id" };
  const body: Record<string, unknown> = { provider: a.provider };
  if (a.model !== undefined && a.provider !== "recorded") body.model = String(a.model);
  if (a.budget_usd !== undefined) {
    if (!(typeof a.budget_usd === "number" && a.budget_usd > 0 && a.budget_usd < 1e6)) return { error: "invalid_request", message: "bad budget" };
    body.budget_usd = a.budget_usd;
  }
  if (a.price !== undefined) {
    if (!(a.price.input >= 0 && a.price.output >= 0)) return { error: "invalid_request", message: "bad price" };
    body.price = { input: a.price.input, output: a.price.output };
  }
  const plan = await engineCall("POST", "/api/runs/plan", body);
  if (isErr(plan)) return plan;
  const start: Record<string, unknown> = { ...body, request_id: "ui-" + randomUUID() };
  if (a.resume) start.resume = a.resume;
  if (plan.price !== null && plan.price !== undefined) {
    const cap = plan.budget_usd;
    const d = await ownerDecision("run", {
      plan_digest: plan.plan_digest, provider: plan.provider.provider, model: plan.provider.model, budget_usd: cap,
    }, () => `OntologyBuilder: authorize ${plan.provider.model} run up to US$${cap} (${String(plan.plan_digest).slice(0, 8)})`);
    if (isErr(d)) return d;
    if (!d || typeof d.event !== "string") return { error: "owner_authorization_missing", message: "the engine did not return an authorization event" };
    start.authorization = d.event;
  }
  const r = await engineCall("POST", "/api/runs", start);
  if (isErr(r)) return r;
  return { job: r.job, plan };
}

async function enrollOwnerKey(): Promise<any> {
  const pk = await localPublicKey();
  if ("error" in pk) return pk.error;
  const r = await ownerDecision("enroll", { public_key: pk.key, origin: `${pk.origin} (reported by helper)` }, (sha) =>
    `OntologyBuilder: enrol this Mac's owner key (${sha.slice(0, 8)})`);
  if (isErr(r)) return r;
  return ownerKeyInfo();
}

// ---------------------------------------------------------------- IPC

function registerIpc(): void {
  ipcMain.handle("obai:api", async (_e, method: unknown, p: unknown, body: unknown) => {
    if (typeof method !== "string" || typeof p !== "string" || !allowed(method.toUpperCase(), p)) {
      return { error: "path_not_allowed", message: `the shell does not forward ${String(method)} ${String(p)}` };
    }
    return engineCall(method.toUpperCase(), p, method.toUpperCase() === "POST" ? (body ?? {}) : undefined);
  });
  ipcMain.handle("obai:approve-design", (_e, a) => approveDesign(a));
  ipcMain.handle("obai:approve-group", (_e, a) => approveGroup(a));
  ipcMain.handle("obai:accept-orsd", (_e, a) => acceptOrsd(a));
  ipcMain.handle("obai:accept-cq", (_e, a) => acceptCq(a));
  ipcMain.handle("obai:register-source", (_e, a) => registerSource(a));
  ipcMain.handle("obai:confirm-source-move", (_e, a) => confirmSourceMove(a));
  ipcMain.handle("obai:start-run", (_e, a) => startRun(a));
  ipcMain.handle("obai:owner-key-info", () => ownerKeyInfo());
  ipcMain.handle("obai:create-owner-key", () => createOwnerKey());
  ipcMain.handle("obai:enroll-owner-key", () => enrollOwnerKey());
  ipcMain.handle("obai:info", () => ({
    shellVersion: readVersion(),
    smoke: SMOKE,
    smokeApprovals: SMOKE_APPROVALS,
  }));
  ipcMain.handle("obai:i18n", () => ({
    en: JSON.parse(fs.readFileSync(path.join(__dirname, "i18n", "en.json"), "utf8")),
    fr: JSON.parse(fs.readFileSync(path.join(__dirname, "i18n", "fr.json"), "utf8")),
  }));
  ipcMain.handle("obai:smoke-report", async (_e, r: any) => {
    if (!SMOKE) return;
    await finishSmoke(r && typeof r === "object" ? r : {});
  });
}

// ---------------------------------------------------------------- window

function createWindow(): BrowserWindow {
  const w = new BrowserWindow({
    width: 1100,
    height: 860,
    show: !SMOKE,
    title: "OntologyBuilder AI",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
    },
  });
  const indexUrl = "file://" + path.join(__dirname, "renderer", "index.html");
  w.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  w.webContents.on("will-navigate", (e, url) => {
    if (url !== indexUrl && !url.startsWith(indexUrl + "#")) e.preventDefault();
  });
  w.webContents.on("will-redirect", (e) => e.preventDefault());
  w.webContents.on("will-attach-webview", (e) => e.preventDefault());
  void w.loadFile(path.join(__dirname, "renderer", "index.html"));
  return w;
}

// ---------------------------------------------------------------- smoke

let smokeDone = false;
let uiLoaded = false;

// Drives the shell's own approval functions (the same ones the buttons call) end to end.
async function smokeApprovalChain(): Promise<Record<string, any>> {
  const out: Record<string, any> = { ran: true };
  const step = (k: string, v: any) => { out[k] = isErr(v) ? v : true; return !isErr(v); };
  if (!step("key_created", await createOwnerKey())) return out;
  if (!step("enrolled", await enrollOwnerKey())) return out;
  const orsd = await engineCall("GET", "/api/orsd");
  const o = orsd.revisions[orsd.revisions.length - 1];
  if (!step("orsd_accepted", await acceptOrsd({ revision: o.revision, digest: o.digest }))) return out;
  for (const cq of await engineCall("GET", "/api/cqs")) {
    const r = cq.revisions[cq.revisions.length - 1];
    if (!step(`${cq.cq}_accepted`, await acceptCq({ cq: cq.cq, revision: r.revision, digest: r.digest }))) return out;
  }
  const designs = await engineCall("GET", "/api/design");
  const d = designs[designs.length - 1];
  if (!step("design_approved", await approveDesign({ design: d.design, revision: d.revision, digest: d.digest }))) return out;
  const v = await engineCall("GET", "/api/review/terms/core");
  if (!step("group_approved", await approveGroup({ group: "terms/core", members: v.members, design_digest: v.design.digest }))) return out;
  const job = await engineCall("POST", "/api/jobs/pipeline");
  let j: any = null;
  for (let i = 0; i < 600; i++) { // up to 60 s: the pipeline runs the full gate (two ROBOT passes)
    j = await engineCall("GET", `/api/jobs/${job.job}`);
    if (j.state !== "running") break;
    await new Promise((res) => setTimeout(res, 100));
  }
  const verify = j?.steps?.[3]?.result;
  out.pipeline_state = j?.state;
  out.signatures = verify?.signatures ?? null;
  if (win) {
    out.after_chain_screens = await win.webContents.executeJavaScript("window.smokeRerender()");
  }
  out.ok = j?.state === "done" && verify?.ok === true && verify?.signatures?.valid === 4 && verify?.signatures?.checked === 4 &&
    out.after_chain_screens?.rendered?.length === 9 && out.after_chain_screens?.errors?.length === 0;
  return out;
}

async function finishSmoke(r: Record<string, any>): Promise<void> {
  if (smokeDone) return;
  smokeDone = true;
  const approvals = SMOKE_APPROVALS ? await smokeApprovalChain() : { ran: false };
  const prefs = win ? (win.webContents as any).getLastWebPreferences?.() ?? {} : {};
  const result = {
    engine_version: r.engine_version ?? null,
    ui_loaded: uiLoaded,
    helper_present: helperPresent(),
    owner_key_info_ok: r.owner_key_info_ok === true,
    example_opened: r.example_opened === true,
    review_items: r.review_items ?? 0,
    context_isolation: prefs.contextIsolation === true,
    sandbox: prefs.sandbox === true,
    renderer_has_node: r.renderer_has_node ?? null,
    disallowed_path_refused: r.disallowed_path_refused === true,
    screens_rendered: r.screens_rendered ?? [],
    render_errors: r.render_errors ?? ["renderer did not report"],
    draft_roundtrip: r.draft_roundtrip ?? null,
    fr_rendered: r.fr_rendered === true,
    providers_listed: r.providers_listed ?? 0,
    run_plan: r.run_plan ?? null,
    run_result: r.run_result ?? null,
    workspace,
    renderer_error: r.renderer_error ?? null,
    approvals,
  };
  const ok =
    typeof result.engine_version === "string" &&
    result.ui_loaded &&
    result.helper_present &&
    result.owner_key_info_ok &&
    result.example_opened &&
    result.review_items === 4 &&
    result.context_isolation &&
    result.sandbox &&
    result.renderer_has_node === false &&
    result.disallowed_path_refused &&
    result.screens_rendered.length === 9 &&
    result.render_errors.length === 0 &&
    result.draft_roundtrip?.ok === true &&
    result.fr_rendered &&
    result.providers_listed >= 6 &&
    result.run_plan?.planned > 0 &&
    result.run_result?.status === "merged" &&
    (!SMOKE_APPROVALS || approvals.ok === true);
  const out = process.env.OBAI_SMOKE_OUT || path.join(__dirname, "..", "out", "smoke.json");
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, JSON.stringify({ ...result, ok }, null, 2) + "\n");
  console.log(JSON.stringify({ ...result, ok }, null, 2));
  quit(ok ? 0 : 1);
}

function quit(code: number): void {
  if (smokeTimer) clearTimeout(smokeTimer);
  stopEngine();
  if (SMOKE && workspace) {
    try {
      fs.rmSync(workspace, { recursive: true, force: true }); // temp smoke workspace only
    } catch {
      /* best effort */
    }
  }
  app.exit(code);
}

// ---------------------------------------------------------------- lifecycle

app.whenReady().then(async () => {
  // Deny every permission request and block any non-file network from the renderer.
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  session.defaultSession.webRequest.onBeforeRequest((details, cb) => {
    cb({ cancel: !(details.url.startsWith("file://") || details.url.startsWith("devtools://")) });
  });

  if (SMOKE) {
    workspace = fs.mkdtempSync(path.join(os.tmpdir(), "obai-smoke-"));
    // Never the real Application Support folder; the file deliberately does not exist.
    smokeKeyFile = path.join(workspace, SMOKE_APPROVALS ? "keys" : "no-such-dir", "owner-key.json");
    smokeTimer = setTimeout(() => {
      console.error("smoke timed out after 60 s");
      quit(2);
    }, 60000);
  } else {
    workspace = process.env.OBAI_WORKSPACE ||
      (PACKAGED ? path.join(app.getPath("userData"), "workspace") : path.join(REPO, "workspace", "app"));
  }

  registerIpc();
  try {
    await startEngine();
  } catch (e) {
    console.error("engine failed to start:", (e as Error).message);
    quit(1);
    return;
  }
  win = createWindow();
  win.webContents.on("did-finish-load", () => {
    uiLoaded = true;
  });
  win.webContents.on("did-fail-load", (_e, code, desc) => {
    console.error("renderer failed to load:", code, desc);
    if (SMOKE) quit(1);
  });
});

app.on("window-all-closed", () => app.quit());
app.on("will-quit", () => stopEngine());
process.on("exit", () => stopEngine());
