/* Aangan on a phone or notebook: the clinic's own Google Drive, drive.file only.
 * Used by the enrol page and by the screens' helper; the service worker asks the open page for files.
 * The pass to the clinic's Google Drive comes in the code scanned from the clinic PC, kept locked with the clinic key:
 * the clinic's own Google sign-in file and the lasting access the clinic PC got when it connected. Nobody signs in to
 * Google on the phone, and no sign-in belongs to anyone but the clinic.
 * Tests put a pretend Drive in window.AANGAN_DRIVE.
 */
"use strict";
var AD = (function () {
  const TOKEN_URL = "https://oauth2.googleapis.com/token";
  const CLIENT_TAIL = ".apps.googleusercontent.com";
  const NEED_CODE = "This device has no pass to the clinic's Google Drive yet. On the clinic PC: Sync → Show the device code. " +
    "Here: ⋯ → Lock → Scan a new code.";
  const PASS_ENDED = "The clinic's Google Drive pass on this device no longer works. On the clinic PC: Sync → Show the device code. " +
    "Here: ⋯ → Lock → Scan a new code.";
  let TOKEN = null, TOKEN_EXP = 0, PASS = null;
  let mode = "google", folder = null, shared = null;
  try {  // an access lasts an hour; kept for this browser tab only, never on disk
    const t = JSON.parse(sessionStorage.getItem("aangan-gtoken") || "null");
    if (t && t.exp > Date.now()) { TOKEN = t.token; TOKEN_EXP = t.exp; }
  } catch (e) {}

  // the pass, as the code on the clinic PC carries it: client ID, client secret and refresh token, one per line
  function readPass(text) {
    let lines = [];
    try {
      if (!/^[A-Za-z0-9_-]{20,}$/.test(text)) throw new Error();
      const b = text.replace(/-/g, "+").replace(/_/g, "/");
      lines = new TextDecoder().decode(Uint8Array.from(atob(b + "=".repeat((4 - b.length % 4) % 4)), (c) => c.charCodeAt(0))).split("\n");
    } catch (e) { lines = []; }
    if (lines.length !== 3 || lines.some((line) => !line || /\s/.test(line))) throw new Error("That device code is incomplete.");
    const [id, secret, refresh] = lines;
    return { id: id.includes(".") ? id : id + CLIENT_TAIL, secret, refresh };
  }
  const forget = () => { TOKEN = null; TOKEN_EXP = 0; try { sessionStorage.removeItem("aangan-gtoken"); } catch (e) {} };
  async function keepPass(key, text) {
    const pass = readPass(text);
    await AL.store.put("drive-pass", await AL.seal(key, new TextEncoder().encode(text), "drive-pass"));
    PASS = pass;
    forget();
  }
  async function openPass(key) {
    const sealed = await AL.store.get("drive-pass");
    PASS = sealed ? readPass(new TextDecoder().decode(await AL.unseal(key, sealed, "drive-pass"))) : null;
    return Boolean(PASS);
  }
  const hasPass = () => Boolean(PASS);
  // a new hour of access from the pass, straight from Google; no window opens
  async function renew() {
    if (!PASS) throw Object.assign(new Error(NEED_CODE), { needCode: true });
    let r;
    try {
      r = await fetch(TOKEN_URL, {
        method: "POST", credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ client_id: PASS.id, client_secret: PASS.secret, refresh_token: PASS.refresh, grant_type: "refresh_token" }),
      });
    } catch (e) { throw new Error("Google Drive could not be reached. Is there internet?"); }
    const body = await r.json().catch(() => ({}));
    if (!r.ok || !body.access_token) {
      if (["invalid_grant", "invalid_client", "unauthorized_client"].includes(body.error))
        throw Object.assign(new Error(PASS_ENDED), { needCode: true });
      throw new Error(`Google Drive said ${r.status}.`);
    }
    TOKEN = body.access_token;
    TOKEN_EXP = Date.now() + ((Number(body.expires_in) || 3600) - 60) * 1000;
    try { sessionStorage.setItem("aangan-gtoken", JSON.stringify({ token: TOKEN, exp: TOKEN_EXP })); } catch (e) {}
    return TOKEN;
  }
  const token = () => (TOKEN && Date.now() < TOKEN_EXP ? Promise.resolve(TOKEN) : renew());
  const ready = () => hasPass();
  // the source is ready to use: the folder or link is chosen, or Google Drive answers with the pass
  function signIn(source = mode) {
    if (source === "folder") return folder ? Promise.resolve() : Promise.reject(new Error("Choose the mirror folder again."));
    if (source === "link") return shared ? Promise.resolve() : Promise.reject(new Error("Enter the shared link again to refresh the copy."));
    if (window.AANGAN_DRIVE) return Promise.resolve("pretend");  // tests
    return token();
  }
  async function send(url, options = {}) {
    for (let attempt = 0; ; attempt++) {
      const r = await fetch(url, { ...options, headers: { ...(options.headers || {}), Authorization: "Bearer " + await token() } });
      if (r.status === 401 && attempt === 0) { forget(); continue; }  // the hour ran out early: renew once
      if (r.status === 401) throw Object.assign(new Error(PASS_ENDED), { needCode: true });
      if (!r.ok) throw new Error(`Google Drive said ${r.status}.`);
      return r;
    }
  }
  const call = (url) => send(url);
  const real = {
    ready,
    async byName(name) {
      const q = encodeURIComponent(`name='${name}' and trashed=false`);
      const list = await (await call(`https://www.googleapis.com/drive/v3/files?q=${q}&fields=files(id)&orderBy=modifiedTime desc`)).json();
      if (!list.files || !list.files.length) return null;
      return (await call(`https://www.googleapis.com/drive/v3/files/${list.files[0].id}?alt=media`)).arrayBuffer();
    },
    async name(id) { return (await (await call(`https://www.googleapis.com/drive/v3/files/${id}?fields=name`)).json()).name; },
    async file(id) { return (await call(`https://www.googleapis.com/drive/v3/files/${id}?alt=media`)).arrayBuffer(); },
    // a locked note for the clinic PC, into the outbox folder the PC made
    async put(name, bytes, parent) {
      const form = new FormData();
      form.append("metadata", new Blob([JSON.stringify({ name, parents: [parent] })], { type: "application/json" }));
      form.append("file", new Blob([bytes], { type: "application/octet-stream" }));
      const r = await send("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",
        { method: "POST", body: form });
      return (await r.json()).id;
    },
  };
  function parts(ref) {
    const path = ref.replace(/^Aangan mirror\//, "");
    if (!/^(?:[a-z0-9_.-]+\/)*[a-z0-9_.-]+$/.test(path) || path.split("/").some((p) => p === "." || p === ".."))
      throw new Error("That file is outside the mirror folder.");
    return path.split("/");
  }
  async function localFile(ref) {
    const path = parts(ref), name = path.pop();
    let dir = folder;
    for (const component of path) dir = await dir.getDirectoryHandle(component);
    return dir.getFileHandle(name);
  }
  const local = {
    ready: () => Boolean(folder),
    async file(ref) { return (await (await localFile(ref)).getFile()).arrayBuffer(); },
    async byName(name) { return this.file(name); },
    async name(ref) { return parts(ref).at(-1); },
    async put(name, bytes, parent) {
      const path = parts(parent), filename = parts(name);
      if (path.length !== 1 || path[0] !== "outbox" || filename.length !== 1 || !/^[0-9a-f]{32}\.aan$/.test(name))
        throw new Error("That note does not belong in the mirror outbox.");
      const dir = await folder.getDirectoryHandle("outbox");
      const handle = await dir.getFileHandle(name, { create: true });
      const writable = await handle.createWritable();
      try { await writable.write(bytes); await writable.close(); }
      catch (error) { await writable.abort().catch(() => {}); throw error; }
    },
  };
  const link = {
    ready: () => Boolean(shared),
    async byName(name) {
      if (name !== "index.aan" || !shared) return null;
      const r = await fetch(shared, { credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store" });
      if (!r.ok) throw new Error("The shared file could not be downloaded. Use a direct download link or choose the synced folder.");
      return r.arrayBuffer();
    },
    async name() { throw new Error("Choose the synced folder to open papers."); },
  };
  async function restoreSource() {
    mode = (await AL.store.get("mirror-source")) || "google";
    if (mode === "folder") folder = await AL.store.get("mirror-directory");
  }
  async function chooseFolder() {
    let selected = await window.showDirectoryPicker({ mode: "readwrite" });
    if (selected.name !== "Aangan mirror") selected = await selected.getDirectoryHandle("Aangan mirror");
    await selected.getFileHandle("index.aan");
    await AL.store.put("mirror-directory", selected);
    folder = selected;
    await selectSource("folder");
  }
  async function chooseLink(text) {
    const url = new URL(text);
    if (url.protocol !== "https:" || url.username || url.password) throw new Error("Use a direct HTTPS link to index.aan.");
    if (["www.dropbox.com", "dropbox.com"].includes(url.hostname)) url.searchParams.set("dl", "1");
    if (["onedrive.live.com", "1drv.ms"].includes(url.hostname) || url.hostname.endsWith(".sharepoint.com"))
      url.searchParams.set("download", "1");
    shared = url.href;
    await selectSource("link");
  }
  async function selectSource(value) {
    if (value === "google") await AL.store.del("mirror-source");
    else await AL.store.put("mirror-source", value);
    mode = value;
  }
  async function downloadIndex(key) {
    if (mode === "google" && !PASS) await openPass(key);
    const sealed = await api.drive.byName("index.aan");
    if (!sealed) return false;
    const index = await AL.openJson(key, sealed, "index");
    if (index.thumbs_digest && mode !== "link") {
      const cached = await AL.store.get("thumbs");
      let ready = cached?.digest === index.thumbs_digest;
      try {
        const name = /^thumbs-[0-9a-f]{32}\.aan$/.test(index.thumbs_file) ? index.thumbs_file : "thumbs.aan";
        const thumbnails = await api.drive.byName(name);
        if (thumbnails) {
          const bytes = await AL.gunzip(await AL.unseal(key, thumbnails, "thumbs"));
          const digest = [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))]
            .map((value) => value.toString(16).padStart(2, "0")).join("");
          if (digest === index.thumbs_digest) {
            await AL.store.put("thumbs", { digest, sealed: thumbnails });
            ready = true;
          }
        }
      } catch (error) { /* The provider might still be publishing the thumbnail file. */ }
      if (!ready && await AL.store.get("index"))
        throw new Error("The new thumbnails are still arriving. Aangan kept the previous copy.");
    }
    await AL.store.put("index", sealed);
    return true;
  }
  const api = { downloadIndex, signIn, keepPass, openPass, hasPass, restoreSource, chooseFolder, chooseLink, selectSource, mode: () => mode,
    get drive() { return mode === "folder" ? local : mode === "link" ? link : window.AANGAN_DRIVE || real; },
    ready: () => api.drive.ready(),
  };
  return api;
})();
