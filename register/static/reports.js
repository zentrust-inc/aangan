/* Reports (B4): counts for a period, and the patients found by their answers, from this clinic's own records.
   For doctors and the owner. Shows what was recorded and how many: no averages, ranges, flags or words about what a
   value means. The server (register/reports.py) does the counting; the request lives in the address (#reports/…),
   so a report can be opened again from a bookmark. */
"use strict";

const REPORT_OPS = {
  number: [["any", "is recorded"], ["ge", "is at least"], ["le", "is at most"], ["eq", "is exactly"]],
  choice: [["any", "is recorded"], ["is", "is"]],
  checklist: [["any", "is recorded"], ["has", "includes"]],
  date: [["any", "is recorded"], ["from", "is on or after"], ["until", "is on or before"]],
  text: [["any", "is recorded"], ["contains", "contains"]],
};
const REPORT_MAX_CONDITIONS = 3;
let REPORT_QUESTIONS = null;
// The download is the owner's. In the demo the role is the demo account's (demo/bridge.js), not a clinic session.
const reportOwner = () => !window.REMOTE && (document.documentElement.classList.contains("demo")
  ? document.documentElement.classList.contains("role-owner") : clinicOwner());

function reportDefaults(last12) {
  const t = today(), d = new Date(t);
  // the demo's made-up visits are older than a year, so there it opens on all time
  if (!last12 && document.documentElement.classList.contains("demo")) return { from: "", to: t, where: [], measure: "" };
  d.setFullYear(d.getFullYear() - 1); d.setDate(d.getDate() + 1);
  return { from: d.toISOString().slice(0, 10), to: t, where: [], measure: "" };
}

function reportFromHash(rest) {
  try {
    const r = rest ? JSON.parse(decodeURIComponent(rest)) : null;
    if (r && typeof r === "object") return { ...reportDefaults(), ...r, where: Array.isArray(r.where) ? r.where : [] };
  } catch (e) { /* an old or broken link: start fresh */ }
  return reportDefaults();
}

const reportQuery = (r) => encodeURIComponent(JSON.stringify({ from: r.from || "", to: r.to, where: r.where, measure: r.measure || "" }));

async function showReports(rest) {
  document.body.classList.add("patient");
  const main = $("#main");
  if (!clinician()) return main.replaceChildren(el("div", { class: "empty" }, "Reports are for doctors and the clinic owner."));
  if (!REPORT_QUESTIONS) {
    const q = await api("/api/reports/questions");
    if (!q.ok) return main.replaceChildren(el("div", { class: "empty" }, (q.data.errors || ["Reports could not be opened."])[0]));
    REPORT_QUESTIONS = q.data;
  }
  const state = reportFromHash(rest);
  const results = el("div", { id: "report-results" });
  main.replaceChildren(
    el("h2", { class: "report-title" }, "Reports ", el("span", { class: "ne" }, "प्रतिवेदन")),
    el("div", { class: "muted report-intro" }, "Counts and answers from this clinic's own records, as they were recorded. Nothing is added."),
    reportForm(state), results, await hmisSection());
  if (rest) drawReport(state, results);
}

// R8a-R8e: counts for the HMIS monthly report (HMIS 9.3, 9.4 or 9.5), for one Nepali month. Counts only; Aangan sends nothing.
const HMIS_FORMS = [
  ["9.3", "HMIS 9.3 · Health post, PHCC, urban health centre"],
  ["9.4", "HMIS 9.4 · Government hospital"],
  ["9.5", "HMIS 9.5 · Private or non-government facility"],
];
function savedHmisForm() {
  try { return localStorage.getItem("aangan.hmisForm") || "9.5"; } catch { return "9.5"; }
}
async function hmisSection() {
  const box = el("section", { class: "hmis-sheet" },
    el("h2", {}, "HMIS monthly sheet ", el("span", { class: "ne" }, "HMIS मासिक विवरण")));
  if (window.REMOTE) return box.appendChild(el("p", { class: "muted" }, "The HMIS sheet is made on the clinic PC.")), box;
  await bsReady;
  const now = toBS(today()) || [2083, 1, 1];
  const last = now[1] === 1 ? [now[0] - 1, 12] : [now[0], now[1] - 1];  // the month just finished
  const chosen = savedHmisForm();
  const form = el("select", { class: "i", "aria-label": "HMIS form",
    onchange: () => { try { localStorage.setItem("aangan.hmisForm", form.value); } catch { /* the choice is only a convenience */ } } },
    ...HMIS_FORMS.map(([id, title]) => el("option", { value: id, selected: id === chosen }, title)));
  const year = el("select", { class: "i", "aria-label": "Nepali year" },
    ...Array.from({ length: 10 }, (_, i) => now[0] - i).map((y) => el("option", { value: y, selected: y === last[0] }, String(y))));
  const month = el("select", { class: "i", "aria-label": "Nepali month" },
    ...(BS?.names || []).map((n, i) => el("option", { value: i + 1, selected: i + 1 === last[1] }, n)));
  const out = el("div", {});
  box.append(el("p", { class: "muted" }, "Counts from this clinic's own register for one Nepali month, arranged as the HMIS " +
      "monthly reporting form asks (2082/83 edition), to copy into the monthly report or DHIS2. Aangan sends nothing; you copy the numbers."),
    el("div", { class: "row hmis-pick" }, form, year, month,
      builderBtn("Make the HMIS sheet", () => drawHmis(year.value, month.value, form.value, out))),
    out);
  return box;
}

async function drawHmis(y, m, f, out) {
  out.replaceChildren(el("div", { class: "muted" }, "Counting…"));
  const r = await api(`/api/reports/hmis?${new URLSearchParams({ y, m, form: f })}`);
  if (!r.ok) return out.replaceChildren(el("div", { class: "empty" }, (r.data.errors || ["The sheet could not be made."])[0]));
  const d = r.data, sexes = d.sexes, dot = (n) => (n ? String(n) : "·"), form = `HMIS ${d.form_id}`;
  const head = (first) => el("thead", {}, el("tr", {}, el("th", {}, first), ...sexes.map((s) => el("th", {}, s))));
  const ages = (rows, totals, part, title) => el("div", { class: "scroll" }, el("table", { class: "rows report-table hmis-table" },
    el("caption", {}, title), head("Age group"),
    el("tbody", {}, ...rows.map((row) => el("tr", {}, el("td", {}, row.age), ...sexes.map((s) => el("td", { class: "n" }, dot(row[part][s]))))),
      el("tr", { class: "total" }, el("td", {}, el("b", {}, "Total")), ...sexes.map((s) => el("td", { class: "n" }, el("b", {}, dot(totals[part][s]))))))));
  const formRow = (rows) => !rows.length ? el("span", { class: "muted" }, "Not on the form's list")
    : rows.length === 1 ? `${rows[0].sn || "(no number)"} · ${rows[0].name}`
    : el("span", {}, el("span", { class: "muted" }, "Same code on several rows; choose one: "),
      rows.map((r) => `${r.sn || "(no number)"} · ${r.name}`).join("; "));
  const coded = (list, caption, none) => list.length ? el("div", { class: "scroll" }, el("table", { class: "rows report-table hmis-table" },
    el("caption", {}, caption),
    el("thead", {}, el("tr", {}, el("th", {}, "ICD-11"), el("th", {}, "Row on the form"), el("th", {}, "Recorded as"), ...sexes.map((s) => el("th", {}, s)))),
    el("tbody", {}, ...list.map((row) => el("tr", {}, el("td", { class: "mono" }, row.code), el("td", {}, formRow(row.form_rows)),
      el("td", {}, row.answers.join("; ")), ...sexes.map((s) => el("td", { class: "n" }, dot(row[s])))))))) : el("p", { class: "muted" }, none);
  const totals = el("div", { class: "scroll" }, el("table", { class: "rows report-table hmis-table" },
    el("caption", {}, "The two lines under section 18"), head(""),
    el("tbody", {}, ...[["new", "Total New OPD Visits"], ["old", "Total Old (repeated) OPD Visits"]].map(([k, label]) =>
      el("tr", {}, el("td", {}, label), ...sexes.map((s) => el("td", { class: "n" }, dot(d.section18_totals[k][s]))))))));
  const uncoded = d.uncoded.length ? el("details", {}, el("summary", {}, `Health problems recorded without an ICD-11 code (${d.uncoded.length})`),
    el("p", { class: "muted" }, "These are not in the tables above. The owner can add ICD-11 codes in Forms › Question settings › Answer codes; " +
      "visits saved from then on carry them."),
    el("ul", {}, ...d.uncoded.map((u) => el("li", {}, `${u.answer} · ${u.times}`)))) : null;
  const noEmergencyForm = "No form is marked as an Emergency service (HMIS 8.3) form, so nothing is counted here. " +
    "The owner can mark one in Forms › form settings › HMIS register.";
  out.replaceChildren(
    el("p", {}, el("b", {}, `${d.year} ${d.month_ne}`), " · ", fmtDate(d.from), " – ", fmtDate(d.to), el("br"), el("span", { class: "muted" }, d.form)),
    ages(d.outpatients, d.outpatient_totals, "new", `${form}, page 1: New Clients Served (first outpatient visit this fiscal year)`),
    ages(d.outpatients, d.outpatient_totals, "all", `${form}, page 1: Total Clients Served (all outpatient visits)`),
    d.form_id === "9.3" ? el("p", { class: "muted" }, "HMIS 9.3 also asks for clients referred in (प्रेषण भई आएका). " +
      "Aangan does not record where a patient was referred from, so that column is not counted here.") : "",
    d.emergency_table ? ages(d.emergency, d.emergency_totals, "all", `${form}, page 1: Emergency Services, Total Clients Served`) : "",
    d.emergency_table && !d.emergency_forms ? el("p", { class: "muted" }, noEmergencyForm) : "",
    coded(d.morbidity, `New outpatient morbidity by ICD-11 code (${form}, section 18)`, "No new health problems with an ICD-11 code this month."),
    totals,
    coded(d.emergency_morbidity, `Common emergency diseases by ICD-11 code (${form}, section 18a)`,
      d.emergency_forms ? "No new emergency diseases with an ICD-11 code this month." : noEmergencyForm),
    uncoded || "",
    el("div", { class: "muted report-note" }, `A new client is one whose outpatient visit is their first in this clinic since Shrawan 1 of the fiscal year (${fmtDate(d.fiscal_year_from)}). ` +
      "Age comes from the date of birth, or from the age the patient told, counted on from that visit. " +
      "A health problem counts as new the first time that patient has that ICD-11 code in the fiscal year, outpatient and emergency visits apart. " +
      "Visits saved with a form marked Emergency service (HMIS 8.3) count under Emergency Services and section 18a; all others are outpatient visits. " +
      "Typed-in lab reports are not visits. The form has Female and Male columns only; " +
      "the other columns show visits recorded otherwise. Codes match the form's rows exactly; a more specific code is not moved to a broader row."),
    builderBtn("Print the sheet", () => { document.body.classList.add("printing-hmis"); window.print(); document.body.classList.remove("printing-hmis"); }));
}

function reportDateInput(label, value, onchange) {
  const bsText = el("span", { class: "bs" }, fmtBS(value));
  const input = el("input", { class: "i", type: "date", value: value || "", "aria-label": label,
    oninput: () => { bsText.textContent = fmtBS(input.value); onchange(input.value); } });
  return el("label", { class: "report-date" }, el("span", { class: "muted" }, label), input, bsText);
}

function reportForm(state) {
  const box = el("section", { class: "report-form" });
  const draw = () => {
    const period = el("div", { class: "report-row" },
      reportDateInput("From", state.from, (v) => { state.from = v; }),
      reportDateInput("To", state.to, (v) => { state.to = v; }),
      el("span", { class: "report-quick" },
        el("button", { class: "btn", type: "button", onclick: () => { const d = reportDefaults(true); state.from = d.from; state.to = d.to; draw(); } }, "Last 12 months"),
        el("button", { class: "btn", type: "button", onclick: () => {
          const b = toBS(today()); state.from = (b && toAD(b[0], 1, 1)) || state.from; state.to = today(); draw();
        } }, "This year (BS)"),
        el("button", { class: "btn", type: "button", onclick: () => { state.from = ""; state.to = today(); draw(); } }, "All time")));
    const conds = state.where.map((w, i) => reportCondition(w, () => { state.where.splice(i, 1); draw(); }));
    const add = state.where.length < REPORT_MAX_CONDITIONS
      ? el("button", { class: "btn", type: "button", onclick: () => { state.where.push({ q: "", op: "any", v: "" }); draw(); } }, "+ Add a condition")
      : null;
    const numbers = REPORT_QUESTIONS.filter((q) => q.kind === "number");
    const measure = el("select", { class: "i", "aria-label": "Show readings of", onchange: (e) => { state.measure = e.target.value; } },
      el("option", { value: "" }, "— none —"),
      ...numbers.map((q) => el("option", { value: q.id, selected: q.id === state.measure }, reportQuestionLabel(q))));
    box.replaceChildren(
      el("h2", {}, "Patients seen"), period,
      el("div", { class: "muted" }, state.from ? "" : "All time: from the first record in the register."),
      el("h2", { class: "report-sub" }, "Who have"),
      ...(conds.length ? conds : [el("div", { class: "muted" }, "No condition: everyone seen in the period.")]), add,
      el("div", { class: "muted report-note" }, "A condition looks at the whole record up to the end date. A number uses its latest reading."),
      el("h2", { class: "report-sub" }, "Show readings of"), el("div", { class: "report-row" }, measure,
        el("span", { class: "muted" }, "Each listed patient's readings in the period.")),
      el("div", { class: "report-row" }, el("button", { class: "btn primary", type: "button", onclick: () => {
        const bad = state.where.findIndex((w) => !w.q);
        if (bad >= 0) return alert("Choose a question for each condition, or remove it.");
        const next = "reports/" + reportQuery(state);
        if (location.hash.slice(1) === next) drawReport(state, $("#report-results")); else location.hash = next;
      } }, "Show")));
  };
  draw();
  return box;
}

const reportQuestionLabel = (q) => q.name_en + (q.units ? ` (${q.units})` : "") + (q.name_ne ? ` · ${q.name_ne}` : "");

function reportCondition(w, remove) {
  const row = el("div", { class: "report-row report-cond" });
  const draw = () => {
    const q = REPORT_QUESTIONS.find((x) => x.id === w.q);
    const pick = el("select", { class: "i", "aria-label": "Question", onchange: (e) => { w.q = e.target.value; w.op = "any"; w.v = ""; draw(); } },
      el("option", { value: "" }, "Choose a question…"),
      ...REPORT_QUESTIONS.map((x) => el("option", { value: x.id, selected: x.id === w.q }, reportQuestionLabel(x))));
    const kids = [pick];
    if (q) {
      if (!REPORT_OPS[q.kind].some(([k]) => k === w.op) && !(q.free && w.op === "contains")) w.op = "any";
      kids.push(el("select", { class: "i", "aria-label": "How", onchange: (e) => { w.op = e.target.value; draw(); } },
        ...REPORT_OPS[q.kind].concat(q.free ? [["contains", "contains"]] : []).map(([k, label]) => el("option", { value: k, selected: k === w.op }, (q.kind === "number" && k !== "any" ? "latest " : "") + label))));
      if (w.op !== "any") kids.push(reportValueInput(q, w));
    }
    kids.push(el("button", { class: "btn", type: "button", title: "Remove this condition", "aria-label": "Remove this condition", onclick: remove }, "×"));
    row.replaceChildren(...kids);
  };
  draw();
  return row;
}

function reportValueInput(q, w) {
  const set = (e) => { w.v = e.target.value; };
  if (q.kind === "number") return el("span", {}, el("input", { type: "number", step: "any", value: w.v ?? "", "aria-label": "Value", oninput: set, class: "i report-num" }), q.units ? " " + q.units : "");
  if (q.kind === "date") return el("input", { class: "i", type: "date", value: w.v || "", "aria-label": "Value", oninput: set });
  if (q.answers.length && !q.free) {
    const answers = q.answers;
    if (!w.v) w.v = answers[0];
    return el("select", { class: "i", "aria-label": "Value", onchange: set }, ...answers.map((a) => el("option", { value: a, selected: a === w.v }, a)));
  }
  const list = "report-list-" + q.id;
  return el("span", {}, el("input", { class: "i", type: "text", value: w.v || "", "aria-label": "Value", list, oninput: set }),
    q.answers.length ? el("datalist", { id: list }, ...q.answers.map((a) => el("option", { value: a }))) : null);
}

async function drawReport(state, box) {
  box.replaceChildren(el("div", { class: "muted" }, "Counting…"));
  const r = await api("/api/reports/run?r=" + reportQuery(state));
  if (!r.ok) return box.replaceChildren(el("div", { class: "empty" }, (r.data.errors || ["The report could not be made."])[0]));
  const d = r.data, c = d.counts;
  const stat = (n, label) => el("div", { class: "report-stat" }, el("b", {}, String(n)), el("span", {}, label));
  const period = el("div", { class: "muted" }, "From ", both(d.from), " to ", both(d.to));
  const months = el("table", { class: "rows report-table" },
    el("thead", {}, el("tr", {}, ...[c.by_year ? "BS year" : "BS month", "Dates (AD)", "Patients seen", "New patients", "Visits", "Lab reports typed in"].map((h) => el("th", {}, h)))),
    el("tbody", {}, ...c.months.map((m) => el("tr", {}, el("td", {}, m.label), el("td", { class: "muted" }, `${fmtDate(m.from)} – ${fmtDate(m.to)}`),
      ...[m.patients, m.new_patients, m.visits, m.lab_reports].map((n) => el("td", { class: "n" }, n ? String(n) : "·"))))));
  const forms = c.forms.length ? el("table", { class: "rows report-table" },
    el("thead", {}, el("tr", {}, el("th", {}, "Form"), el("th", {}, "Saved"))),
    el("tbody", {}, ...c.forms.map((f) => el("tr", {}, el("td", {}, f.label), el("td", { class: "n" }, String(f.visits)))))) : null;
  const counts = el("section", {}, el("h2", {}, "Counts"), period,
    el("div", { class: "report-stats" }, stat(c.patients, "patients seen"), stat(c.new_patients, "new patients"),
      stat(c.visits, "visits"), stat(c.lab_reports, "lab reports typed in")),
    el("div", { class: "scroll" }, months), forms ? el("h2", { class: "report-sub" }, "By form") : null, forms,
    el("div", { class: "muted report-note" }, "New patient: the first record of that patient in the register falls in the month."));
  box.replaceChildren(counts, reportPatients(state, d));
}

function reportPatients(state, d) {
  const m = d.measure;
  const what = d.conditions.length ? "where " + d.conditions.join("; and ") : "everyone";
  const head = ["Name", "Clinic number", "Sex", "Last seen", "Visits", ...d.conditions];
  if (m) head.push(`${m.name_en} readings in period`, "First", "Latest", "");
  let rows = d.patients.slice(), sortBy = "name";
  const table = el("table", { class: "rows report-table report-people" });
  const value = (s) => s ? [s.value, " ", el("span", { class: "muted" }, fmtDate(s.date))] : "";
  const reading = (x) => x ? [`${fmtNum(x[1])}${m.units ? " " + m.units : ""}`, " ", el("span", { class: "muted" }, fmtDate(x[0]))] : "";
  const sorters = {
    name: (a, b) => (a.name || "").localeCompare(b.name || ""),
    last: (a, b) => (b.last_visit || "").localeCompare(a.last_visit || ""),
    latest: (a, b) => (b.readings.length ? b.readings[b.readings.length - 1][1] : -Infinity) - (a.readings.length ? a.readings[a.readings.length - 1][1] : -Infinity),
  };
  const sortable = { 0: "name", 3: "last", ...(m ? { [head.length - 2]: "latest" } : {}) };
  const draw = () => {
    rows.sort(sorters[sortBy]);
    table.replaceChildren(
      el("thead", {}, el("tr", {}, ...head.map((h, i) => sortable[i]
        ? el("th", {}, el("button", { class: "linklike", type: "button", title: "Sort", onclick: () => { sortBy = sortable[i]; draw(); } }, h + (sortBy === sortable[i] ? " ▾" : "")))
        : el("th", {}, h)))),
      el("tbody", {}, ...rows.map((p) => el("tr", {},
        el("td", {}, el("a", { href: "#p/" + p.id }, p.name)), el("td", {}, p.clinic_id || ""), el("td", {}, p.sex),
        el("td", {}, fmtDate(p.last_visit)), el("td", { class: "n" }, String(p.visits)),
        ...p.shown.map((s) => el("td", {}, value(s))),
        ...(m ? [el("td", { class: "n" }, String(p.readings.length)), el("td", {}, reading(p.readings[0])),
          el("td", {}, reading(p.readings[p.readings.length - 1])), el("td", {}, sparkline(p.readings.map((x) => x[1])))] : [])))));
  };
  draw();
  const download = reportOwner() && d.matched ? el("button", { class: "btn", type: "button", onclick: async () => {
    let res = await fetch("/api/reports/csv?r=" + reportQuery(state));
    if (res.status === 403 && (await res.clone().json().catch(() => ({}))).needs_code && await askTwoStepCode())
      res = await fetch("/api/reports/csv?r=" + reportQuery(state));  // directive 2081 §46(10)
    if (!res.ok) return alert(((await res.json().catch(() => ({}))).errors || ["The list could not be downloaded."])[0]);
    const a = el("a", { href: URL.createObjectURL(await res.blob()), download: `Aangan report ${d.from} to ${d.to}.csv` });
    document.body.append(a); a.click(); a.remove();
  } }, "Download as CSV") : null;
  return el("section", {},
    el("h2", {}, `${d.matched} patient${d.matched === 1 ? "" : "s"}`),
    el("div", { class: "muted" }, "Seen in the period, " + what + "."),
    m ? el("div", { class: "muted" }, `${d.with_reading} of them have a ${m.name_en} reading in the period.`) : null,
    d.listed < d.matched ? el("div", { class: "notice" }, `Showing the first ${d.listed}. The download has all ${d.matched}.`) : null,
    d.matched ? el("div", { class: "scroll" }, table) : null,
    download ? el("div", { class: "report-row" }, download, el("span", { class: "muted" }, "With mobile numbers, for this clinic's own use." + (clinicUser() ? " The download is noted in the audit trail." : ""))) : null);
}
