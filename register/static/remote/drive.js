/* Aangan on a phone or notebook: the clinic's own Google Drive, drive.file only.
 * Used by the enrol page and by the screens' helper; the service worker asks the open page for files.
 * Tests put a pretend Drive in window.AANGAN_DRIVE.
 */
"use strict";
var AD = (function () {
  const CLIENT_ID = "453582197207-215lmm4kmrscj72mvcs51njds32ebg8t.apps.googleusercontent.com";
  const SCOPE = "https://www.googleapis.com/auth/drive.file";
  let TOKEN = null, TOKEN_EXP = 0, GIS = null;
  let mode = "google", folder = null, shared = null;
  try {  // a sign-in lasts an hour; kept for this browser tab only, never on disk
    const t = JSON.parse(sessionStorage.getItem("aangan-gtoken") || "null");
    if (t && t.exp > Date.now()) { TOKEN = t.token; TOKEN_EXP = t.exp; }
  } catch (e) {}

  function loadGoogle(source = mode) {
    if (source !== "google" || window.AANGAN_DRIVE) return Promise.resolve();
    if (GIS) return GIS;
    GIS = new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = "https://accounts.google.com/gsi/client"; s.async = true;
      s.onload = res; s.onerror = () => { GIS = null; rej(new Error("Google sign-in could not load. Is there internet?")); };
      document.head.append(s);
    });
    return GIS;
  }
  const ready = () => !!TOKEN && Date.now() < TOKEN_EXP;
  // call straight from a tap, so the Google window may open
  function signIn(source = mode) {
    if (source === "folder") return folder ? Promise.resolve() : Promise.reject(new Error("Choose the mirror folder again."));
    if (source === "link") return shared ? Promise.resolve() : Promise.reject(new Error("Enter the shared link again to refresh the copy."));
    if (window.AANGAN_DRIVE) return Promise.resolve("pretend");  // tests
    if (ready()) return Promise.resolve(TOKEN);
    return new Promise((res, rej) => {
      if (!(window.google && google.accounts && google.accounts.oauth2)) return rej(new Error("Google sign-in is still loading. Try again in a moment."));
      const c = google.accounts.oauth2.initTokenClient({
        client_id: CLIENT_ID, scope: SCOPE,
        callback: (r) => {
          if (r.error) return rej(new Error("Google sign-in: " + r.error));
          TOKEN = r.access_token; TOKEN_EXP = Date.now() + (r.expires_in - 60) * 1000;
          try { sessionStorage.setItem("aangan-gtoken", JSON.stringify({ token: TOKEN, exp: TOKEN_EXP })); } catch (e) {}
          res(TOKEN);
        },
        error_callback: (e) => rej(new Error(e && e.type === "popup_closed" ? "Google sign-in was closed." : "Google sign-in did not open (allow pop-ups for this app).")),
      });
      c.requestAccessToken({ prompt: "" });
    });
  }
  async function call(url) {
    if (!ready()) throw Object.assign(new Error("Sign in to Google first."), { needSignIn: true });
    const r = await fetch(url, { headers: { Authorization: "Bearer " + TOKEN } });
    if (r.status === 401) { TOKEN = null; throw Object.assign(new Error("Google sign-in ran out."), { needSignIn: true }); }
    if (!r.ok) throw new Error(`Google Drive said ${r.status}.`);
    return r;
  }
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
      if (!ready()) throw Object.assign(new Error("Sign in to Google first."), { needSignIn: true });
      const form = new FormData();
      form.append("metadata", new Blob([JSON.stringify({ name, parents: [parent] })], { type: "application/json" }));
      form.append("file", new Blob([bytes], { type: "application/octet-stream" }));
      const r = await fetch("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",
        { method: "POST", headers: { Authorization: "Bearer " + TOKEN }, body: form });
      if (r.status === 401) { TOKEN = null; throw Object.assign(new Error("Google sign-in ran out."), { needSignIn: true }); }
      if (!r.ok) throw new Error(`Google Drive said ${r.status}.`);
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
  const api = { downloadIndex, loadGoogle, signIn, restoreSource, chooseFolder, chooseLink, selectSource, mode: () => mode,
    get drive() { return mode === "folder" ? local : mode === "link" ? link : window.AANGAN_DRIVE || real; },
    ready: () => api.drive.ready(),
  };
  return api;
})();
