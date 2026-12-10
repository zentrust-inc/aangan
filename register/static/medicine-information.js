/* NHS text bundled with Aangan. No medicine or patient information leaves the app. */
let nhsMedicineCatalog;

function loadNhsMedicineCatalog() {
  nhsMedicineCatalog ??= fetch("/nhs-medicines.json").then((response) => {
    if (!response.ok) throw new Error("NHS medicine reference unavailable");
    return response.json();
  }).catch((error) => {
    nhsMedicineCatalog = undefined;
    throw error;
  });
  return nhsMedicineCatalog;
}

function medicineInformation(name, form) {
  const trimmed = (name || "").trim();
  if (!trimmed) return null;
  const key = trimmed.toLowerCase().replace(/\s+/g, " ");
  const details = el("details", { class: "nhs-medicine" }, el("summary", {},
    el("span", { class: "en" }, "Medicine information · " + trimmed), " ",
    el("span", { class: "ne" }, "औषधीबारे जानकारी")));
  const body = el("div", { class: "nhs-medicine-body" });
  details.append(body);
  let loaded = false;
  details.addEventListener("toggle", async () => {
    if (!details.open || loaded) return;
    body.textContent = "Opening the medicine reference…";
    try {
      const { articles, aliases, form_articles = {}, copied_on } = await loadNhsMedicineCatalog();
      // Earlier visits sometimes stored a generic, strength and form in the same field.
      const generic = key.replace(/ \d+(?:\.\d+)?\s*(?:mcg|mg|g|iu)(?: (?:tablets?|capsules?))?$/, "");
      const listedForm = (form || key.match(/ (tablet|capsule)s?$/)?.[1] || "").trim().toLowerCase();
      const nameKey = Object.hasOwn(articles, key) || Object.hasOwn(aliases, key) || Object.hasOwn(form_articles, key) ? key : generic;
      const byForm = Object.hasOwn(form_articles, nameKey) ? form_articles[nameKey] : null;
      const slug = byForm && Object.hasOwn(byForm, listedForm) ? byForm[listedForm]
        : Object.hasOwn(aliases, nameKey) ? aliases[nameKey] : nameKey.replaceAll(" ", "-");
      const article = Object.hasOwn(articles, slug) ? articles[slug] : null;
      if (article && (!article.forms || article.forms.includes(listedForm))) {
        const link = (href, label) => el("a", { href, target: "_blank", rel: "noopener noreferrer" }, label);
        const [year, month, day] = copied_on.split("-");
        body.replaceChildren(el("div", { class: "muted" }, "General medicine information from the UK"),
          el("h4", {}, article.title),
          ...article.paragraphs.map((paragraph) => el("p", {}, paragraph)),
          el("p", { class: "med-src" }, link("https://www.nhs.uk/medicines/" + article.path,
            "Information from the NHS website"), `, as at ${day}/${month}/${year.slice(-2)}`),
          el("p", { class: "med-src" }, "Information from the NHS website is licensed under the ",
            link("https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/", "Open Government Licence v3.0"), "."));
      } else if (article || byForm) {
        body.textContent = "No NHS article is bundled for this form of the medicine.";
      } else {
        body.textContent = "No NHS article is bundled for this medicine.";
      }
      loaded = true;
    } catch {
      body.textContent = "The medicine reference could not be opened. Close this panel and try again.";
    }
  });
  return details;
}
