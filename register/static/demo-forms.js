/* In-memory form definitions for the public demo. The clinic PC keeps its own API and database. */
"use strict";
function createDemoFormBuilder(data, json, error) {
  const defaults = data.form_builder;
  const forms = new Map(defaults.forms.map((form) => [form.name, structuredClone(form)]));
  const sections = new Map(defaults.sections.map(({ questions, ...section }) =>
    [section.key, { ...section, order: questions.map((question) => question.id) }]));
  const concepts = data.api["/api/concepts"];
  const history = new Map();
  let needsStart = true;

  const clean = (value, size = 80) => String(value ?? "").trim().slice(0, size);
  const unique = (label, prefix, taken) => {
    const stem = prefix + (clean(label).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 45) || "demo");
    let id = stem;
    for (let index = 2; taken(id); index++) id = stem + "_" + index;
    return id;
  };
  const labels = (body) => ({ label_en: clean(body.label_en), label_ne: clean(body.label_ne) });
  const listing = () => [...forms.values()].map(({ items, ...form }) => ({ ...form, sections: items.length }));
  const questions = (section) => section.order.map((id) => concepts[id]);
  const refresh = () => {
    data.api["/api/forms"] = listing().filter((form) => !form.retired);
    for (const { items, ...form } of forms.values()) {
      data.api["/api/form/" + form.name] = { ...form, sections: items.map((key) => {
        const section = sections.get(key);
        return { set: key, repeating: defaults.repeating.includes(key), en: section.label_en,
          ne: section.label_ne, concepts: questions(section) };
      }) };
    }
  };

  function saveForm(name, form, note) {
    const previous = history.get(name) || [];
    const version = (previous[0]?.version || 0) + 1;
    forms.set(name, { ...form, name, version });
    previous.unshift({ version, saved_at: new Date().toISOString(), saved_by: "Demo visitor",
      note: clean(note, 300), data: structuredClone(form) });
    history.set(name, previous);
    needsStart = false;
    refresh();
    return json({ name, version });
  }

  function editForm(name, body) {
    const old = forms.get(name);
    if (!old) return error("Form not found.", 404);
    const { items, kind, retired } = body;
    if (!clean(body.label_en)) return error("Give the form an English name.");
    if (!Array.isArray(items) || !items.length || new Set(items).size !== items.length || !items.every((key) => sections.has(key)))
      return error("Choose at least one section and add each section only once.");
    if (!["first", "visit"].includes(kind) || (defaults.forms.some((form) => form.name === name) && kind !== old.kind))
      return error("Choose a valid form type.");
    if (kind === "first" && !items.includes("identity")) return error("A new patient form needs the Who section.");
    const activeFirst = (form) => form.kind === "first" && !form.retired && form.items.includes("identity");
    if (!activeFirst(body) && ![...forms.values()].some((form) => form.name !== name && activeFirst(form)))
      return error("Keep at least one new patient form in use.");
    return saveForm(name, { ...labels(body), items, kind, retired: Boolean(retired) }, body.note);
  }

  function editQuestion(id, body) {
    const old = id ? concepts[id] : null;
    const section = sections.get(old?.set || id || body.set);
    if ((id && !old) || !section) return error("Question or section not found.", 404);
    if (!old && section.fixed) return error("This section has its own screen. Add questions to a different section.");
    if (["name", "mobile"].includes(id) && body.retired) return error("The Who section keeps the name and phone questions.");
    const types = { Text: "Text", "Long text": "Text", Number: "Numeric", Choice: "Coded", Date: "Date" };
    const datatype = old?.datatype || types[body.type];
    const name_en = clean(body.name_en, 200);
    if (!name_en || !datatype) return error("Give the question English wording and choose its answer type.");
    const question = { ...old, name_en, name_ne: clean(body.name_ne, 200), note: clean(body.note, 300),
      datatype, retired: Boolean(body.retired), long: old ? old.long : body.type === "Long text" };
    if (datatype === "Numeric") {
      const [low, high] = [body.absolute_low, body.absolute_high].map((value) => clean(value) ? Number(value) : null);
      if ([low, high].some((value) => value !== null && !Number.isFinite(value)) || (low !== null && high !== null && low >= high))
        return error("Enter valid bounds, with the lowest number below the highest.");
      Object.assign(question, { units: clean(body.units, 20), absolute_low: low, absolute_high: high });
    }
    if (datatype === "Coded" && !(old && section.fixed && !section.single)) {
      const answers = [...new Set((body.answers || []).map((value) => clean(value)).filter(Boolean))];
      if (answers.length < 2) return error("Add at least two choices.");
      question.answers = answers;
    }
    const key = id || unique(name_en, "q_", (candidate) => Object.hasOwn(concepts, candidate) || sections.has(candidate));
    if (!old) {
      Object.assign(question, { id: key, set: section.key, class: "Question", answers: question.answers || [] });
      section.order.push(key);
    }
    concepts[key] = question;
    refresh();
    return json({ id: key });
  }

  function read(path, id) {
    if (path === "status") return json({ signed_in: true });
    if (path === "forms") return json(listing());
    if (path === "start") return json({ needed: needsStart });
    if (path === "library") return json([...sections.values()].map(({ order, ...section }) => ({
      ...section, questions: order.filter((id) => !concepts[id].retired).length, first: concepts[order[0]]?.name_en || "",
    })));
    if (path === "form" && forms.has(id)) {
      const { items, ...form } = forms.get(id);
      return json({ ...form, base: defaults.forms.some((form) => form.name === id),
        history: history.get(id) || [], sections: items.map((key) => {
          const section = sections.get(key);
          return { ...section, questions: questions(section) };
        }) });
    }
    return error("Form builder action unavailable.", 404);
  }

  function write(path, id, body) {
    if (path === "forms") {
      const { kind, copy_from } = body;
      const items = [...(forms.get(copy_from)?.items || (kind === "first" ? ["identity"] : ["vitals"]))];
      if (kind === "first" && !items.includes("identity")) items.unshift("identity");
      if (!clean(body.label_en)) return error("Give the form an English name.");
      const name = unique(body.label_en, "f_", (key) => forms.has(key));
      return saveForm(name, { ...labels(body), items, kind, retired: false }, "New form");
    }
    if (path === "form") return editForm(id, body);
    if (path === "section") {
      if (!clean(body.label_en) && !id) return error("Give the section an English title.");
      if (!id) {
        const key = unique(body.label_en, "s_", (key) => sections.has(key) || Object.hasOwn(concepts, key));
        sections.set(key, { ...labels(body), key, order: [], single: false, fixed: false });
        return json({ key });
      }
      const section = sections.get(id);
      if (!section || !Array.isArray(body.order) || body.order.length !== section.order.length ||
          new Set(body.order).size !== body.order.length || !body.order.every((key) => section.order.includes(key)))
        return error("The questions changed. Open the section again.");
      Object.assign(section, labels(body), { order: body.order });
      refresh();
      return json({ key: id });
    }
    if (path === "concept") return editQuestion(id, body);
    if (path === "start" && needsStart && ["usual", "blank"].includes(body.choice)) {
      needsStart = false;
      if (body.choice === "blank") {
        for (const form of [...forms.values()]) {
          const first = form.name === "first_visit";
          saveForm(form.name, { ...form, items: first ? ["identity"] : form.items, retired: !first }, "Blank start");
        }
      }
      return json({ ok: true });
    }
    if (path === "restore" && body.kind === "form") {
      const previous = body.version === 0 ? defaults.forms.find((form) => form.name === body.key)
        : history.get(body.key)?.find((version) => version.version === body.version)?.data;
      return previous ? editForm(body.key, { ...previous, note: "Restored version " + body.version })
        : error("Version not found.", 404);
    }
    return error("Form builder action unavailable.", 404);
  }

  return (path, options) => {
    const [action, id] = path.slice("/api/admin/".length).split("/");
    return options.method === "POST" ? write(action, id, JSON.parse(options.body)) : read(action, id);
  };
}
