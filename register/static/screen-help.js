/* Plain-language help for the Aangan screens. Nepali copy awaits native review. */
"use strict";

const SCREEN_HELP = {
  signin: ["Sign in with your username and PIN. On a new PC, the clinic owner creates the first account.",
    "आफ्नो प्रयोगकर्ता नाम र पिन राखेर प्रवेश गर्नुहोस्। नयाँ कम्प्युटरमा क्लिनिकका मालिकले पहिलो खाता बनाउनुहुन्छ।"],
  search: ["Find a patient by name, phone or clinic number. Open a result to see the register entry.",
    "नाम, फोन वा क्लिनिक नम्बरबाट बिरामी खोज्नुहोस्। अभिलेख हेर्न खोजीको नतिजा खोल्नुहोस्।"],
  p: ["Use the patient page to find visits and papers already in the register. Open a visit to see what was recorded.",
    "बिरामीको पानामा पहिलेका भेट र कागजात खोज्नुहोस्। लेखिएको विवरण हेर्न भेट खोल्नुहोस्।"],
  new: ["Choose a form to register a new patient. Search for the patient first to find any existing record.",
    "नयाँ बिरामी दर्ता गर्न फाराम छान्नुहोस्। पहिले दर्ता भएको छ कि भनेर खोज्नुहोस्।"],
  form: ["Fill in the details for this visit and choose Save. The form shows the questions the clinic uses.",
    "यो भेटको विवरण भरेर सेभ गर्नुहोस्। फाराममा क्लिनिकले प्रयोग गर्ने प्रश्नहरू देखिन्छन्।"],
  print: ["Review the visit page, then choose Print or save as PDF. Your browser opens the print options.",
    "भेटको पाना हेरेर प्रिन्ट गर्नुहोस् वा पीडीएफमा सेभ गर्नुहोस्। ब्राउजरमा प्रिन्टका विकल्प खुल्छन्।"],
  account: ["The owner can add accounts and set their roles here. Use Sign out when leaving a shared PC.",
    "मालिकले यहाँ खाता थप्न र भूमिका तोक्न सक्नुहुन्छ। साझा कम्प्युटर छोड्दा खाताबाट बाहिरिनुहोस्।"],
  admin: ["The owner can edit a form, preview it and publish it for new visits. Open a form to see its questions.",
    "मालिकले फाराम सच्याउन, पहिल्यै हेर्न र नयाँ भेटका लागि प्रकाशित गर्न सक्नुहुन्छ। प्रश्नहरू हेर्न फाराम खोल्नुहोस्।"],
  reports: ["Choose dates and conditions to make a list from the register. The report shows recorded answers and counts.",
    "अभिलेखबाट सूची बनाउन मिति र सर्तहरू छान्नुहोस्। रिपोर्टमा लेखिएका जवाफ र सङ्ख्या देखिन्छन्।"],
  sync: ["Choose Sync now to send an encrypted copy. The backup section shows when each copy last finished.",
    "गुप्तिकरण गरिएको प्रतिलिपि पठाउन अहिले सिङ्क गर्नुहोस्। ब्याकअप खण्डमा प्रतिलिपि बनेको पछिल्लो समय देखिन्छ।"],
  pending: ["Open a waiting item to see the patient and the change sent by the other device.",
    "अर्को उपकरणबाट आएको परिवर्तन र बिरामीको विवरण हेर्न पर्खिरहेको वस्तु खोल्नुहोस्।"],
};

const FIRST_DAY = [
  ["Install", "Unzip the Windows release and open Start Aangan.bat. Keep the data folder somewhere you can find again."],
  ["Set up the owner", "Create the first owner account with a private PIN. If using Sync, connect the clinic’s Google Drive, print the recovery key and keep it away from the PC."],
  ["Choose forms", "Open Forms and choose the usual forms or start blank. Preview a new form before publishing it."],
  ["Add staff", "Open your account, choose Add an account and give each person the role they use."],
  ["Register a patient", "Search first. If there is no match, choose New patient, fill in the form and save."],
  ["Print a visit", "Open the patient's visit and choose Print or save as PDF. Check the name and date before printing."],
  ["Make a copy", "Open Sync and choose Sync now if Drive is connected. Check the local and cloud backup dates after it finishes."],
];

function screenHelp(routeKey) {
  const panel = document.getElementById("screen-help");
  const key = routeKey.split("/")[0];
  const topic = routeKey === "signin" ? "signin" : key === "new" && routeKey === "new" ? "new"
    : ["new", "edit", "visit"].includes(key) ? "form" : key === "s" ? "search" : key;
  const [english, nepali] = SCREEN_HELP[topic] || SCREEN_HELP.search;
  panel.hidden = key === "first-day";
  panel.open = false;
  panel.replaceChildren(
    el("summary", {}, "Help ", el("span", { lang: "ne", "data-translation-review": "pending" }, "· मद्दत")),
    el("p", {}, english),
    el("p", { lang: "ne", "data-translation-review": "pending" }, nepali),
    el("small", {}, "Nepali text awaits native review."),
    key === "signin" ? null : el("p", {}, el("a", { href: "#first-day" }, "Your first day with Aangan")),
  );
}

function showFirstDay() {
  document.body.classList.add("patient", "printing", "first-day");
  document.getElementById("main").replaceChildren(
    el("div", { class: "vpage-bar" }, el("a", { class: "btn", href: "#" }, "Back to search"),
      el("button", { class: "btn", type: "button", onclick: () => window.print() }, "Print or save as PDF")),
    el("article", { class: "vpage first-day-guide" },
      el("h1", {}, "Your first day with Aangan"),
      el("ol", {}, ...FIRST_DAY.map(([title, directions]) =>
        el("li", {}, el("h2", {}, title), el("p", {}, directions))))),
  );
}
