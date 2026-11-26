const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..");
fs.mkdirSync(path.join(root, "out/renderer"), { recursive: true });
for (const f of ["index.html", "styles.css"]) {
  fs.copyFileSync(path.join(root, "src/renderer", f), path.join(root, "out/renderer", f));
}
fs.mkdirSync(path.join(root, "out/i18n"), { recursive: true });
for (const f of ["en.json", "fr.json"]) {
  fs.copyFileSync(path.join(root, "src/i18n", f), path.join(root, "out/i18n", f));
}
