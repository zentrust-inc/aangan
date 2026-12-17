/* The production Forms screen. All definitions are stored by the clinic PC. */
"use strict";

const questionTypes = {
  Text: "Text", Numeric: "Number", Coded: "Single choice", Date: "Date", Boolean: "Existing checkbox",
  YesNo: "Yes / No", Multi: "Checklist", Calculated: "Calculated number", Label: "Label",
};
const operators = {
  is: "is", is_not: "is not", has_any: "has any of", has_none: "has none of",
  filled: "is filled", empty: "is empty", gt: "greater than", lt: "less than",
};
const calculations = { sum: "Add", difference: "Subtract", product: "Multiply", quotient: "Divide", formula: "Formula" };
const builderId = (prefix) => prefix + crypto.randomUUID().replaceAll("-", "");
const option = (value, name, selected) => el("option", { value, selected: value === selected }, name);
function builderLabel(name, control) {
  control.setAttribute("aria-label", name);
  return el("label", { class: "f" }, el("span", {}, name), control);
}
const builderBtn = (name, action, primary = false) =>
  el("button", { type: "button", class: "btn" + (primary ? " primary" : ""), onclick: action }, name);
const builderInput = (value, onchange, props = {}) =>
  el("input", { class: "i", value: value ?? "", oninput: (e) => onchange(e.target.value), ...props });
const builderSelect = (choices, current, change) =>
  el("select", { class: "i", onchange: (event) => change(event.target.value) },
    ...Object.entries(choices).map(([value, title]) => option(value, title, current)));
const builderTick = (label, current, change) => el("label", { class: "builder-tick" },
  el("input", { type: "checkbox", checked: current, onchange: (event) => change(event.target.checked) }), label);
const whoFills = (access) => ["Owner", access.doctor && "Doctors", access.staff && "Staff"].filter(Boolean).join(", ");
// "English | नेपाली" on one line: the English part is the saved answer, the Nepali part is shown beside it.
function builderPair(line) {
  const split = line.indexOf("|");
  return split < 0 ? { name_en: line.trim(), name_ne: "" }
    : { name_en: line.slice(0, split).trim(), name_ne: line.slice(split + 1).trim() };
}
const builderWords = (value) => value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
const builderFold = (value) => value.normalize("NFKC").trim().toLocaleLowerCase().replace(/\s+/g, " ");

// "Did you mean?": finds existing questions that sound like what the owner typed, allowing small misspellings,
// so the clinic does not end up with two questions that mean the same thing.
function builderEdits(a, b) {
  if (Math.abs(a.length - b.length) > 2) return 3;
  let before = [], prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], before[j - 2] + 1);
    }
    before = prev; prev = row;
  }
  return prev[b.length];
}
function builderWordLike(typed, word) {
  if (word.startsWith(typed) || (typed.length >= 3 && word.includes(typed))) return true;
  const allowed = typed.length >= 7 ? 2 : typed.length >= 4 ? 1 : 0;
  return allowed > 0 && builderEdits(typed, word) <= allowed;
}
function builderTerms(q) {
  const synonyms = Array.isArray(q.synonyms) ? q.synonyms : String(q.synonyms || "").split(/[|,]/);
  return [q.name_en, q.name_ne, ...synonyms].map((t) => builderFold(t || "")).filter(Boolean);
}
function builderLooksLike(typed, q) {
  const query = builderFold(typed || "");
  if (query.length < 2) return false;
  const words = query.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  return builderTerms(q).some((term) => {
    if (term.includes(query)) return true;
    const termWords = term.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    return words.length > 0 && words.every((w) => termWords.some((t) => builderWordLike(w, t)));
  });
}

async function productionBuilder(path) {
  if (!path.length) return builderHome();
  if (path[0] === "layouts" && path[1]) return layoutEditor(decodeURIComponent(path[1]));
  const r = await adminApi("/api/admin/builder/" + encodeURIComponent(path[0]));
  if (!r.ok) return adminPage(el("div", { class: "errors" }, r.data.errors));
  builderEditor(r.data);
}

async function builderHome() {
  const result = await adminApi("/api/admin/builder");
  if (!result.ok) return adminPage(el("div", { class: "errors" }, result.data.errors));
  const data = result.data;
  if (data.first_start) return adminPage(el("h2", {}, "Form builder"), startChoice(builderHome));
  const copy = builderSelect({ "": "Empty form", ...Object.fromEntries(data.forms
    .filter((form) => form.published).map((form) => [form.name, "Copy " + form.label_en])) }, "", () => {});
  const kind = builderSelect({ visit: "Follow-up or other visit", first: "New patient" }, "visit", () => {});
  const err = errBox();
  const [whoEl, who] = whoField();
  const upload = el("input", { class: "i", type: "file", accept: ".json,application/json" });
  const uploadReview = el("div", { class: "stack", "aria-live": "polite" });
  const sharingDetails = (metadata) => {
    const field = (key, limit) => typeof metadata?.[key] === "string" ? metadata[key].trim().slice(0, limit) : "";
    return [el("div", { class: "muted" }, field("description", 300)),
      el("div", { class: "muted" }, (field("author", 120) || "Author unknown") + " · " + (field("licence", 100) || "CC BY 4.0"))];
  };
  let importing = false;
  async function loadDraft(formPackage) {
    if (importing) return;
    importing = true;
    try {
      const r = await adminApi("/api/admin/builder/import", { package: formPackage, saved_by: who() });
      if (r.ok) location.hash = "admin/builder/" + r.data.definition.name;
      else showErr(err, r);
    } finally {
      importing = false;
    }
  }
  upload.addEventListener("change", async () => {
    uploadReview.replaceChildren();
    const file = upload.files[0];
    if (!file) return;
    if (file.size > 800000) {
      return showErr(uploadReview, { data: { errors: ["Choose a form definition file under 800 KB."] } });
    }
    let formPackage;
    try { formPackage = JSON.parse(await file.text()); }
    catch { /* Invalid files are reported below. */ }
    if (upload.files[0] !== file) return;
    if (formPackage?.format !== "aangan.form.v1" || typeof formPackage.form?.label_en !== "string") {
      return showErr(uploadReview, { data: { errors: ["Choose an aangan.form.v1 form definition."] } });
    }
    uploadReview.replaceChildren(el("div", {}, el("b", {}, formPackage.form.label_en.slice(0, 80)),
      ...sharingDetails(formPackage.form.metadata)),
      el("div", { class: "row" }, builderBtn("Import as draft", () => loadDraft(formPackage))));
  });
  adminPage(el("div", { class: "builder-page" },
    el("h2", {}, "Form builder", el("span", { class: "ne" }, " फारम निर्माता")),
    err,
    el("section", {}, el("h3", {}, "Clinic forms"),
      ...data.forms.map((form) => el("div", { class: "item" },
        el("div", { class: "grow" }, el("b", {}, form.label_en), el("div", { class: "muted" },
          [form.draft ? "Draft" : "", form.version ? "Published version " + form.version : (form.draft ? "" : "As installed"),
            form.retired ? "Out of use" : "", form.access ? "Filled by: " + whoFills(form.access) : ""].filter(Boolean).join(" · "))),
        el("a", { class: "btn small", href: "#admin/builder/" + form.name, "aria-label": "Edit " + form.label_en }, "Edit")))),
    el("section", {}, el("h3", {}, "New form"), el("div", { class: "grid" },
      builderLabel("Visit type", kind), builderLabel("Start from", copy)),
      builderBtn("Create form", async () => {
        const r = await adminApi("/api/admin/builder/new?" + new URLSearchParams({ kind: kind.value, copy: copy.value }));
        if (r.ok) builderEditor(r.data);
        else showErr(err, r);
      }, true)),
    el("section", { "aria-labelledby": "form-library-heading" }, el("h3", { id: "form-library-heading" }, "Add from the library"),
      ...(data.templates || []).map((t) => el("div", { class: "item" },
        el("div", { class: "grow" }, el("b", {}, t.label_en), t.label_ne && el("span", { class: "ne" }, " · " + t.label_ne),
          ...sharingDetails(t.metadata)),
        el("button", { type: "button", class: "btn small", "aria-label": "Import " + t.label_en + " as draft",
          onclick: () => loadDraft(t.package) }, "Import as draft")))),
    el("section", { "aria-labelledby": "form-upload-heading" }, el("h3", { id: "form-upload-heading" }, "Import a form"),
      whoEl, builderLabel("Form definition file", upload), uploadReview),
    layoutsPanel(who)));
}

// The clinic's printout layouts (register/layouts.py): one patient across all visits, printed from the patient page.
// Here the owner brings one in from a file, takes it out of use or back, and exports it to share with another clinic.
function layoutsPanel(who) {
  const list = el("div", { class: "stack" });
  const err = errBox();
  const upload = el("input", { class: "i", type: "file", accept: ".json,application/json" });
  const review = el("div", { class: "stack", "aria-live": "polite" });
  async function refresh() {
    const r = await adminApi("/api/admin/builder/layouts");
    if (!r.ok) return showErr(err, r);
    list.replaceChildren(...(r.data.layouts.length ? r.data.layouts.map((l) => el("div", { class: "item" },
      el("div", { class: "grow" }, el("b", {}, l.label_en), l.label_ne ? el("span", { class: "ne" }, " · " + l.label_ne) : null,
        el("div", { class: "muted" }, ["Version " + l.version, l.saved_by, l.retired ? "Out of use" : ""].filter(Boolean).join(" · "))),
      el("a", { class: "btn small", href: "#admin/builder/layouts/" + encodeURIComponent(l.name), "aria-label": "Edit " + l.label_en }, "Edit"),
      el("button", { type: "button", class: "btn small", "aria-label": "Export " + l.label_en, onclick: async () => {
        const x = await adminApi("/api/admin/builder/layouts/export/" + encodeURIComponent(l.name));
        if (!x.ok) return showErr(err, x);
        const url = URL.createObjectURL(new Blob([JSON.stringify(x.data, null, 2)], { type: "application/json" }));
        el("a", { href: url, download: l.label_en.replace(/[^\w ()-]+/g, "") + ".aangan.layout.v1.json" }).click();
        setTimeout(() => URL.revokeObjectURL(url), 500);
      } }, "Export"),
      el("button", { type: "button", class: "btn small", "aria-label": (l.retired ? "Bring back " : "Take out of use ") + l.label_en,
        onclick: async () => {
          const x = await adminApi("/api/admin/builder/layouts/retire", { name: l.name, retired: !l.retired, saved_by: who() });
          if (!x.ok) return showErr(err, x);
          refresh();
        } }, l.retired ? "Bring back" : "Take out of use")))
      : [el("div", { class: "muted" }, "No printout layouts yet.")]));
  }
  upload.addEventListener("change", async () => {
    review.replaceChildren();
    const file = upload.files[0];
    if (!file) return;
    if (file.size > 400000) return showErr(review, { data: { errors: ["Choose a layout file under 400 KB."] } });
    let pkg;
    try { pkg = JSON.parse(await file.text()); } catch { /* reported below */ }
    if (upload.files[0] !== file) return;
    if (pkg?.format !== "aangan.layout.v1" || typeof pkg.layout?.label_en !== "string") {
      return showErr(review, { data: { errors: ["Choose an aangan.layout.v1 file."] } });
    }
    review.replaceChildren(el("div", {}, el("b", {}, pkg.layout.label_en.slice(0, 80))),
      el("div", { class: "row" }, builderBtn("Import layout", async () => {
        const x = await adminApi("/api/admin/builder/layouts/import", { package: pkg, saved_by: who() });
        if (!x.ok) return showErr(review, x);
        review.replaceChildren(el("div", {}, "Imported: " + pkg.layout.label_en.slice(0, 80)));
        upload.value = "";
        refresh();
      })));
  });
  refresh();
  return el("section", { "aria-labelledby": "layouts-heading" },
    el("h3", { id: "layouts-heading" }, "Printout layouts", el("span", { class: "ne" }, " प्रिन्ट ढाँचा")),
    el("p", { class: "muted" }, "All of one patient's visits on one page, as your clinic sets it out. Each layout gets a Print button on the patient page."),
    err, list, el("div", { class: "row" }, el("a", { class: "btn primary", href: "#admin/builder/layouts/new" }, "New layout")),
    builderLabel("Layout file", upload), review);
}

// The owner's screen for one printout layout: its name, then its parts in order (text, tables and graphs).
// A table row or a graph shows one number: a question of this clinic, picked by name, or the owner's formula.
// What the page adds to the numbers (ideal text, ideal bands, bold limits, notes) is the owner's own words.
async function layoutEditor(name) {
  const fresh = name === "new";
  const r = await adminApi("/api/admin/builder/layouts/" + (fresh ? "questions" : "get/" + encodeURIComponent(name)));
  if (!r.ok) return adminPage(el("div", { class: "errors" }, r.data.errors));
  const questions = r.data.questions || [];
  const layout = fresh ? { label_en: "", label_ne: "", carry: [], max_visits: 0, blocks: [] } : structuredClone(r.data.layout);
  layout.carry = layout.carry || [];
  layout.blocks = layout.blocks || [];
  const [whoEl, who] = whoField();
  const err = errBox();
  const status = el("div", { class: "muted", role: "status", "aria-live": "polite" },
    fresh ? "New layout" : "Version " + r.data.layout.version);
  const parts = el("div", { class: "stack" });
  const askName = (q) => q.name_en + (q.units ? " (" + q.units + ")" : "") + " · " + q.code;
  const FORMULA = "__formula";

  // A bold limit or an ideal band: one for everyone, or one for women and one for men.
  function limitField(target, key, title, example) {
    const bySex = typeof target[key] === "object" && target[key] !== null;
    const one = builderInput(bySex ? "" : target[key], (v) => { target[key] = v; }, { placeholder: example });
    const women = builderInput(bySex ? target[key].F : "", (v) => { target[key] = { ...target[key], F: v }; }, { placeholder: example });
    const men = builderInput(bySex ? target[key].M : "", (v) => { target[key] = { ...target[key], M: v }; }, { placeholder: example });
    const split = el("div", { class: "grid", hidden: !bySex }, builderLabel(title + ", women", women), builderLabel(title + ", men", men));
    const single = builderLabel(title, one);
    single.hidden = bySex;
    const tick = builderTick("Different for women and men", bySex, (on) => {
      target[key] = on ? { F: one.value, M: one.value } : (women.value || "");
      if (on) { women.value = men.value = one.value; } else { one.value = women.value; }
      split.hidden = !on; single.hidden = on;
    });
    return el("div", { class: "stack" }, single, split, tick);
  }

  // What a row or graph shows: a recorded number picked by name, or a formula over the clinic's codes.
  function measureField(target, title) {
    const choices = { "": "Choose a number", ...Object.fromEntries(questions.map((q) => [q.code, askName(q)])), [FORMULA]: "Worked out by a formula" };
    const current = target.formula ? FORMULA : (target.code || "");
    const formulaInput = builderInput(target.formula, (v) => { target.formula = v; delete target.code; },
      { placeholder: "{weight} / ({height} / 100) ^ 2", spellcheck: false });
    const formulaLabel = builderLabel("Formula (codes in braces, as shown after the dot in the list)", formulaInput);
    formulaLabel.hidden = current !== FORMULA;
    const pick = builderSelect(choices, current, (v) => {
      formulaLabel.hidden = v !== FORMULA;
      if (v === FORMULA) { delete target.code; target.formula = formulaInput.value; }
      else { delete target.formula; target.code = v; }
    });
    const places = target.decimals == null ? "" : String(target.decimals);
    const decimals = el("select", { class: "i", onchange: (e) => {
      if (e.target.value === "") delete target.decimals; else target.decimals = Number(e.target.value);
    } }, ...[["", "As recorded"], ...["0", "1", "2", "3", "4"].map((d) => [d, d])].map(([v, t]) => option(v, t, places)));
    return el("div", { class: "grid" }, builderLabel(title, pick), builderLabel("Decimals", decimals), formulaLabel);
  }

  function move(list, i, by) {
    const j = i + by;
    if (j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    draw();
  }
  const tools = (list, i, what) => el("div", { class: "row" },
    builderBtn("Move up", () => move(list, i, -1)), builderBtn("Move down", () => move(list, i, 1)),
    builderBtn("Remove " + what, () => { list.splice(i, 1); draw(); }));

  function rowEditor(table, row, i) {
    return el("fieldset", { class: "stack layout-row" }, el("legend", {}, "Row " + (i + 1)),
      el("div", { class: "grid" },
        builderLabel("Row name", builderInput(row.en, (v) => { row.en = v; })),
        builderLabel("Row name in Nepali", builderInput(row.ne, (v) => { row.ne = v; }))),
      measureField(row, "Number to show"),
      builderLabel("Ideal (printed in the Ideal column)", builderInput(row.ideal, (v) => { row.ideal = v; }, { maxlength: 40 })),
      limitField(row, "bold", "Bold limit", ">2, <60 or 90–140"),
      el("div", { class: "grid" },
        builderLabel("Note", builderInput(row.note_en, (v) => { row.note_en = v; }, { maxlength: 300 })),
        builderLabel("Note in Nepali", builderInput(row.note_ne, (v) => { row.note_ne = v; }, { maxlength: 300 }))),
      tools(table.rows, i, "row"));
  }

  function partEditor(block, i) {
    const head = { text: "Text", table: "Table", graph: "Graph" }[block.type];
    const box = el("fieldset", { class: "stack layout-part" }, el("legend", {}, `Part ${i + 1}: ${head}`));
    if (block.type === "text") {
      box.append(
        builderLabel("Text", el("textarea", { class: "i", rows: 3, oninput: (e) => { block.en = e.target.value; } }, block.en || "")),
        builderLabel("Text in Nepali", el("textarea", { class: "i", rows: 3, oninput: (e) => { block.ne = e.target.value; } }, block.ne || "")));
    } else if (block.type === "table") {
      block.rows = block.rows || [];
      box.append(el("div", { class: "grid" },
        builderLabel("Table title", builderInput(block.en, (v) => { block.en = v; })),
        builderLabel("Table title in Nepali", builderInput(block.ne, (v) => { block.ne = v; }))),
      ...block.rows.map((row, n) => rowEditor(block, row, n)),
      el("div", { class: "row" }, builderBtn("Add row", () => { block.rows.push({ en: "" }); draw(); })));
    } else {
      box.append(el("div", { class: "grid" },
        builderLabel("Graph title", builderInput(block.en, (v) => { block.en = v; })),
        builderLabel("Graph title in Nepali", builderInput(block.ne, (v) => { block.ne = v; }))),
      measureField(block, "Number to draw"),
      builderLabel("Unit", builderInput(block.unit, (v) => { block.unit = v; }, { maxlength: 20, placeholder: "kg" })),
      limitField(block, "band", "Ideal band (shaded)", "18.5–25, <88 or >60"));
    }
    box.append(tools(layout.blocks, i, "part"));
    return box;
  }

  const carryList = el("div", { class: "row" });
  function drawCarry() {
    carryList.replaceChildren(...layout.carry.map((code, i) => {
      const q = questions.find((x) => x.code === code);
      return el("span", { class: "chip" }, q ? q.name_en : code,
        el("button", { type: "button", class: "text-action", "aria-label": "Stop carrying " + (q ? q.name_en : code),
          onclick: () => { layout.carry.splice(i, 1); drawCarry(); } }, " ×"));
    }));
  }
  const carryPick = builderSelect({ "": "Add a number to carry forward", ...Object.fromEntries(questions
    .filter((q) => q.code !== "age").map((q) => [q.code, askName(q)])) }, "", (v) => {
    if (v && !layout.carry.includes(v)) layout.carry.push(v);
    carryPick.value = "";
    drawCarry();
  });

  function draw() {
    parts.replaceChildren(...(layout.blocks.length ? layout.blocks.map(partEditor)
      : [el("div", { class: "muted" }, "No parts yet. Add a table, a graph or a text.")]));
  }

  const trial = el("input", { class: "i", type: "search", placeholder: "Name or clinic number" });
  const trialOut = el("div", { class: "stack", "aria-live": "polite" });
  async function tryOn() {
    trialOut.replaceChildren();
    if (!layout.name) return trialOut.append(el("div", { class: "muted" }, "Save the layout first."));
    const found = await api("/api/search?q=" + encodeURIComponent(trial.value.trim()));
    const list = Array.isArray(found.data) ? found.data.slice(0, 5) : [];
    trialOut.append(...(list.length ? list.map((p) => el("a", { class: "text-action", href: "#layout/" + p.id + "/" + encodeURIComponent(layout.name) },
      "Print " + p.name)) : [el("div", { class: "muted" }, "No patient matches.")]));
  }

  async function saveLayout() {
    err.replaceChildren();
    const x = await adminApi("/api/admin/builder/layouts/save", { layout, saved_by: who() });
    if (!x.ok) return showErr(err, x);
    layout.name = x.data.name;
    status.textContent = "Saved as version " + x.data.version + ".";
    if (fresh) history.replaceState(null, "", "#admin/builder/layouts/" + encodeURIComponent(x.data.name));
  }

  drawCarry();
  draw();
  adminPage(el("div", { class: "builder-page layout-editor" },
    el("h2", {}, "Printout layout", el("span", { class: "ne" }, " प्रिन्ट ढाँचा")),
    el("p", { class: "muted" }, "The ideal text, ideal bands, bold limits and notes you write here are printed as your clinic's own words."),
    status, err,
    el("section", { class: "stack" },
      el("div", { class: "grid" },
        builderLabel("Layout name", builderInput(layout.label_en, (v) => { layout.label_en = v; }, { maxlength: 80 })),
        builderLabel("Layout name in Nepali", builderInput(layout.label_ne, (v) => { layout.label_ne = v; }, { maxlength: 80 })),
        builderLabel("Visits to print (0 prints all)", builderInput(layout.max_visits, (v) => { layout.max_visits = Number(v) || 0; },
          { type: "number", min: 0, max: 24, inputmode: "numeric" }))),
      el("div", {}, el("b", {}, "Carried forward"),
        el("div", { class: "muted" }, "A formula can use the last value recorded before that date, such as height."),
        carryList, carryPick)),
    el("section", { "aria-labelledby": "layout-parts-heading" }, el("h3", { id: "layout-parts-heading" }, "Parts, printed in this order"),
      parts,
      el("div", { class: "row" },
        builderBtn("Add table", () => { layout.blocks.push({ type: "table", en: "", ne: "", rows: [{ en: "" }] }); draw(); }),
        builderBtn("Add graph", () => { layout.blocks.push({ type: "graph", en: "", ne: "" }); draw(); }),
        builderBtn("Add text", () => { layout.blocks.push({ type: "text", en: "", ne: "" }); draw(); }))),
    el("section", { class: "stack" }, whoEl, el("div", { class: "row" }, builderBtn("Save layout", saveLayout, true))),
    el("section", { class: "stack", "aria-labelledby": "layout-try-heading" },
      el("h3", { id: "layout-try-heading" }, "Try it on a patient"),
      el("div", { class: "row" }, trial, builderBtn("Find", tryOn)), trialOut)));
}

function builderEditor(state) {
  const form = state.definition;
  const errorBox = el("div", { class: "author-feedback", role: "status", "aria-live": "polite" });
  const [whoEl, who] = whoField();
  let active = { type: "form" }, insertion = null, dragging = null, dropTarget = null;
  let dirty = false, busy = false, previewing = false;
  const status = el("span", { class: "author-status", role: "status" });
  const canvas = el("div", { class: "author-canvas", "aria-label": "Form canvas" });
  const inspector = el("aside", { class: "author-inspector", "aria-label": "Form properties" });
  const selectionTitle = el("h2", { class: "author-properties-title", tabindex: "-1" });
  const activeButton = (isActive) => isActive ? "true" : "false";
  const previewSize = el("div", { class: "author-widths", role: "group", "aria-label": "Preview width", hidden: true });
  const selectedSection = () => form.sections.find((section) => section.set === active.section);
  const selectedQuestion = () => selectedSection()?.concepts.find((q) => q.id === active.id);
  const updateStatus = () => { status.textContent = dirty ? "Unsaved changes" :
    state.revision ? "Draft saved" : state.published ? "Published v" + state.published : "New draft"; };
  const mark = () => { dirty = true; updateStatus(); };
  const bind = (target, key) => (value) => {
    target[key] = value;
    mark();
    if (target.id) {
      const face = canvas.querySelector(`[data-preview-for="${target.id}"]`);
      if (face) drawFace(face, target);
      if (key === "name_en") {
        face?.parentElement.querySelector(".author-configure").setAttribute("aria-label", "Question settings: " + (value || "Untitled question"));
        if (target === selectedQuestion()) selectionTitle.textContent = value || "Question";
      }
    } else if (target === selectedSection() && key === "en") {
      selectionTitle.textContent = describeSection(target);
      canvas.querySelector(".author-section.author-selected .author-configure")?.setAttribute("aria-label",
        "Section settings: " + describeSection(target));
    }
  };
  const showMessage = (message) => errorBox.replaceChildren(el("div", { class: "muted" }, message));
  async function save(message = "Draft saved.") {
    const definition = definitionForPreview();
    const r = await adminApi("/api/admin/builder/draft", { definition, revision: state.revision,
      published: state.published ?? -1, saved_by: who() });
    if (!r.ok) { showErr(errorBox, r); return false; }
    state.revision = r.data.revision;
    dirty = false;
    updateStatus();
    showMessage(message);
    return true;
  }
  async function commitAction(action) {
    if (busy) return;
    busy = true;
    canvas.inert = inspector.inert = true;
    try { await action(); }
    catch (error) {
      if (error.message !== "signin") showErr(errorBox, { data: { errors: ["The clinic app could not complete this action. Try again."] } });
    } finally {
      busy = false;
      canvas.inert = inspector.inert = false;
    }
  }
  const used = () => new Set(form.sections.flatMap((section) => section.concepts.map((q) => q.id)));
  const fixed = (section) => section.fixed || section.single || section.concepts.some((q) => q.id === section.set);
  const describeSection = (section) => section.en || section.concepts[0]?.name_en || "Untitled section";
  const selected = (type, section, id) => active.type === type && active.section === section && active.id === id;
  function reflectSelection() {
    for (const node of canvas.querySelectorAll("[data-block-type]")) {
      const on = selected(node.dataset.blockType, node.dataset.section, node.dataset.question);
      node.classList.toggle("author-selected", on);
      node.querySelector(":scope > .author-block-head > [aria-pressed]")?.setAttribute("aria-pressed", activeButton(on));
    }
  }
  function choose(type, section, id) {
    active = { type, section, id };
    reflectSelection();
    drawInspector();
  }
  function openSettings(type, section, id) {
    choose(type, section, id);
    if (matchMedia("(max-width: 760px)").matches) selectionTitle.focus();
  }
  function focusSelected() {
    canvas.querySelector(".author-selected > .author-block-head button[aria-pressed]")?.focus();
  }
  function reorderSections(index, direction) {
    const [section] = form.sections.splice(index, 1);
    form.sections.splice(index + direction, 0, section);
    mark(); draw(); focusSelected();
  }
  function moveQuestion(source, question, target, before) {
    if (fixed(source) || fixed(target) || before === question.id) return;
    const at = source.concepts.indexOf(question);
    if (at < 0 || (before && !target.concepts.some((q) => q.id === before))) return;
    source.concepts.splice(at, 1);
    target.concepts.splice(before ? target.concepts.findIndex((q) => q.id === before) : target.concepts.length, 0, question);
    active = { type: "question", section: target.set, id: question.id };
    insertion = null;
    mark(); draw(); focusSelected();
  }
  function addQuestion(section, question, before) {
    const at = section.concepts.findIndex((q) => q.id === before);
    section.concepts.splice(at < 0 ? section.concepts.length : at, 0, question);
    active = { type: "question", section: section.set, id: question.id };
    insertion = null;
    mark(); draw();
    canvas.querySelector(".author-selected [data-question-title]")?.focus();
  }
  function drawFace(host, q) {
    if (q.datatype === "Label") { host.replaceChildren(); return; }
    if (q.datatype === "Calculated") {
      host.replaceChildren(el("span", { class: "author-calc" }, "Calculated from other answers"));
      return;
    }
    if (["Coded", "Multi"].includes(q.datatype) && !(q.answers || []).length) {
      host.replaceChildren(el("span", { class: "muted" }, "Add answer choices in Question settings."));
      return;
    }
    const field = managedField({ ...q, name_en: "", name_ne: "", required: false, note: "" }, null);
    host.replaceChildren(field.element);
  }
  function dropPoint(section, before) {
    const node = el("div", { class: "author-drop" }, before && el("button", {
      type: "button", class: "author-insert-here", "aria-label": "Insert question above " +
        (section.concepts.find((q) => q.id === before)?.name_en || "untitled question"),
      onclick: () => beginInsert(section, before),
    }, "+"));
    node.addEventListener("dragover", (event) => {
      if (!dragging || fixed(section) || before === dragging.question.id) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      if (dropTarget !== node) {
        dropTarget?.classList.remove("author-drop-active");
        dropTarget = node;
        node.classList.add("author-drop-active");
      }
    });
    node.addEventListener("dragleave", () => { if (dropTarget === node) clearDrop(); });
    node.addEventListener("drop", (event) => {
      if (!dragging || fixed(section)) return;
      event.preventDefault();
      const { section: source, question } = dragging;
      dragging = null;
      clearDrop();
      moveQuestion(source, question, section, before);
    });
    return node;
  }
  function clearDrop() {
    dropTarget?.classList.remove("author-drop-active");
    dropTarget = null;
  }
  function fieldCard(section, q) {
    const face = el("div", { class: "author-field-face", "data-preview-for": q.id, inert: true, "aria-hidden": "true" });
    drawFace(face, q);
    const setFocus = () => { if (!selected("question", section.set, q.id)) choose("question", section.set, q.id); };
    const grip = fixed(section) ? null : el("span", { class: "author-grip", draggable: "true", title: "Drag question to rearrange",
      "aria-hidden": "true", ondragstart: (event) => {
        dragging = { section, question: q };
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", q.id);
        queueMicrotask(() => canvas.classList.add("author-dragging"));
      }, ondragend: () => { dragging = null; clearDrop(); canvas.classList.remove("author-dragging"); } }, "⠿");
    const header = el("div", { class: "author-block-head" },
      grip, el("span", { class: "author-kind" }, questionTypes[q.datatype], q.required ? " · Required" : "", q.show_if ? " · Conditional" : ""),
      el("button", { class: "author-configure", type: "button", "aria-label": "Question settings: " + (q.name_en || "Untitled question"),
        "aria-pressed": "false", onclick: () => openSettings("question", section.set, q.id) }, "Settings"));
    return el("article", { class: "author-field", "data-block-type": "question", "data-section": section.set, "data-question": q.id },
      header,
      builderInput(q.name_en, bind(q, "name_en"), { class: "author-inline author-question-title", "data-question-title": "",
        "aria-label": "Question in English", placeholder: "Question in English", onfocus: setFocus }),
      builderInput(q.name_ne, bind(q, "name_ne"), { class: "author-inline author-translation", lang: "ne",
        "aria-label": "Question in Nepali", placeholder: "प्रश्न नेपालीमा", onfocus: setFocus }),
      face);
  }
  // Who may record visits with this form. Saved with the form, so a change is a draft until published.
  function accessSettings() {
    form.access = form.access || { doctor: true, staff: false };
    const tick = (role, label) => builderTick(label, Boolean(form.access[role]), (value) => {
      form.access = { ...form.access, [role]: value }; mark();
    });
    return el("fieldset", { class: "author-access", "data-access": "" },
      el("legend", {}, "Who can fill in this form"),
      tick("doctor", "Doctors"), tick("staff", "Staff"),
      el("p", { class: "muted" }, "The owner always can. Read-only accounts never can. Everyone who signs in can still read saved visits."),
      form.kind === "first" ? el("p", { class: "muted" },
        "Without Staff ticked, staff can still use this form to register a new patient: Who, address and vitals only.") : null);
  }
  // R8e: which HMIS register this form's visits go to. Saved with the form version, so earlier visits keep theirs.
  function serviceSettings() {
    return el("fieldset", { class: "author-access", "data-service": "" },
      el("legend", {}, "HMIS register"),
      builderLabel("Visits saved with this form are",
        builderSelect({ "": "Outpatient (OPD)", emergency: "Emergency service (HMIS 8.3)" }, form.service || "",
          (value) => { form.service = value; mark(); })),
      el("p", { class: "muted" }, "The HMIS monthly sheet counts emergency-service visits under Emergency Services and " +
        "section 18a, and outpatient visits under Hospital Services and section 18."));
  }
  function formTitle() {
    return el("div", { class: "author-form-title" },
      builderInput(form.label_en, bind(form, "label_en"), { class: "author-inline author-title", "aria-label": "Form name in English",
        placeholder: "Untitled form", onfocus: () => choose("form") }),
      builderInput(form.label_ne, bind(form, "label_ne"), { class: "author-inline author-translation", lang: "ne",
        "aria-label": "Form name in Nepali", placeholder: "फारमको नाम नेपालीमा", onfocus: () => choose("form") }));
  }
  function drawCanvas() {
    canvas.classList.remove("author-dragging");
    canvas.replaceChildren(formTitle(), ...form.sections.map((section) => {
      const setFocus = () => { if (!selected("section", section.set)) choose("section", section.set); };
      const fields = section.concepts.map((q) => [
        !fixed(section) ? dropPoint(section, q.id) : null,
        insertion?.section === section && insertion.before === q.id ? questionPicker(section, q.id) : null,
        fieldCard(section, q),
      ]).flat();
      return el("section", { class: "author-section", "data-block-type": "section", "data-section": section.set },
        el("div", { class: "author-block-head" }, el("span", { class: "author-kind" },
          section.repeating ? "Repeating section" : "Section", fixed(section) ? " · Built-in" : "", section.show_if ? " · Conditional" : ""),
          el("button", { class: "author-configure", type: "button", "aria-label": "Section settings: " + describeSection(section),
            "aria-pressed": "false", onclick: () => openSettings("section", section.set) }, "Settings")),
        builderInput(section.en, bind(section, "en"), { class: "author-inline author-section-title", "aria-label": "Section title in English",
          placeholder: describeSection(section), onfocus: setFocus }),
        builderInput(section.ne, bind(section, "ne"), { class: "author-inline author-translation", lang: "ne",
          "aria-label": "Section title in Nepali", placeholder: "खण्डको शीर्षक", onfocus: setFocus }),
        ...fields,
        !fixed(section) ? dropPoint(section, null) : null,
        !fixed(section) && insertion?.section === section && insertion.before == null ? questionPicker(section, null) : null,
        !fixed(section) && !(insertion?.section === section && insertion.before == null) ?
          builderBtn("+ Add question", () => beginInsert(section, null)) : null);
    }), el("div", { class: "author-canvas-add" }, builderBtn("+ Add section", addSection),
      builderBtn("Use a usual section", () => { choose("form"); inspector.querySelector("select")?.focus(); })));
    reflectSelection();
  }
  function beginInsert(section, before) {
    if (busy) return;
    insertion = { section, before };
    drawCanvas();
    canvas.querySelector("[data-insert-question]")?.focus();
  }
  function addSection() {
    const section = { set: builderId("s_"), en: "", ne: "", concepts: [], repeating: false };
    form.sections.push(section);
    active = { type: "section", section: section.set };
    mark(); draw();
    canvas.querySelector(".author-section.author-selected input")?.focus();
  }

  function preceding(section, question) {
    const earlier = [];
    for (const s of form.sections) {
      if (!question && s === section) break;
      for (const q of s.concepts) {
        if (q === question) return earlier;
        if (!s.repeating && q.datatype !== "Label" && !q.retired) earlier.push(q);
      }
    }
    return earlier;
  }
  function drawInspector() {
    const section = selectedSection(), q = selectedQuestion();
    inspector.hidden = previewing;
    if (previewing) return;
    selectionTitle.textContent = q ? q.name_en || "Question" : section ? describeSection(section) : "Form settings";
    let children;
    if (q) {
      const index = section.concepts.indexOf(q);
      const destinations = Object.fromEntries(form.sections.filter((s) => s !== section && !fixed(s))
        .map((s) => [s.set, describeSection(s)]));
      const buttons = [
        step("Move question up", !fixed(section) && index > 0,
          () => moveQuestion(section, q, section, section.concepts[index - 1].id), "↑"),
        step("Move question down", !fixed(section) && index + 1 < section.concepts.length,
          () => moveQuestion(section, q, section, section.concepts[index + 2]?.id || null), "↓"),
      ];
      const known = state.concepts.some((concept) => concept.id === q.id);
      children = [el("div", { class: "muted" }, questionTypes[q.datatype]),
        known && el("p", { class: "muted author-meaning" },
          "Answers already saved under this question stay with it. Change the wording only to say the same thing better. " +
          "To ask something else, remove it and add a new question. Old visits keep their answers."),
        !["Label", "Calculated"].includes(q.datatype) && builderTick("Required", q.required, (value) => { bind(q, "required")(value); drawCanvas(); }),
        questionOptions(q, preceding(section, q), fixed(section)),
        !fixed(section) && ruleEditor("Show question when", q, preceding(section, q)),
        !fixed(section) && el("div", { class: "author-position stack" },
          el("div", { class: "row" }, ...buttons, builderBtn("Insert after", () => beginInsert(section, section.concepts[index + 1]?.id || null))),
          Object.keys(destinations).length ? builderLabel("Move to section", builderSelect({ "": "Choose a section", ...destinations }, "", (value) => {
            const destination = form.sections.find((s) => s.set === value);
            if (destination) moveQuestion(section, q, destination, null);
          })) : null,
          builderBtn("Remove question", () => { section.concepts.splice(index, 1); active = { type: "section", section: section.set }; mark(); draw(); }))];
    } else if (section) {
      const index = form.sections.indexOf(section);
      children = [fixed(section) ? el("div", { class: "muted" }, "This built-in section keeps its questions.") :
        builderTick("Repeat this section", section.repeating, (value) => { bind(section, "repeating")(value); drawCanvas(); }),
        !fixed(section) && ruleEditor("Show section when", section, preceding(section)),
        el("div", { class: "row" },
          step("Move section up", index > 0, () => reorderSections(index, -1), "↑"),
          step("Move section down", index + 1 < form.sections.length, () => reorderSections(index, 1), "↓"),
          !(form.kind === "first" && section.set === "identity") && builderBtn("Remove section", () => {
            form.sections.splice(index, 1); active = { type: "form" }; insertion = null; mark(); draw();
          }))];
    } else {
      children = [builderTick("In use after publishing", !form.retired, (value) => bind(form, "retired")(!value)),
        accessSettings(), serviceSettings(), whoEl, sectionSettings(), builderLabel("Publication note", publishNote),
        el("details", {}, el("summary", {}, "Sharing details"),
          builderLabel("Author", builderInput(form.metadata.author, bind(form.metadata, "author"), { maxlength: 120 })),
          builderLabel("Licence", builderInput(form.metadata.licence, bind(form.metadata, "licence"), { maxlength: 100, placeholder: "CC BY 4.0" })),
          builderLabel("Description", el("textarea", { class: "i", rows: 3, maxlength: 300,
            oninput: (event) => bind(form.metadata, "description")(event.target.value) }, form.metadata.description))),
        builderBtn("Export definition", () => commitAction(exported)), publishedHistory()];
    }
    inspector.replaceChildren(el("div", { class: "author-block-head" }, el("span", { class: "author-kind" },
      q ? "Question settings" : section ? "Section settings" : "Form settings")), selectionTitle, ...children.flat().filter((child) => child != null && child !== false));
  }
  function draw() {
    drawCanvas();
    drawInspector();
  }
  const step = (title, enabled, click, glyph) =>
    el("button", { type: "button", class: "ic", "aria-label": title, title, disabled: !enabled, onclick: click }, glyph);
  function sectionSettings() {
    const picker = builderSelect({ "": "Pick a usual section", ...Object.fromEntries(state.sections.map((s) =>
      [s.key, s.label_en || s.first || s.key])) }, "", () => {});
    return el("div", { class: "stack" }, builderLabel("Usual sections", picker), builderBtn("Add usual section", () => commitAction(async () => {
      const key = picker.value;
      if (!key || form.sections.some((s) => s.set === key)) return;
      const r = await adminApi("/api/admin/builder/section/" + encodeURIComponent(key));
      if (!r.ok) return showErr(errorBox, r);
      const existing = used();
      if (r.data.section.concepts.some((q) => existing.has(q.id)))
        return showErr(errorBox, { data: { errors: ["This section contains a question already on the form."] } });
      form.sections.push(r.data.section);
      active = { type: "section", section: key };
      mark(); draw(); focusSelected();
    })));
  }

  function questionOptions(q, earlier, fixed) {
    const controls = [builderLabel("Help text", builderInput(q.note, bind(q, "note")))];
    if (q.datatype !== "Label") {
      controls.push(builderLabel("Code (LOINC)", builderInput(q.loinc, bind(q, "loinc"), { placeholder: "Optional" })));
    }
    if (q.datatype === "Text") controls.push(builderTick("Long answer", q.long, bind(q, "long")));
    if (["Coded", "Multi", "YesNo"].includes(q.datatype)) {
      const answerCodes = el("div", { class: "grid" });
      const drawCodes = () => {
        const choices = q.datatype === "YesNo" ? ["Yes", "No"] : [...new Set(q.answers || [])];
        // ICD-11 is what Nepal's NP Core asks for on health problems; ICD-10 stays for clinics that use it.
        // Each is typed by the owner; neither is filled in from the other.
        answerCodes.replaceChildren(...choices.flatMap((answer) => [["icd11", "ICD-11", "Optional"], ["icd10", "ICD-10", "Optional"]]
          .map(([key, title, hint]) => {
            const code = Object.hasOwn(q[key] || {}, answer) ? q[key][answer] : "";
            return builderLabel(title + " · " + answer, builderInput(code, (value) => {
              q[key] = { ...q[key], [answer]: value };
              mark();
            }, { placeholder: hint }));
          })));
      };
      if (!fixed && q.datatype !== "YesNo") {
        if (q.datatype === "Multi") {
          controls.push(builderTick("Group choices by body region", q.regions != null, (enabled) => {
            if (enabled) q.regions = [{ name_en: "", name_ne: "", answers: (q.answers || []).map((name_en) => ({ name_en })) }];
            else delete q.regions;
            mark(); draw();
          }));
        }
        if (!q.regions) controls.push(el("p", { class: "muted", style: "grid-column: 1 / -1" },
          "One choice per line. For Nepali, write English | नेपाली. The English words are what is saved."));
        controls.push(q.regions ? regionOptions(q, drawCodes) : builderLabel("Choices, one per line", el("textarea", { class: "i", rows: 6,
          oninput: (event) => {
            const lines = builderWords(event.target.value).map(builderPair);
            q.answers_ne = Object.fromEntries(lines.filter((l) => l.name_ne).map((l) => [l.name_en, l.name_ne]));
            bind(q, "answers")([...new Set(lines.map((l) => l.name_en).filter(Boolean))]);
            drawCodes();
          } }, (q.answers || []).map((a) => a + (q.answers_ne?.[a] ? " | " + q.answers_ne[a] : "")).join("\n"))));
        if (q.datatype === "Multi") {
          q.exclusive ||= q.none_choice ? [q.none_choice] : [];
          controls.push(builderLabel("Choices that clear the others (optional), one per line", el("textarea", { class: "i", rows: 2,
            placeholder: "e.g. None of these",
            oninput: (event) => { q.none_choice = ""; bind(q, "exclusive")(builderWords(event.target.value)); } }, q.exclusive.join("\n"))));
          controls.push(builderLabel("Most choices allowed (optional)", builderInput(q.max_choices ?? "", (value) =>
            bind(q, "max_choices")(value === "" ? null : Number(value)), { type: "number", min: 1, step: 1, placeholder: "No limit" })));
        }
      }
      drawCodes();
      controls.push(el("details", { class: "author-answer-codes" },
        el("summary", {}, "Answer codes (ICD-11, ICD-10)"), answerCodes));
    }
    if (["Numeric", "Calculated"].includes(q.datatype)) {
      controls.push(builderLabel("Unit", builderInput(q.units, bind(q, "units"),
        { readonly: state.concepts.some((concept) => concept.id === q.id) })));
      for (const [key, title] of Object.entries({
        absolute_low: "Lowest possible", absolute_high: "Highest possible", warning_low: "Warn below", warning_high: "Warn above",
      })) controls.push(builderLabel(title, builderInput(q[key], bind(q, key), { type: "number", step: "any" })));
    }
    if (q.datatype === "Calculated") {
      q.calculation ||= { operation: "sum", fields: [] };
      const fields = earlier.filter((c) => ["Numeric", "Calculated"].includes(c.datatype));
      const choices = { "": "Choose an earlier number", ...Object.fromEntries(fields.map((f) => [f.id, f.name_en])) };
      q.calculation.fields ||= [];
      controls.push(builderLabel("Operation", builderSelect(calculations, q.calculation.operation, (value) => {
        const sign = { sum: " + ", difference: " - ", product: " * ", quotient: " / " }[q.calculation.operation];
        if (value === "formula" && !q.calculation.expression && sign)
          q.calculation.expression = q.calculation.fields.filter(Boolean).map((f) => "{" + f + "}").join(sign);
        q.calculation.operation = value; mark(); drawInspector();
      })));
      if (q.calculation.operation === "formula") controls.push(formulaEditor(q, fields));
      else controls.push(...Array.from({ length: 6 }, (_, i) => builderLabel("Input " + (i + 1) + (i > 1 ? " (optional)" : ""),
        builderSelect(choices, q.calculation.fields[i] || "", (value) => { q.calculation.fields[i] = value; mark(); }))));
    }
    return el("div", { class: "grid" }, ...controls);
  }

  function regionOptions(q, drawCodes) {
    const updateAnswers = () => {
      bind(q, "answers")([...new Set(q.regions.flatMap((part) => part.answers.map((answer) => answer.name_en).filter(Boolean)))]);
      drawCodes();
    };
    const updateGroups = () => { updateAnswers(); drawInspector(); };
    return el("div", { class: "stack" },
      el("p", { class: "muted" }, "One symptom per line. For a Nepali label, use English | नेपाली."),
      ...q.regions.map((part, index) => el("fieldset", { class: "author-access" },
        el("legend", {}, "Body region " + (index + 1)),
        builderLabel("Region in English", builderInput(part.name_en, (value) => { part.name_en = value; bind(q, "regions")(q.regions); })),
        builderLabel("Region in Nepali", builderInput(part.name_ne, (value) => { part.name_ne = value; bind(q, "regions")(q.regions); })),
        builderLabel("Symptoms, one per line", el("textarea", { class: "i", rows: 4, oninput: (event) => {
          part.answers = builderWords(event.target.value).map(builderPair);
          updateAnswers();
        } }, part.answers.map((answer) => answer.name_en + (answer.name_ne ? " | " + answer.name_ne : "")).join("\n"))),
        builderBtn("Remove region", () => { q.regions.splice(index, 1); updateGroups(); }))),
      builderBtn("Add region", () => { q.regions.push({ name_en: "", name_ne: "", answers: [] }); updateGroups(); }));
  }

  // The owner writes question names in braces, {Weight}; the form stores their codes, so renaming a question
  // later does not break the formula. A name used by two earlier questions is shown by its code instead.
  function formulaEditor(q, fields) {
    const usable = (f) => f.name_en && !/[{}]/.test(f.name_en) && f.name_en.length <= 80 &&
      fields.filter((g) => builderFold(g.name_en || "") === builderFold(f.name_en)).length === 1;
    const shown = (expr) => (expr || "").replace(/\{\s*([^{}]+?)\s*\}/g, (all, key) => {
      const f = fields.find((g) => g.id === key);
      return "{" + (f && usable(f) ? f.name_en : key) + "}";
    });
    const stored = (text) => text.replace(/\{\s*([^{}]+?)\s*\}/g, (all, key) => {
      if (fields.some((g) => g.id === key)) return "{" + key + "}";
      const hits = fields.filter((g) => usable(g) && builderFold(g.name_en) === builderFold(key));
      return "{" + (hits.length === 1 ? hits[0].id : key) + "}";
    });
    const check = el("p", { class: "muted", role: "status", "aria-live": "polite" });
    const area = el("textarea", { class: "i", rows: 3, spellcheck: false,
      placeholder: "e.g. round({Weight} / ({Height} / 100) ^ 2, 1)",
      oninput: () => { q.calculation.expression = stored(area.value); mark(); verify(); } }, shown(q.calculation.expression));
    function verify() {
      try {
        const { fields: used } = formulaParse(q.calculation.expression || "");
        const unknown = used.filter((key) => !fields.some((g) => g.id === key));
        if (unknown.length) throw new FormulaError(`{${unknown[0]}} is not an earlier number question on this form.`);
        check.className = "muted";
        check.textContent = "Uses " + used.map((key) => fields.find((g) => g.id === key).name_en || key).join(", ") +
          ". Blank if any of them is blank.";
      } catch (error) {
        if (!(error instanceof FormulaError)) throw error;
        check.className = "errors";
        check.textContent = error.message;
      }
    }
    const insert = builderSelect({ "": "Insert an earlier number", ...Object.fromEntries(fields.map((f) => [f.id, f.name_en || f.id])) }, "",
      (key) => {
        if (!key) return;
        const f = fields.find((g) => g.id === key), word = "{" + (usable(f) ? f.name_en : key) + "}";
        const at = area.selectionStart ?? area.value.length;
        area.value = area.value.slice(0, at) + word + area.value.slice(area.selectionEnd ?? at);
        area.dispatchEvent(new Event("input"));
        insert.value = ""; area.focus();
      });
    verify();
    return el("div", { class: "stack", style: "grid-column: 1 / -1" },
      builderLabel("Formula", area), check, builderLabel("Insert an earlier number", insert),
      el("p", { class: "muted" }, "Use + − × ÷ (or * /), ^ for power, brackets, and round(x, 1), min(a, b), max(a, b), ln(x), exp(x), sqrt(x), abs(x). " +
        "Example, BMI from kg and cm: round({Weight} / ({Height} / 100) ^ 2, 1)"));
  }

  function questionPicker(section, before) {
    const words = builderInput("", suggest, { "data-insert-question": "", placeholder: "e.g. Sleep quality", required: true });
    const pick = builderSelect(Object.fromEntries(Object.entries(questionTypes).filter(([key]) => key !== "Boolean")), "Text", () => {});
    const matches = el("div", { class: "stack author-matches", role: "status" });
    let shown = [], confirmed = "";
    function onForm() {
      const here = new Map();
      for (const s of form.sections) for (const q of s.concepts) if (!q.retired) here.set(q.id, { q, s });
      return here;
    }
    function suggest(value) {
      confirmed = "";
      const here = onForm();
      const found = new Map();
      for (const { q, s } of here.values()) if (builderLooksLike(value, q)) found.set(q.id, { q, s, here: true });
      for (const q of state.concepts) if (!found.has(q.id) && !here.has(q.id) && builderLooksLike(value, q)) found.set(q.id, { q });
      shown = [...found.values()].slice(0, 6);
      matches.replaceChildren(...(shown.length ? [el("div", { class: "muted" }, "Did you mean?"), el("div", { class: "row" },
        ...shown.map(({ q, s, here: already }) => already
          ? builderBtn("Already on this form: " + q.name_en, () => {
            insertion = null; active = { type: "question", section: s.set, id: q.id }; draw(); focusSelected();
          })
          : builderBtn("Use existing: " + q.name_en, () => addQuestion(section, structuredClone(q), before))))] : []));
    }
    return el("form", { class: "author-insert stack", onsubmit: (event) => {
      event.preventDefault();
      const name = words.value.trim();
      if (!name) { words.focus(); return; }
      if (shown.length && confirmed !== name) {
        confirmed = name;
        matches.append(el("div", { class: "errors" },
          "A question like this already exists. Use it, so answers from every visit stay together. " +
          "If yours asks something different, press Add new question again."));
        return;
      }
      addQuestion(section, { id: builderId("q_"), datatype: pick.value, name_en: name, name_ne: "", answers: [] }, before);
    } }, builderLabel("Add a question", words), builderLabel("Answer type", pick),
      el("div", { class: "row" },
        el("button", { class: "btn primary", type: "submit" }, "Add new question"),
        builderBtn("Cancel", () => { insertion = null; drawCanvas(); })), matches);
  }

  function ruleEditor(title, target, earlier) {
    const rule = target.show_if;
    const choices = { "": "Choose an earlier question", ...Object.fromEntries(earlier.map((q) => [q.id, q.name_en])) };
    return el("details", { class: "builder-rules", open: Boolean(rule) }, el("summary", {}, title),
      !rule ? builderBtn("Add rule", () => {
        target.show_if = { join: "ALL", conditions: [{ field: earlier[0]?.id || "", op: "filled", value: null }] }; mark(); draw();
      }) : el("div", { class: "stack" },
        builderLabel("Match", builderSelect({ ALL: "All conditions", ANY: "Any condition" }, rule.join, bind(rule, "join"))),
        ...rule.conditions.map((test, index) => el("div", { class: "grid" },
          builderLabel("Earlier question", builderSelect(choices, test.field, bind(test, "field"))),
          builderLabel("Comparison", builderSelect(operators, test.op, (op) => {
            test.op = op; test.value = null; mark(); draw();
          })),
          !["filled", "empty"].includes(test.op) && builderLabel("Value", builderInput(
            Array.isArray(test.value) ? test.value.join(", ") : test.value,
            (value) => bind(test, "value")(["has_any", "has_none"].includes(test.op) ? value.split(",").map((v) => v.trim()) : value))),
          builderBtn("Remove condition", () => {
            rule.conditions.splice(index, 1); if (!rule.conditions.length) target.show_if = null; mark(); draw();
          }))),
        rule.conditions.length < 3 && builderBtn("Add condition", () => {
          rule.conditions.push({ field: earlier[0]?.id || "", op: "filled", value: null }); mark(); draw();
        })));
  }

  const publishNote = builderInput("", () => {}, { placeholder: "Optional change note" });
  async function exported() {
    // Unsaved edits are saved as the draft first; an unchanged published form is exported as published.
    if ((dirty || !state.published) && !(await save())) return;
    historyReplaceForm(form.name);
    const r = await adminApi("/api/admin/builder/export/" + form.name + (state.revision ? "?draft=1" : ""));
    if (!r.ok) return showErr(errorBox, r);
    const url = URL.createObjectURL(new Blob([JSON.stringify(r.data, null, 2)], { type: "application/json" }));
    el("a", { href: url, download: form.name + ".aangan.form.v1.json" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 500);
  }
  function definitionForPreview() {
    const copy = structuredClone(form);
    for (const s of copy.sections) for (const q of s.concepts) {
      if (q.calculation) q.calculation.fields = (q.calculation.fields || []).filter(Boolean);
    }
    return { ...copy, managed: true };
  }
  function publishedHistory() {
    const versions = [...(state.history || [])];
    if (["first_visit", "follow_up", "vitals_only"].includes(form.name)) versions.push({ version: 0 });
    if (!versions.length) return null;
    return el("details", {}, el("summary", {}, "Published history"), ...versions.map((version) =>
      el("div", { class: "item" }, el("div", { class: "grow" },
        version.version ? "Version " + version.version : "As installed",
        el("div", { class: "muted" }, [version.saved_by, version.saved_at, version.note].filter(Boolean).join(" · "))),
        builderBtn("Put back", () => commitAction(async () => {
          if (!confirm("Publish this earlier version again?")) return;
          const r = await adminApi("/api/admin/builder/restore", { name: form.name, version: version.version, saved_by: who() });
          if (!r.ok) return showErr(errorBox, r);
          forgetForms(); await productionBuilder([form.name]);
        })))));
  }
  const workspace = el("div", { class: "author-workspace" }, canvas, inspector);
  let phone = false, previewHost = null, editorScroll = 0;
  const phoneButton = builderBtn("Phone width", () => setWidth(true));
  const pcButton = builderBtn("PC width", () => setWidth(false));
  function setWidth(narrow) {
    phone = narrow;
    previewHost?.classList.toggle("form-preview-phone", phone);
    phoneButton.setAttribute("aria-pressed", activeButton(phone));
    pcButton.setAttribute("aria-pressed", activeButton(!phone));
  }
  async function openPreview() {
    if (busy || previewing) return;
    editorScroll = window.scrollY;
    previewing = true;
    const host = el("div", { class: "author-preview", "aria-label": "Visit preview" }, "Loading preview…");
    previewHost = host;
    workspace.hidden = actions.hidden = true;
    previewSize.hidden = false;
    workspace.after(host);
    setWidth(phone);
    window.scrollTo(0, 0);
    try { await showForm(form.name, { preview: definitionForPreview(), previewHost: host }); }
    catch { host.textContent = "The preview could not be loaded."; }
  }
  function closePreview() {
    previewHost?.remove();
    previewHost = null;
    previewing = false;
    workspace.hidden = actions.hidden = false;
    previewSize.hidden = true;
    previewButton.focus({ preventScroll: true });
    window.scrollTo(0, editorScroll);
  }
  previewSize.append(builderBtn("Back to editor", closePreview), phoneButton, pcButton,
    el("span", { class: "muted" }, "Preview answers are never saved"));
  const previewButton = builderBtn("Preview", openPreview);
  const actions = el("div", { class: "author-toolbar-actions" },
    builderBtn("Form settings", () => {
      choose("form");
      inspector.querySelector("input")?.focus();
    }),
    builderBtn("Save draft", () => commitAction(async () => {
      if (await save()) historyReplaceForm(form.name);
    })), previewButton,
    builderBtn("Publish", () => commitAction(async () => {
      if (!confirm("Publish this version for new visits?") || !(await save())) return;
      const r = await adminApi("/api/admin/builder/publish", {
        name: form.name, revision: state.revision, published: state.published ?? -1, saved_by: who(), note: publishNote.value,
      });
      if (!r.ok) return showErr(errorBox, r);
      forgetForms();
      historyReplaceForm(form.name);
      await productionBuilder([form.name]);
    }), true));
  adminPage(el("div", { class: "visual-author" },
    el("div", { class: "author-toolbar" },
      el("div", { class: "author-toolbar-main" },
        el("a", { href: "#admin/builder", onclick: (event) => {
          if (dirty && !confirm("Leave without saving the draft?")) event.preventDefault();
        } }, "All forms"), status, actions, previewSize), errorBox),
    workspace));
  updateStatus();
  draw();
}

function historyReplaceForm(name) {
  window.history.replaceState(null, "", "#admin/builder/" + name);
}

