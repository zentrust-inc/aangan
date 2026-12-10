/* Render the same managed questions in clinic visits and the owner's preview. */
"use strict";

function formNumber(raw) {
  if (raw == null || raw === "") return null;
  const value = Number(String(raw).replace(",", "."));
  return Number.isFinite(value) ? value : null;
}

function formVisible(rule, context) {
  if (!rule) return true;
  const test = ({ field, op, value }) => {
    const answer = context[field];
    if (op === "filled" || op === "empty") {
      const present = answer != null && answer !== "" && answer !== false && (!Array.isArray(answer) || Boolean(answer.length));
      return present === (op === "filled");
    }
    if (op === "has_any" || op === "has_none")
      return value.some((v) => (Array.isArray(answer) ? answer : [answer]).includes(v)) === (op === "has_any");
    if (op === "gt" || op === "lt") {
      const n = formNumber(answer);
      return n != null && (op === "gt" ? n > value : n < value);
    }
    const comparable = answer == null ? "None" : String(answer);
    return (comparable === value) === (op === "is");
  };
  return rule.join === "ALL" ? rule.conditions.every(test) : rule.conditions.some(test);
}

function calculatedField(rule, context) {
  const nums = rule.fields.map((code) => formNumber(context[code]));
  if (nums.length < 2 || nums.includes(null)) return null;
  const value = rule.operation === "sum" ? nums.reduce((a, b) => a + b, 0) :
    rule.operation === "product" ? nums.reduce((a, b) => a * b, 1) :
    rule.operation === "difference" ? nums[0] - nums[1] : nums[0] / nums[1];
  return Number.isFinite(value) ? Math.round(value * 1000) / 1000 : null;
}

function formContextValue(question, raw) {
  if (raw == null) return raw;
  if (typeof raw !== "object" || Array.isArray(raw)) return raw;
  const value = formNumber(raw.value);
  if (value == null) return raw.value;
  if (raw.unit === "mmol/mol" && question.id === "hba1c") return value * .0915 + 2.15;
  if (raw.unit === "µmol/L" && question.id === "creatinine") return value / 88.4;
  const equivalent = { glucose: 18, glucose_pp: 18, tg: 88.57, hdl: 38.67, ldl: 38.67, total_cholesterol: 38.67 };
  return raw.unit === "mmol/L" && equivalent[question.id] ? value * equivalent[question.id] : raw.value;
}

function managedField(q, value) {
  const title = el("span", { class: q.name_ne ? "en" : "" }, q.name_en, q.units ? " (" + q.units + ")" : "",
    q.required ? el("span", { class: "required-mark", title: "Required" }, " *") : null);
  const nepali = q.name_ne && el("span", { class: "ne" }, q.name_ne);
  let element, get, output;
  if (q.datatype === "Label") {
    element = el("div", { class: "f" }, el("b", {}, title), nepali || null);
    get = () => null;
  } else if (q.datatype === "Multi") {
    const boxes = (q.answers || []).map((answer) => ({ answer,
      input: el("input", { type: "checkbox", checked: Array.isArray(value) && value.includes(answer) }) }));
    const exclusive = boxes.find((item) => item.answer === q.none_choice);
    for (const item of boxes) item.input.addEventListener("change", () => {
      if (!item.input.checked || !exclusive) return;
      if (item === exclusive) boxes.forEach((other) => { if (other !== item) other.input.checked = false; });
      else exclusive.input.checked = false;
    });
    element = el("fieldset", { class: "f form-checklist" },
      el("legend", {}, title, nepali || null), ...boxes.map(({ answer, input }) => el("label", { class: "builder-tick" }, input, answer)));
    get = () => boxes.filter((item) => item.input.checked).map((item) => item.answer);
  } else if (q.datatype === "Calculated") {
    output = el("output", { class: "i" }, "");
    element = el("div", { class: "f" }, title, nepali || null, output);
    get = () => output.value === "" ? null : Number(output.value);
  } else if (q.datatype === "YesNo") {
    const input = choice(["Yes", "No"], value);
    element = el("div", { class: "f" }, title, nepali || null, input);
    get = () => input.value || null;
  } else {
    [element, get] = field(q, value);
    if (q.required) element.firstElementChild?.append(el("span", { class: "required-mark", title: "Required" }, " *"));
  }
  if (q.note) element.append(el("span", { class: "muted" }, q.note));
  const warning = el("span", { class: "muted input-warning", role: "status", hidden: true }, "Unusual value. Please check.");
  if (q.warning_low != null || q.warning_high != null) element.append(warning);
  return { q, element, get, update(context, show) {
    element.hidden = !show;
    if (output) output.value = show && q.calculation ? (calculatedField(q.calculation, context) ?? "") : "";
    if (warning.parentNode) {
      const n = formNumber(formContextValue(q, get()));
      warning.hidden = !show || n == null || !((q.warning_low != null && n < q.warning_low) ||
        (q.warning_high != null && n > q.warning_high));
    }
  } };
}

function managedRows(section, existing) {
  const rows = [];
  const area = el("div", { class: "stack" });
  const add = (values = {}) => {
    const controls = section.concepts.filter((q) => !q.retired || values[q.id] != null).map((q) => managedField(q, values[q.id]));
    const card = el("div", { class: "form-repeat-row" }, el("div", { class: "grid" }, ...controls.map((f) => f.element)));
    const row = { controls, card };
    card.append(el("button", { class: "btn small", type: "button", onclick: () => {
      rows.splice(rows.indexOf(row), 1); card.remove();
    } }, "Remove row"));
    rows.push(row);
    area.append(card);
  };
  (existing || []).forEach(add);
  const element = el("div", {}, area, el("button", { class: "btn small", type: "button", onclick: () => add() }, "Add row"));
  return { element, get: () => rows.map(({ controls }) => Object.fromEntries(controls
      .filter((f) => !f.element.hidden && f.q.datatype !== "Label")
      .map((f) => [f.q.id, f.get()]).filter(([, value]) => value != null && value !== "" && (!Array.isArray(value) || value.length)))),
    update: (context, show) => rows.forEach(({ controls }) => controls.forEach((f) => f.update(context, show && formVisible(f.q.show_if, context)))) };
}

function refreshManagedForm(sections, getters) {
  const context = {};
  for (const { section, card, fields, group } of sections) {
    const show = formVisible(section.show_if, context);
    card.hidden = !show;
    group?.update(context, show);
    if (section.repeating) continue;
    for (const q of section.concepts) {
      const field = fields.get(q.id);
      const visible = show && !q.retired && formVisible(q.show_if, context);
      field?.update(context, visible);
      if (visible && getters[q.id]) context[q.id] = formContextValue(q, getters[q.id]());
    }
  }
}
