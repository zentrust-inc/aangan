// Builds the live demo's two generated parts into register/static/demo/build/ (never committed):
//   pyodide/       Python for the browser, copied from the pinned npm package (so no other website is used)
//   register.json  Aangan's own Python, dictionary files and bundled form library
// Run by `npx wrangler deploy` (the "build" in wrangler.jsonc), or by hand: npm install && npm run build
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OUT = path.join(ROOT, "register", "static", "demo", "build");
const PYODIDE = path.join(ROOT, "node_modules", "pyodide");
const PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "package.json"];

if (!fs.existsSync(path.join(PYODIDE, "pyodide.mjs"))) {
  console.error("pyodide is not installed: run npm install first");
  process.exit(1);
}
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(path.join(OUT, "pyodide"), { recursive: true });
for (const f of PYODIDE_FILES) fs.copyFileSync(path.join(PYODIDE, f), path.join(OUT, "pyodide", f));

const files = {};
function walk(rel) {
  for (const name of fs.readdirSync(path.join(ROOT, rel)).sort()) {
    const r = path.posix.join(rel, name), full = path.join(ROOT, r);
    if (r === "register/dictionary/nepal_drugs.csv") continue; // never bundle the bulk DDA snapshot
    if (fs.statSync(full).isDirectory()) { if (name !== "static" && name !== "__pycache__") walk(r); }
    else if (/\.(py|csv|json)$/.test(name)) files[r] = fs.readFileSync(full, "utf8");
  }
}
walk("register");
walk("forms/library");
for (const name of ["labs.csv", "vitals.csv"]) {
  const rel = "codes/" + name;
  files[rel] = fs.readFileSync(path.join(ROOT, rel), "utf8");
}
fs.writeFileSync(path.join(OUT, "register.json"), JSON.stringify(files));
const kb = (p) => Math.round(fs.statSync(p).size / 1024);
console.log(`demo build: ${Object.keys(files).length} Aangan files (${kb(path.join(OUT, "register.json"))} KB), Pyodide ${JSON.parse(fs.readFileSync(path.join(PYODIDE, "package.json"))).version}`);
