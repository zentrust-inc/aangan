/* Aangan on a phone or notebook: the clinic's own Google Drive, drive.file only.
 * Used by the enrol page and by the screens' helper; the service worker asks the open page for files.
 * Tests put a pretend Drive in window.AANGAN_DRIVE.
 */
"use strict";
var AD = (function () {
  const CLIENT_ID = "453582197207-215lmm4kmrscj72mvcs51njds32ebg8t.apps.googleusercontent.com";
  const SCOPE = "https://www.googleapis.com/auth/drive.file";
  let TOKEN = null, TOKEN_EXP = 0, GIS = null;
  try {  // a sign-in lasts an hour; kept for this browser tab only, never on disk
    const t = JSON.parse(sessionStorage.getItem("aangan-gtoken") || "null");
    if (t && t.exp > Date.now()) { TOKEN = t.token; TOKEN_EXP = t.exp; }
  } catch (e) {}

  function loadGoogle() {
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
  function signIn() {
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
  const drive = (typeof window !== "undefined" && window.AANGAN_DRIVE) || real;
  async function downloadIndex(key) {
    const sealed = await drive.byName("index.aan");
    if (!sealed) return false;
    const index = await AL.openJson(key, sealed, "index");
    if (index.thumbs_digest) {
      const cached = await AL.store.get("thumbs");
      let ready = cached?.digest === index.thumbs_digest;
      try {
        const thumbnails = await drive.byName("thumbs.aan");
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
  return { loadGoogle, signIn, ready: () => (drive.ready ? drive.ready() : ready()), drive, downloadIndex };
})();
