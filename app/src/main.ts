import { app, BrowserWindow, dialog, ipcMain, Menu, session, shell } from "electron";
import { ChildProcess, execFile, spawn } from "node:child_process";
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
      if (engine === child) engine = null;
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
      if (SMOKE) process.stderr.write(`[smoke] ${method} ${p} -> ${res.status}\n`);
      return { error: "bad_response", message: `engine answered ${res.status} with non-JSON` };
    }
  } catch (e) {
    return { error: "engine_unreachable", message: String((e as Error).message ?? e) };
  }
}

// ---------------------------------------------------------------- allowlist

// For texts only: app.name comes from package.json and decides the folder of the settings (userData). Never change it.
const APP_NAME = "OntologyBuilder AI";

const GET_EXACT = new Set([
  "/api/health", "/api/status", "/api/proposals", "/api/design", "/api/review/terms/core", "/api/owner/key",
  "/api/orsd", "/api/cqs", "/api/trace", "/api/quality", "/api/releases", "/api/imports", "/api/imports/terms",
  "/api/sources", "/api/providers", "/api/runs", "/api/prompts", "/api/reports/compare",
  "/api/diff/pending", "/api/workbooks/imports", "/api/reconcile", "/api/publication/metadata", "/api/safeguards",
]);
const POST_EXACT = new Set(["/api/jobs/pipeline", "/api/orsd", "/api/cqs", "/api/design", "/api/design/fork",
  "/api/runs/plan", "/api/providers/default", "/api/terms", "/api/proposals/merge", "/api/reconcile", "/api/publication/metadata",
  "/api/version"]);
const PROVIDER_IDS = "(?:claude|openai|google|omlx|ollama|lmstudio)";
const ID = "[A-Za-z0-9][A-Za-z0-9_-]{0,39}";
const PID = "P-[0-9]{1,8}";
const VER = "[0-9]{1,4}\\.[0-9]{1,4}\\.[0-9]{1,4}(?:-[0-9A-Za-z.]{1,20})?";
const GET_PATTERNS = [
  /^\/api\/jobs\/JOB-[0-9a-f]{1,32}$/,
  /^\/api\/orsd\/[0-9]{1,6}$/,
  new RegExp(`^/api/cqs/CQ-[A-Za-z0-9_-]{1,36}/[0-9]{1,6}$`),
  new RegExp(`^/api/design/${ID}/[0-9]{1,6}$`),
  new RegExp(`^/api/design/${ID}/diff\\?a=[0-9]{1,6}&b=[0-9]{1,6}$`),
  /^\/api\/imports\/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\/inventory$/,
  new RegExp(`^/api/providers/${PROVIDER_IDS}/probe$`),
  new RegExp("^/api/sources/SRC-[0-9]{1,8}/passages\\?offset=[0-9]{1,7}&limit=[0-9]{1,2}&q=[A-Za-z0-9%_.!~*'()-]{0,900}$"),
  new RegExp(`^/api/proposals/${PID}$`),
  new RegExp(`^/api/proposals/${PID}/notes$`),
  new RegExp(`^/api/proposals/${PID}/diff(\\?a=[0-9]{1,6}&b=[0-9]{1,6})?$`),
  /^\/api\/workbooks\/imports\/IMP-[0-9]{1,8}$/,
  new RegExp(`^/api/publications/${VER}$`),
  new RegExp(`^/api/publications/${VER}/rules$`),
];
const POST_PATTERNS = [
  new RegExp(`^/api/providers/${PROVIDER_IDS}/configure$`),
  /^\/api\/runs\/RUN-[0-9]{1,6}\/cancel$/,
  new RegExp(`^/api/proposals/${PID}/(?:revise|notes|split|evidence|links)$`),
  /^\/api\/sources\/SRC-[0-9]{1,8}\/authority$/,
  new RegExp(`^/api/publications/${VER}/(?:prepare|submit)$`),
];
// Query strings are validated key by key (names and value shapes), so a path cannot smuggle other parameters.
const QUERY_RULES: Record<string, Record<string, RegExp>> = {
  "/api/inbox": {
    status: /^(?:proposed|approved|changed-after-approval|rejected|superseded|deprecated)$/,
    group: /^[A-Za-z0-9][A-Za-z0-9_/-]{0,59}$/, kind: /^(?:class|object_property)$/,
    q: /^[^\u0000-\u001f]{1,100}$/, changes_requested: /^(?:true|false)$/,
    sort: /^(?:id|name|status|group)$/, offset: /^[0-9]{1,7}$/, limit: /^[0-9]{1,3}$/,
  },
  "/api/graph": { scope: /^(?:approved|preview)$/, group: /^[A-Za-z0-9][A-Za-z0-9_/-]{0,59}$/ },
  "/api/tree": { scope: /^(?:approved|preview)$/ },
  "/api/diff/release": { release: /^[0-9A-Za-z][0-9A-Za-z._-]{0,39}$/ },
};
// Everything under /api/owner/ except the read-only key view stays refused: owner decisions go only
// through the dedicated IPC handlers below, which sign with the owner's key. Workbook export/import, backup and
// restore take their file paths from native dialogs in main, so they are not forwarded either. The same goes for
// everything that changes the open project (create, open, example): it also has to reset the window.

function allowed(method: string, p: string): boolean {
  // smoke harness only: lets the renderer smoke create throw-away proposals to split, merge and edit
  if (SMOKE && method === "POST" && p === "/api/proposals") return true;
  const q = p.indexOf("?");
  const pathOnly = q < 0 ? p : p.slice(0, q);
  const rules = QUERY_RULES[pathOnly];
  if (method === "GET" && rules) {
    if (q < 0) return true;
    for (const part of p.slice(q + 1).split("&")) {
      const eq = part.indexOf("=");
      if (eq <= 0) return false;
      const key = part.slice(0, eq);
      let val: string;
      try { val = decodeURIComponent(part.slice(eq + 1).replace(/\+/g, " ")); } catch { return false; }
      if (!rules[key] || !rules[key].test(val)) return false;
    }
    return true;
  }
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

let signaturesAsked = 0; // read only by the smoke check
function runHelper(args: string[], stdin?: string): Promise<HelperResult> {
  if (args[0] === "sign") signaturesAsked += 1;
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

// One signature over the source rights, quality rules and migration notes exactly as the screen showed them.
async function acceptSafeguards(a: { digest: string }): Promise<any> {
  if (!a || !/^[0-9a-f]{64}$/.test(String(a.digest))) return { error: "invalid_request", message: "the digest shown is required" };
  return ownerDecision("safeguards", { digest: a.digest }, (sha) =>
    `OntologyBuilder: sign the source rights, quality rules and migration notes (${sha.slice(0, 8)})`);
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
// A request that the engine answered with a warning (BACKLOG 106, 70, 108): sent again with `anyway` only if the owner
// continues in the page's window. The path stays here: the page never gives one.
let pendingAnyway: { warning: string; route: string; body: Record<string, unknown> } | null = null;
async function warnable(route: string, body: Record<string, unknown>): Promise<any> {
  pendingAnyway = null;
  const r = await engineCall("POST", route, body);
  if (isErr(r) && r.details && typeof r.details.warning === "string") pendingAnyway = { warning: r.details.warning, route, body };
  return r;
}
async function continueAnyway(a: { warning: string }): Promise<any> {
  const p = pendingAnyway;
  pendingAnyway = null;
  if (!p || !a || a.warning !== p.warning) return { error: "invalid_request", message: "nothing is waiting for this answer; do it again" };
  return engineCall("POST", p.route, { ...p.body, anyway: true, request_id: "ui-" + randomUUID() });
}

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
    return warnable("/api/sources/url", { url: u.toString(), lead: a.lead === true, ...common });
  }
  if (a.kind !== "file" && a.kind !== "folder") return { error: "invalid_request", message: "kind must be file, folder or url" };
  const pick = await dialog.showOpenDialog(win!, { properties: [a.kind === "file" ? "openFile" : "openDirectory"] });
  if (pick.canceled || pick.filePaths.length === 0) return { cancelled: true };
  const chosen = pick.filePaths[0];
  const r = await warnable(a.kind === "file" ? "/api/sources/file" : "/api/sources/root", { path: chosen, ...common });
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

// ---------------------------------------------------------------- review decisions, workbooks, backup (increment D)

const PROP_RE = /^P-[0-9]{1,8}$/;
const TERM_RE = /^[A-Za-z0-9_]{1,60}$/;

async function rejectProposals(a: { members: { proposal: string; revision: number; hash: string }[]; reason: string }): Promise<any> {
  if (!a || !Array.isArray(a.members) || a.members.length === 0 || !isStr(a.reason) ||
      !a.members.every((m) => m && PROP_RE.test(String(m.proposal)) && Number.isInteger(m.revision) && isStr(m.hash))) {
    return { error: "invalid_request", message: "members and a reason are required" };
  }
  const members = a.members.map((m) => ({ proposal: m.proposal, revision: m.revision, hash: m.hash }));
  return ownerDecision("reject", { members, reason: a.reason }, (sha) =>
    `OntologyBuilder: reject ${members.length} proposal(s) (${sha.slice(0, 8)})`);
}

async function deprecateTerm(a: { term: string; replacement?: string | null; note: string }): Promise<any> {
  if (!a || !TERM_RE.test(String(a.term)) || !isStr(a.note) || (a.replacement != null && !TERM_RE.test(String(a.replacement)))) {
    return { error: "invalid_request", message: "term and a note are required" };
  }
  return ownerDecision("deprecate", { term: a.term, replacement: a.replacement ?? null, note: a.note }, (sha) =>
    `OntologyBuilder: deprecate ${a.term} (${sha.slice(0, 8)})`);
}

async function applyImport(a: { import: string; rows?: number[] }): Promise<any> {
  if (!a || !/^IMP-[0-9]{1,8}$/.test(String(a.import)) || (a.rows !== undefined && !(Array.isArray(a.rows) && a.rows.every((n) => Number.isInteger(n))))) {
    return { error: "invalid_request", message: "an import id is required" };
  }
  let n = a.rows ? a.rows.length : 0;
  if (!a.rows) {
    const rep = await engineCall("GET", `/api/workbooks/imports/${a.import}`);
    if (isErr(rep)) return rep;
    n = (rep.rows ?? []).filter((r: any) => r.outcome === "valid").length;
  }
  const params: Record<string, unknown> = { import: a.import };
  if (a.rows) params.rows = a.rows;
  return ownerDecision("apply", params, (sha) => `OntologyBuilder: apply workbook import ${a.import}: ${n} rows (${sha.slice(0, 8)})`);
}

// Paths come only from native dialogs in main. In smoke mode (set by the harness) the dialogs are replaced by fixed
// files inside the temporary workspace; nothing else changes the paths.
const smokeDir = (): string => {
  const d = path.join(workspace, "smoke-files");
  fs.mkdirSync(d, { recursive: true });
  return d;
};
async function pickSave(defaultName: string, ext: string): Promise<string | null> {
  if (SMOKE) return path.join(smokeDir(), defaultName);
  const r = await dialog.showSaveDialog(win!, { defaultPath: defaultName, filters: [{ name: ext.toUpperCase(), extensions: [ext] }] });
  return r.canceled || !r.filePath ? null : r.filePath;
}
async function pickOpenFile(ext: string, smokeName: string): Promise<string | null> {
  if (SMOKE) return path.join(smokeDir(), smokeName);
  const r = await dialog.showOpenDialog(win!, { properties: ["openFile"], filters: [{ name: ext.toUpperCase(), extensions: [ext] }] });
  return r.canceled || r.filePaths.length === 0 ? null : r.filePaths[0];
}
async function pickFolder(smokeName: string): Promise<string | null> {
  if (SMOKE) return path.join(smokeDir(), smokeName);
  const r = await dialog.showOpenDialog(win!, { properties: ["openDirectory", "createDirectory"] });
  return r.canceled || r.filePaths.length === 0 ? null : r.filePaths[0];
}

// Smoke only: a reviewer's filled-in workbook (one comment row), made with the engine's own openpyxl.
// Uses obai.testing fill-workbook: the frozen engine in a packaged app, the checkout's venv otherwise.
function smokeFillWorkbook(src: string, dst: string): Promise<void> {
  const [cmd, args] = PACKAGED
    ? [path.join(RES, "obai-engine", "obai-engine"), ["fixture-owner", "fill-workbook", src, dst]]
    : [path.join(REPO, ".venv", "bin", "python"), ["-m", "obai.testing", "fill-workbook", src, dst]];
  return new Promise((resolve, reject) => {
    const c = spawn(cmd, args, { stdio: "ignore" });
    c.on("error", reject);
    c.on("close", (n) => (n === 0 ? resolve() : reject(new Error("fill failed"))));
  });
}

async function exportWorkbook(a: { group?: string; audience: string }): Promise<any> {
  if (!a || (a.audience !== "internal" && a.audience !== "external") || (a.group !== undefined && a.group !== "" && !/^[A-Za-z0-9][A-Za-z0-9_/-]{0,59}$/.test(a.group))) {
    return { error: "invalid_request", message: "audience must be internal or external" };
  }
  const target = await pickSave(`review-${a.audience}.xlsx`, "xlsx");
  if (!target) return { cancelled: true };
  const body: Record<string, unknown> = { path: target, audience: a.audience, request_id: "ui-" + randomUUID() };
  if (a.group) body.group = a.group;
  const r = await engineCall("POST", "/api/workbooks/export", body);
  if (SMOKE && !isErr(r)) {
    try { await smokeFillWorkbook(target, path.join(smokeDir(), "filled.xlsx")); } catch { /* reported by the import step */ }
  }
  return r;
}

async function importWorkbook(): Promise<any> {
  const file = await pickOpenFile("xlsx", "filled.xlsx");
  if (!file) return { cancelled: true };
  return engineCall("POST", "/api/workbooks/import", { path: file, request_id: "ui-" + randomUUID() });
}

// The path comes from the native dialog: POST /api/imports is not forwarded from the page.
async function importVocabulary(a: ObaiImportArgs): Promise<any> {
  if (!a || !isStr(a.id) || !isStr(a.version) || !isStr(a.license) || typeof a.replace !== "boolean") {
    return { error: "invalid_request", message: "an ID, a version, a licence and replace are required" };
  }
  const file = await pickOpenFile("ttl", "vocabulary.ttl");
  if (!file) return { cancelled: true };
  return warnable("/api/imports", { path: file, id: a.id, version: a.version, license: a.license, replace: a.replace,
    request_id: "ui-" + randomUUID(), ...(Number.isInteger(a.expected_revision) ? { expected_revision: a.expected_revision } : {}) });
}

async function backupProject(a: { include_private: boolean }): Promise<any> {
  const target = await pickSave("ontologybuilder-backup.zip", "zip");
  if (!target) return { cancelled: true };
  return warnable("/api/backup", { path: target, include_private: !!(a && a.include_private), request_id: "ui-" + randomUUID() });
}

let lastRestored: string | null = null;
async function restoreProject(): Promise<any> {
  const zip = await pickOpenFile("zip", "ontologybuilder-backup.zip");
  if (!zip) return { cancelled: true };
  const dest = await pickFolder("restored");
  if (!dest) return { cancelled: true };
  const r = await engineCall("POST", "/api/restore", { zip, dest });
  if (!isErr(r)) lastRestored = String(r.restored ?? dest);
  return r;
}

async function openRestored(a: ObaiSwitchArgs): Promise<any> {
  if (!lastRestored) return { error: "invalid_request", message: "nothing was restored in this session" };
  return switchProject("/api/project/open", { path: lastRestored }, a);
}

// ---------------------------------------------------------------- projects: new, open, recent, example (BACKLOG 73)

// Folders come only from native dialogs and from main's own list of recent projects: the renderer sends no path.
// The engine checks the new project before it replaces the open one, and refuses while a job is running.
const RECENTS_MAX = 8;
type Recent = { path: string; name: string };
const recentId = (p: string): string => createHash("sha256").update(p).digest("hex").slice(0, 16);

function readRecents(): Recent[] {
  try {
    const v = JSON.parse(fs.readFileSync(path.join(workspace, "recent-projects.json"), "utf8"));
    return (Array.isArray(v) ? v : []).filter((r: any) => r && isStr(r.path) && path.isAbsolute(r.path) && isStr(r.name))
      .slice(0, RECENTS_MAX).map((r: any) => ({ path: r.path, name: r.name }));
  } catch {
    return []; // absent or unreadable: an empty list
  }
}

function writeWorkspaceFile(name: string, value: unknown): void {
  fs.mkdirSync(workspace, { recursive: true });
  const file = path.join(workspace, name);
  fs.writeFileSync(file + ".tmp", JSON.stringify(value, null, 2) + "\n");
  fs.renameSync(file + ".tmp", file);
}

function writeRecents(list: Recent[]): void {
  try {
    writeWorkspaceFile("recent-projects.json", list.slice(0, RECENTS_MAX));
  } catch (e) {
    console.error("recent projects not saved:", (e as Error).message); // the project is open all the same
  }
}

// The interface language (BACKLOG 81). It is kept in the app's workspace, never in a project, and the smoke check has
// its own temporary workspace. English until the user chooses.
const UI_SETTINGS = "ui-settings.json";
type Lang = "en" | "fr";

function readLang(): Lang {
  try {
    return JSON.parse(fs.readFileSync(path.join(workspace, UI_SETTINGS), "utf8")).lang === "fr" ? "fr" : "en";
  } catch {
    return "en"; // absent or unreadable
  }
}

function saveLang(lang: unknown): any {
  if (lang !== "en" && lang !== "fr") return { error: "invalid_request", message: "the language is en or fr" };
  try {
    writeWorkspaceFile(UI_SETTINGS, { lang });
    return { saved: lang };
  } catch (e) {
    console.error("language not saved:", (e as Error).message); // the interface has changed all the same
    return { error: "invalid_request", message: "the language could not be saved" };
  }
}

// What the reloaded page shows first. Kept here because the reload clears everything in the page.
let afterReload: { lang: "en" | "fr"; opened: string } | null = null;
let switching = false;

async function switchProject(route: string, body: Record<string, unknown>, a: ObaiSwitchArgs): Promise<any> {
  if (switching) return { error: "conflict", message: "another project is already being opened" };
  switching = true;
  try {
    const r = await engineCall("POST", route, body);
    if (isErr(r)) return r;
    if (!isStr(r.path) || !isStr(r.name)) return { error: "bad_response", message: "the engine did not say which project is open" };
    if (r.same === true) return { opened: r.name, same: true }; // already open: the page keeps its unsaved work
    // nothing remembered for the previous project may be used in this one
    pendingMove = null; pendingAnyway = null; lastRestored = null; lastFolderDest = null;
    writeRecents([{ path: r.path, name: r.name }, ...readRecents().filter((x) => x.path !== r.path)]);
    // Drafts, forms and results of the previous project live in the page: reload it, so none can be saved here.
    // The first part of the smoke check drives the page without a reload; its last part checks the reload.
    if (!SMOKE || smokeDone) {
      afterReload = { lang: a && a.lang === "fr" ? "fr" : "en", opened: r.name };
      win?.webContents.reload();
    }
    return { opened: r.name };
  } finally {
    switching = false;
  }
}

// A folder name from the project name: no accents, spaces or separators.
function slug(name: string): string {
  return name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "").slice(0, 60) || "project";
}

let smokeOpenDir = ""; // smoke only: the folder the Open project dialog would have returned

async function newProject(a: ObaiNewProjectArgs): Promise<any> {
  const short = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;
  if (!a || !isStr(a.name) || !short(a.name, 120) || !isStr(a.base_iri) || !short(a.base_iri, 300) ||
      !short(a.owner, 120) || !short(a.data_origin, 300)) {
    return { error: "invalid_request", message: "a project name and a base address are required" };
  }
  let dir: string | null;
  if (SMOKE) dir = path.join(smokeDir(), slug(a.name));
  else {
    // The home folder: Desktop and Documents are often synchronised, and macOS restricts Downloads.
    const text = JSON.parse(fs.readFileSync(path.join(__dirname, "i18n", a.lang === "fr" ? "fr.json" : "en.json"), "utf8"));
    const r = await dialog.showSaveDialog(win!, {
      message: text["project.choose_folder"], buttonLabel: text["project.create"], nameFieldLabel: text["project.folder_name"],
      defaultPath: path.join(os.homedir(), slug(a.name)), properties: ["createDirectory", "showOverwriteConfirmation"],
    });
    dir = r.canceled || !r.filePath ? null : r.filePath;
  }
  if (!dir) return { cancelled: true };
  // only these fields: a project made here is never a fixture
  return switchProject("/api/project/create", { path: dir, name: a.name, base_iri: a.base_iri, owner: a.owner, data_origin: a.data_origin }, a);
}

async function openProject(a: ObaiSwitchArgs): Promise<any> {
  let dir: string | null;
  if (SMOKE) dir = smokeOpenDir || null;
  else {
    const r = await dialog.showOpenDialog(win!, { defaultPath: os.homedir(), properties: ["openDirectory"] });
    dir = r.canceled || r.filePaths.length === 0 ? null : r.filePaths[0];
  }
  if (!dir) return { cancelled: true };
  return switchProject("/api/project/open", { path: dir }, a);
}

function recentProjects(): { id: string; name: string; path: string; found: boolean }[] {
  return readRecents().map((r) => ({ id: recentId(r.path), name: r.name, path: r.path, found: fs.existsSync(path.join(r.path, "project.yaml")) }));
}

async function openRecent(a: ObaiSwitchArgs & { id: string }): Promise<any> {
  const r = readRecents().find((x) => a && recentId(x.path) === a.id);
  if (!r) return { error: "not_found", message: "this project is no longer in the list" };
  return switchProject("/api/project/open", { path: r.path }, a);
}

const openExample = (a: ObaiSwitchArgs): Promise<any> => switchProject("/api/example/open", {}, a);

// ---------------------------------------------------------------- publication (increment E)

const VER_RE = /^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-[0-9A-Za-z.]{1,20})?$/;
let lastFolderDest: string | null = null;

// Authorize publishing a prepared release to a local folder or bare Git repository. The target comes from a native
// dialog (in smoke mode a fixed path in the temp workspace; a bare repository is created there, smoke only).
async function publishAuthorize(a: { version: string; kind: string; tag?: boolean }): Promise<any> {
  if (!a || !VER_RE.test(String(a.version)) || (a.kind !== "folder" && a.kind !== "git")) {
    return { error: "invalid_request", message: "version and kind (folder or git) are required" };
  }
  let target: string | null;
  if (SMOKE) {
    // the engine initialises a new or empty git destination itself (no git executable needed)
    target = path.join(smokeDir(), a.kind === "git" ? "publish-repo.git" : "publish-folder");
  } else {
    const r = await dialog.showOpenDialog(win!, { properties: ["openDirectory", "createDirectory"] });
    target = r.canceled || r.filePaths.length === 0 ? null : r.filePaths[0];
  }
  if (!target) return { cancelled: true };
  const tag = a.kind === "git" && a.tag === true;
  const d = await ownerDecision("publish", { version: a.version, destination: { kind: a.kind, target }, tag }, () =>
    `OntologyBuilder: publish ${a.version} to ${a.kind} ${target} (tag: ${tag ? "yes" : "no"})`);
  if (isErr(d)) return d;
  if (!d || typeof d.event !== "string") return { error: "owner_authorization_missing", message: "the engine did not return an authorization event" };
  if (a.kind === "folder") lastFolderDest = path.join(target, a.version);  // the site keeps <version>/ and latest/
  return { event: d.event, kind: a.kind, target, tag };
}

// Consumer verification: the engine CLI (`obai publish verify FOLDER`) in the frozen engine when packaged, the venv otherwise.
async function verifyConsumer(a: { useLast?: boolean }): Promise<any> {
  let folder: string | null = null;
  if (a && a.useLast && lastFolderDest) folder = lastFolderDest;
  else if (SMOKE) folder = path.join(smokeDir(), "publish-folder", "latest");  // the site keeps <version>/ and latest/
  else {
    const r = await dialog.showOpenDialog(win!, { properties: ["openDirectory"] });
    folder = r.canceled || r.filePaths.length === 0 ? null : r.filePaths[0];
  }
  if (!folder) return { cancelled: true };
  const cliArgs = ["--json", "publish", "verify", folder];
  const [cmd, args, cwd] = PACKAGED
    ? [path.join(RES, "obai-engine", "obai-engine"), cliArgs, RES]
    : [path.join(REPO, ".venv", "bin", "python"), ["-m", "obai.cli", ...cliArgs], path.join(REPO, "engine")];
  return new Promise((resolve) => {
    execFile(cmd, args, { cwd, maxBuffer: 16 * 1024 * 1024, timeout: 120000 }, (_err, stdout, stderr) => {
      try {
        const rep = JSON.parse(stdout);
        resolve({ folder, ...rep });
      } catch {
        let e: any = {};
        try { e = JSON.parse(stderr); } catch { /* not JSON */ }
        resolve({ error: String(e.error ?? "verify_failed"), message: String(e.message ?? (stderr || stdout || "verification did not run")).slice(0, 500) });
      }
    });
  });
}

// Open a release's generated documentation, only from inside the open project's releases folder.
async function openDocs(a: { version: string; lang: string }): Promise<any> {
  if (!a || !VER_RE.test(String(a.version)) || (a.lang !== "en" && a.lang !== "fr")) {
    return { error: "invalid_request", message: "version and language (en or fr) are required" };
  }
  const h = await engineCall("GET", "/api/health");
  if (isErr(h) || !h.project) return { error: "not_found", message: "no project is open" };
  const releases = path.join(fs.realpathSync(h.project), "releases");
  const file = path.join(releases, a.version, "docs", `index-${a.lang}.html`);
  let real: string;
  try { real = fs.realpathSync(file); } catch { return { error: "not_found", message: `no documentation for ${a.version} (${a.lang})` }; }
  if (!real.startsWith(releases + path.sep)) return { error: "policy_denied", message: "the page is outside the project's releases folder" };
  if (SMOKE) return { path: real, opened: false };
  const err = await shell.openPath(real);
  return err ? { error: "open_failed", message: err } : { path: real, opened: true };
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
  ipcMain.handle("obai:accept-safeguards", (_e, a) => acceptSafeguards(a));
  ipcMain.handle("obai:approve-group", (_e, a) => approveGroup(a));
  ipcMain.handle("obai:accept-orsd", (_e, a) => acceptOrsd(a));
  ipcMain.handle("obai:accept-cq", (_e, a) => acceptCq(a));
  ipcMain.handle("obai:register-source", (_e, a) => registerSource(a));
  ipcMain.handle("obai:import-vocabulary", (_e, a) => importVocabulary(a));
  ipcMain.handle("obai:continue-anyway", (_e, a) => continueAnyway(a));
  ipcMain.handle("obai:confirm-source-move", (_e, a) => confirmSourceMove(a));
  ipcMain.handle("obai:start-run", (_e, a) => startRun(a));
  ipcMain.handle("obai:smoke-touch", async () => { // smoke harness only: an external edit for the reconcile flow
    if (!SMOKE) return { error: "path_not_allowed", message: "smoke only" };
    const h = await engineCall("GET", "/api/health");
    if (isErr(h) || !h.project) return { error: "not_found", message: "no project" };
    const f = path.join(h.project, "requirements", "smoke-note.yaml");
    fs.mkdirSync(path.dirname(f), { recursive: true });
    fs.writeFileSync(f, "note: written outside the app by the smoke harness\n");
    return { touched: path.relative(h.project, f) };
  });
  ipcMain.handle("obai:publish-authorize", (_e, a) => publishAuthorize(a));
  ipcMain.handle("obai:verify-consumer", (_e, a) => verifyConsumer(a));
  ipcMain.handle("obai:open-docs", (_e, a) => openDocs(a));
  ipcMain.handle("obai:reject", (_e, a) => rejectProposals(a));
  ipcMain.handle("obai:deprecate", (_e, a) => deprecateTerm(a));
  ipcMain.handle("obai:apply-import", (_e, a) => applyImport(a));
  ipcMain.handle("obai:export-workbook", (_e, a) => exportWorkbook(a));
  ipcMain.handle("obai:import-workbook", () => importWorkbook());
  ipcMain.handle("obai:backup", (_e, a) => backupProject(a));
  ipcMain.handle("obai:restore", () => restoreProject());
  ipcMain.handle("obai:open-restored", (_e, a) => openRestored(a));
  ipcMain.handle("obai:project-new", (_e, a) => newProject(a));
  ipcMain.handle("obai:project-open", (_e, a) => openProject(a));
  ipcMain.handle("obai:project-recent", (_e, a) => openRecent(a));
  ipcMain.handle("obai:project-example", (_e, a) => openExample(a));
  ipcMain.handle("obai:project-recents", () => recentProjects());
  ipcMain.handle("obai:owner-key-info", () => ownerKeyInfo());
  ipcMain.handle("obai:create-owner-key", () => createOwnerKey());
  ipcMain.handle("obai:enroll-owner-key", () => enrollOwnerKey());
  ipcMain.handle("obai:info", () => {
    const reloaded = afterReload;
    afterReload = null;
    return { shellVersion: readVersion(), smoke: SMOKE && !smokeDone, smokeApprovals: SMOKE_APPROVALS, lang: readLang(), reloaded };
  });
  ipcMain.handle("obai:save-lang", (_e, lang) => saveLang(lang));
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

const SMOKE_NOTE_ADDRESS = "https://example.org/smoke-glossary"; // in the signed note, then registered (BACKLOG 106)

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
  // the owner's one signature over source rights, quality rules and migration notes, needed before a release
  const sg = await engineCall("GET", "/api/safeguards");
  if (!step("safeguards_signed", isErr(sg) ? sg : await acceptSafeguards({ digest: sg.digest }))) return out;
  // a release needs publication metadata (licence, creators); the renderer smoke saved it through the form
  const md = await engineCall("GET", "/api/publication/metadata");
  if (!isErr(md) && !md.metadata) {
    await engineCall("POST", "/api/publication/metadata", { metadata: { licence: "CC-BY-4.0", creators: [{ name: "Smoke Author" }], title: { en: "Smoke", fr: "Fumée" }, description: { en: "x", fr: "x" }, keywords: [] }, request_id: "ui-" + randomUUID() });
  }
  const pipeline = async (): Promise<any> => {
    const job = await engineCall("POST", "/api/jobs/pipeline");
    for (let i = 0; ; i++) { // up to 60 s: the pipeline runs the full gate (two ROBOT passes)
      const now = await engineCall("GET", `/api/jobs/${job.job}`);
      if (now.state !== "running" || i >= 600) return now;
      await new Promise((res) => setTimeout(res, 100));
    }
  };
  const j = await pipeline();
  const verify = j?.steps?.[3]?.result;
  out.pipeline_state = j?.state;
  out.signatures = verify?.signatures ?? null;
  if (win) {
    out.after_chain_screens = await win.webContents.executeJavaScript("window.smokeRerender()");
  }
  // publication (increment E): prepare, authorize + submit to a folder and a bare git repository, consumer verify
  if (win && j?.state === "done") out.publish = await win.webContents.executeJavaScript("window.smokePublish()");
  else out.publish = { ok: false, error: "no release" };
  // review decisions (increment D), after the release so its 4 signatures stay as counted
  const imps = await engineCall("GET", "/api/workbooks/imports");
  const imp = isErr(imps) ? null : (imps.imports ?? []).find((i: any) => (i.summary?.valid ?? 0) > 0 && !i.applied_by);
  if (imp) {
    const ap = await applyImport({ import: imp.id });
    out.workbook_apply = isErr(ap) ? ap : { import: imp.id, applied: ap.applied };
  } else out.workbook_apply = { error: "no_valid_import", message: "the renderer smoke did not leave a valid import" };
  const extra = await engineCall("POST", "/api/proposals", {
    payload: { kind: "class", name: "SmokeRejectMe", labels: { en: "Smoke reject me", fr: "Rejetez-moi" },
               definitions: { en: "A smoke-test class to be rejected.", fr: "Une classe de test à rejeter." } },
    evidence: [], group: "terms/extra", request_id: "ui-" + randomUUID() });
  if (!isErr(extra)) {
    const st = (await engineCall("GET", "/api/proposals")).find((x: any) => x.proposal === extra.proposal);
    const rj = await rejectProposals({ members: [{ proposal: st.proposal, revision: st.latest_revision, hash: st.latest_hash }], reason: "smoke test rejection" });
    const after = (await engineCall("GET", "/api/proposals")).find((x: any) => x.proposal === extra.proposal);
    out.reject = isErr(rj) ? rj : { proposal: extra.proposal, status: after?.status };
  } else out.reject = extra;
  // owner deprecation of an approved term (with a replacement), then check the inbox shows it deprecated
  const appr = await engineCall("GET", "/api/inbox?status=approved&limit=50");
  const terms = isErr(appr) ? [] : (appr.items ?? []).filter((i: any) => i.term_id);
  if (terms.length >= 2) {
    const dp = await deprecateTerm({ term: terms[0].term_id, replacement: terms[1].term_id, note: `smoke deprecation, see ${SMOKE_NOTE_ADDRESS}` });
    const dep = await engineCall("GET", "/api/inbox?status=deprecated&limit=50");
    const listed = !isErr(dep) && (dep.items ?? []).some((i: any) => i.term_id === terms[0].term_id);
    out.deprecate = isErr(dp) ? dp : { term: terms[0].term_id, replacement: terms[1].term_id, listed_deprecated: listed };
    const next = await pipeline(); // a second release, with the deprecated term (BACKLOG 99)
    const gate = next?.steps?.[1]?.result?.gate?.checks ?? [];
    const v2 = next?.steps?.[3]?.result;
    out.release_after_deprecation = { state: next?.state, error: next?.error?.message, release: v2?.release, signatures: v2?.signatures,
      governance: gate.find((c: any) => c.id === "QA-SHACL-01")?.status,
      ok: next?.state === "done" && v2?.ok === true && v2?.release === "0.1.1" && v2?.signatures?.valid === 5 && v2?.signatures?.checked === 5
        && gate.find((c: any) => c.id === "QA-SHACL-01")?.status === "pass" };
  } else out.deprecate = { error: "no_terms", message: "fewer than two approved terms" };
  out.ok = j?.state === "done" && verify?.ok === true && verify?.signatures?.valid === 4 && verify?.signatures?.checked === 4 &&
    out.publish?.ok === true && out.workbook_apply?.applied >= 1 && out.deprecate?.listed_deprecated === true && out.release_after_deprecation?.ok === true && out.reject?.status === "rejected" &&
    out.after_chain_screens?.rendered?.length === 9 && out.after_chain_screens?.errors?.length === 0;
  return out;
}

// BACKLOG 87: the shell's own approval is refused before a signature while a term is incomplete, and then works.
async function smokeApproveAfter(terms: string[]): Promise<Record<string, any>> {
  const approve = async (): Promise<any> => {
    const v = await engineCall("GET", "/api/review/terms/core");
    return approveGroup({ group: "terms/core", members: v.members, design_digest: v.design.digest });
  };
  const extra = await engineCall("POST", "/api/proposals", {
    payload: { kind: "class", name: "SmokeNoEvidence", labels: { en: "x", fr: "x" }, definitions: { en: "x", fr: "x" } },
    evidence: [], group: "terms/core", request_id: "ui-" + randomUUID() });
  const asked = signaturesAsked;
  const refused = await approve();
  const notAsked = signaturesAsked === asked;
  const added = await engineCall("POST", `/api/proposals/${extra.proposal}/evidence`,
    { evidence: [{ source: "SRC-001", block: 4, relation: "supports" }], request_id: "ui-" + randomUUID() });
  const done = await approve();
  const askedOnce = signaturesAsked === asked + 1; // control: a complete group does ask
  const states = await engineCall("GET", "/api/proposals");
  const all = [...terms, extra.proposal].map((id) => states.find((s: any) => s.proposal === id));
  return { refused: refused?.error ?? "not refused", names: refused?.message ?? "", not_asked: notAsked, asked_once: askedOnce, added: isErr(added) ? added : added.status,
    done: isErr(done) ? done : "approved", statuses: all.map((s: any) => s?.status),
    ok: refused?.error === "schema_validation" && String(refused?.message).includes(extra.proposal) && notAsked && askedOnce && added?.status === "proposed"
      && !isErr(done) && terms.length === 3 && all.every((s: any) => s?.status === "approved" && s?.term_id) };
}

// Projects (BACKLOG 73), last because every switch reloads the page. The page drives its own buttons; main only
// stands in for the native dialogs. A and B both have an ORSD revision 1: an unsaved draft must not follow the owner.
async function smokeProjects(axeSource: string): Promise<Record<string, any>> {
  const o: Record<string, any> = {};
  const wc = win!.webContents;
  const js = (code: string): Promise<any> => wc.executeJavaScript(code);
  // runs something that must reload the page, then waits for the new page to be ready
  const reloads = async (code: string | (() => void)): Promise<boolean> => {
    let timer: NodeJS.Timeout | undefined;
    const loaded = new Promise<boolean>((res) => {
      wc.once("did-finish-load", () => res(true));
      timer = setTimeout(() => res(false), 15000);
    });
    if (typeof code === "string") js(code).catch(() => undefined); // the page goes away before it can answer
    else code();
    const ok = await loaded;
    clearTimeout(timer);
    return ok && (await js("window.smokeBooted()"));
  };
  const openNow = async (): Promise<string> => String((await engineCall("GET", "/api/health")).project ?? "");
  const example = await openNow();
  const dirA = path.join(smokeDir(), "projet-ete-a"), dirB = path.join(smokeDir(), "projet-b");

  o.refused_empty_form = await js("window.smokeNewProject('', '', 'projects.error')");
  o.refused_bad_iri = await js("window.smokeNewProject('Projet Été A', 'not an address', 'schema_validation')");
  o.refused_after_closing = await js("window.smokeNewProject('Projet Été A', 'not an address', 'schema_validation', true)");
  o.nothing_created = !fs.existsSync(dirA) && (await openNow()) === example;
  o.a_reloaded = await reloads("window.smokeNewProject('Projet Été A', 'https://example.org/a/', '')");
  o.a_folder = (await openNow()) === fs.realpathSync(dirA);
  o.a_not_fixture = /^fixture: false$/m.test(fs.readFileSync(path.join(dirA, "project.yaml"), "utf8"));
  o.a_start = await js("window.smokeStartProject('Projet Été A', 'TEXT-A')");
  if (axeSource) {
    await js(axeSource);
    const a = await js("window.smokeA11y(true)");
    o.a11y_empty = { ok: a.ok, blocking: a.blocking, focus_failures: a.focus_failures };
  } else o.a11y_empty = { ok: true, skipped: true };
  o.refused_existing = await js("window.smokeNewProject('Projet Été A', 'https://example.org/a2/', 'conflict')");
  o.b_reloaded = await reloads("window.smokeNewProject('Projet B', 'https://example.org/b/', '')");
  o.b_start = await js("window.smokeStartProject('Projet B', 'TEXT-B')");
  o.term_needs_source = await js("window.smokeAddTermNoSource()");

  fs.writeFileSync(path.join(smokeDir(), "vocabulary.ttl"), "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n" +
    "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n<https://example.org/vocab/ontology> a owl:Ontology .\n" +
    "<https://example.org/vocab/Thing> a owl:Class ; rdfs:label \"thing\"@en , \"chose\"@fr ; rdfs:seeAlso _:r .\n_:r rdfs:label \"x\" .\n");
  o.vocabulary = await js("window.smokeVocabulary()");

  // a folder that is not a project: an error, and B stays open
  smokeOpenDir = workspace;
  o.refused_folder = await js("window.smokeOpenRefused('not_found')");
  o.leave_can_be_cancelled = (await js("window.smokeCancelLeave()")) && (await openNow()) === fs.realpathSync(dirB);
  o.b_still_open = (await openNow()) === fs.realpathSync(dirB);

  // leave an unsaved draft in B, then go back to A from the recent projects
  o.recents = await js("window.smokeLeaveDraft('DRAFT-B')");
  o.back_to_a_reloaded = await reloads("window.smokeClickRecent('Projet Été A')");
  o.back_to_a = await js("window.smokeCheckProject('Projet Été A', 'TEXT-A', ['TEXT-B', 'DRAFT-B'])");
  // control: the same check does find a text that is there
  o.leak_check_finds = (await js("window.smokeCheckProject('Projet Été A', 'TEXT-A', ['TEXT-A', 'DRAFT-B'])")).leaked.join() === "TEXT-A";
  // and back to B with Open project
  smokeOpenDir = dirB;
  o.back_to_b_reloaded = await reloads("window.smokeLeave('btn-open-project')");
  o.back_to_b = await js("window.smokeCheckProject('Projet B', 'TEXT-B', ['TEXT-A', 'DRAFT-B'])");
  o.example_reloaded = await reloads("window.smokeLeave('btn-open')");
  o.example_open = (await openNow()) === example;
  // choosing the project that is already open keeps its unsaved draft
  let reloaded = false;
  const onLoad = (): void => { reloaded = true; };
  wc.on("did-finish-load", onLoad);
  o.same_project_keeps_draft = (await js("window.smokeSameProject('DRAFT-EXAMPLE')")) && !reloaded;
  wc.removeListener("did-finish-load", onLoad);
  o.recents_file = readRecents().map((x) => x.name);

  // warnings; then a second program really uses the open project, and is killed
  o.warnings = await js("window.smokeWarnings()");
  o.alone = await js("window.smokeSharedWith('agent', false)");
  const agentArgs = ["--project", example, "mcp"];
  const agent = PACKAGED
    ? spawn(path.join(RES, "obai-engine", "obai-engine"), agentArgs, { stdio: ["pipe", "ignore", "ignore"] })
    : spawn(path.join(REPO, ".venv", "bin", "python"), ["-m", "obai.cli", ...agentArgs], { cwd: path.join(REPO, "engine"), stdio: ["pipe", "ignore", "ignore"] });
  try { o.agent_seen = await js("window.smokeSharedWith('agent', true)"); } finally { agent.kill("SIGKILL"); }
  o.agent_gone = await js("window.smokeSharedWith('agent', false)");
  const roles = (items: Electron.MenuItem[]): string[] => items.flatMap((i) => [String(i.role ?? "").toLowerCase(), ...(i.submenu ? roles(i.submenu.items) : [])]);
  const menu = roles(Menu.getApplicationMenu()?.items ?? []);
  const labels = (items: Electron.MenuItem[]): string[] => items.flatMap((i) => [String(i.label), ...(i.submenu ? labels(i.submenu.items) : [])]);
  const shown = labels(Menu.getApplicationMenu()?.items ?? []);
  o.menu_names = ["About", "Hide", "Quit"].every((x) => shown.includes(`${x} ${APP_NAME}`)) && !shown.some((x) => x.includes(app.name));
  o.settings_folder_kept = app.name === "ontologybuilder-ai-shell"; // the folder of the settings has this name
  o.menu_has_no_reload = !menu.includes("reload") && !menu.includes("forcereload") && menu.includes("copy") && menu.includes("quit");

  // the New project form fits: at the default window size and in a smaller window (a project is open)
  const [w, h] = win!.getContentSize();
  for (const width of [w, 868, 661]) { // BACKLOG 68: the default window, and the two widths where it was seen
    win!.setContentSize(width, h);
    o[`width_${width === w ? "default" : width}`] = await js(`window.smokeWidth(${width})`);
  }
  win!.setContentSize(w, h);
  o.form_default = await js(`window.smokeFormFits("project", ${h})`);
  o.term_form_default = await js(`window.smokeFormFits("term", ${h})`);
  o.evidence_form_default = await js(`window.smokeFormFits("evidence", ${h})`);
  const askedFirst = signaturesAsked;
  o.messages_default = await js(`window.smokeMessages(${h})`);
  win!.setContentSize(w, 600);
  o.form_small = await js('window.smokeFormFits("project", 600)');
  o.term_form_small = await js('window.smokeFormFits("term", 600)');
  o.evidence_form_small = await js('window.smokeFormFits("evidence", 600)');
  o.messages_small = await js("window.smokeMessages(600)");
  o.messages_sign_nothing = signaturesAsked === askedFirst;
  o.messages_with_key = [o.messages_default, o.messages_small].every((m) => m.with_key === SMOKE_APPROVALS);
  o.form_small_scrolls = [o.form_small, o.term_form_small].every((f) => f.scrolls_fr === true && f.scrolls_en === true); // control
  win!.setContentSize(w, h);

  o.add_term = await js("window.smokeAddTerm()");
  o.problems = await js(`window.smokeProblems(${SMOKE_APPROVALS})`);
  if (SMOKE_APPROVALS) o.problems_then_approved = await smokeApproveAfter(o.problems.terms ?? []);
  const asked = signaturesAsked;
  o.detail = await js(`window.smokeDetail(${SMOKE_APPROVALS})`);
  o.detail_signatures = signaturesAsked - asked === (SMOKE_APPROVALS ? 2 : 0); // one rejection and one deprecation
  const askedBefore = signaturesAsked;
  o.ticks = await js(`window.smokeTicks(${SMOKE_APPROVALS})`);
  o.ticks_sign_nothing = signaturesAsked === askedBefore;
  o.authority = await js("window.smokeAuthority()");
  o.authority_signs_nothing = signaturesAsked === askedBefore;
  o.late = await js("window.smokeLate()");
  o.late_signs_nothing = signaturesAsked === askedBefore;
  o.links = await js("window.smokeLinks()");
  o.anyway = await js("window.smokeAnyway()");
  if (SMOKE_APPROVALS) o.note_address = await js(`window.smokeNoteAddress(${JSON.stringify(SMOKE_NOTE_ADDRESS)})`);
  o.links_deprecated = !SMOKE_APPROVALS || o.links.deprecated === true; // the plain smoke has no deprecated term
  o.links_sign_nothing = signaturesAsked === askedBefore;
  o.words = await js("window.smokeWords()");

  // the language: nothing above saved it; then each choice is saved, and is there after a plain reload (which reads
  // the file again, as a new start does)
  const langFile = path.join(workspace, UI_SETTINGS);
  const saved = async (want: string): Promise<boolean> => {
    for (let i = 0; i < 40; i++) {
      try { if (fs.readFileSync(langFile, "utf8") === JSON.stringify({ lang: want }, null, 2) + "\n") return true; } catch { /* not yet */ }
      await new Promise((r) => setTimeout(r, 50));
    }
    return false;
  };
  const restartShows = async (lang: string): Promise<boolean> => (await reloads(() => wc.reload())) && (await js(`window.smokeLangShown('${lang}')`));
  o.lang_not_saved_by_itself = !fs.existsSync(langFile) && (await restartShows("en"));
  o.lang_button = (await js("window.smokeLangButton('en')")) && (await saved("fr")) && (await restartShows("fr"));
  o.lang_refused = (await js("window.smokeLangRefused()")) && (await saved("fr"));
  o.lang_settings = (await js("window.smokeLangSettings('en')")) && (await saved("en")) && (await restartShows("en"));
  o.lang_settings_fr = (await js("window.smokeLangSettings('fr')")) && (await saved("fr")) && (await restartShows("fr"));
  fs.writeFileSync(langFile, "{ not JSON");
  o.lang_damaged_file = await restartShows("en");
  fs.writeFileSync(langFile, JSON.stringify({ lang: "de" }));
  o.lang_unknown = await restartShows("en");
  const good = (v: any): boolean => v === true || (v && typeof v === "object" && !Array.isArray(v) && v.ok === true);
  o.failed = Object.entries(o).filter(([k, v]) => k !== "recents_file" && !good(v)).map(([k]) => k);
  o.ok = o.failed.length === 0 && o.recents_file.length === 3;
  return o;
}

async function finishSmoke(r: Record<string, any>): Promise<void> {
  if (smokeDone) return;
  smokeDone = true;
  const approvals = SMOKE_APPROVALS ? await smokeApprovalChain() : { ran: false };
  // The window is hidden in smoke, so Chromium sends no focus events (the forms use them) and shows no :focus-visible
  // style. Emulate page focus, in the packaged app too (BACKLOG 90); without it, the smoke fails and says why.
  let focusEmulated: true | string = "no window";
  if (win) {
    try {
      win.webContents.debugger.attach("1.3");
      await win.webContents.debugger.sendCommand("Emulation.setFocusEmulationEnabled", { enabled: true });
      focusEmulated = true;
    } catch (e) { focusEmulated = String((e as Error).message ?? e); }
  }
  // accessibility pass: axe-core is a dev dependency, read from node_modules and injected only here, in smoke mode
  let a11y: any = { ok: false, error: "not run" };
  let axeSource = "";
  if (PACKAGED) {
    // axe-core is a dev dependency and is not shipped; the accessibility pass runs in the development smoke
    a11y = { ok: true, skipped: "packaged app: axe-core is not bundled; see the development smoke" };
  } else if (win) {
    try {
      const axeFile = path.join(__dirname, "..", "node_modules", "axe-core", "axe.min.js");
      axeSource = fs.readFileSync(axeFile, "utf8") + "\n;undefined";
      await win.webContents.executeJavaScript(axeSource);
      a11y = await win.webContents.executeJavaScript("window.smokeA11y()");
    } catch (e) { a11y = { ok: false, error: String((e as Error).message ?? e) }; }
  }
  let projects: any;
  try { projects = await smokeProjects(axeSource); } catch (e) { projects = { ok: false, error: String((e as Error).message ?? e) }; }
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
    review: r.review ?? null,
    publish_form: r.publish_form ?? null,
    workspace,
    renderer_error: r.renderer_error ?? null,
    approvals,
    focus_emulated: focusEmulated,
    a11y,
    projects,
  };
  const ok =
    result.focus_emulated === true &&
    result.a11y?.ok === true &&
    result.projects?.ok === true &&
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
    result.review?.ok === true &&
    result.publish_form?.ok === true &&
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
      console.error("smoke timed out after 300 s");
      quit(2);
    }, 300000);
  } else {
    workspace = process.env.OBAI_WORKSPACE ||
      (PACKAGED ? path.join(app.getPath("userData"), "workspace") : path.join(REPO, "workspace", "app"));
  }

  // The standard menu, without Reload and Force Reload: they would skip the warning about work in progress (BACKLOG 84)
  // and the question asked before unsaved work is lost. The page has its own Refresh button.
  app.setAboutPanelOptions({ applicationName: APP_NAME, applicationVersion: readVersion() });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: APP_NAME, submenu: [{ role: "about", label: `About ${APP_NAME}` }, { type: "separator" }, { role: "services" }, { type: "separator" },
      { role: "hide", label: `Hide ${APP_NAME}` }, { role: "hideOthers" }, { role: "unhide" }, { type: "separator" }, { role: "quit", label: `Quit ${APP_NAME}` }] },
    { role: "fileMenu" }, { role: "editMenu" },
    { label: "View", submenu: [{ role: "toggleDevTools" }, { type: "separator" }, { role: "resetZoom" }, { role: "zoomIn" },
      { role: "zoomOut" }, { type: "separator" }, { role: "togglefullscreen" }] },
    { role: "windowMenu" },
  ]));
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
