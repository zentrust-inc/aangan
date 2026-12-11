import { loadPyodide } from "/demo/build/pyodide/pyodide.mjs";

// Run the clinic's B4 report code on a projection of the locked copy. This worker uses memory only.
const ready = (async () => {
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

self.onmessage = async ({ data }) => {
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
