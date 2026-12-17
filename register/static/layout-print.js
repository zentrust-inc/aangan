/* The clinic owner's printout layout: one patient across all visits (register/layouts.py keeps the layouts).
 *
 * Each table has one row per measure and one column per date that has a value in that table. A graph draws one
 * measure across the dates that have a value, with the owner's ideal band shaded behind it. A value is a number
 * recorded that date (an Excel import or a visit saved in Aangan, side by side by date) or a number the owner's
 * formula works out from that date's values. Ideal text, ideal bands, bold limits and notes are the owner's own words: Aangan adds
 * nothing about what a value means, and the page says so.
 *
 * layoutPrintModel and layoutGraphShape are pure (no page, no network) so the tests run them in Node; index.html
 * draws the page from them.
 * It needs formulaParse, formulaEvaluate and roundHalfAway from visit-form.js.
 */
"use strict";

function layoutSex(sex) {
  const s = String(sex || "").trim();
  if (s === "महिला") return "F";
  if (s === "पुरुष") return "M";
  const first = s.slice(0, 1).toUpperCase();
  return first === "F" || first === "M" ? first : "";
}

// The owner's bold limit for this patient: ">2", "<60", "90–140", or one of these for each sex ("" if none applies).
function layoutRule(bold, sex) {
  if (!bold) return "";
  if (typeof bold === "object") return bold[sex] || "";
  return bold;
}

// True when the value is past the owner's limit: above ">x", below "<x", or outside "a–b". Same as criteria.is_bold.
function layoutBold(value, rule) {
  if (!rule || typeof value !== "number" || !Number.isFinite(value)) return false;
  let m = /^\s*([<>])\s*([\d.]+)\s*$/.exec(rule);
  if (m) return m[1] === ">" ? value > Number(m[2]) : value < Number(m[2]);
  m = /^\s*([\d.]+)\s*[–-]\s*([\d.]+)\s*$/.exec(rule);
  if (m) return value < Number(m[1]) || value > Number(m[2]);
  return false;
}

function layoutNumber(v) {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v !== "string" || !v.trim()) return null;
  const n = Number(v.trim().replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

function layoutText(n, decimals) {
  if (decimals == null) return String(roundHalfAway(n, 2)).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
  return roundHalfAway(n, decimals).toFixed(decimals);
}

// Whole years from date of birth to the visit date (both YYYY-MM-DD), or null.
function layoutAge(dob, date) {
  const b = /^(\d{4})-(\d{2})-(\d{2})/.exec(dob || ""), d = /^(\d{4})-(\d{2})-(\d{2})/.exec(date || "");
  if (!b || !d) return null;
  let age = Number(d[1]) - Number(b[1]);
  if (d[2] + d[3] < b[2] + b[3]) age -= 1;
  return age >= 0 && age < 130 ? age : null;
}

// {date: {code: number}}: the patient page's values by date. Excel imports and Aangan's own Vital and Lab answers
// are already together in page.labs; a number question of the owner's own forms comes from its visit.
function layoutValuesByDate(page) {
  const out = {};
  const put = (date, code, v) => {
    const n = layoutNumber(v);
    if (!date || n == null) return;
    const day = (out[date] = out[date] || {});
    if (!(code in day)) day[code] = n;
  };
  for (const row of page.labs || []) for (const [date, v] of Object.entries(row.values || {})) put(date, row.code, v);
  for (const e of page.encounters || []) for (const [code, v] of Object.entries(e.values || {})) put(e.date, code, v);
  return out;
}

function layoutPrintModel(layout, page, { date = (d) => d } = {}) {
  const byDate = layoutValuesByDate(page);
  const sex = layoutSex(page.patient?.sex);
  const dob = page.patient?.dob || "";
  const dates = Object.keys(byDate).sort();
  const carry = layout.carry || [];
  const carried = {};
  const day = {};  // values a formula may use on each date: that date's, the carried ones, and age at the visit
  for (const d of dates) {
    for (const code of carry) if (byDate[d][code] != null) carried[code] = byDate[d][code];
    const age = byDate[d].age ?? layoutAge(dob, d);
    day[d] = { ...carried, ...byDate[d], ...(age != null ? { age } : {}) };
  }
  const parsed = new Map();
  const formula = (text) => {
    if (!parsed.has(text)) {
      try { parsed.set(text, formulaParse(text).tree); } catch (e) { parsed.set(text, null); }
    }
    return parsed.get(text);
  };
  const cell = (row, d) => {
    if (row.code) {
      const v = row.code === "age" ? day[d]?.age : byDate[d]?.[row.code];
      return v == null ? null : v;
    }
    const tree = formula(row.formula);
    return tree ? formulaEvaluate(tree, day[d] || {}) : null;
  };

  const blocks = [];
  for (const block of layout.blocks || []) {
    if (block.type === "text") { blocks.push({ kind: "text", en: block.en || "", ne: block.ne || "" }); continue; }
    if (block.type === "graph") {
      let used = dates.filter((d) => cell(block, d) != null);
      if (layout.max_visits > 0) used = used.slice(-layout.max_visits);
      if (!used.length) continue;
      const rule = layoutRule(block.band, sex);
      blocks.push({
        kind: "graph", en: block.en || "", ne: block.ne || "", unit: block.unit || "",
        band: layoutBand(rule), band_text: rule,
        points: used.map((d) => {
          const v = roundHalfAway(cell(block, d), block.decimals ?? 2);
          return { iso: d, date: date(d), value: v, text: layoutText(v, block.decimals) };
        }),
      });
      continue;
    }
    const rows = block.rows || [];
    let used = dates.filter((d) => rows.some((r) => cell(r, d) != null));
    if (layout.max_visits > 0) used = used.slice(-layout.max_visits);
    if (!used.length) continue;  // nothing recorded for this table yet
    const out = rows.map((r) => {
      const rule = layoutRule(r.bold, sex);
      return {
        en: r.en, ne: r.ne || "", ideal: r.ideal || "", note_en: r.note_en || "", note_ne: r.note_ne || "",
        calculated: !r.code,
        cells: used.map((d) => {
          const v = cell(r, d);
          return v == null ? { text: "", bold: false } : { text: layoutText(v, r.decimals), bold: layoutBold(v, rule) };
        }),
      };
    });
    blocks.push({
      kind: "table", en: block.en || "", ne: block.ne || "",
      dates: used.map((d) => ({ iso: d, text: date(d) })),
      show_ideal: out.some((r) => r.ideal), show_note: out.some((r) => r.note_en || r.note_ne),
      rows: out,
    });
  }
  return { label_en: layout.label_en || "", label_ne: layout.label_ne || "", blocks };
}

// The owner's ideal band as numbers: "18.5–25" is from 18.5 to 25, "<88" is up to 88, ">60" is from 60 up.
function layoutBand(rule) {
  if (!rule || typeof rule !== "string") return null;
  let m = /^\s*([<>])\s*([\d.]+)\s*$/.exec(rule);
  if (m) return m[1] === "<" ? { from: null, to: Number(m[2]) } : { from: Number(m[2]), to: null };
  m = /^\s*([\d.]+)\s*[–-]\s*([\d.]+)\s*$/.exec(rule);
  return m ? { from: Number(m[1]), to: Number(m[2]) } : null;
}

// A step of 1, 2 or 5 times a power of ten, so the scale reads in round numbers.
function layoutStep(span) {
  if (!(span > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(span / 4));
  const step = [1, 2, 5, 10].map((f) => f * power).find((x) => span / x <= 5);
  return step || 10 * power;
}

// Where everything of one graph goes, in the page's units: the scale, the shaded band, the line and its points.
// Dates sit at their true distance apart, so a gap of a year looks like one.
function layoutGraphShape(graph, { width = 640, height = 200 } = {}) {
  const plot = { x: 52, y: 12, w: width - 52 - 16, h: height - 12 - 40 };
  const values = graph.points.map((p) => p.value);
  const band = graph.band;
  const edges = [...values, band?.from, band?.to].filter((v) => typeof v === "number" && Number.isFinite(v));
  // A band open on one side ("<6.5", ">60") gets room past its edge, so it shows even when every value is beyond it.
  const reach = (Math.max(...edges) - Math.min(...edges)) * 0.25 || Math.abs(edges[0]) * 0.1 || 1;
  if (band && band.from == null && band.to != null) edges.push(band.to - reach);
  if (band && band.to == null && band.from != null) edges.push(band.from + reach);
  let bottom = Math.min(...edges), top = Math.max(...edges);
  if (bottom === top) { bottom -= Math.abs(bottom) * 0.1 || 1; top += Math.abs(top) * 0.1 || 1; }
  const step = layoutStep(top - bottom);
  bottom = Math.floor(bottom / step) * step;
  top = Math.ceil(top / step) * step;
  if (bottom === top) top = bottom + step;
  const y = (v) => plot.y + plot.h - ((v - bottom) / (top - bottom)) * plot.h;
  const times = graph.points.map((p) => Date.parse(p.iso + "T00:00:00Z"));
  const first = Math.min(...times), last = Math.max(...times);
  const x = (t) => last === first ? plot.x + plot.w / 2 : plot.x + ((t - first) / (last - first)) * plot.w;
  const round = (n) => Math.round(n * 10) / 10;
  const digits = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  const ticks = [];
  for (let v = bottom; v <= top + step / 2; v += step) ticks.push({ y: round(y(v)), text: v.toFixed(digits) });
  const points = graph.points.map((p, i) => ({ x: round(x(times[i])), y: round(y(p.value)), text: p.text }));
  const every = Math.ceil(points.length / 6);
  const labels = graph.points.map((p, i) => ({ x: points[i].x, text: p.date }))
    .filter((_, i) => i % every === 0 || i === points.length - 1);
  let shade = null;
  if (band) {
    const from = band.from == null ? bottom : Math.max(bottom, band.from);
    const to = band.to == null ? top : Math.min(top, band.to);
    if (to > from) shade = { x: plot.x, w: plot.w, y: round(y(to)), h: round(y(from) - y(to)) };
  }
  return { width, height, plot, ticks, shade, points, labels, line: points.map((p) => p.x + "," + p.y).join(" "),
    values: points.length <= 12 };
}
