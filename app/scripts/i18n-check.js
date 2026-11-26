const fs = require("fs");
const path = require("path");
const dir = path.join(__dirname, "..", "src", "i18n");
const en = Object.keys(JSON.parse(fs.readFileSync(path.join(dir, "en.json"), "utf8"))).sort();
const fr = Object.keys(JSON.parse(fs.readFileSync(path.join(dir, "fr.json"), "utf8"))).sort();
const missingFr = en.filter((k) => !fr.includes(k));
const missingEn = fr.filter((k) => !en.includes(k));
if (missingFr.length || missingEn.length) {
  console.error("i18n key mismatch");
  if (missingFr.length) console.error("  missing in fr.json:", missingFr.join(", "));
  if (missingEn.length) console.error("  missing in en.json:", missingEn.join(", "));
  process.exit(1);
}
console.log(`i18n ok: ${en.length} keys in both files`);
