// Sign OntologyBuilder.app with the owner's Developer ID (hardened runtime, timestamp), inside out.
// Usage: node tools/packaging/sign_app.mjs <path/to/OntologyBuilder.app> "<identity>"
import { signAsync } from "@electron/osx-sign";
import path from "node:path";
import { fileURLToPath } from "node:url";

const [app, identity] = process.argv.slice(2);
if (!app || !identity) { console.error("usage: sign_app.mjs APP IDENTITY"); process.exit(2); }
const ent = path.join(path.dirname(fileURLToPath(import.meta.url)), "entitlements.plist");
await signAsync({
  app, identity, platform: "darwin", type: "distribution",
  // every Mach-O file in the bundle, including Resources/obai-engine, Resources/runtime/jre and the helper
  optionsForFile: () => ({ hardenedRuntime: true, entitlements: ent, timestamp: undefined }),
  preAutoEntitlements: false,
});
console.log("signed", app);
