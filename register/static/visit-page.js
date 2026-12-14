/* The printed visit page: what one visit recorded, in the order its form asked it.
 *
 * Answers only. A question left blank is left off; a section with no answers is left off. Nothing is added that the
 * visit did not record: no warning ranges, no flags, no words about what a value means. A visit keeps the form it
 * was saved with (form_schema), so the page follows that form even after the form is changed.
 *
 * visitPageModel is pure (no page, no network) so the tests run it in Node; index.html draws the page from it.
 */
"use strict";

// The heading carries the clinic identity. Official IDs stay in the authorised clinic record.
const VISIT_PAGE_SKIP = new Set([
  "name", "first_name", "middle_name", "last_name", "prefix", "clinic_id",
  "health_id", "id_document_type", "id_document_number",
]);
const VISIT_PAGE_WIDE = 4;  // a repeating section with more answered columns than this prints row by row

function visitPageBlank(v) {
  return v == null || v === "" || v === false || (Array.isArray(v) && !v.length);
}

function visitPageAnswer(v, q, date) {
  if (Array.isArray(v)) return v.join(", ");
  if (q.datatype === "Multi" && typeof v === "string" && v.startsWith("[")) {
    try { return JSON.parse(v).join(", "); } catch (e) { /* kept as written */ }
  }
  if (q.datatype === "Date") return date(String(v));
  if (["Numeric", "Calculated"].includes(q.datatype)) {
    const n = String(v).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
    return q.units ? `${n} ${q.units}` : n;
  }
  return String(v);
}

function visitPageMedicine(m, date) {
  const text = (k) => visitPageBlank(m[k]) ? "" : String(m[k]);
  const old = [["dose_morning", "morning"], ["dose_noon", "afternoon"], ["dose_evening", "evening"], ["dose_night", "night"],
    ["dose_bedtime", "before sleep"]].filter(([k]) => text(k)).map(([k, w]) => `${w} ${m[k]}`).join(" · ");
  const dose = text("dose_pattern") ? `${m.dose_pattern} ${text("dose_unit")}`.trim() : old;
  return {
    medicine: text("medicine"),
    detail: [text("medicine_generic"), text("medicine_strength"), text("medicine_form")].filter(Boolean).join(" "),
    take: [dose, text("frequency"), text("food_timing"), text("route"), text("dose_note")].filter(Boolean).join(" · "),
    for: text("medicine_for"),
    dates: [text("medicine_start") ? "from " + date(m.medicine_start) : "", text("duration")].filter(Boolean).join(" · "),
    stopped: text("medicine_stop") ? date(m.medicine_stop) + (text("medicine_stop_reason") ? ` (${m.medicine_stop_reason})` : "") : "",
    source: text("medicine_source"),
  };
}

/* enc: one visit as the patient page receives it ({form, date, values, rows, form_schema, entered_by, signed_*}).
 * concepts: the dictionary, for visits saved before forms were kept with the visit.
 * form: the form as it is now, for visits saved without their own copy of the form (the built-in forms until the owner
 *   first changes them); its order is followed, and answers it no longer asks are printed after it.
 * date: turns "YYYY-MM-DD" into the words to print. */
function visitPageModel(enc, { concepts = {}, form = null, date = (d) => d, formLabel = (f) => f } = {}) {
  const schema = enc.form_schema || (form && form.sections ? form : null);
  const frozen = {};
  for (const s of schema?.sections || []) for (const q of s.concepts) frozen[q.id] = q;
  const concept = (k) => ({ id: k, name_en: k, ...(concepts[k] || {}), ...(frozen[k] || {}) });
  const values = enc.values || {}, rows = enc.rows || {};
  const label = (q) => ({ en: q.name_en || q.id, ne: q.name_ne || "" });
  const printed = new Set();
  const blocks = [];

  const answersOf = (questions) => {
    const items = [];
    let heading = null;
    for (const q of questions) {
      if (q.datatype === "Label") { heading = { kind: "heading", ...label(q) }; continue; }
      const v = values[q.id];
      if (VISIT_PAGE_SKIP.has(q.id) || visitPageBlank(v) || printed.has(q.id)) continue;
      printed.add(q.id);
      if (heading) { items.push(heading); heading = null; }
      items.push({ kind: "answer", id: q.id, ...label(q), text: visitPageAnswer(v, q, date) });
    }
    return items;
  };

  const repeating = (set, title, questions) => {
    const list = (rows[set] || []).filter((r) => Object.values(r).some((v) => !visitPageBlank(v)));
    if (!list.length) return null;
    if (set === "medicines")
      return { kind: "medicines", ...title, rows: list.map((m) => visitPageMedicine(m, date)) };
    const answered = new Set(list.flatMap((r) => Object.keys(r).filter((k) => !VISIT_PAGE_SKIP.has(k) && !visitPageBlank(r[k]))));
    if (!answered.size) return null;
    const order = questions.map((q) => q.id).filter((k) => answered.has(k));
    for (const k of answered) if (!order.includes(k)) order.push(k);  // kept on the visit, no longer on the form
    const columns = order.map((k) => ({ id: k, ...label(concept(k)) }));
    const cells = list.map((r) => order.map((k) => visitPageBlank(r[k]) ? "" : visitPageAnswer(r[k], concept(k), date)));
    return columns.length > VISIT_PAGE_WIDE
      ? { kind: "rows", ...title, columns, rows: cells }
      : { kind: "table", ...title, columns, rows: cells };
  };

  const done = new Set();
  for (const s of schema?.sections || []) {
    const title = { en: s.en || s.set, ne: s.ne || "" };
    if (s.repeating) {
      done.add(s.set);
      const block = repeating(s.set, title, s.concepts);
      if (block) blocks.push(block);
      continue;
    }
    const items = answersOf(s.concepts);
    if (items.some((i) => i.kind === "answer")) blocks.push({ kind: "section", ...title, items });
  }
  // Older visits (saved before forms were kept with the visit), and answers the form no longer asks: apply the same
  // print exclusions when rendering those answers.
  for (const set of Object.keys(rows)) {
    if (done.has(set)) continue;
    const first = concepts[Object.keys(rows[set][0] || {})[0]] || {};
    const block = repeating(set, { en: set === "medicines" ? "Medicines" : set === "conditions" ? "Other health problems"
      : (first.set_en || set.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())), ne: "" },
    Object.keys(concepts).filter((k) => concepts[k].set === set).map((k) => concept(k)));
    if (block) blocks.push(block);
  }
  const rest = answersOf(Object.keys(values).filter((k) => !printed.has(k)).map(concept));
  if (rest.length) blocks.push({ kind: "section", en: schema ? "Also recorded on this visit" : "Recorded on this visit",
    ne: "", items: rest });

  // A section that asks one question of the same name (Profession, Referred by…) needs no heading of its own:
  // runs of them print as one list without a heading.
  const merged = [];
  for (const b of blocks) {
    const answered = b.kind === "section" && b.items.length === 1 && b.items[0].en === b.en;
    const last = merged[merged.length - 1];
    if (answered && last && last.untitled) last.items.push(...b.items);
    else merged.push(answered ? { kind: "section", en: "", ne: "", untitled: true, items: [...b.items] } : b);
  }

  return {
    form: { en: schema?.label_en || formLabel(enc.form), ne: schema?.label_ne || "" },
    date: enc.date,
    entered_by: enc.entered_by || "",
    signed_by: enc.signed_by || "",
    signed_at: enc.signed_at || "",
    blocks: merged,
  };
}
