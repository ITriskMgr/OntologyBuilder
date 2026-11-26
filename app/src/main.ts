import { app, BrowserWindow, ipcMain, session, systemPreferences } from "electron";
import { ChildProcess, spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

const REPO = path.resolve(__dirname, "..", "..");
const SMOKE = process.env.OBAI_SMOKE === "1";
const MANUAL_APPROVE_HINT =
  "Approve in a terminal instead: `obai design approve ODS-001` / `obai review approve terms/core`.";

let engine: ChildProcess | null = null;
let enginePort = 0;
let ownerCapability = false;
// Secrets live only in this module's memory; they are never sent to the renderer.
const sessionToken = randomBytes(32).toString("hex");
const ownerSecret = randomBytes(32).toString("hex");
let win: BrowserWindow | null = null;
let workspace = "";
let smokeTimer: NodeJS.Timeout | null = null;

function readVersion(): string {
  try {
    return fs.readFileSync(path.join(REPO, "VERSION"), "utf8").trim();
  } catch {
    return "unknown";
  }
}

// ---------------------------------------------------------------- engine

function startEngine(): Promise<void> {
  return new Promise((resolve, reject) => {
    const python = path.join(REPO, ".venv", "bin", "python");
    const child = spawn(python, ["-m", "obai.cli", "serve", "--workspace", workspace, "--session-from-stdin"], {
      cwd: path.join(REPO, "engine"),
      stdio: ["pipe", "pipe", "pipe"],
    });
    engine = child;
    // The credentials go over stdin only (not argv, not env).
    child.stdin!.write(JSON.stringify({ session_token: sessionToken, owner_secret: ownerSecret }) + "\n");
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
          ownerCapability = info.owner_capability === true;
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

async function engineCall(method: string, p: string, body?: unknown, extra: Record<string, string> = {}): Promise<any> {
  try {
    const res = await fetch(`http://127.0.0.1:${enginePort}${p}`, {
      method,
      headers: {
        Authorization: `Bearer ${sessionToken}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...extra,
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

const GET_EXACT = new Set(["/api/health", "/api/status", "/api/proposals", "/api/design", "/api/review/terms/core"]);
const POST_EXACT = new Set(["/api/example/open", "/api/jobs/pipeline"]);
const JOB_RE = /^\/api\/jobs\/JOB-[0-9a-f]{1,32}$/;

function allowed(method: string, p: string): boolean {
  if (method === "GET") return GET_EXACT.has(p) || JOB_RE.test(p);
  if (method === "POST") return POST_EXACT.has(p);
  return false;
}

// ---------------------------------------------------------------- owner approvals

async function touchIdGate(reason: string): Promise<{ error: string; message: string } | null> {
  if (process.platform !== "darwin" || !systemPreferences.canPromptTouchID()) {
    return {
      error: "touch_id_unavailable",
      message: "Touch ID is not available on this Mac. " + MANUAL_APPROVE_HINT,
    };
  }
  try {
    await systemPreferences.promptTouchID(reason);
    return null;
  } catch (e) {
    return { error: "touch_id_denied", message: "Touch ID was cancelled or failed: " + String((e as Error).message ?? e) };
  }
}

const isStr = (v: unknown): v is string => typeof v === "string" && v.length > 0;

async function approveDesign(a: ObaiApproveDesignArgs): Promise<any> {
  if (!a || !isStr(a.design) || !Number.isInteger(a.revision) || !isStr(a.digest)) {
    return { error: "invalid_request", message: "design, revision and digest are required" };
  }
  const gate = await touchIdGate(`Approve design ${a.design} revision ${a.revision} (digest ${a.digest.slice(0, 8)})`);
  if (gate) return gate;
  return engineCall(
    "POST",
    "/api/owner/design/approve",
    {
      design: a.design,
      revision: a.revision,
      digest: a.digest,
      expected_revision: a.expected_revision,
      request_id: "ui-" + randomUUID(),
    },
    { "X-Obai-Owner-Proof": ownerSecret },
  );
}

async function approveGroup(a: ObaiApproveGroupArgs): Promise<any> {
  if (!a || !isStr(a.group) || !Array.isArray(a.members) || a.members.length === 0 || !isStr(a.design_digest)) {
    return { error: "invalid_request", message: "group, members and design_digest are required" };
  }
  const gate = await touchIdGate(
    `Approve group ${a.group}: ${a.members.length} term(s), design digest ${a.design_digest.slice(0, 8)}`,
  );
  if (gate) return gate;
  return engineCall(
    "POST",
    "/api/owner/review/approve",
    {
      group: a.group,
      members: a.members, // exactly what the screen displayed; the engine rejects a stale view with 409
      design_digest: a.design_digest,
      expected_revision: a.expected_revision,
      request_id: "ui-" + randomUUID(),
    },
    { "X-Obai-Owner-Proof": ownerSecret },
  );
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
  ipcMain.handle("obai:info", () => ({
    shellVersion: readVersion(),
    smoke: SMOKE,
    canPromptTouchID: process.platform === "darwin" && systemPreferences.canPromptTouchID(),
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

async function finishSmoke(r: Record<string, any>): Promise<void> {
  if (smokeDone) return;
  smokeDone = true;
  const prefs = win ? (win.webContents as any).getLastWebPreferences?.() ?? {} : {};
  const result = {
    engine_version: r.engine_version ?? null,
    ui_loaded: uiLoaded,
    owner_capability: r.owner_capability ?? ownerCapability,
    example_opened: r.example_opened === true,
    review_items: r.review_items ?? 0,
    can_prompt_touch_id: process.platform === "darwin" && systemPreferences.canPromptTouchID(),
    context_isolation: prefs.contextIsolation === true,
    sandbox: prefs.sandbox === true,
    renderer_has_node: r.renderer_has_node ?? null,
    disallowed_path_refused: r.disallowed_path_refused === true,
    workspace,
    renderer_error: r.renderer_error ?? null,
  };
  const ok =
    typeof result.engine_version === "string" &&
    result.ui_loaded &&
    result.owner_capability === true &&
    result.example_opened &&
    result.review_items === 4 &&
    result.context_isolation &&
    result.sandbox &&
    result.renderer_has_node === false &&
    result.disallowed_path_refused;
  const out = process.env.OBAI_SMOKE_OUT || path.join(__dirname, "..", "out", "smoke.json");
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, JSON.stringify({ ...result, ok }, null, 2) + "\n");
  console.log(JSON.stringify({ ...result, ok }, null, 2));
  quit(ok ? 0 : 1);
}

function quit(code: number): void {
  if (smokeTimer) clearTimeout(smokeTimer);
  stopEngine();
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
    smokeTimer = setTimeout(() => {
      console.error("smoke timed out after 60 s");
      quit(2);
    }, 60000);
  } else {
    workspace = process.env.OBAI_WORKSPACE || path.join(REPO, "workspace", "app");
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
