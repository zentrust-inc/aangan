/* Aangan on a phone or notebook: before the screens open. Enrol (the code on the clinic PC, or the recovery
 * key), choose a PIN, fetch the locked copy from Google Drive (with the pass the code carries), and unlock with the PIN. Then the clinic's own
 * screens open (index.html), answered by the service worker from the unlocked copy.
 */
"use strict";
(function () {
  const $ = (s) => document.querySelector(s);
  const el = (tag, attrs = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else e.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
    return e;
  };
  const show = (...kids) => { $("#main").replaceChildren(...kids.flat().filter(Boolean)); window.scrollTo(0, 0); };
  const err = (m) => (m ? el("div", { class: "errors" }, m) : null);

  async function worker() {
    if (!("serviceWorker" in navigator)) throw new Error("This browser cannot run Aangan. Please use Chrome, Edge or Safari 16.4 or newer.");
    const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    await navigator.serviceWorker.ready;
    return reg.active || (await navigator.serviceWorker.ready).active;
  }
  function tell(w, msg) {
    return new Promise((res) => { const ch = new MessageChannel(); ch.port1.onmessage = (e) => res(e.data); w.postMessage(msg, [ch.port2]); });
  }
  // the screens open only once the worker holds the unlocked copy
  async function unlockCopy(key) {
    const w = await worker();
    const r = await tell(w, { type: "unlock", key });
    if (!r.ok) throw new Error(r.error === "no records on this device yet" ? "No records on this device yet." : "The records could not be opened: " + r.error);
    return r;
  }
  async function open(key) {
    await unlockCopy(key);
    location.replace("/");
  }

  async function download(key, btn) {
    btn.disabled = true;
    try {
      if (!(await AD.downloadIndex(key))) throw new Error("No synced copy found yet. On the clinic PC: Sync → Sync now.");
      await open(key);
    } finally { btn.disabled = false; }
  }

  // an iPhone keeps a home-screen app apart from Safari (its own storage): add Aangan to the home screen first,
  // then add this phone from there, so the key is kept where the app will look for it
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const iPhone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  function welcome(e) {
    const first = iPhone && !standalone ? el("section", { class: "first" },
      el("p", {}, el("b", {}, "First, make Aangan an app on this iPhone:")),
      el("p", {}, "Tap ", el("b", {}, "Share"), " (the square with the arrow) → ", el("b", {}, "Add to Home Screen"), " → ", el("b", {}, "Add"),
        ". Then open Aangan from the home screen (the tree icon) and continue there.")) : null;
    show(el("h1", {}, "Welcome"), first, el("section", {},
      el("p", {}, "Aangan on this device shows the clinic PC's register, from the locked copy the PC sends to Google Drive when you click Sync. Only this device, with your PIN, can open it."),
      el("p", {}, "On the clinic PC: Aangan → ", el("b", {}, "Sync"), " → ", el("b", {}, "Show the code to add a phone"), ". Then:"),
      err(e),
      el("div", { class: "row" }, el("button", { class: "btn primary", onclick: () => scan() }, "Scan the code on the clinic PC"),
        el("button", { class: "btn", onclick: typeKey }, "Type the recovery key"))));
  }

  async function scan(onCode = enrolCode, back = welcome) {
    const video = el("video", { class: "scan", playsinline: true, muted: true, autoplay: true });
    let stream, alive = true;
    const stop = () => { alive = false; if (stream) stream.getTracks().forEach((t) => t.stop()); };
    show(el("button", { type: "button", class: "text-action back", onclick: () => { stop(); back(); } }, "← back"), el("h1", {}, "Scan the code"),
      el("section", {}, video, el("div", { class: "muted" }, "Point the camera at the code on the clinic PC.")));
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false }); }
    catch (e) { return back("The camera could not be opened. Allow the camera for this app, or type the code."); }
    video.srcObject = stream;
    const c = document.createElement("canvas"), ctx = c.getContext("2d", { willReadFrequently: true });
    const tick = async () => {
      if (!alive) return;
      if (video.readyState >= 2) {
        c.width = video.videoWidth; c.height = video.videoHeight; ctx.drawImage(video, 0, 0);
        const code = window.jsQR(ctx.getImageData(0, 0, c.width, c.height).data, c.width, c.height);
        if (code && /^aangan:[123]:/.test(code.data)) { stop(); try { return await onCode(code.data); } catch (x) { return back(x.message); } }
      }
      setTimeout(tick, 200);
    };
    tick();
  }

  function typeKey() {
    const t = el("textarea", { class: "i", rows: 3, placeholder: "ABCD EFGH …", autocapitalize: "characters", spellcheck: "false" });
    const box = el("div");
    show(el("button", { type: "button", class: "text-action back", onclick: () => welcome() }, "← back"), el("h1", {}, "Recovery key"),
      el("section", {}, el("p", {}, "Type the device code shown on the clinic PC, or the 13 groups from the printed recovery key for read-only access. " +
        "The recovery key alone opens a synced folder or a shared link; the device code also opens the clinic's Google Drive copy."), t, box,
        el("div", { class: "row" }, el("button", { class: "btn primary", onclick: () => {
          try { enrolCode(t.value); } catch (e) { box.replaceChildren(err(e.message)); }
        } }, "Next"))));
  }

  // "aangan:3:<key>:<editing grant or nothing>:<Google Drive pass>", "aangan:2:<key>:<grant>", "aangan:1:<key>" or the recovery key
  function parseCode(text) {
    const code = text.trim();
    const full = /^aangan:3:([A-Za-z0-9_-]{43}):((?:[0-9a-f]{48}\.[A-Za-z0-9_-]+)?):([A-Za-z0-9_-]{20,})$/.exec(code);
    if (full) return { raw: AL.keyFromText("aangan:1:" + full[1]), grant: full[2] || undefined, pass: full[3] };
    if (code.startsWith("aangan:3:")) throw new Error("That device code is incomplete.");
    const grant = /^aangan:2:([A-Za-z0-9_-]{43}):([0-9a-f]{48}\.[A-Za-z0-9_-]+)$/.exec(code);
    if (code.startsWith("aangan:2:") && !grant) throw new Error("That device code is incomplete.");
    return { raw: AL.keyFromText(grant ? "aangan:1:" + grant[1] : code), grant: grant?.[2] };
  }

  function enrolCode(text) {
    const { raw, grant, pass } = parseCode(text);
    setPin(raw, grant, pass);
  }

  // a newer code from the clinic PC, on a device already set up: an editing code, the Google Drive pass, or both
  async function useCode(key, text) {
    const { raw, grant, pass } = parseCode(text);
    try {
      if (!grant && !pass) throw new Error("On the clinic PC: Sync → Show the device code, and scan the code it shows now.");
      const candidate = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["decrypt"]);
      const check = await AL.seal(key, new Uint8Array([1]), "verify-editing-code");
      try { await AL.unseal(candidate, check, "verify-editing-code"); }
      catch { throw new Error("This code is for a different clinic."); }
      if (grant) await AL.store.put("remote-grant", await AL.seal(key, new TextEncoder().encode(grant), "remote-grant"));
      if (pass) { await AD.keepPass(key, pass); await AD.selectSource("google"); }
    } finally { raw.fill(0); }
    if (pass) {
      try { await AD.downloadIndex(key); } catch (x) { return latestCopy(key, x.message); }
    }
    // the phone's copy may be older than this code: then it does not know the account yet, so get the newest copy
    if ((await unlockCopy(key)).editing === "waiting") return latestCopy(key);
    location.replace("/");
  }

  function newCode(key, error) {
    const field = el("textarea", { class: "i", rows: 3, autocomplete: "off", spellcheck: "false" });
    const message = el("div", { role: "status" }, err(error));
    const back = (e) => newCode(key, e);
    show(el("button", { type: "button", class: "text-action back", onclick: () => lockScreen() }, "← back"),
      el("h1", {}, "Scan a new code"),
      el("section", {}, message,
        el("p", {}, "On the clinic PC: ", el("b", {}, "Sync"), " → ", el("b", {}, "Show the device code"),
          ". The code brings an editing code for a clinic account and the pass to the clinic's Google Drive copy."),
        el("button", { class: "btn", type: "button", onclick: () => scan((text) => useCode(key, text), back) }, "Scan the code"),
        el("label", {}, "Device code", field),
        el("button", { class: "btn primary", type: "button", onclick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try { await useCode(key, field.value); }
          catch (x) { message.replaceChildren(err(x.message)); }
          finally { button.disabled = false; }
        } }, "Use this code")));
  }

  // after an editing code: the copy on this phone was made before the code, so it still opens read-only
  function latestCopy(key, error) {
    const message = el("div", { role: "status" }, err(error));
    if (AD.mode() === "link") {
      return show(el("h1", {}, "Editing code kept"), el("section", {}, message,
        el("p", {}, "This device opens a shared link, and a shared link copy is always read-only. To make changes here, tap ",
          el("b", {}, "Scan a new code"), " on the Locked screen and scan the device code on the clinic PC."),
        el("div", { class: "row" }, el("button", { class: "btn primary", type: "button", onclick: () => open(key) }, "Open read-only"))));
    }
    const get = el("button", { class: "btn primary", type: "button", onclick: async () => {
      get.disabled = true;
      try {
        await AD.signIn();
        if (!(await AD.downloadIndex(key))) throw new Error("No synced copy found yet. On the clinic PC: Sync → Sync now.");
        if ((await unlockCopy(key)).editing === "waiting")
          throw new Error("The copy in Google Drive was made before this editing code. On the clinic PC click Sync now, wait until it finishes, then tap Get the latest sync again.");
        location.replace("/");
      } catch (x) { latestCopy(key, x.message); }
    } }, "Get the latest sync");
    show(el("h1", {}, "Editing code kept"), el("section", {}, message,
      el("p", {}, "The records on this device were copied before this editing code was made, so they still open read-only."),
      el("ol", {}, el("li", {}, "On the clinic PC: ", el("b", {}, "Sync"), " → ", el("b", {}, "Sync now"), ". Wait until it finishes."),
        el("li", {}, "Here: tap ", el("b", {}, "Get the latest sync"), ".")),
      el("div", { class: "row" }, get, el("button", { class: "btn", type: "button", onclick: () => open(key) }, "Open read-only for now"))));
  }

  function setPin(raw, grant, pass) {
    const a = el("input", { class: "i pin", type: "password", inputmode: "numeric", autocomplete: "new-password", maxlength: 8 });
    const b = el("input", { class: "i pin", type: "password", inputmode: "numeric", autocomplete: "new-password", maxlength: 8 });
    const box = el("div");
    const go = el("button", { class: "btn primary", onclick: async () => {
      if (!/^\d{4,8}$/.test(a.value)) return box.replaceChildren(err("The PIN must be 4 to 8 digits."));
      if (a.value !== b.value) return box.replaceChildren(err("The two PINs are not the same."));
      go.disabled = true; go.textContent = "Locking the key…";
      const key = await AL.keepKey(raw, a.value);
      if (grant) await AL.store.put("remote-grant", await AL.seal(key, new TextEncoder().encode(grant), "remote-grant"));
      else await AL.store.del("remote-grant");
      if (!pass) { await AL.store.del("drive-pass"); return connect(key); }
      // the code carried the pass to the clinic's Google Drive: get the records straight away, no second step
      go.textContent = "Getting the records…";
      try {
        await AD.keepPass(key, pass);
        await AD.selectSource("google");
        await download(key, go);
      } catch (x) { connect(key, x.message); }
    } }, "Keep the key on this device");
    show(el("h1", {}, "Choose a PIN"), el("section", {},
      el("p", {}, "Choose a PIN of 4 to 8 digits. Aangan asks for it each time it opens on this device."),
      el("label", {}, "PIN", a), el("label", {}, "Again", b), box, el("div", { class: "row" }, go),
      el("p", { class: "muted" }, `After ${AL.MAX_TRIES} wrong PINs the key is removed from this device, and it has to be scanned again at the clinic.`)));
    a.focus();
  }

  async function connect(key, e) {
    await AD.openPass(key).catch(() => false);
    const google = AD.hasPass() || window.AANGAN_DRIVE ? el("button", { class: "btn primary", onclick: async (event) => {
      const button = event.currentTarget;
      try { await AD.selectSource("google"); await download(key, button); }
      catch (x) { connect(key, x.message); }
    } }, "Get the records from Google Drive") : el("button", { class: "btn primary", onclick: () =>
      scan((text) => useCode(key, text), (x) => connect(key, x)) }, "Scan the code on the clinic PC");
    const folder = window.showDirectoryPicker ? el("button", { class: "btn", onclick: async (event) => {
      const button = event.currentTarget;
      try { await AD.chooseFolder(); await download(key, button); }
      catch (x) { if (x.name !== "AbortError") connect(key, x.message); }
    } }, "Choose mirror folder") : null;
    const shared = el("input", { type: "url", class: "i", placeholder: "Direct HTTPS link to index.aan", autocomplete: "off" });
    const openLink = el("button", { class: "btn", onclick: async (event) => {
      const button = event.currentTarget;
      try { await AD.chooseLink(shared.value.trim()); await download(key, button); }
      catch (x) { connect(key, x.message); }
    } }, "Open shared copy");
    show(el("h1", {}, "Get the records"), el("section", {},
      el("p", {}, AD.hasPass() || window.AANGAN_DRIVE
        ? "Open the locked copy from the clinic’s Google Drive, a synced folder, or a direct link to index.aan."
        : "To open the clinic’s Google Drive copy, scan the device code on the clinic PC (Sync → Show the device code). Or open a synced folder, or a direct link to index.aan."),
      err(e), el("div", { class: "row" }, google, folder),
      el("p", { class: "muted" }, "A shared link opens a read-only register copy. Choose the synced folder to open papers and send changes."),
      el("label", {}, "Shared link", shared), openLink));
  }

  function lockScreen(e) {
    const pin = el("input", { class: "i pin", type: "password", inputmode: "numeric", autocomplete: "current-password", maxlength: 8 });
    const go = el("button", { class: "btn primary", onclick: async () => {
      go.disabled = true;
      let key;
      try { key = await AL.unlock(pin.value); } catch (x) { return lockScreen(x.message); }
      try { await open(key); } catch (x) { connect(key, x.message); }
    } }, "Open");
    const edit = el("button", { class: "btn", onclick: async () => {
      edit.disabled = true;
      try { newCode(await AL.unlock(pin.value)); } catch (x) { lockScreen(x.message); }
    } }, "Scan a new code");
    pin.addEventListener("keydown", (ev) => { if (ev.key === "Enter") go.click(); });
    show(el("h1", {}, "Locked"), el("section", {}, el("label", {}, "PIN", pin), err(e), el("div", { class: "row" }, go, edit),
      el("p", { class: "muted" }, el("a", { href: "#", onclick: async (ev) => {
        ev.preventDefault();
        if (confirm("Remove the clinic key and the records from this device? To use Aangan here again, scan the code at the clinic.")) { await AL.store.clear(); welcome(); }
      } }, "Remove Aangan from this device"))));
    pin.focus();
  }

  (async function start() {
    if (!(window.crypto && crypto.subtle && window.DecompressionStream && window.indexedDB))
      return show(el("section", {}, "This browser is too old for Aangan. Please update it (Chrome, Edge, Safari 16.4 or newer)."));
    try { await worker(); } catch (e) { return show(err(e.message)); }
    await AD.restoreSource();
    (await AL.store.get("wrap")) ? lockScreen() : welcome();
  })();
})();
