// Runs the phone's Python worker (register/static/remote/report-worker.js) in Node, on the demo build that
// tools/demo_build.mjs makes, and prints its answers. Used by tests/test_phone_parity.py.
// argv: repo_root messages_file (a JSON list of messages as the screen sends them, e.g. {"type": "drugs", "q": "para"})
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [root, messagesFile] = process.argv.slice(2);
const build = path.join(root, "register", "static", "demo", "build");
const source = fs.readFileSync(path.join(root, "register", "static", "remote", "report-worker.js"), "utf8")
  .replace('"/demo/build/pyodide/pyodide.mjs"', JSON.stringify(pathToFileURL(path.join(build, "pyodide", "pyodide.mjs")).href))
  .replace('"/demo/build/pyodide/"', JSON.stringify(path.join(build, "pyodide") + path.sep));
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, ...rest) => url === "/demo/build/register.json"
  ? new Response(fs.readFileSync(path.join(build, "register.json"))) : realFetch(url, ...rest);
const waiting = new Map();
globalThis.self = globalThis;
globalThis.postMessage = (m) => { waiting.get(m.id)?.(m); };
const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "aangan-worker-")), "worker.mjs");
fs.writeFileSync(file, source);
await import(pathToFileURL(file).href);
const out = [];
let id = 0;
for (const message of JSON.parse(fs.readFileSync(messagesFile, "utf8"))) {
  const mine = ++id;
  out.push(await new Promise((resolve) => { waiting.set(mine, resolve); self.onmessage({ data: { ...message, id: mine } }); }));
}
process.stdout.write(JSON.stringify(out.map((m) => ("errors" in m ? m.errors : m.body ?? { error: m.error }))));
process.exit(0);
