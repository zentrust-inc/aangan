/* The live demo's stand-in for the clinic PC: Aangan's own Python (register/), run in this browser by Pyodide.
 *
 * The demo screens (/demo/app/, the clinic PC's own index.html) ask "/api/…" as on the PC; the service worker hands
 * each request to the open page (demo/bridge.js), which hands it here. register/demo.py answers it with the clinic
 * PC's request handler. The made-up clinic and the visitor's changes are kept in this browser only (IndexedDB),
 * and "Start over" removes them. Nothing is sent anywhere.
 */
import { loadPyodide } from "/demo/build/pyodide/pyodide.mjs";

const DB = "aangan-demo", STORE = "files", KEY = "clinic-v1", DATA = "/data";

function idb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function idbDo(mode, fn) {
  const db = await idb();
  return new Promise((res, rej) => {
    const tx = db.transaction(STORE, mode), req = fn(tx.objectStore(STORE));
    tx.oncomplete = () => { db.close(); res(req && req.result); };
    tx.onerror = tx.onabort = () => { db.close(); rej(tx.error); };
  });
}
const idbGet = (k) => idbDo("readonly", (s) => s.get(k));
const idbPut = (k, v) => idbDo("readwrite", (s) => s.put(v, k));   // "Start over" deletes the whole database

let PY = null;
function walk(dir, out = {}) {
  for (const name of PY.FS.readdir(dir)) {
    if (name === "." || name === "..") continue;
    const p = dir + "/" + name, st = PY.FS.stat(p);
    if (PY.FS.isDir(st.mode)) walk(p, out); else out[p.slice(DATA.length + 1)] = PY.FS.readFile(p);
  }
  return out;
}
function writeTree(base, files) {
  for (const [rel, data] of Object.entries(files)) {
    const p = base + "/" + rel;
    PY.FS.mkdirTree(p.slice(0, p.lastIndexOf("/")));
    PY.FS.writeFile(p, data);
  }
}
const persist = () => idbPut(KEY, walk(DATA));

const READY = (async () => {
  const [py, code, saved] = await Promise.all([
    loadPyodide({ indexURL: "/demo/build/pyodide/" }),
    fetch("/demo/build/register.json").then((r) => { if (!r.ok) throw new Error("register.json " + r.status); return r.json(); }),
    idbGet(KEY).catch(() => null),
  ]);
  PY = py;
  writeTree("/app", code);
  PY.FS.mkdirTree(DATA);
  if (saved) writeTree(DATA, saved);
  PY.runPython(`import sys\nsys.path.insert(0, "/app")\nfrom register import demo\nSERVER = demo.open_demo("${DATA}")`);
  if (!saved) await persist();
  return PY.globals.get("SERVER");
})();

const enc = new TextEncoder();
const failed = (msg) => ({ status: 500, type: "application/json; charset=utf-8", body: enc.encode(JSON.stringify({ errors: [msg] })) });

self.onmessage = async (e) => {
  const m = e.data || {};
  if (m.type === "ready") {
    try { await READY; self.postMessage({ id: m.id, ok: true }); }
    catch (err) { self.postMessage({ id: m.id, ok: false, error: String(err && err.message || err) }); }
    return;
  }
  let out;
  try {
    const server = await READY;
    const headers = PY.toPy(m.headers || {});
    const r = server.handle(m.method, m.path, m.body || "", headers);
    headers.destroy();
    const js = r.toJs({ dict_converter: Object.fromEntries });
    r.destroy();
    out = { status: js.status, type: js.type, body: new Uint8Array(js.body) };
    if (m.method === "POST" && out.status < 400) await persist();
  } catch (err) {
    out = failed("The demo could not do this: " + String(err && err.message || err).split("\n").slice(-2).join(" "));
  }
  self.postMessage(Object.assign(out, { id: m.id }), [out.body.buffer]);
};
