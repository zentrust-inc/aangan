/* Help inside Aangan (C4). Every word of help lives in /help/: the task pages (*.md, listed in index.json), the
   two-line text of each screen's Help panel (screens.json) and the first-day guide (first-day.json). This file only
   shows them. It works offline: the service worker keeps /help/ with the app's other files.
   The pages are rendered by a tiny renderer that knows only headings, lists, bold and paragraphs. Every word is
   added as plain text, so nothing in a help file can become HTML. Nepali copy awaits native review. */
"use strict";

const HELP_ROLES = { owner: "owner", doctor: "doctor", staff: "staff", read_only: "read-only", readonly: "read-only" };
let helpData = null;

function helpLoad() {
  if (!helpData) helpData = (async () => {
    const json = async (path) => { const r = await fetch(path); if (!r.ok) throw new Error(path + " " + r.status); return r.json(); };
    const [index, screens, firstDay] = await Promise.all([json("/help/index.json"), json("/help/screens.json"),
      json("/help/first-day.json")]);
    const pages = await Promise.all(index.pages.map(async (name) => {
      const r = await fetch("/help/" + name);
      if (!r.ok) throw new Error(name + " " + r.status);
      return helpParse(await r.text());
    }));
    pages.sort((a, b) => a.order - b.order);
    return { pages, screens: screens.screens, firstDay };
  })().catch((error) => { helpData = null; throw error; });
  return helpData;
}

function helpParse(text) {
  const match = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(text.replace(/\r\n/g, "\n"));
  const head = {};
  for (const line of (match ? match[1] : "").split("\n")) {
    const at = line.indexOf(":");
    if (at > 0) head[line.slice(0, at).trim()] = line.slice(at + 1).split("#")[0].trim();
  }
  const sections = {};
  let name = null;
  for (const line of (match ? match[2] : text).split("\n")) {
    const heading = /^## (.+)$/.exec(line);
    if (heading) { name = heading[1].trim(); sections[name] = []; } else if (name) sections[name].push(line);
  }
  return {
    id: head.id, titleNe: head.title_ne || "", titleEn: head.title_en || "", order: Number(head.order) || 0,
    roles: (head.roles || "").split(",").map((r) => r.trim()).filter(Boolean),
    screens: (head.screens || "").split(",").map((s) => s.trim()).filter(Boolean),
    pending: head.nepali_review !== "done",
    ne: (sections["नेपाली"] || []).join("\n"), en: (sections["English"] || []).join("\n"),
  };
}

/* **bold** becomes <b>; everything else stays plain text. */
function helpInline(text) {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => i % 2 ? el("b", {}, part) : part);
}

/* Paragraphs, numbered lists, dotted lists (one level under a numbered step), and bold. */
function helpRender(markdown, lang) {
  const out = [];
  let list = null, item = null, sub = null, para = [];
  const flush = () => { if (para.length) out.push(el("p", { lang }, ...helpInline(para.join(" ")))); para = []; };
  for (const raw of markdown.split("\n")) {
    const numbered = /^(\d+)\. (.*)$/.exec(raw), dotted = /^(\s*)- (.*)$/.exec(raw);
    if (numbered) {
      flush();
      if (!list) { list = el("ol", { lang }); out.push(list); }
      item = el("li", {}, ...helpInline(numbered[2])); list.append(item); sub = null;
    } else if (dotted && item && dotted[1].length) {
      if (!sub) { sub = el("ul"); item.append(sub); }
      sub.append(el("li", {}, ...helpInline(dotted[2])));
    } else if (dotted) {
      flush(); list = null; item = null;
      if (!sub) { sub = el("ul", { lang }); out.push(sub); }
      sub.append(el("li", {}, ...helpInline(dotted[2])));
    } else if (!raw.trim()) {
      flush(); list = null; item = null; sub = null;
    } else {
      list = null; item = null; sub = null; para.push(raw.trim());
    }
  }
  flush();
  return out;
}

function helpRole() {
  let user = typeof clinicUser === "function" ? clinicUser() : null;
  if (!user && window.DEMO) { // the live demo keeps its pretend sign-in in the tab (demo/bridge.js)
    try { user = JSON.parse(sessionStorage.getItem("aanganDemo") || "null"); } catch (e) { user = null; }
  }
  return user ? HELP_ROLES[user.role] || user.role : null; // no accounts on this PC: every page
}

const helpVisible = (page) => !helpRole() || page.roles.includes(helpRole());

function helpTopic(routeKey) {
  const key = routeKey.split("/")[0];
  if (routeKey === "signin") return "signin";
  if (key === "new" && routeKey === "new") return "new";
  if (["new", "edit", "visit"].includes(key)) return "form";
  if (key === "s" || key === "") return "search";
  return key;
}

function screenHelp(routeKey) {
  const panel = document.getElementById("screen-help");
  const key = routeKey.split("/")[0];
  const topic = helpTopic(routeKey);
  panel.hidden = key === "first-day";
  panel.open = false;
  panel.dataset.topic = topic;
  panel.replaceChildren(el("summary", {}, "Help ", el("span", { lang: "ne", "data-translation-review": "pending" }, "· मद्दत")));
  helpLoad().then((help) => {
    if (panel.dataset.topic !== topic) return; // the person has already moved to another screen
    const text = help.screens[topic] || help.screens.search;
    const pages = topic === "signin" || topic === "help" ? [] : help.pages.filter((p) => p.screens.includes(topic) && helpVisible(p));
    panel.append(
      el("p", { lang: "ne", "data-translation-review": "pending" }, text.ne),
      el("p", {}, text.en),
      el("small", {}, "Nepali text awaits native review."),
      pages.length ? el("ul", { class: "help-links" }, ...pages.map((p) =>
        el("li", {}, el("a", { href: "#help/" + p.id }, p.titleNe + " · " + p.titleEn)))) : null,
      topic === "signin" ? null : el("p", {}, el("a", { href: "#help" }, "All help · सबै मद्दत"),
        " · ", el("a", { href: "#first-day" }, "Your first day with Aangan")),
    );
  }).catch(() => panel.append(el("p", {}, "The help files could not be opened.")));
}

async function showHelp(rest) {
  document.body.classList.add("patient", "help-screen");
  const main = document.getElementById("main");
  let help;
  try { help = await helpLoad(); } catch (e) {
    return main.replaceChildren(el("div", { class: "empty" }, "The help files could not be opened."));
  }
  const id = decodeURIComponent(rest || "");
  const page = id && help.pages.find((p) => p.id === id && helpVisible(p));
  if (id && !page) return location.replace("#help");
  if (page) return showHelpPage(page);
  const search = el("input", { class: "i", type: "search", "aria-label": "Search the help", autocomplete: "off",
    placeholder: "Search the help · मद्दत खोज्नुहोस्" });
  const list = el("ul", { class: "help-list" });
  const draw = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const found = help.pages.filter(helpVisible).filter((p) => {
      const text = [p.titleNe, p.titleEn, p.ne, p.en].join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
    list.replaceChildren(...found.map((p) => el("li", {}, el("a", { href: "#help/" + p.id },
      el("span", { lang: "ne" }, p.titleNe), el("span", { class: "muted" }, p.titleEn)))));
    if (!found.length) list.append(el("li", { class: "muted" }, "No help page has every word. · कुनै पानामा सबै शब्द छैनन्।"));
  };
  search.addEventListener("input", draw);
  draw();
  main.replaceChildren(el("section", { class: "help-home" },
    el("h2", {}, el("span", { lang: "ne" }, "मद्दत"), " · Help"),
    el("p", {}, el("a", { href: "#first-day" }, "Your first day with Aangan"), el("span", { class: "muted" }, " · printable")),
    search, list));
}

function showHelpPage(page) {
  document.body.classList.add("printing");
  document.getElementById("main").replaceChildren(
    el("div", { class: "vpage-bar" }, el("a", { class: "btn", href: "#help" }, "← All help · सबै मद्दत"),
      el("button", { class: "btn", type: "button", onclick: () => window.print() }, "Print or save as PDF")),
    el("article", { class: "vpage help-page", "data-help": page.id },
      el("h1", {}, el("span", { lang: "ne" }, page.titleNe), el("br"), el("span", { class: "help-en-title" }, page.titleEn)),
      el("div", { class: "help-lang", lang: "ne", "data-translation-review": page.pending ? "pending" : "done" }, ...helpRender(page.ne, "ne")),
      page.pending ? el("small", { class: "muted" }, "Nepali text awaits native review.") : null,
      el("hr"),
      el("div", { class: "help-lang", lang: "en" }, ...helpRender(page.en, "en"))),
  );
}

async function showFirstDay() {
  document.body.classList.add("patient", "printing", "first-day");
  let guide;
  try { guide = (await helpLoad()).firstDay; } catch (e) {
    return document.getElementById("main").replaceChildren(el("div", { class: "empty" }, "The help files could not be opened."));
  }
  document.getElementById("main").replaceChildren(
    el("div", { class: "vpage-bar" }, el("a", { class: "btn", href: "#" }, "Back to search"),
      el("button", { class: "btn", type: "button", onclick: () => window.print() }, "Print or save as PDF")),
    el("article", { class: "vpage first-day-guide" },
      el("h1", {}, guide.title),
      el("ol", {}, ...guide.steps.map((step) => el("li", {}, el("h2", {}, step.title), el("p", {}, step.text))))),
  );
}
