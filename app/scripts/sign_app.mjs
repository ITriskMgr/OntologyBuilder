// Sign OntologyBuilder.app with the owner's Developer ID (hardened runtime, timestamp), inside out.
// Usage: node tools/packaging/sign_app.mjs <path/to/OntologyBuilder.app> "<identity>"
import { sign } from "@electron/osx-sign";
import path from "node:path";
import { fileURLToPath } from "node:url";

const [app, identity] = process.argv.slice(2);
if (!app || !identity) { console.error("usage: sign_app.mjs APP IDENTITY"); process.exit(2); }
const ent = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "tools", "packaging", "entitlements.plist");
await sign({
  app, identity, platform: "darwin", type: "distribution",
  // every other Mach-O file in the bundle (Electron, its frameworks and helper apps)
  optionsForFile: () => ({ hardenedRuntime: true, entitlements: ent }),
  preAutoEntitlements: false,
  // signed earlier, file by file (PyInstaller signs the frozen engine; the JRE and helper are signed by
  // package-app.sh); osx-sign cannot sign PyInstaller's embedded Python.framework as a bundle
  ignore: (file) => /\/Contents\/Resources\/(obai-engine|runtime|obai-owner-key)(\/|$)/.test(file),
});
console.log("signed", app);
