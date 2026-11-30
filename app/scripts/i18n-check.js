const fs = require("fs");
const path = require("path");
const dir = path.join(__dirname, "..", "src", "i18n");
const enObj = JSON.parse(fs.readFileSync(path.join(dir, "en.json"), "utf8"));
const frObj = JSON.parse(fs.readFileSync(path.join(dir, "fr.json"), "utf8"));
const en = Object.keys(enObj).sort();
const fr = Object.keys(frObj).sort();
const missingFr = en.filter((k) => !fr.includes(k));
const missingEn = fr.filter((k) => !en.includes(k));
// every literal key used in the renderer must exist (t("key"), btn("key", ...), card("key"), and field-label keys)
const rdir = path.join(__dirname, "..", "src", "renderer");
const used = new Set();
for (const f of fs.readdirSync(rdir).filter((x) => x.endsWith(".ts"))) {
  const src = fs.readFileSync(path.join(rdir, f), "utf8");
  for (const m of src.matchAll(/"((?:app|lang|origin|fixture|btn|nav|owner|orsd|cq|design|diff|review|proposals|sources|imports|inventory|quality|trace|releases|pipeline|settings|findings|draft|json|error|status|step|progress|touchid|sources|src|rep|prov|runs|perm|rights|authority|runstatus|kb|wb|backup|conflict|stale|rec|note|grade|rel|sort|pstatus|pub|pubstate|remote|table|project)\.[a-z0-9_.]+)"/g)) {
    if (!m[1].endsWith(".")) used.add(m[1]);
  }
}
const undefinedKeys = [...used].filter((k) => !(k in enObj));
if (missingFr.length || missingEn.length || undefinedKeys.length) {
  console.error("i18n problem");
  if (missingFr.length) console.error("  missing in fr.json:", missingFr.join(", "));
  if (missingEn.length) console.error("  missing in en.json:", missingEn.join(", "));
  if (undefinedKeys.length) console.error("  used in the renderer but undefined:", undefinedKeys.join(", "));
  process.exit(1);
}
console.log(`i18n ok: ${en.length} keys in both files, ${used.size} used literally in the renderer`);
