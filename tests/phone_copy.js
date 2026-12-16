// Runs register/static/sw.js in Node with a fake browser around it and answers requests from a synced copy, as
// the phone or notebook does at clinic.abhilekh.org.
// The test that uses it: tests/test_phone_parity.py. argv: static_dir index_file key_hex actor_json requests_json
// A request is a GET path, or {key, path, body} for a POST.
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path");
const [staticDir, indexFile, keyHex, actorJson, pathsJson] = process.argv.slice(2);
const kv = new Map([["index", new Uint8Array(fs.readFileSync(indexFile)).buffer]]);
const ctx = {
  console, TextEncoder, TextDecoder, URL, Response, Request, Headers, Blob, CompressionStream, DecompressionStream,
  crypto: globalThis.crypto, atob, btoa, setTimeout, clearTimeout, MessageChannel,
  navigator: { userAgent: "Node" }, location: { origin: "https://clinic.abhilekh.org" },
  caches: { open: async () => ({ addAll: async () => {}, put: async () => {} }), keys: async () => [], match: async () => undefined },
  indexedDB: null, fetch: async () => new Response("", { status: 404 }),
};
ctx.self = ctx;
// one open screen, as bridge.js answers: the Python worker itself is tested in tests/phone_python.mjs, so here the
// screen answers with what it was asked
const screen = { id: "screen", postMessage: (m, [port]) => port.postMessage(m.type === "ping" ? { bridge: true }
  : m.type === "drugs" ? { body: [{ asked: m.q }] }
  : m.type === "check" ? { errors: [`checked ${m.args[0].form} with the form ${m.args[1]?.name} and ${Object.keys(m.args[2]).length > 0} items`] }
  : {}) };
ctx.self.clients = { matchAll: async () => [screen], get: async () => screen, claim: async () => {} };
ctx.self.addEventListener = () => {};
ctx.self.skipWaiting = () => {};
ctx.importScripts = (...files) => { for (const f of files) vm.runInContext(fs.readFileSync(path.join(staticDir, f), "utf8"), ctx, { filename: f }); };
vm.createContext(ctx);
ctx.importScripts("/remote/lock.js", "/remote/search.js");
ctx.AL.store.get = async (k) => kv.get(k); ctx.AL.store.put = async (k, v) => kv.set(k, v);
ctx.AL.store.del = async (k) => kv.delete(k); ctx.AL.store.keys = async () => [...kv.keys()];
vm.runInContext(fs.readFileSync(path.join(staticDir, "sw.js"), "utf8").replace(/^importScripts\(.*\);$/m, ""), ctx, { filename: "sw.js" });
(async () => {
  const raw = Uint8Array.from(Buffer.from(keyHex, "hex"));
  ctx.__key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
  await vm.runInContext("load(__key)", ctx);
  if (actorJson !== "none") vm.runInContext(`ACTOR = ${actorJson};`, ctx);
  const out = {};
  for (const item of JSON.parse(pathsJson)) {
    const p = typeof item === "string" ? item : item.path, body = typeof item === "string" ? null : item.body;
    const url = new URL("https://clinic.abhilekh.org" + p);
    ctx.__req = { method: body ? "POST" : "GET", mode: "cors", destination: "", headers: new Headers(), json: async () => JSON.parse(JSON.stringify(body)) };
    ctx.__url = url;
    const r = await vm.runInContext("answer(__req, __url, null, null)", ctx);
    if (!r) { out[typeof item === 'string' ? item : item.key] = { status: "network", body: null }; continue; }
    const text = await r.text();
    let answerBody; try { answerBody = JSON.parse(text); } catch { answerBody = text.slice(0, 200); }
    out[typeof item === "string" ? item : item.key] = { status: r.status, body: answerBody };
  }
  process.stdout.write(JSON.stringify(out), () => process.exit(0));  // open message ports would keep Node running
})().catch((e) => { console.error(e); process.exit(1); });
