// Run the clinic PC's own Python on the phone: the B4 reports on a projection of the locked copy, the medicine
// box's suggestions from the list Aangan ships with, and the PC's checks of a visit before it is kept.
// This worker uses memory only.
// Python is loaded on first use. If it cannot be (no copy of it here yet, or no internet the first time), each
// request below still gets its answer: an empty list, no checks here, or a report that could not be made.
const ready = (async () => {
  const { loadPyodide } = await import("/demo/build/pyodide/pyodide.mjs");
  const [py, files] = await Promise.all([
    loadPyodide({ indexURL: "/demo/build/pyodide/" }),
    fetch("/demo/build/register.json").then((r) => r.json()),
  ]);
  for (const [name, text] of Object.entries(files)) {
    const path = "/app/" + name;
    py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    py.FS.writeFile(path, text);
  }
  py.runPython("import sys, json\nsys.path.insert(0, '/app')\nfrom register import reports");
  return py;
})();
ready.catch(() => {});  // answered per request below

let drugsLoaded = false;
self.onmessage = async ({ data }) => {
  if (data.type === "drugs") {  // the medicine box: the PC's dictionary.find_drugs
    try {
      const py = await ready;
      if (!drugsLoaded) { py.runPython("from register import dictionary as dic\ndic.load_drug_index(None)"); drugsLoaded = true; }
      py.globals.set("drug_query", String(data.q || ""));
      try {
        self.postMessage({ id: data.id, body: JSON.parse(py.runPython("json.dumps(dic.find_drugs(drug_query), ensure_ascii=False)")) });
      } finally { py.globals.delete("drug_query"); }
    } catch {
      self.postMessage({ id: data.id, body: [] });
    }
    return;
  }
  if (data.type === "check") {  // the PC's entries.check_visit: the errors saving would give on the clinic PC
    try {
      const py = await ready;
      py.globals.set("check_request", JSON.stringify(data.args));
      try {
        const errors = py.runPython("from register import entries\njson.dumps(entries.check_visit(*json.loads(check_request)))");
        self.postMessage({ id: data.id, errors: JSON.parse(errors) });
      } finally { py.globals.delete("check_request"); }
    } catch {
      self.postMessage({ id: data.id, errors: null });  // the clinic PC checks it when it takes the visit in
    }
    return;
  }
  try {
    const py = await ready;
    py.globals.set("report_request", JSON.stringify(data.args));
    try {
      const body = py.runPython("json.dumps(reports.run_snapshot(*json.loads(report_request)), ensure_ascii=False)");
      self.postMessage({ id: data.id, body: JSON.parse(body) });
    } finally { py.globals.delete("report_request"); }
  } catch {
    self.postMessage({ id: data.id, error: "The report could not be made from this copy." });
  }
};
