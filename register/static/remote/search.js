/* Aangan on a phone or notebook: the desktop's search (register/search.py and register/textnorm.py), for the
 * service worker, answering /api/search exactly as the clinic PC does, from the search lines the PC sent.
 * A copy from an older clinic PC has no lab-test lines: for that one, they are made here from the lab values.
 */
"use strict";
var AS = (function () {
  const VOWELS = { "अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au" };
  const MATRAS = { "ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au" };
  const CONS = { "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph",
    "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "w", "श": "sh", "ष": "sh", "स": "s", "ह": "h" };
  const SIGNS = { "ं": "n", "ँ": "n", "ः": "h", "़": "" }, VIRAMA = "्", DEVA = /[ऀ-ॿ]/;
  function translit(t) {
    if (!t || !DEVA.test(t)) return t || "";
    const c = [...t], out = [];
    for (let i = 0; i < c.length; i++) {
      const ch = c[i], nx = c[i + 1] || "";
      if (CONS[ch]) {
        out.push(CONS[ch]);
        if (nx === VIRAMA) { i++; continue; }
        if (MATRAS[nx]) { out.push(MATRAS[nx]); i++; continue; }
        if (nx && DEVA.test(nx)) out.push("a");  // inherent vowel, dropped at the end of a word
        continue;
      }
      if (VOWELS[ch]) out.push(VOWELS[ch]); else if (MATRAS[ch]) out.push(MATRAS[ch]); else if (ch in SIGNS) out.push(SIGNS[ch]);
      else if (ch >= "०" && ch <= "९") out.push(String(ch.charCodeAt(0) - 0x0966)); else if (ch !== VIRAMA) out.push(ch);
    }
    return out.join("");
  }
  const fold = (t) => (t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const roman = (t) => fold(translit(t));
  const toks = (t) => (t || "").toLowerCase().match(/[\p{L}\p{N}_ऀ-ॿ]+/gu) || [];
  const DIGRAPHS = [["chh", "c"], ["sh", "s"], ["ch", "c"], ["th", "t"], ["dh", "d"], ["bh", "b"], ["ph", "f"], ["kh", "k"], ["gh", "g"],
    ["jh", "j"], ["ck", "k"], ["q", "k"], ["z", "j"], ["x", "ks"], ["w", "b"], ["v", "b"]];
  function skeleton(word) {
    let w = roman(word);
    if (!w) return "";
    if (/^\d+$/.test(w)) return w;
    for (const [a, b] of DIGRAPHS) w = w.split(a).join(b);
    w = w.replace(/[^a-z0-9]/g, "");
    if (!w) return "";
    const first = w[0];
    w = (first + w.slice(1).replace(/[aeiouyh]/g, "")).replace(/(.)\1+/g, "$1");
    if ("aeiou".includes(first) && w.length > 1) w = w.slice(1);
    return w;
  }
  const CATS = {
    patient: ["name", "phone", "address", "referred_by", "accompanied_by", "profession", "email", "dob", "clinic number"],
    diagnosis: ["diagnosis", "family_history"],
    medication: ["medicine", "allergy"],
    symptoms: ["symptom"],
    lab: ["lab test"],
    notes: ["visit note", "document"],
  };
  const LABELS = { name: "Name", phone: "Phone", address: "Address", referred_by: "Referred by", accompanied_by: "Accompanied by",
    profession: "Profession", family_history: "Family history", email: "E-mail", dob: "Date of birth",
    "lab test": "Lab test", medicine: "Medicine",
    document: "Document", allergy: "Allergy", diagnosis: "Diagnosis", symptom: "Symptom", "visit note": "Visit note", "clinic number": "Clinic number" };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fmtDate = (d) => { const [y, m, dd] = d.slice(0, 10).split("-"); return `${+dd} ${MONTHS[+m - 1]} ${y}`; };
  const fmtNum = (v) => typeof v === "number" ? (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? String(+v.toFixed(1)) : String(+v.toFixed(2))) : String(v ?? "");

  function build(ix) {
    const lines = [];
    const pcLabs = Object.values(ix.search || {}).some((rows) => rows.some((r) => r[0] === "lab test"));
    for (const [pid, d] of Object.entries(ix.patients)) {
      const rows = (ix.search && ix.search[pid]) || [];
      for (const [field, display, weight, raw, skel] of rows)
        lines.push({ pid, field, display: display || "", weight: +weight || 1, raw: toks(raw), skel: (skel || "").split(" ") });
      if (pcLabs) continue;
      for (const r of d.labs || []) {  // a copy from an older PC: the latest value of each lab test
        const ds = Object.keys(r.values || {}).filter((x) => r.values[x] != null).sort();
        if (!ds.length) continue;
        const last = ds[ds.length - 1];
        lines.push({ pid, field: "lab test", display: `${r.name}: ${fmtNum(r.values[last])} ${r.unit || ""} (${fmtDate(last)})`, weight: 3,
          raw: toks(roman(r.name + " " + r.code.replace(/_/g, " "))), skel: toks(r.name + " " + r.code.replace(/_/g, " ")).map(skeleton) });
      }
    }
    return lines;
  }
  function terms(q) {
    return toks(q).map((tok) => {
      const r = roman(tok), romans = toks(r).length ? toks(r) : [r];
      return { orig: tok, romans, deva: DEVA.test(tok), skels: romans.map(skeleton).filter((s, i) => s && s.length >= 2 && !/^\d+$/.test(romans[i])) };
    });
  }
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reEsc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  function highlight(display, romans) {
    let text = display;
    if (display.length > 160) {
      const low = roman(display);
      let pos = -1;
      for (const r of romans) { const i = low.search(new RegExp("(?<![a-z0-9])" + reEsc(r))); if (i >= 0) { pos = i; break; } }
      const start = pos >= 0 ? Math.max(0, pos - 60) : 0;
      text = (start ? "…" : "") + display.slice(start, start + 160) + (start + 160 < display.length ? "…" : "");
    }
    let out = esc(text);
    const rs = romans.filter((r) => r.length >= 2).sort((a, b) => b.length - a.length);
    for (const r of rs) out = out.replace(new RegExp("(?<![\\p{L}\\p{N}_])(" + reEsc(r) + "[\\p{L}\\p{N}_]*)", "giu"), "<mark>$1</mark>");
    return out;
  }
  function search(ix, q, cat, limit = 30) {
    const found = searchOnce(ix, q, cat, limit), s = (q || "").trim();
    // a number read off a card in groups ("123 456 7890"): the register keeps IDs such as the NIN as one run of digits
    if (!found.length && /^[\d\s-]+$/.test(s) && /[\s-]/.test(s)) return searchOnce(ix, s.replace(/\D/g, ""), cat, limit);
    return found;
  }
  function searchOnce(ix, q, cat, limit) {
    const allowed = cat && cat !== "all" ? CATS[cat] : null, ts = terms(q);
    if (!ts.length) return [];
    let per = null;
    for (const t of ts) {
      const hits = new Map(), digits = /^\d+$/.test(t.orig);
      const take = (L, exact) => {
        const score = L.weight * (exact || L.field === "phone" ? 2 : 1) * (allowed && allowed.includes(L.field) ? 3 : 1);
        const h = hits.get(L.pid);
        if (!h || score > h.score) hits.set(L.pid, { score, field: L.field, display: L.display });
      };
      for (const L of ix.lines) {
        const exact = t.romans.some((r) => r && L.raw.some((x) => x.startsWith(r))) || (t.deva && L.display.toLowerCase().includes(t.orig));
        if (exact || t.skels.some((s) => L.skel.some((x) => x === s || (s.length >= 4 && x.startsWith(s))))) take(L, exact);
      }
      // then, as on the PC, a number typed in part or without its spaces: the digits of each phone number
      if (digits && t.orig.length >= 3)
        for (const L of ix.lines) if (L.field === "phone" && L.display.replace(/\D/g, "").includes(t.orig)) take(L, true);
      if (per === null) per = new Map([...hits].map(([pid, h]) => [pid, { score: h.score, hits: [h] }]));
      else for (const [pid, d] of per) { const h = hits.get(pid); if (!h) per.delete(pid); else { d.score += h.score; d.hits.push(h); } }
      if (!per.size) return [];
    }
    const romans = ts.flatMap((t) => t.romans), out = [];
    for (const [pid, d] of per) {
      if (allowed && !d.hits.some((h) => allowed.includes(h.field))) continue;
      const others = (allowed && d.hits.filter((h) => allowed.includes(h.field))) || d.hits.filter((h) => h.field !== "name" && h.field !== "phone");
      const best = (others.length ? others : d.hits).reduce((a, b) => (b.score > a.score ? b : a));
      const p = ix.patients[pid].patient;
      out.push({ id: +pid, name: p.name, phones: p.phones, last_visit: p.last_visit, n_visits: p.n_visits, address: p.address,
        score: Math.round(d.score * 100) / 100,
        match_field: LABELS[best.field] || best.field, match_html: highlight(best.display, romans) });
    }
    return out.sort((a, b) => b.score - a.score || (b.last_visit || "").localeCompare(a.last_visit || "")).slice(0, limit);
  }
  return { build, search, skeleton, translit };
})();
if (typeof self !== "undefined") self.AS = AS;
