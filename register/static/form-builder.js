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
const calculations = { sum: "Add", difference: "Subtract", product: "Multiply", quotient: "Divide" };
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
const builderWords = (value) => value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
const builderFold = (value) => value.normalize("NFKC").trim().toLocaleLowerCase().replace(/\s+/g, " ");

async function productionBuilder(path) {
  if (!path.length) return builderHome();
  const r = await adminApi("/api/admin/builder/" + encodeURIComponent(path[0]));
  if (!r.ok) return adminPage(el("div", { class: "errors" }, r.data.errors));
  builderEditor(r.data);
}

async function builderHome() {
  const result = await adminApi("/api/admin/builder");
  if (!result.ok) return adminPage(el("div", { class: "errors" }, result.data.errors));
  const data = result.data;
  if (data.first_start) return adminPage(el("h2", {}, "Form builder"), startChoice(builderHome));
  const copy = builderSelect({ "": "Start with a basic form", ...Object.fromEntries(data.forms
    .filter((form) => form.published).map((form) => [form.name, "Copy " + form.label_en])) }, "", () => {});
  const kind = builderSelect({ visit: "Follow-up or other visit", first: "New patient" }, "visit", () => {});
  const err = errBox();
  const [whoEl, who] = whoField();
  const upload = el("input", { class: "i", type: "file", accept: ".json,application/json" });
  async function loadDraft(formPackage) {
    const r = await adminApi("/api/admin/builder/import", { package: formPackage, saved_by: who() });
    if (r.ok) location.hash = "admin/builder/" + r.data.definition.name;
    else showErr(err, r);
  }
  adminPage(el("div", { class: "builder-page" },
    el("h2", {}, "Form builder", el("span", { class: "ne" }, " फारम निर्माता")),
    err,
    el("section", {}, el("h3", {}, "Clinic forms"),
      ...data.forms.map((form) => el("div", { class: "item" },
        el("div", { class: "grow" }, el("b", {}, form.label_en), el("div", { class: "muted" },
          [form.draft ? "Draft" : "", form.version ? "Published version " + form.version : (form.draft ? "" : "As installed"),
            form.retired ? "Out of use" : ""].filter(Boolean).join(" · "))),
        el("a", { class: "btn small", href: "#admin/builder/" + form.name, "aria-label": "Edit " + form.label_en }, "Edit")))),
    el("section", {}, el("h3", {}, "New form"), el("div", { class: "grid" },
      builderLabel("Visit type", kind), builderLabel("Start from", copy)),
      builderBtn("Create form", async () => {
        const r = await adminApi("/api/admin/builder/new?" + new URLSearchParams({ kind: kind.value, copy: copy.value }));
        if (r.ok) builderEditor(r.data);
        else showErr(err, r);
      }, true)),
    el("section", {}, el("h3", {}, "Import or use a template"), whoEl, builderLabel("Form definition file", upload),
      el("div", { class: "row" },
        builderBtn("Import as draft", async () => {
          if (!upload.files[0] || upload.files[0].size > 800000)
            return showErr(err, { data: { errors: ["Choose a form definition file under 800 KB."] } });
          try { await loadDraft(JSON.parse(await upload.files[0].text())); }
          catch (e) { showErr(err, { data: { errors: ["The form definition file could not be read."] } }); }
        }),
        ...Object.keys(builderTemplates).map((name) => builderBtn(name, () => loadDraft(builderTemplates[name]())))))));
}

function builderEditor(state) {
  const form = state.definition;
  const errorBox = el("div", { role: "status", "aria-live": "polite" });
  const [whoEl, who] = whoField();
  let current = null;
  let dirty = false;
  const status = el("span", { class: "muted" });
  const mark = () => { dirty = true; status.textContent = "Unsaved changes"; };
  const bind = (target, key) => (v) => { target[key] = v; mark(); };
  const list = el("div", { class: "stack builder-sections" });
  const showMessage = (message) => errorBox.replaceChildren(el("div", { class: "muted" }, message));
  async function save(message = "Draft saved.") {
    const definition = definitionForPreview();
    const r = await adminApi("/api/admin/builder/draft", { definition, revision: state.revision,
      published: state.published ?? -1, saved_by: who() });
    if (!r.ok) { showErr(errorBox, r); return false; }
    state.revision = r.data.revision;
    dirty = false;
    status.textContent = "Draft saved";
    showMessage(message);
    return true;
  }
  const used = () => new Set(form.sections.flatMap((section) => section.concepts.map((q) => q.id)));
  const move = (array, index, delta) => {
    [array[index], array[index + delta]] = [array[index + delta], array[index]];
    mark();
    draw();
  };
  const step = (title, enabled, click, glyph) =>
    el("button", { type: "button", class: "ic", "aria-label": title, title, disabled: !enabled, onclick: click }, glyph);
  const open = (key) => { current = key; draw(); };

  function draw() {
    const earlier = [];
    list.replaceChildren(...form.sections.map((s, index) => {
      const preceding = earlier.slice();
      const qEditors = s.concepts.map((question, rank) => {
        const before = earlier.slice();
        if (!s.repeating && question.datatype !== "Label" && !question.retired) earlier.push(question);
        return el("details", { open: current === question.id, class: "builder-question" },
          el("summary", {}, question.name_en || "New question", " ",
            el("span", { class: "muted" }, questionTypes[question.datatype])),
          el("div", { class: "muted" }, "Rewording keeps the same question. If its meaning changes, remove it from this form and add a new question."),
          el("div", { class: "grid" },
            builderLabel("Question in English", builderInput(question.name_en, bind(question, "name_en"))),
            builderLabel("प्रश्न नेपालीमा", builderInput(question.name_ne, bind(question, "name_ne")))),
          el("div", { class: "row" },
            step("Move question up", rank > 0, () => move(s.concepts, rank, -1), "↑"),
            step("Move question down", rank < s.concepts.length - 1, () => move(s.concepts, rank, 1), "↓"),
            !s.fixed && builderBtn("Remove from form", () => { s.concepts.splice(rank, 1); mark(); draw(); }),
            !["Label", "Calculated"].includes(question.datatype) && builderTick("Required", question.required, bind(question, "required"))),
          questionOptions(question, before, s.fixed),
          !s.fixed && ruleEditor("Show question when", question, before));
      });
      const add = questionPicker(s);
      return el("section", {}, el("div", { class: "row builder-section-header" },
        el("h3", {}, s.en || (s.single ? s.concepts[0]?.name_en : s.set) || "Section"),
        step("Move section up", index > 0, () => move(form.sections, index, -1), "↑"),
        step("Move section down", index < form.sections.length - 1, () => move(form.sections, index, 1), "↓"),
        !(form.kind === "first" && s.set === "identity") && builderBtn("Remove section", () => {
          form.sections.splice(index, 1); mark(); draw();
        })),
      el("div", { class: "grid" }, builderLabel("Section title in English", builderInput(s.en, bind(s, "en"))),
        builderLabel("खण्डको शीर्षक", builderInput(s.ne, bind(s, "ne")))),
      !s.fixed && el("div", { class: "row" }, builderTick("Repeat this section", s.repeating, (value) => {
        bind(s, "repeating")(value); draw();
      })),
      !s.fixed && ruleEditor("Show section when", s, preceding),
      ...qEditors, !s.fixed && add);
    }));
  }

  function questionOptions(q, earlier, fixed) {
    const controls = [builderLabel("Help text", builderInput(q.note, bind(q, "note")))];
    if (q.datatype === "Text") controls.push(builderTick("Long answer", q.long, bind(q, "long")));
    if (!fixed && ["Coded", "Multi"].includes(q.datatype)) {
      controls.push(builderLabel("Choices, one per line", el("textarea", { class: "i", rows: 4,
        oninput: (event) => bind(q, "answers")(builderWords(event.target.value)) }, (q.answers || []).join("\n"))));
      if (q.datatype === "Multi") controls.push(builderLabel("Exclusive choice (optional)", builderInput(q.none_choice, bind(q, "none_choice"),
        { placeholder: "e.g. None of these" })));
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
      controls.push(builderLabel("Operation", builderSelect(calculations, q.calculation.operation, bind(q.calculation, "operation"))));
      controls.push(...Array.from({ length: 6 }, (_, i) => builderLabel("Input " + (i + 1) + (i > 1 ? " (optional)" : ""),
        builderSelect(choices, q.calculation.fields[i] || "", (value) => { q.calculation.fields[i] = value; mark(); }))));
    }
    return el("div", { class: "grid" }, ...controls);
  }

  function questionPicker(section) {
    const words = builderInput("", suggest, { placeholder: "e.g. Sleep quality" });
    const pick = builderSelect(Object.fromEntries(Object.entries(questionTypes).filter(([key]) => key !== "Boolean")), "Text", () => {});
    const matches = el("div", { class: "row" });
    function suggest(value) {
      const query = builderFold(value);
      const existing = used();
      matches.replaceChildren(...(query.length < 2 ? [] : state.concepts.filter((q) => {
        const aliases = Array.isArray(q.synonyms) ? q.synonyms : (q.synonyms || "").split("|");
        return !existing.has(q.id) && [q.name_en, q.name_ne, ...aliases].some((term) => builderFold(term || "").includes(query));
      }).slice(0, 5).map((q) => builderBtn("Use existing: " + q.name_en, () => {
        section.concepts.push(structuredClone(q)); mark(); open(q.id);
      }))));
    }
    return el("div", { class: "builder-add" }, el("div", { class: "grid" }, builderLabel("Add a question", words),
      builderLabel("Answer type", pick)),
      builderBtn("Add new question", () => {
        if (!words.value.trim()) return showErr(errorBox, { data: { errors: ["Type the question in English first."] } });
        const q = { id: builderId("q_"), datatype: pick.value, name_en: words.value.trim(), name_ne: "", answers: [] };
        section.concepts.push(q); mark(); open(q.id);
      }), matches);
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

  const sectionPicker = builderSelect({ "": "Pick a usual section", ...Object.fromEntries(state.sections.map((s) =>
    [s.key, s.label_en || s.first || s.key])) }, "", () => {});
  const publishNote = builderInput("", () => {}, { placeholder: "Optional change note" });
  async function exported() {
    if (!(await save())) return;
    const r = await adminApi("/api/admin/builder/export/" + form.name + "?draft=1");
    if (!r.ok) return showErr(errorBox, r);
    const url = URL.createObjectURL(new Blob([JSON.stringify(r.data, null, 2)], { type: "application/json" }));
    const a = el("a", { href: url, download: form.name + ".aangan.form.v1.json" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 500);
  }
  function definitionForPreview() {
    const copy = structuredClone(form);
    for (const s of copy.sections) for (const q of s.concepts) {
      if (q.calculation) q.calculation.fields = q.calculation.fields.filter(Boolean);
    }
    return { ...copy, managed: true };
  }
  const history = state.history || [];
  const versions = [...history];
  if (["first_visit", "follow_up", "vitals_only"].includes(form.name)) versions.push({ version: 0 });
  adminPage(el("div", { class: "builder-page stack" },
    el("a", { href: "#admin/builder", onclick: (event) => { if (dirty && !confirm("Leave without saving the draft?")) event.preventDefault(); } }, "All forms"),
    el("h2", {}, form.label_en || "New form"), errorBox, status,
    el("section", {}, el("div", { class: "grid" },
      builderLabel("Form name in English", builderInput(form.label_en, bind(form, "label_en"))),
      builderLabel("फारमको नाम नेपालीमा", builderInput(form.label_ne, bind(form, "label_ne")))),
      builderTick("In use after publishing", !form.retired, (value) => bind(form, "retired")(!value))),
    list,
    el("section", {}, el("div", { class: "row" },
      builderBtn("Add empty section", () => {
        form.sections.push({ set: builderId("s_"), en: "New section", ne: "", concepts: [], repeating: false }); mark(); draw();
      }),
      sectionPicker, builderBtn("Add usual section", async () => {
        const key = sectionPicker.value;
        if (!key || form.sections.some((s) => s.set === key)) return;
        const r = await adminApi("/api/admin/builder/section/" + encodeURIComponent(key));
        if (!r.ok) return showErr(errorBox, r);
        const existing = used();
        if (r.data.section.concepts.some((q) => existing.has(q.id)))
          return showErr(errorBox, { data: { errors: ["This section contains a question already on the form."] } });
        form.sections.push(r.data.section); mark(); draw();
      }))),
    el("section", {}, whoEl, builderLabel("Publication note", publishNote),
      el("div", { class: "row" },
        builderBtn("Save draft", async () => {
          if (await save()) historyReplaceForm(form.name);
        }, true),
        builderBtn("Preview", () => showForm(form.name, {
          preview: definitionForPreview(), onClosePreview: () => builderEditor(state),
        })),
        builderBtn("Export definition", exported),
        builderBtn("Publish", async () => {
          if (!confirm("Publish this version for new visits?") || !(await save())) return;
          const r = await adminApi("/api/admin/builder/publish", {
            name: form.name, revision: state.revision, published: state.published ?? -1, saved_by: who(), note: publishNote.value,
          });
          if (!r.ok) return showErr(errorBox, r);
          forgetForms(); historyReplaceForm(form.name);
          await productionBuilder([form.name]);
        }))),
    versions.length ? el("details", {}, el("summary", {}, "Published history"), ...versions.map((version) =>
      el("div", { class: "item" }, el("div", { class: "grow" },
        version.version ? "Version " + version.version : "As installed",
        el("div", { class: "muted" }, [version.saved_by, version.saved_at, version.note].filter(Boolean).join(" · "))),
        builderBtn("Put back", async () => {
          if (!confirm("Publish this earlier version again?")) return;
          const r = await adminApi("/api/admin/builder/restore", { name: form.name, version: version.version, saved_by: who() });
          if (!r.ok) return showErr(errorBox, r);
          forgetForms(); await productionBuilder([form.name]);
        })))) : null));
  draw();
}

function historyReplaceForm(name) {
  window.history.replaceState(null, "", "#admin/builder/" + name);
}

const templateField = (id, datatype, name_en, name_ne, extra = {}) => ({ id, datatype, name_en, name_ne, ...extra });
function builderTemplate(name, nameNe, repeat, questions) {
  return { format: "aangan.form.v1", form: {
    kind: "visit", label_en: name, label_ne: nameNe, sections: [
      { set: builderId("s_"), en: name, ne: nameNe, repeating: repeat, concepts: questions },
    ],
  } };
}
const builderTemplates = {
  "Family history": () => builderTemplate("Family history", "पारिवारिक इतिहास", true, [
    templateField("q_relative", "Coded", "Relative", "नातेदार", { answers: ["Parent", "Sibling", "Child", "Other"] }),
    templateField("q_relative_condition", "Text", "Health condition", "स्वास्थ्य समस्या"),
  ]),
  "Habits checklist": () => builderTemplate("Habits checklist", "बानीको सूची", false, [
    templateField("q_habits_checklist", "Multi", "Habits discussed", "छलफल गरिएका बानी",
      { answers: ["Tobacco", "Alcohol", "Physical activity", "Sleep", "None of these"], none_choice: "None of these" }),
  ]),
  "Diabetes symptoms checklist": () => builderTemplate("Diabetes symptoms checklist", "मधुमेहका लक्षणहरूको सूची", false, [
    templateField("q_diabetes_symptoms", "Multi", "Symptoms reported", "बताइएका लक्षण",
      { answers: ["Increased thirst", "Frequent urination", "Fatigue", "None of these"], none_choice: "None of these" }),
  ]),
};
