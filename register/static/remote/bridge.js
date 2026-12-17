/* Aangan on a phone or notebook: loaded into the clinic's own screens (index.html) when they run here.
 * It keeps the unlocked key in this page's memory for the service worker, fetches papers from Google Drive when
 * the worker asks, and adds a ⋯ menu in the corner: Get the latest sync, Sign in to Google (for papers),
 * what is waiting for the clinic PC, and Lock. It locks by itself after 10 minutes away.
 */
"use strict";
(function () {
  const LOCK_AFTER_MS = 10 * 60 * 1000;
  let KEY = null;
  let reportWorker;
  let reportId = 0;
  function report(args, reply, extra) {
    reportWorker ||= new Worker("/remote/report-worker.js", { type: "module" });
    const id = ++reportId;
    const done = ({ data }) => {
      if (data.id !== id) return;
      reportWorker.removeEventListener("message", done);
      reply(data);
    };
    reportWorker.addEventListener("message", done);
    reportWorker.postMessage({ id, args, ...extra });
  }
  const sw = navigator.serviceWorker;
  const tell = (msg) => new Promise((res) => {
    if (!sw.controller) return res({});
    const ch = new MessageChannel(); ch.port1.onmessage = (e) => res(e.data); sw.controller.postMessage(msg, [ch.port2]);
  });

  sw.addEventListener("message", async (e) => {
    const m = e.data || {}, reply = (x, t) => e.ports[0] && e.ports[0].postMessage(x, t || []);
    if (m.type === "ping") return reply({ bridge: true });
    if (m.type === "need-key") return reply({ key: KEY });
    if (m.type === "flush") { reply({ ok: true }); return flush(); }
    if (m.type === "report") return report(m.args, reply);
    if (m.type === "drugs") return report(null, reply, { type: "drugs", q: m.q });
    if (m.type === "check") return report(m.args, reply, { type: "check" });
    if (m.type === "fetch-file") {
      if (AD.mode() === "link") return reply({ linkOnly: true });
      if (!AD.ready()) { showSignIn(true); return reply({ needSignIn: true }); }
      try {
        const name = await AD.drive.name(m.id), bytes = await AD.drive.file(m.id);
        reply({ name, bytes }, [bytes]);
      } catch (x) {
        if (x.needSignIn) showSignIn(true);
        reply({ needSignIn: !!x.needSignIn });
      }
    }
  });

  // saves made here, locked, go to the outbox folder in Google Drive for the clinic PC
  let flushing = null, again = false;
  function flush() {
    if (flushing) { again = true; return flushing; }
    flushing = (async () => {
      do {
        again = false;
        const st = await tell({ type: "unsent" });
        if (!(st.notes && st.notes.length && st.folder && AD.ready())) break;
        for (const n of st.notes) {
          try { await AD.drive.put(n.id + ".aan", n.sealed, st.folder); await tell({ type: "sent", id: n.id }); }
          catch (x) { if (x.needSignIn) showSignIn(); again = false; break; }
        }
      } while (again);
    })().finally(() => { flushing = null; showWaiting(); });
    return flushing;
  }
  const waitLink = Object.assign(document.createElement("a"), { href: "#pending" });
  async function showWaiting() {
    const st = await tell({ type: "outbox-state" });
    const words = !st.waiting ? "" : `${st.waiting} change${st.waiting > 1 ? "s" : ""} waiting for the clinic PC` +
      (st.unsent ? ` (${st.unsent} not sent yet${AD.ready() ? "" : ": sign in to Google"})` : "");
    waitLink.textContent = words;
    waitNote.textContent = words;
  }
  function lock() { reportWorker?.terminate(); tell({ type: "lock" }).finally(() => location.replace("/remote/")); }

  // the phone's few extras, in one ⋯ menu in the corner; a line under the search box only when something needs doing
  const menu = Object.assign(document.createElement("div"), { className: "rmenu" });
  const menuBtn = Object.assign(document.createElement("button"), { className: "rmenu-btn", textContent: "⋯", title: "Menu" });
  menuBtn.setAttribute("aria-label", "Menu");
  menuBtn.setAttribute("aria-controls", "remote-menu-links");
  const list = Object.assign(document.createElement("div"), { className: "rmenu-list", id: "remote-menu-links" });
  const info = Object.assign(document.createElement("div"), { className: "rm-info" });
  const signBtn = Object.assign(document.createElement("button"), { textContent: "Sign in to Google" });
  const syncBtn = Object.assign(document.createElement("button"), { textContent: "Get the latest sync" });
  const folderBtn = Object.assign(document.createElement("button"), { textContent: "Choose mirror folder", hidden: true });
  const lockBtn = Object.assign(document.createElement("button"), { textContent: "Lock" });
  // Aangan as an app on the home screen, with the tree icon, opening in its own window (like Edge/Chrome on the PC)
  const installBtn = Object.assign(document.createElement("button"), { textContent: "Add Aangan to the home screen" });
  const standalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const iPhone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  let installEvent = null;
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; showInstall(); });
  window.addEventListener("appinstalled", () => { installEvent = null; showInstall(); });
  function showInstall() { installBtn.style.display = !standalone() && (installEvent || iPhone) ? "" : "none"; }
  installBtn.addEventListener("click", async () => {
    if (installEvent) { installEvent.prompt(); await installEvent.userChoice; installEvent = null; showInstall(); return; }
    note.textContent = iPhone ? "In Safari: tap Share (the square with the arrow) → Add to Home Screen → Add. Then open Aangan from the home screen and add this phone once more there: an iPhone keeps home-screen apps apart from Safari."
      : "In the browser menu (⋮): Add to Home screen, or Install app.";
  });
  showInstall();
  list.append(info, syncBtn, folderBtn, signBtn, waitLink, installBtn, lockBtn);
  menu.append(menuBtn, list);
  function menuOpen(open, restoreFocus = false) {
    menu.classList.toggle("open", open);
    menuBtn.setAttribute("aria-expanded", String(open));
    if (restoreFocus) menuBtn.focus();
  }
  menuOpen(false);
  menuBtn.addEventListener("click", (e) => { e.stopPropagation(); menuOpen(!menu.classList.contains("open")); });
  document.addEventListener("click", (e) => { if (!menu.contains(e.target)) menuOpen(false); });
  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu.classList.contains("open")) menuOpen(false, true);
  });
  list.addEventListener("click", (e) => { if (e.target.closest("button, a") && e.target !== syncBtn) menuOpen(false); });
  const noteLine = Object.assign(document.createElement("div"), { className: "rnote" });
  const note = Object.assign(document.createElement("span"), {});
  const copyLine = Object.assign(document.createElement("span"), {});
  const waitNote = Object.assign(document.createElement("a"), { href: "#pending" });
  noteLine.append(copyLine, note, waitNote);
  function showInfo() {
    const s = window.AANGAN_STATUS;
    if (s && s.synced_copy) {
      const date = typeof fmtDate === "function" ? fmtDate(s.synced_copy.slice(0, 10)) : s.synced_copy.slice(0, 10);
      copyLine.textContent = `Copy from the clinic PC, ${date}, ${s.synced_copy.slice(11, 16)}`;
      info.textContent = `${s.patients} patients · records as of ${date}, ${s.synced_copy.slice(11, 16)}`;
    }
  }
  window.addEventListener("aangan-status", showInfo);
  function showSignIn(nudge) {
    signBtn.style.display = AD.mode() !== "google" || AD.ready() ? "none" : "";
    folderBtn.hidden = AD.mode() !== "folder" || !window.showDirectoryPicker;
    if (nudge && !AD.ready()) note.textContent = "Papers need Google sign-in.";
  }
  signBtn.addEventListener("click", async () => {
    try { await AD.signIn(); note.textContent = ""; showSignIn(); flush(); window.dispatchEvent(new HashChangeEvent("hashchange")); }
    catch (x) { note.textContent = x.message; }
  });
  syncBtn.addEventListener("click", async () => {
    menuOpen(false);
    syncBtn.disabled = true; note.textContent = "Fetching the latest sync…";
    try {
      if (AD.mode() === "link" && !AD.ready()) {
        const url = prompt("Enter the direct HTTPS link to index.aan");
        if (!url) { note.textContent = ""; syncBtn.disabled = false; return; }
        await AD.chooseLink(url);
      }
      if (AD.mode() === "folder" && !AD.ready()) await AD.chooseFolder();
      await AD.signIn();
      await flush();  // what was saved here goes first, so the PC can take it in
      if (!(await AD.downloadIndex(KEY))) throw new Error("No synced copy found.");
      await tell({ type: "unlock", key: KEY });
      location.reload();
    } catch (x) { note.textContent = x.message; syncBtn.disabled = false; showSignIn(); }
  });
  folderBtn.addEventListener("click", async () => {
    try { await AD.chooseFolder(); syncBtn.click(); }
    catch (error) { if (error.name !== "AbortError") note.textContent = error.message; }
  });
  lockBtn.addEventListener("click", lock);

  let away = 0, idle = null;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) away = Date.now(); else if (away && Date.now() - away > LOCK_AFTER_MS) lock();
  });
  ["pointerdown", "keydown", "scroll"].forEach((ev) => document.addEventListener(ev, () => {
    clearTimeout(idle); idle = setTimeout(lock, LOCK_AFTER_MS);
  }, { passive: true, capture: true }));

  async function start() {
    document.body.append(menu);
    const row = document.querySelector("header .qrow");
    if (row) row.after(noteLine);
    showInfo();
    const st = await new Promise((res) => {
      if (!sw.controller) return res({});
      const ch = new MessageChannel(); ch.port1.onmessage = (e) => res(e.data);
      sw.controller.postMessage({ type: "get-key" }, [ch.port2]);
    });
    if (!st.key) return lock();
    KEY = st.key;
    await AD.restoreSource();
    AD.loadGoogle().catch(() => {});
    showSignIn();
    flush();
    // an editing code this copy does not know yet: the screens are read-only until the newer copy arrives
    if ((await tell({ type: "state" })).editing === "waiting")
      note.textContent = "Your editing code is waiting for the clinic PC: click Sync now there, then choose Get the latest sync in the ⋯ menu.";
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
