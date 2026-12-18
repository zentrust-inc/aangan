/* Aangan on a phone or notebook: the stand-in for the clinic PC.
 *
 * The screens are the clinic PC's own (index.html, the same file). They ask "/api/…", "/page/…" and so on, as
 * on the PC; here this service worker answers, from the locked copy the PC sent on Sync, unlocked in memory
 * with the clinic key. So the phone shows the same screens, and a change to them reaches the phone by itself.
 * Papers are fetched from Google Drive by the open page (it holds the clinic's Google Drive pass) and unlocked
 * here; nothing unlocked is ever written to the phone's storage.
 *
 * Saving: the screens send the same requests as on the PC. Here each one is locked with the clinic key and kept as
 * a note ("out:<id>", locked) until the open page sends it to the outbox folder in Google Drive; the clinic PC takes
 * it in on manual Sync, through its own saving code. Until then the patient's page lists it as waiting.
 *
 * The live demo: the same screens at /demo/app/. Their requests go to the open demo page (demo/bridge.js), which runs
 * Aangan's own Python in this browser with a made-up clinic. Visitors without a clinic copy choose at /welcome/.
 */
"use strict";
importScripts("/remote/lock.js", "/remote/search.js");

const SHELL = "aangan-shell-35";
const SHELL_FILES = ["/", "/welcome/", "/remote/", "/remote/enrol.js", "/remote/lock.js", "/remote/drive.js", "/remote/search.js",
  "/remote/bridge.js", "/remote/report-worker.js", "/remote/jsQR.js", "/clean.js", "/visit-form.js", "/visit-page.js", "/layout-print.js", "/reports.js", "/form-builder.js", "/form-editor.css", "/clinic-accounts.js", "/screen-help.js",
  "/help/index.json", "/help/screens.json", "/help/first-day.json", "/help/find-patient.md", "/help/register-patient.md", "/help/record-vitals.md", "/help/add-lab-report.md", "/help/add-paper.md", "/help/send-paper-to-abhilekh.md", "/help/check-in-with-abhilekh.md", "/help/add-account.md", "/help/back-up.md", "/help/export-fhir.md", "/help/correct-visit.md", "/help/two-step.md", "/help/discharge-summary.md", "/help/add-plugin.md", "/help/hmis-sheet.md", "/help/referral-slip.md", "/help/emergency-form.md", "/help/view-photos.md", "/help/add-patient-photo.md", "/help/correct-imported-details.md", "/help/printout-layout.md", "/help/print-layout.md", "/accessibility.css", "/display-preferences.js",
  "/licences/jsqr.txt", "/licences/pyodide.txt", "/licences/python.txt",
  "/abhilekh-share.js", "/medicine-information.js", "/nhs-medicines.json", "/manifest.webmanifest", "/icons/icon-aangan.ico", "/icons/icon-64.png", "/icons/icon-180.png", "/icons/icon-192.png", "/icons/icon-512.png"];
let KEY = null, IX = null, KEY_PID = {}, ENC_PID = {}, DOC_PID = {}, PENDING = null;
let THUMB_BY_PHOTO = {};
let GRANT = null, ACTOR = null, EDITING = "none";  // EDITING: "none" (no editing code here), "ready", or "waiting" (the copy is older than the code)
const PHONE_PATHS = /^\/api\/(encounter|encounter\/\d+|encounter\/\d+\/void|document|document\/\d+\/void)$/;
const IDENTITY = { name: "name", mobile: "phones", tole: "address", address_text: "address", municipality: "address", referred_by: "referred_by",
  accompanied_by: "accompanied_by", profession: "profession", email: "email", dob: "dob", sex: "sex" };
const te = new TextEncoder(), td = new TextDecoder();
const DEVICE = (() => { const u = (self.navigator && navigator.userAgent) || "";
  return /iPhone/.test(u) ? "iPhone" : /iPad/.test(u) ? "iPad" : /Android/.test(u) ? "Android phone" : /Mac/.test(u) ? "Mac" : /Windows/.test(u) ? "Windows PC" : "browser"; })();

self.addEventListener("install", (e) => { e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).catch(() => {})); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

async function load(key) {
  const sealed = await AL.store.get("index");
  if (!sealed) throw new Error("no records on this device yet");
  const ix = await AL.openJson(key, sealed, "index");
  ix.lines = AS.build(ix);
  KEY_PID = {}; ENC_PID = {}; DOC_PID = {};
  for (const [pid, d] of Object.entries(ix.patients)) {
    KEY_PID[d.patient.key] = pid;
    for (const e of d.encounters || []) ENC_PID[e.id] = pid;
    for (const x of d.documents || []) DOC_PID[x.id] = pid;
  }
  THUMB_BY_PHOTO = {};
  const cached = await AL.store.get("thumbs");
  if (ix.thumbs_digest && cached?.digest === ix.thumbs_digest) {
    try {
      const thumbnails = await AL.openJson(key, cached.sealed, "thumbs");
      for (const [pid, page] of Object.entries(ix.patients)) {
        const photo = page.photos?.[0], thumbnail = thumbnails[page.thumbnail_patient_id ?? pid];
        if (photo && thumbnail && ix.files?.["photo:" + photo]) THUMB_BY_PHOTO[photo] = thumbnail;
      }
    } catch (error) { /* Keep the register usable if its optional thumbnail cache is damaged. */ }
  }
  KEY = key; IX = ix; PENDING = null;
  GRANT = ACTOR = null; EDITING = "none";
  const proof = await AL.store.get("remote-grant");
  if (proof && ix.api?.remote_grants) {
    try {
      const [id, encoded] = td.decode(await AL.unseal(key, proof, "remote-grant")).split(".");
      const raw = Uint8Array.from(atob(encoded.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
      const privateKey = await crypto.subtle.importKey("pkcs8", raw, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
      raw.fill(0);
      GRANT = { id, privateKey };
      ACTOR = ix.api.remote_grants[id] || null;
    } catch { GRANT = null; }
  }
  // an editing code reaches the copy only when the clinic PC syncs after making it; until this phone gets that copy,
  // the account is unknown here and the screens open read-only
  if (proof && ix.api?.remote_grants !== null) EDITING = ACTOR ? "ready" : "waiting";
  // what the clinic PC has taken in is no longer waiting here
  const taken = new Set(ix.taken_in || []);
  for (const k of await AL.store.keys()) if (String(k).startsWith("out:") && taken.has(String(k).slice(4))) await AL.store.del(k);
}

// ---------------- the outbox ----------------
const hex = (n) => [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, "0")).join("");
function localIso() {
  const d = new Date(), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
async function pendingNotes() {
  if (PENDING) return PENDING;
  const out = {};
  for (const k of await AL.store.keys()) {
    if (!String(k).startsWith("out:")) continue;
    const id = String(k).slice(4), v = await AL.store.get(k);
    try {
      const envelope = JSON.parse(td.decode(await AL.gunzip(await AL.unseal(KEY, v.sealed, "outbox/" + id))));
      out[id] = Object.assign(envelope.signed ? JSON.parse(envelope.signed) : envelope, { sent: !!v.sent });
    }
    catch (e) { /* locked with another clinic's key: left alone */ }
  }
  return (PENDING = out);
}
function keyOf(n) {
  if (n.path === "/api/encounter" && !n.body.patient_key) return "pending:" + n.id;
  if (n.body.patient_key) return n.body.patient_key;
  let m = n.path.match(/^\/api\/encounter\/(\d+)/);
  if (m && ENC_PID[m[1]]) return IX.patients[ENC_PID[m[1]]].patient.key;
  m = n.path.match(/^\/api\/document\/(\d+)/);
  if (m && DOC_PID[m[1]]) return IX.patients[DOC_PID[m[1]]].patient.key;
  return null;
}
const pidOf = (key) => (key && key.startsWith("pending:") ? "n" + key.slice(8) : KEY_PID[key] || null);
function summary(n) {
  const b = n.body || {};
  const m = n.path.match(/^\/api\/encounter\/(\d+)$/);
  let visit_date = null;
  if (m && ENC_PID[m[1]]) { const e = IX.patients[ENC_PID[m[1]]].encounters.find((x) => String(x.id) === m[1]); visit_date = e && e.date; }
  return { id: n.id, path: n.path, form: b.form || null, new_patient: n.path === "/api/encounter" && !b.patient_key,
    date: b.date || b.date_written || null, visit_date, entered_by: b.entered_by || "", made_at: n.made_at, sent: n.sent,
    doc_type: b.doc_type || null, pages: (b.pages || []).length, reason: b.reason || null };
}
async function pendingFor(key) {
  return Object.values(await pendingNotes()).filter((n) => keyOf(n) === key).sort((a, b) => a.made_at.localeCompare(b.made_at)).map(summary);
}
function newPatientPage(n) {
  const d = JSON.parse(JSON.stringify(IX.api["/api/patient-blank"] || {}));
  const v = n.body.values || {}, p = { id: "n" + n.id, key: "pending:" + n.id };
  for (const [c, col] of Object.entries(IDENTITY)) if (v[c] != null && v[c] !== "" && !p[col]) p[col] = typeof v[c] === "object" ? v[c].value : v[c];
  d.patient = p; d.clinic_id = "given at the next Sync";
  return d;
}
async function saveHere(req, path, clientId, skipId) {
  if ((await AL.store.get("mirror-source")) === "link")
    return json({ errors: ["This shared copy is read-only. Choose the synced folder to record changes."] }, 403);
  const legacy = IX.api?.remote_grants === null;
  const visit = path.match(/^\/api\/encounter(?:\/(\d+)(\/sign)?)?$/);
  const paper = path === "/api/document";
  if (!visit && !paper && !(legacy && PHONE_PATHS.test(path) && !path.endsWith("/void")))
    return json({ errors: ["This is done on the clinic PC."] }, 400);
  let body;
  try { body = await req.json(); } catch (e) { return json({ errors: ["bad request"] }, 400); }
  if (!body || typeof body !== "object" || Array.isArray(body)) return json({ errors: ["bad request"] }, 400);
  if (!legacy) {
    if (!ACTOR || ACTOR.role === "read_only") return json({ errors: ["Use a clinic account to make changes." ] }, 403);
    const actual = visit?.[1] && IX.patients[ENC_PID[visit[1]]]?.encounters.find((e) => String(e.id) === visit[1]);
    if (visit?.[1] && !actual) return json({ errors: ["This visit is not in the copy."] }, 404);
    const definition = IX.api["/api/form/" + (actual?.form || body.form)];
    const first = !actual && definition?.kind === "first" && !body.patient_key && !body.rows;
    const fields = definition?.sections.flatMap((s) => s.concepts.filter((q) =>
      q.class === "Demographic" || ["identity", "id_documents", "payment", "address", "vitals"].includes(s.set)).map((q) => q.id)) || [];
    const limited = ACTOR.role === "staff" && first && Object.keys(body.values || {}).every((k) => fields.includes(k));
    const clinician = ["owner", "doctor"].includes(ACTOR.role);
    // staff at the desk may add a patient's photo, not their papers (accounts.can_save on the clinic PC)
    const allowed = paper ? clinician || (ACTOR.role === "staff" && body.doc_type === "Patient photo") : visit[2] ? clinician && !actual.signed_at
      : definition && (ACTOR.role === "owner" || definition.access?.[ACTOR.role] || limited);
    if (!allowed) return json({ errors: ["Your clinic account cannot make this change."] }, 403);
    body.entered_by = ACTOR.display_name;
  }
  // the same checks as the clinic PC; it checks again when it takes this in
  if (!String(body.entered_by || "").trim()) return json({ errors: ["please choose who is entering this"] }, 400);
  if (path === "/api/encounter" && !body.patient_key && !(body.values || {}).name) return json({ errors: ["a new patient needs a name"] }, 400);
  if (paper) {
    if (!(IX.api["/api/document-types"] || []).includes(body.doc_type)) return json({ errors: ["please choose what kind of paper this is"] }, 400);
    if (!(body.pages || []).length) return json({ errors: ["add at least one page"] }, 400);
  }
  if (visit && !visit[2]) {  // the rest of the clinic PC's checks (entries.check_visit), run by the screen's Python
    const enc = visit[1] && IX.patients[ENC_PID[visit[1]]]?.encounters.find((e) => String(e.id) === visit[1]);
    const form = enc?.form || body.form;
    const reply = await ask(await helper(clientId, skipId), { type: "check", args: [body, IX.api?.["/api/form/" + form] || null,
      IX.api?.["/api/concepts"] || {}, enc?.form_schema || null, !!enc] }, 30000);  // no answer: the PC checks at Sync
    if (reply?.errors?.length) return json({ errors: reply.errors }, 400);
  }
  if (!IX.outbox) return json({ errors: ["Press Sync on the clinic PC once, then Get the latest sync here: saving from the phone needs it."] }, 400);
  const id = hex(16);
  const note = { v: 1, id, made_at: localIso(), base: IX.made_at, device: DEVICE, path, body };
  let envelope = note;
  if (ACTOR) {
    const signed = JSON.stringify(note);
    const bytes = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, GRANT.privateKey, te.encode(signed)));
    const signature = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
    envelope = { id, made_at: note.made_at, grant_id: GRANT.id, signed, signature };
  }
  const sealed = await AL.seal(KEY, await AL.gzip(te.encode(JSON.stringify(envelope))), "outbox/" + id);
  await AL.store.put("out:" + id, { sealed, sent: false, made_at: note.made_at });
  (await pendingNotes())[id] = Object.assign(note, { sent: false });
  helper(clientId, skipId).then((c) => ask(c, { type: "flush" }, 100));   // the page sends it to Google Drive
  const key = keyOf(note);
  return json({ ok: true, pending: id, patient_key: key, patient_id: pidOf(key), encounter_id: null });
}

self.addEventListener("message", (e) => {
  const m = e.data || {}, reply = (x) => e.ports[0] && e.ports[0].postMessage(x);
  if (m.type === "unlock") load(m.key).then(() => reply({ ok: true, editing: EDITING }), (err) => reply({ ok: false, error: String(err.message || err) }));
  else if (m.type === "lock") { KEY = IX = PENDING = GRANT = ACTOR = null; EDITING = "none"; THUMB_BY_PHOTO = {}; reply({ ok: true }); }
  else if (m.type === "unsent") {  // locked notes not yet in Google Drive: the page sends them
    (async () => {
      const out = [];
      for (const k of await AL.store.keys()) if (String(k).startsWith("out:")) { const v = await AL.store.get(k); if (!v.sent) out.push({ id: String(k).slice(4), sealed: v.sealed }); }
      reply({ notes: out, folder: IX && IX.outbox });
    })();
  }
  else if (m.type === "sent") {
    (async () => {
      const v = await AL.store.get("out:" + m.id);
      if (v) { v.sent = true; await AL.store.put("out:" + m.id, v); }
      if (PENDING && PENDING[m.id]) PENDING[m.id].sent = true;
      reply({ ok: true });
    })();
  }
  else if (m.type === "outbox-state") {
    (async () => {
      let waiting = 0, unsent = 0;
      for (const k of await AL.store.keys()) if (String(k).startsWith("out:")) { waiting++; if (!(await AL.store.get(k)).sent) unsent++; }
      reply({ waiting, unsent });
    })();
  }
  else if (m.type === "state") reply({ unlocked: !!IX, made_at: IX && IX.made_at, editing: IX ? EDITING : "none" });
  else if (m.type === "get-key") reply({ key: IX ? KEY : null });
});

// after the phone stopped this worker, the key is asked back from an open Aangan page (it keeps it in memory)
// the PC's dictionary.national_id: the 10 digits of a National ID number (NIN), or "" when it is not one
function ninDigits(raw) {
  const d = String(raw || "").trim().replace(/[०-९]/g, (c) => String(c.charCodeAt(0) - 0x0966)).replace(/[\s\-./]/g, "");
  return /^\d{10}$/.test(d) ? d : "";
}
function ask(client, msg, ms = 4000) {
  return new Promise((res) => {
    if (!client) return res(null);
    const ch = new MessageChannel(); const t = setTimeout(() => res(null), ms);
    ch.port1.onmessage = (e) => { clearTimeout(t); res(e.data); };
    client.postMessage(msg, [ch.port2]);
  });
}
// the open Aangan screen that can help (it answers "ping"): the one that asked, else any other open one
async function helper(clientId, skipId) {
  const all = await self.clients.matchAll({ type: "window" });
  const own = clientId ? all.filter((c) => c.id === clientId) : [];
  for (const c of [...own, ...all.filter((c) => c.id !== clientId && c.id !== skipId)]) {
    const r = await ask(c, { type: "ping" }, 700);
    if (r && r.bridge) return c;
  }
  return null;
}
async function ready(clientId, skipId) {
  if (IX) return true;
  const client = await helper(clientId, skipId);
  const got = await ask(client, { type: "need-key" });
  if (got && got.key) { try { await load(got.key); return true; } catch (e) { return false; } }
  return false;
}

const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
const html = (body, status = 200) => new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font:17px/1.5 system-ui,sans-serif;padding:24px;max-width:640px;margin:auto;background:#f7f4ea;color:#1b2419">${body}<p><a href="/" target="_top" style="color:#1d5a24">← Back to Aangan</a></p>`,
  { status, headers: { "Content-Type": "text/html; charset=utf-8" } });
function kind(bytes) {
  return bytes[0] === 0x25 && bytes[1] === 0x50 ? "application/pdf" : bytes[0] === 0x89 ? "image/png" : bytes[0] === 0x52 ? "image/webp" : "image/jpeg";
}

async function paper(ref, clientId, skipId) {
  const f = IX.files[ref];
  if (!f) return null;
  const client = await helper(clientId, skipId);
  if (!client) return "sign-in";
  const got = await ask(client, { type: "fetch-file", id: typeof f === "string" ? f : f.id }, 60000);
  if (got?.linkOnly) return "folder-needed";
  if (!got || got.needCode) return "sign-in";
  if (!got.bytes) return null;
  const bytes = new Uint8Array(await AL.unseal(KEY, got.bytes, got.name.replace(/\.aan$/, "")));
  return new Response(bytes, { headers: { "Content-Type": kind(bytes), "Cache-Control": "no-store" } });
}

// ---------------- the live demo ----------------
const isDemoApp = (u) => /^\/demo\/app(\/|$)/.test(new URL(u).pathname);
async function demoHelper(clientId) {
  const all = (await self.clients.matchAll({ type: "window" })).filter((c) => isDemoApp(c.url));
  for (const c of [...all.filter((c) => c.id === clientId), ...all.filter((c) => c.id !== clientId)]) {
    const r = await ask(c, { type: "ping" }, 1500);
    if (r && r.demo) return c;
  }
  return null;
}
async function demoAnswer(req, url, clientId) {
  const client = await demoHelper(clientId);
  if (!client) return json({ errors: ["The demo is not open: start it again from the sign-in page."] }, 503);
  const headers = {};
  for (const h of ["Content-Type", "X-Admin-Token"]) if (req.headers.get(h)) headers[h] = req.headers.get(h);
  const body = req.method === "POST" ? await req.text() : "";
  const r = await ask(client, { type: "demo", method: req.method, path: url.pathname + url.search, headers, body }, 180000);
  if (!r) return json({ errors: ["The demo did not answer in time."] }, 504);
  return new Response(r.body, { status: r.status, headers: { "Content-Type": r.type, "Cache-Control": "no-store" } });
}
async function fromDemo(clientId) {  // a request made by the demo's screens (or a paper they opened in a new tab)
  if (!clientId) return false;
  const c = await self.clients.get(clientId);
  return !!(c && isDemoApp(c.url));
}

async function answer(req, url, clientId, skipId) {
  const parts = url.pathname.split("/").filter(Boolean);
  if (req.mode === "navigate" && isDemoApp(url.href)) {   // the demo's screens are the clinic PC's own index.html
    return fetch("/").then((r) => (r.ok ? r : caches.match("/"))).catch(() => caches.match("/"));
  }
  if (await fromDemo(clientId)) return demoAnswer(req, url, clientId);
  if (!IX && !(await AL.store.get("index"))) {  // never received a clinic's copy
    if (req.mode === "navigate" && !["page", "photo", "doc"].includes(parts[0])) return Response.redirect("/welcome/?launch", 302);
    return demoAnswer(req, url, clientId);       // e.g. a demo paper opened in a new tab
  }
  if (!(await ready(clientId, skipId))) {
    if (req.mode === "navigate") return Response.redirect("/remote/", 302);
    return json({ errors: ["Aangan is locked on this device."] }, 401);
  }
  if (req.method !== "GET") return saveHere(req, url.pathname, clientId, skipId);
  if (parts[0] === "api") {
    const path = "/" + parts.join("/");
    if (path === "/api/session") return json({ required: false, copy_read_only: (await AL.store.get("mirror-source")) === "link", user: ACTOR ||
      (IX.api?.remote_grants === null ? null : { role: "read_only", display_name: "Read-only copy" }) });
    if (parts[1] === "reports") {
      if (!["doctor", "owner"].includes(ACTOR?.role)) return json({ errors: ["Reports are for doctors and the clinic owner."] }, 403);
      if (path === "/api/reports/questions") return json(IX.api[path] || []);
      if (path !== "/api/reports/run" || !IX.api.report_data) return json({ errors: ["Use the clinic PC for this report action."] }, 404);
      let options;
      try { options = JSON.parse(url.searchParams.get("r") || "{}"); } catch { return json({ errors: ["Invalid report request."] }, 400); }
      const labels = Object.fromEntries((IX.api["/api/forms"] || []).map((f) => [f.name, f.label_en]));
      const reply = await ask(await helper(clientId, skipId), { type: "report", args: [IX.api.report_data, options, IX.api["/api/concepts"], labels] }, 180000);
      return reply?.body ? json(reply.body) : json({ errors: [reply?.error || "The report could not be opened."] }, 400);
    }
    if (path === "/api/search") {
      const q = url.searchParams.get("q") || "", cat = url.searchParams.get("cat");
      const res = AS.search(IX, q, cat);
      for (const result of res) {
        const photo = IX.patients[result.id]?.photos?.[0];
        if (photo && THUMB_BY_PHOTO[photo]) result.photo = photo;
      }
      if (!cat || cat === "patient") {  // new patients saved here, until the clinic PC takes them in
        const words = q.toLowerCase().split(/\s+/).filter(Boolean);
        for (const n of Object.values(await pendingNotes())) {
          const p = n.path === "/api/encounter" && !n.body.patient_key ? newPatientPage(n).patient : null;
          if (p && words.length && words.every((w) => `${p.name || ""} ${p.phones || ""}`.toLowerCase().includes(w)))
            res.unshift({ id: p.id, name: p.name, phones: p.phones, address: p.address, n_visits: 0, score: 99,
              match_field: "New", match_html: "saved on this phone · waiting for the clinic PC" });
        }
      }
      return json(res);
    }
    if (path === "/api/pending") {
      const out = [];
      for (const n of Object.values(await pendingNotes())) {
        const key = keyOf(n), pid = pidOf(key);
        const name = key && key.startsWith("pending:") ? (newPatientPage((await pendingNotes())[key.slice(8)] || n).patient.name) : pid && IX.patients[pid] ? IX.patients[pid].patient.name : "";
        out.push(Object.assign(summary(n), { patient_id: pid, name }));
      }
      return json(out.sort((a, b) => a.made_at.localeCompare(b.made_at)));
    }
    if (parts[1] === "patient" && parts[2] && parts[2][0] === "n") {
      const n = (await pendingNotes())[parts[2].slice(1)];
      if (!n) return json({ error: "This new patient is on the clinic PC now: search for the name." }, 404);
      const d = newPatientPage(n);
      d.pending = await pendingFor(d.patient.key);
      return json(d);
    }
    if (parts[1] === "patient" && IX.patients[parts[2]]) {
      const d = Object.assign({}, IX.patients[parts[2]]);
      d.criteria_heading = IX.criteria_heading;
      if (d.photos?.length) {
        const available = d.photos.filter((photo) => IX.files?.["photo:" + photo]);
        d.missing_photo_count = d.photos.length - available.length;
        d.photos = available;
      }
      d.pending = await pendingFor(d.patient.key);
      return json(d);
    }
    if (path === "/api/status") {  // the PC's settings as at the last Sync (clinic name, facility code, version), with this copy's own counts
      const pc = (IX.api && IX.api["/api/status"]) || {};
      return json(Object.assign({}, pc, { clinic_name: pc.clinic_name || "", clinic_prefix: pc.clinic_prefix || "",
        google_account: pc.google_account || "", patients: Object.keys(IX.patients).length, synced_copy: IX.made_at }));
    }
    if (path === "/api/national-id") {  // the PC's entries.national_id_owners, from the copy's search lines
      const nin = ninDigits(url.searchParams.get("n")), except = url.searchParams.get("key") || "", same = [];
      for (const [pid, rows] of Object.entries((nin && IX.search) || {})) {
        const d = IX.patients[pid];
        if (d && d.patient.key !== except && rows.some((r) => r[0] === "National ID" && r[1] === nin))
          same.push({ patient_id: +pid, name: d.patient.name, clinic_id: d.clinic_id ?? null });
      }
      return json({ same });
    }
    if (IX.api && path in IX.api) return json(IX.api[path]);
    if (path === "/api/drugs") {  // the PC's own medicine suggestions, made by its Python in the open screen
      const q = url.searchParams.get("q") || "";
      if (q.trim().length < 2) return json([]);
      const reply = await ask(await helper(clientId, skipId), { type: "drugs", q }, 60000);
      return json(Array.isArray(reply?.body) ? reply.body : []);
    }
    return json({ error: "not on the phone" }, 404);
  }
  if (["page", "photo", "doc"].includes(parts[0]) && /^\d+$/.test(parts[1])) {
    if (parts[0] === "photo" && url.searchParams.has("s")) {
      const thumbnail = THUMB_BY_PHOTO[parts[1]];
      if (!thumbnail) return new Response(null, { status: 204 });
      const bytes = Uint8Array.from(atob(thumbnail), (char) => char.charCodeAt(0));
      return new Response(bytes, { headers: { "Content-Type": kind(bytes), "Cache-Control": "no-store" } });
    }
    const r = await paper(parts[0] + ":" + parts[1], clientId, skipId);
    if (r === "folder-needed") return req.destination === "image" ? new Response(null, { status: 204 })
      : html("<p>Choose the synced mirror folder to open papers and photos.</p>");
    if (r === "sign-in") return req.destination === "image" ? new Response("", { status: 204 })
      : html("<p>To open papers here, this device needs the newest code from the clinic PC. Go back, tap <b>⋯</b> → <b>Lock</b> → <b>Scan a new code</b>, and scan the device code on the clinic PC (Sync → Show the device code).</p>");
    return r || html("<p>This paper was not in the last sync.</p>", 404);
  }
  return null;
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;                     // Google: never touched here
  const p = url.pathname;
  if (e.request.mode === "navigate" && p === "/welcome/") {
    e.respondWith(fetch(e.request).catch(() => caches.match("/welcome/")));
    return;
  }
  const ours = p.startsWith("/api/") || /^\/(page|photo|doc)\//.test(p) ||
    (e.request.mode === "navigate" && (p === "/" || p === "/index.html" || isDemoApp(e.request.url)));
  if (ours) {
    e.respondWith((async () => {
      const r = await answer(e.request, url, e.clientId, e.resultingClientId);
      if (r) return r;
      return fetch(e.request).catch(() => caches.match("/"));    // the screens themselves
    })());
    return;
  }
  // the app's own files: the newest when online, the kept copy when not
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok && e.request.method === "GET") { const c = r.clone(); caches.open(SHELL).then((x) => x.put(e.request, c)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
