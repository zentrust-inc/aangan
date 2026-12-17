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

// Round 2.5 to 3 and -2.5 to -3, exactly as register/formula.py does.
function roundHalfAway(value, digits = 0) {
  const scale = 10 ** digits;
  const r = Math.floor(Math.abs(value) * scale + 0.5) / scale;
  return value < 0 || Object.is(value, -0) ? -r : r;
}

// The clinic owner's formula, e.g. round({weight} / ({height} / 100) ^ 2, 1).
// Same grammar, limits and messages as register/formula.py (checked by tests/test_formula.py).
const FORMULA_FUNCTIONS = { round: [1, 2], min: [1, 12], max: [1, 12], ln: [1, 1], exp: [1, 1], sqrt: [1, 1], abs: [1, 1] };
class FormulaError extends Error {}
function formulaParse(text) {
  if (typeof text !== "string" || !text.trim()) throw new FormulaError("Write a formula.");
  if (text.length > 300) throw new FormulaError("A formula can be at most 300 characters.");
  text = text.replaceAll("×", "*").replaceAll("÷", "/").replaceAll("−", "-");
  const tokens = [], pattern = /\s*(?:(\d+(?:\.\d+)?|\.\d+)|\{([^{}]{1,80})\}|([A-Za-z]+)|([\s\S]))/y;
  let m;
  while (pattern.lastIndex < text.length && (m = pattern.exec(text)) && m[0].length) {
    if (m[1] != null) tokens.push(["num", Number(m[1])]);
    else if (m[2] != null) tokens.push(["field", m[2].trim()]);
    else if (m[3] != null) tokens.push(["word", m[3].toLowerCase()]);
    else if (m[4] != null && m[4].trim()) {
      if (!"+-*/^(),".includes(m[4])) throw new FormulaError(`“${m[4]}” cannot be used in a formula.`);
      tokens.push(["op", m[4]]);
    }
  }
  let at = 0;
  const fields = [];
  const peek = () => tokens[at] || [null, null];
  const take = (kind, value) => {
    const [k, v] = peek();
    if (k === null || k !== kind || v !== value) return null;
    at++; return [k, v];
  };
  const takeOp = (...ops) => { for (const o of ops) { const t = take("op", o); if (t) return t; } return null; };
  function expression(depth) {
    if (depth > 20) throw new FormulaError("The formula has too many brackets inside brackets.");
    let node = term(depth), t;
    while ((t = takeOp("+", "-"))) node = [t[1], node, term(depth)];
    return node;
  }
  function term(depth) {
    let node = power(depth), t;
    while ((t = takeOp("*", "/"))) node = [t[1], node, power(depth)];
    return node;
  }
  function power(depth) {
    const node = unary(depth);
    return take("op", "^") ? ["^", node, power(depth + 1)] : node;
  }
  function unary(depth) {
    if (take("op", "-")) return ["neg", unary(depth + 1)];
    if (take("op", "+")) return unary(depth + 1);
    return atom(depth);
  }
  function atom(depth) {
    const [kind, value] = peek();
    if (kind === "num") { at++; return ["num", value]; }
    if (kind === "field") { at++; if (!fields.includes(value)) fields.push(value); return ["field", value]; }
    if (kind === "word") {
      at++;
      if (!(value in FORMULA_FUNCTIONS)) throw new FormulaError(`“${value}” is not a formula word. Use round, min, max, ln, exp, sqrt or abs, ` +
        "and put question names in braces, like {Weight}.");
      if (!take("op", "(")) throw new FormulaError(`Put brackets after ${value}, like ${value}(…).`);
      const args = [expression(depth + 1)];
      while (take("op", ",")) args.push(expression(depth + 1));
      if (!take("op", ")")) throw new FormulaError(`Close the bracket after ${value}(….`);
      const [low, high] = FORMULA_FUNCTIONS[value];
      if (args.length < low || args.length > high) throw new FormulaError(value === "round"
        ? "round takes a number and, if you like, 0 to 4 decimals: round(x, 1)."
        : `${value} takes ${high === 1 ? "one number" : "one to twelve numbers"}.`);
      if (value === "round" && args.length === 2 && !(args[1][0] === "num" && [0, 1, 2, 3, 4].includes(args[1][1])))
        throw new FormulaError("Decimals in round must be a plain 0, 1, 2, 3 or 4.");
      return ["call", value, args];
    }
    if (take("op", "(")) {
      const node = expression(depth + 1);
      if (!take("op", ")")) throw new FormulaError("A bracket is opened but not closed.");
      return node;
    }
    if (kind === null) throw new FormulaError("The formula ends too early.");
    throw new FormulaError(`“${value}” is in the wrong place.`);
  }
  const tree = expression(0);
  if (peek()[0] !== null) throw new FormulaError(peek()[1] === ")" ? "A bracket is closed but never opened." : `“${peek()[1]}” is in the wrong place.`);
  if (!fields.length) throw new FormulaError("Use at least one earlier number question, in braces, like {Weight}.");
  return { tree, fields };
}
function formulaEvaluate(tree, values) {
  const blank = {};
  function run(node) {
    const [kind] = node;
    if (kind === "num") return node[1];
    if (kind === "field") { const v = values[node[1]]; if (v == null) throw blank; return v; }
    if (kind === "neg") return -run(node[1]);
    if (kind === "call") {
      const args = node[2].map(run), name = node[1];
      if (name === "round") return roundHalfAway(args[0], args.length === 2 ? args[1] : 0);
      if (name === "min") return Math.min(...args);
      if (name === "max") return Math.max(...args);
      if (name === "abs") return Math.abs(args[0]);
      if (name === "exp") return Math.exp(args[0]);  // too large: Infinity, left blank below
      if (name === "sqrt") { if (args[0] < 0) throw blank; return Math.sqrt(args[0]); }
      if (args[0] <= 0) throw blank;
      return Math.log(args[0]);
    }
    const a = run(node[1]), b = run(node[2]);
    if (kind === "+") return a + b;
    if (kind === "-") return a - b;
    if (kind === "*") return a * b;
    if (kind === "/") { if (b === 0) throw blank; return a / b; }
    if ((a === 0 && b < 0) || (a < 0 && b !== Math.trunc(b))) throw blank;
    return a ** b;
  }
  try {
    const result = run(tree);
    return Number.isFinite(result) ? result : null;
  } catch (error) {
    if (error === blank) return null;
    throw error;
  }
}

function calculatedField(rule, context) {
  if (rule.operation === "formula") {
    try {
      const { tree, fields } = formulaParse(rule.expression);
      const value = formulaEvaluate(tree, Object.fromEntries(fields.map((f) => [f, formNumber(context[f])])));
      return value == null ? null : roundHalfAway(value, 3);
    } catch (error) {
      if (error instanceof FormulaError) return null;
      throw error;
    }
  }
  const nums = rule.fields.map((code) => formNumber(context[code]));
  if (nums.length < 2 || nums.includes(null)) return null;
  const value = rule.operation === "sum" ? nums.reduce((a, b) => a + b, 0) :
    rule.operation === "product" ? nums.reduce((a, b) => a * b, 1) :
    rule.operation === "difference" ? nums[0] - nums[1] : nums[0] / nums[1];
  return Number.isFinite(value) ? roundHalfAway(value, 3) : null;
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

function regionalChecklist(regions, boxes) {
  const inputs = new Map(boxes.map(({ answer, input }) => [answer, input]));
  const region = el("select", { class: "i", "aria-label": "Body region · शरीरको भाग" },
    el("option", { value: "" }, "Choose a body region · शरीरको भाग छान्नुहोस्"),
    ...regions.map((part, i) => el("option", { value: String(i) },
      part.name_en + (part.name_ne ? " · " + part.name_ne : ""))));
  const selected = el("div", { class: "muted", "aria-live": "polite" });
  const symptoms = el("div", { class: "stack" });
  const showSelected = () => {
    const checked = boxes.filter(({ input }) => input.checked).map(({ answer }) => answer);
    selected.textContent = checked.length ? "Selected · छानिएका: " + checked.join(", ") : "";
  };
  const showRegion = () => {
    const answers = region.value === "" ? [] : regions[Number(region.value)].answers;
    symptoms.replaceChildren(...answers.map(({ name_en, name_ne }) => {
      const input = inputs.get(name_en);
      return input && el("label", { class: "builder-tick" },
        input, el("span", {}, name_en, name_ne && el("span", { class: "ne" }, " · " + name_ne)));
    }).filter(Boolean));
  };
  const firstChecked = regions.findIndex((part) => part.answers.some(({ name_en }) => inputs.get(name_en)?.checked));
  if (firstChecked >= 0) region.value = String(firstChecked);
  region.addEventListener("change", showRegion);
  for (const { input } of boxes) input.addEventListener("change", showSelected);
  showRegion();
  showSelected();
  return el("div", { class: "stack" },
    el("label", { class: "f" }, el("span", {}, "Body region", el("span", { class: "ne" }, " · शरीरको भाग")), region),
    selected, symptoms);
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
    // Choices that clear the others ("Prefer to skip"), and an optional limit on how many may be ticked.
    const clearing = new Set(q.exclusive?.length ? q.exclusive : [q.none_choice].filter(Boolean));
    const limit = q.max_choices || 0;
    const applyLimit = () => {
      if (!limit) return;
      const full = boxes.filter((item) => item.input.checked).length >= limit;
      for (const item of boxes) item.input.disabled = full && !item.input.checked && !clearing.has(item.answer);
    };
    for (const item of boxes) item.input.addEventListener("change", () => {
      if (item.input.checked) {
        if (clearing.has(item.answer)) boxes.forEach((other) => { if (other !== item) other.input.checked = false; });
        else boxes.forEach((other) => { if (clearing.has(other.answer)) other.input.checked = false; });
      }
      applyLimit();
    });
    applyLimit();
    const grouped = Boolean(q.regions?.length);
    const options = grouped ? [regionalChecklist(q.regions, boxes)]
      : boxes.map(({ answer, input }) => el("label", { class: "builder-tick" }, input,
        el("span", {}, answer, q.answers_ne?.[answer] && el("span", { class: "ne" }, " · " + q.answers_ne[answer]))));
    element = el("fieldset", { class: "f form-checklist" + (grouped ? " form-regional-checklist" : "") },
      el("legend", {}, title, nepali || null),
      limit ? el("span", { class: "muted" }, `Choose up to ${limit} · बढीमा ${String(limit).replace(/\d/g, (d) => "०१२३४५६७८९"[d])} वटा`) : null,
      ...options);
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
