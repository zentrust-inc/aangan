/* Public demo API. It uses the shared Aangan screens and search, with a fresh
 * synthetic register in this tab. Only the initial snapshot is fetched. */
"use strict";
window.AanganDemo = (() => {
  const ready = fetch("/demo-data.json", { cache: "no-cache" }).then((response) => {
    if (!response.ok) throw Error("Demo data is unavailable.");
    return response.json();
  }).then((data) => {
    data.lines = AS.build(data);
    data.formBuilder = createDemoFormBuilder(data, json, error);
    return data;
  });
  const json = (body, status = 200) => Response.json(body, { status });
  const error = (message, status = 400) => json({ errors: [message] }, status);
  const plain = (answer) => typeof answer === "object" ? answer?.value : answer;

  function addVisit(data, body) {
    const { form, date, values = {}, rows = {}, patient_key: key } = body;
    const definition = data.api["/api/form/" + form];
    if (!definition || definition.retired) return error("Choose an active demo visit form.");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date || "")) return error("Enter a visit date.");
    const concepts = data.api["/api/concepts"];
    for (const [id, answer] of Object.entries(values)) {
      if (!id.startsWith("q_") || !Object.hasOwn(concepts, id)) continue;
      const question = concepts[id], value = plain(answer);
      if (value == null || value === "") continue;
      if (question.datatype === "Numeric") {
        const number = Number(value);
        if (!Number.isFinite(number) || (question.absolute_low != null && number < question.absolute_low) ||
            (question.absolute_high != null && number > question.absolute_high))
          return error(question.name_en + ": enter a number within the allowed range.");
      }
      if (question.datatype === "Coded" && !question.answers.includes(value))
        return error(question.name_en + ": choose one of the listed answers.");
    }
    let record = Object.values(data.patients).find((item) => item.patient.key === key);
    if (key && !record) return error("Demo patient not found.", 404);
    if (!record) {
      const name = String(plain(values.name) || "").trim();
      if (!name) return error("Enter a name for your fictional patient.");
      const id = Math.max(0, ...Object.keys(data.patients).map(Number)) + 1;
      const clinicId = "DEMO-" + String(id).padStart(5, "0");
      const patient = { id, key: "demo-" + id, name, n_visits: 0 };
      for (const [field, column] of Object.entries({ mobile: "phones", address_text: "address",
        tole: "address", sex: "sex", dob: "dob", profession: "profession", family_history: "family_history" })) {
        if (plain(values[field])) patient[column] = plain(values[field]);
      }
      record = { ...structuredClone(data.api["/api/patient-blank"]), patient, clinic_id: clinicId };
      data.patients[id] = record;
      data.search[id] = [];
      for (const [field, value, weight] of [
        ["name", name, 10], ["phone", patient.phones, 8], ["address", patient.address, 4],
        ["clinic number", clinicId, 10],
      ]) {
        if (!value) continue;
        const raw = AS.translit(String(value)).toLowerCase();
        data.search[id].push([field, String(value), weight, raw, raw.split(/\s+/).map(AS.skeleton).join(" ")]);
      }
    }
    const patient = record.patient;
    const visitId = Math.max(0, ...Object.values(data.patients).flatMap((r) => r.encounters.map((e) => e.id))) + 1;
    const answers = Object.fromEntries(Object.entries(values).map(([field, value]) => [field, plain(value)]));
    for (const [field, value] of Object.entries(answers)) {
      const concept = concepts[field];
      if (!concept || !["Vital", "Lab"].includes(concept.class) || value == null || value === "") continue;
      let lab = record.labs.find((item) => item.code === field);
      if (!lab) {
        lab = { code: field, name: concept.name_en, unit: concept.units || "", values: {} };
        record.labs.push(lab);
      }
      lab.values[date] = Number.isFinite(Number(value)) ? Number(value) : value;
      if (!record.dates.includes(date)) record.dates.push(date);
    }
    record.dates.sort();
    record.encounters.unshift({ id: visitId, form, form_version: definition.version, date, values: answers, rows, entered_by: "Demo visitor" });
    patient.n_visits += 1;
    patient.first_visit = !patient.first_visit || date < patient.first_visit ? date : patient.first_visit;
    patient.last_visit = !patient.last_visit || date > patient.last_visit ? date : patient.last_visit;
    data.lines = AS.build(data);
    return json({ ok: true, patient_id: patient.id, encounter_id: visitId });
  }

  async function request(url, options = {}) {
    try {
      const data = await ready;
      const { pathname, searchParams } = new URL(url, location.origin);
      if (pathname.startsWith("/api/admin/")) return data.formBuilder(pathname, options);
      if (options.method === "POST") {
        if (pathname !== "/api/encounter") return error("This action is unavailable in the public demo.", 405);
        return addVisit(data, JSON.parse(options.body));
      }
      if (pathname === "/api/search") return json(AS.search(data, searchParams.get("q") || "", searchParams.get("cat")));
      if (/^\/api\/patient\/\d+$/.test(pathname)) {
        const record = data.patients[pathname.split("/").pop()];
        return record ? json(record) : error("Demo patient not found.", 404);
      }
      if (pathname === "/api/status") return json({ ...data.api[pathname], patients: Object.keys(data.patients).length });
      if (pathname === "/api/drugs") return json([]);
      return Object.hasOwn(data.api, pathname) ? json(data.api[pathname]) : error("Unavailable in the public demo.", 404);
    } catch {
      return error("The demo could not load. Refresh the page to try again.", 503);
    }
  }

  return {
    request,
    patients: () => ready.then((data) => Object.values(data.patients).map(({ patient, clinic_id }) =>
      ({ id: patient.id, name: patient.name, clinicId: clinic_id }))),
  };
})();
