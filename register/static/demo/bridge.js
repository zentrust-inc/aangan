/* The live demo, loaded into Aangan's own screens (index.html) when they open at /demo/app/.
 * It starts Aangan's Python in a worker (demo/worker.js), answers the service worker's requests with it, keeps each
 * role to what it may do, and shows the demo band at the top of every screen: SAMPLE · नमूना, who is signed in,
 * Reports (doctor and owner), Forms (the owner), Start over, Sign out.
 */
"use strict";
(function () {
  let me = null;
  try { me = JSON.parse(sessionStorage.getItem("aanganDemo") || "null"); } catch (e) {}
  if (!me) { window.AANGAN_LEAVING = true; location.replace("/demo/"); return; }
  document.documentElement.classList.add("demo", "role-" + me.role);

  const worker = new Worker("/demo/worker.js", { type: "module" });
  const waiting = new Map();
  let n = 0;
  worker.onmessage = (e) => { const done = waiting.get(e.data.id); waiting.delete(e.data.id); if (done) done(e.data); };
  worker.onerror = (e) => showProblem(e.message || "The demo could not start in this browser.");
  const call = (msg, transfer) => new Promise((res) => { const id = ++n; waiting.set(id, res); worker.postMessage(Object.assign(msg, { id }), transfer || []); });

  const enc = new TextEncoder();
  const refused = (text) => ({ status: 403, type: "application/json; charset=utf-8", body: enc.encode(JSON.stringify({ errors: [text] })) });
  async function answer(m) {
    const no = window.DEMO_REFUSE(me.role, m.method, m.path.split("?")[0], m.body);
    if (no) return refused(no);
    return call({ method: m.method, path: m.path, body: m.body, headers: m.headers });
  }

  const sw = navigator.serviceWorker;
  sw.addEventListener("message", (e) => {
    const m = e.data || {}, port = e.ports[0];
    if (!port) return;
    if (m.type === "ping") return port.postMessage({ bridge: true, demo: true });
    if (m.type === "demo") answer(m).then((r) => port.postMessage(r, [r.body.buffer]));
  });
  sw.startMessages();

  // ---------------- the band, the stamp and the first-start message ----------------
  const css = document.createElement("style");
  css.textContent = `
    html.demo .pc-only { display: none !important; }
    html.demo body.has-q header, html.demo body.patient header { top: var(--demo-band, 0px); }
    .demo-band { position: sticky; top: 0; z-index: 20; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; padding: 7px 14px; background: #1d5a24;
      color: #fff; font: 14px/1.4 system-ui, sans-serif; }
    .demo-band b { font-weight: 700; letter-spacing: .02em; }
    .demo-band .grow { flex: 1; min-width: 160px; opacity: .92; }
    .demo-band button { font: inherit; color: #1d5a24; background: #f7f4ea; border: 0; border-radius: 999px; padding: 3px 12px; cursor: pointer; }
    .demo-band a { color: #fff; }
    .demo-band .stamp { border: 2px solid #f3d27a; color: #f3d27a; border-radius: 4px; padding: 0 7px; }
    @media (max-width: 640px) { .demo-band .grow { display: none; } .demo-band { gap: 6px 8px; padding: 6px 10px; } }
    .demo-wait { position: fixed; inset: 0; z-index: 100; display: flex; align-items: center; justify-content: center; text-align: center;
      background: #f7f4ea; color: #1b2419; font: 17px/1.5 system-ui, sans-serif; padding: 24px; }
    .demo-wait small { display: block; color: #5d6b58; font-size: 14px; margin-top: 6px; }`;
  document.head.append(css);

  const wait = document.createElement("div");
  wait.className = "demo-wait";
  wait.innerHTML = "<div>Opening the demo clinic…<small>The first time takes a few seconds: Aangan starts inside this browser.</small></div>";
  function showProblem(text) {
    wait.innerHTML = "";
    const d = document.createElement("div");
    d.append("The demo could not open here.", Object.assign(document.createElement("small"), { textContent: text + " Try a recent Chrome, Edge, Firefox or Safari." }));
    wait.append(d);
  }

  function band() {
    const b = document.createElement("div");
    b.className = "demo-band";
    b.innerHTML = `<b class="stamp">SAMPLE · नमूना</b><span class="grow">Demo clinic: made-up patients, kept only in this browser.
      Signed in as <b></b>.</span>`;
    b.querySelector(".grow b").textContent = `${me.title} (${me.name})`;
    const start = Object.assign(document.createElement("button"), { type: "button", textContent: "Start over" });
    start.onclick = async () => {
      if (!confirm("Start over? Every change you made in the demo is removed and the made-up clinic comes back as new.")) return;
      worker.terminate();
      await new Promise((res) => { const r = indexedDB.deleteDatabase("aangan-demo"); r.onsuccess = r.onerror = r.onblocked = res; });
      try { sessionStorage.removeItem("adminToken"); } catch (e) {}
      location.hash = ""; location.reload();
    };
    const out = Object.assign(document.createElement("button"), { type: "button", textContent: "Sign out" });
    out.onclick = () => { try { sessionStorage.removeItem("aanganDemo"); sessionStorage.removeItem("adminToken"); } catch (e) {} location.replace("/demo/"); };
    const gh = Object.assign(document.createElement("a"), { href: "https://github.com/zentrust-inc/aangan", target: "_blank", rel: "noopener",
      textContent: "Run it on your clinic PC" });
    if (me.role === "owner" || me.role === "doctor") {   // as Forms below: the clinic PC shows Reports in the header
      b.append(Object.assign(document.createElement("button"), { type: "button", textContent: "Reports", onclick: () => { location.hash = "reports"; } }));
    }
    if (me.role === "owner") {   // the clinic PC shows Forms in the corner of the header; here it sits in the band
      b.append(Object.assign(document.createElement("button"), { type: "button", textContent: "Forms", onclick: () => { location.hash = "admin/builder"; } }));
    }
    b.append(start, out, gh);
    new ResizeObserver(() => document.documentElement.style.setProperty("--demo-band", b.offsetHeight + "px")).observe(b);
    return b;
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.body.prepend(band());
    document.body.append(wait);
    call({ type: "ready" }).then((r) => { if (r.ok) wait.remove(); else showProblem(r.error || ""); });
  });
})();
