/* Sign-in and account management for the offline clinic PC. */
"use strict";

const roles = { owner: "Owner", doctor: "Doctor", staff: "Staff", read_only: "Read-only" };
let clinicSession = null;
const clinicUser = () => clinicSession?.user || null;
const clinician = () => !clinicUser() || ["owner", "doctor"].includes(clinicUser().role);
const clinicOwner = () => !clinicUser() || clinicUser().role === "owner";
const canRegister = () => !clinicSession?.copy_read_only && clinicUser()?.role !== "read_only";
const staffAccount = () => clinicUser()?.role === "staff";
// Whether the signed-in role may record visits with this form. The owner chooses per form, in Forms; the server holds
// the same rule and has the last word. A form not in the list (taken out of use) keeps the usual default.
const STAFF_FORMS = ["vitals_only", "lab_report", "details"];
function mayFill(name) {
  if (clinicSession?.copy_read_only) return false;
  const user = clinicUser();
  if (!user || user.role === "owner") return true;
  if (user.role === "read_only") return false;
  if (name === "lab_report") return true;
  const form = (typeof FORMLIST !== "undefined" && FORMLIST || []).find((f) => f.name === name);
  const access = form?.access || { doctor: true, staff: STAFF_FORMS.includes(name) };
  return Boolean(access[user.role]);
}
// staff on a new-patient form they are not allowed may still register someone: Who, address and vitals only
const registersOnly = (name) => staffAccount() && !mayFill(name);

function updateClinicSession(session) {
  clinicSession = session;
  document.documentElement.classList.toggle("clinic-locked", session.required && !session.user);
  document.documentElement.classList.toggle("clinic-non-owner", Boolean(session.user) && session.user.role !== "owner");
  document.documentElement.classList.toggle("clinic-read-only", session.copy_read_only || session.user?.role === "read_only");
  document.documentElement.classList.toggle("clinic-not-clinician", Boolean(session.user) && !["owner", "doctor"].includes(session.user.role));
  document.documentElement.classList.toggle("clinic-has-account", Boolean(session.user));
  const menu = document.getElementById("clinic-account-link");
  if (menu) menu.textContent = session.user?.display_name || "Account";
}

async function clinicSessionInfo() {
  const response = await fetch("/api/session", { cache: "no-store" });
  if (!response.ok) throw Error("Could not check the clinic account.");
  return response.json();
}

async function clinicStart() {
  try {
    updateClinicSession(await clinicSessionInfo());
    route();
    if (!window.REMOTE && clinicSession?.required) setInterval(async () => {
      if (!clinicUser()) return;
      try {
        const current = await clinicSessionInfo();
        if (!current.user) { updateClinicSession(current); route(); }
      } catch { /* the clinic server may have been closed */ }
    }, 30_000);
  } catch (error) {
    document.getElementById("main").replaceChildren(el("div", { class: "errors" }, error.message));
  }
}

async function clinicExpired() {
  if (!clinicUser()) return;
  try {
    const current = await clinicSessionInfo();
    if (!current.user) { updateClinicSession(current); route(); }
  } catch { /* the clinic server may have been closed */ }
}

function clinicSignIn() {
  screenHelp("signin");
  const setup = !clinicSession.configured;
  const errors = el("div", { role: "alert" });
  const username = el("input", { class: "i", autocomplete: "username", required: true, maxlength: 40 });
  const display = el("input", { class: "i", autocomplete: "name", required: true, maxlength: 80 });
  const pass = (mode) => el("input", { class: "i", type: "password", autocomplete: mode, inputmode: "numeric", maxlength: 12, required: true });
  const pin = pass(setup ? "new-password" : "current-password"), confirmation = pass("new-password"), old = pass("current-password");
  const submit = el("button", { class: "btn primary", type: "submit" }, setup ? "Create owner account" : "Sign in");
  const form = el("form", { class: "stack", onsubmit: async (event) => {
    event.preventDefault();
    if (setup && pin.value !== confirmation.value) {
      return showErr(errors, { data: { errors: ["The PINs do not match."] } });
    }
    submit.disabled = true;
    try {
      const r = await api("/api/session/" + (setup ? "setup" : "login"), {
        username: username.value, display_name: setup ? display.value : undefined,
        pin: pin.value, old_pin: setup && clinicSession.legacy_pin ? old.value : undefined,
      });
      if (!r.ok) return showErr(errors, r);
      updateClinicSession({ required: true, configured: true, user: r.data.user });
      forgetForms();
      route();
    } catch {
      showErr(errors, { data: { errors: ["The clinic server did not respond."] } });
    } finally {
      submit.disabled = false;
    }
  } },
    setup ? builderLabel("Full name", display) : null, builderLabel("Username", username),
    setup && clinicSession.legacy_pin ? builderLabel("Current superadmin PIN", old) : null,
    builderLabel(setup ? "New PIN (6 to 12 digits)" : "PIN", pin),
    setup ? builderLabel("Repeat PIN", confirmation) : null,
    errors, el("div", {}, submit));
  document.body.classList.remove("patient", "has-q");
  $("#q").value = "";
  $("#main").replaceChildren(el("section", { class: "clinic-sign-in" },
    el("h2", {}, setup ? "Set up the clinic owner" : "Sign in to Aangan"),
    setup ? el("p", { class: "muted" }, "The owner can add accounts for doctors, staff, and read-only users.") : null, form));
  (setup ? display : username).focus();
}

async function clinicSignOut() {
  const r = await api("/api/session/logout", {});
  if (!r.ok) return;
  updateClinicSession({ required: true, configured: true, user: null });
  forgetForms();
  location.hash = "";
  clinicSignIn();
}

async function clinicAccounts() {
  const user = clinicUser();
  if (!user) return;
  document.body.classList.add("patient");
  const header = el("section", {}, el("h2", {}, user.display_name),
    el("div", { class: "muted" }, roles[user.role]), builderBtn("Sign out", clinicSignOut),
    el("p", {}, el("a", { href: "#help" }, "Help · मद्दत")));
  $("#main").replaceChildren(header);
  if (user.role !== "owner") return;
  $("#main").append(await twoStepSection());
  // corrections to saved visits that wait for the owner (directive 2081, §35); each is decided on the visit itself
  const fixes = await api("/api/corrections");
  if (fixes.ok && fixes.data.length) $("#main").append(el("section", {},
    el("h2", {}, "Corrections waiting for you ", el("span", { class: "muted ne" }, "स्वीकृति पर्खिरहेका सच्याइहरू")),
    el("ul", {}, ...fixes.data.map((c) => el("li", {},
      c.patient_id ? el("a", { href: "#p/" + c.patient_id }, el("b", {}, c.patient_name || "patient")) : el("b", {}, "a visit"),
      ` · visit of ${c.visit_date} · asked by ${c.requested_by}: ${c.reason}`)))));
  const users = await api("/api/accounts");
  if (!users.ok) return;
  $("#main").append(el("section", {}, el("h2", {}, "Clinic users"), ...users.data.map((account) => clinicUserEditor(account, user)),
    el("details", {}, el("summary", {}, "Add an account"), clinicUserEditor(null, user))));
  $("#main").append(await pluginsSection());
  const backupMessage = el("div", { role: "status" });
  const log = el("div", { class: "stack" });
  async function auditPage(before) {
    const r = await api("/api/accounts/audit" + (before ? "?before=" + before : ""));
    if (!r.ok) return showErr(log, r);
    const prior = log.querySelector("button");
    prior?.remove();
    log.append(...r.data.map((event) => el("div", { class: "audit-line" },
      el("b", {}, event.actor), " · ", event.action.replaceAll(".", " ").replaceAll("_", " "),
      event.record_key ? " · " + event.record_key : "",
      el("div", { class: "muted" }, event.created_at.replace("T", " "), event.detail ? " · " + event.detail : ""))));
    if (r.data.length === 100) log.append(builderBtn("Show older entries", () => auditPage(r.data.at(-1).id)));
  }
  $("#main").append(el("section", {}, el("h2", {}, "Backup"), builderBtn("Back up now", async () => {
    const r = await api("/api/backup", {});
    if (!r.ok || !r.data.ok) return showErr(backupMessage, r);
    backupMessage.textContent = "Backup saved in the clinic’s backups folder.";
  }), backupMessage), el("section", {}, el("h2", {}, "Audit trail"), log));
  await auditPage();
}

function clinicUserEditor(account, owner) {
  const errors = el("div", { role: "alert" });
  const username = el("input", { class: "i", autocomplete: "off", maxlength: 40 });
  const display = el("input", { class: "i", value: account?.display_name || "", maxlength: 80 });
  const council = el("input", { class: "i", value: account?.council_no || "", maxlength: 30, placeholder: "e.g. NMC 12345" });
  const who = builderSelect(roles, account?.role || "staff", () => {});
  if (account?.id === owner.id) who.disabled = true;
  const pin = el("input", { class: "i", type: "password", inputmode: "numeric", autocomplete: "new-password", maxlength: 12 });
  const disabled = el("input", { type: "checkbox", disabled: account?.id === owner.id, checked: Boolean(account?.disabled) });
  return el("div", { class: "stack account-row" }, account ? el("b", {}, account.username) : builderLabel("Username", username),
    el("div", { class: "grid" }, builderLabel("Full name", display), builderLabel("Role", who),
      builderLabel("Council registration number", council),
      builderLabel(account ? "New PIN (only to reset it)" : "PIN (6 to 12 digits)", pin)),
    account ? el("label", {}, disabled, " Disable account") : null,
    errors, el("div", {}, builderBtn(account ? "Save account" : "Create account", async () => {
      const r = await api("/api/accounts" + (account ? "/" + account.id : ""), {
        display_name: display.value, role: who.value, disabled: disabled.checked, council_no: council.value,
        username: account ? undefined : username.value, pin: !account || pin.value ? pin.value : undefined,
      });
      if (!r.ok) return showErr(errors, r);
      if (account?.id === owner.id && pin.value) return clinicSignOut();
      await clinicAccounts();
    })));
}

// Two-step sign-in for the owner's sensitive actions (directive 2081, §46(10)): an authenticator app on the phone,
// no internet and no SMS needed.
async function twoStepSection() {
  const box = el("section", {}, el("h2", {}, "Two-step sign-in ", el("span", { class: "muted ne" }, "दुई चरणको प्रमाणीकरण")));
  const msg = el("div", { role: "status" });
  if (window.DEMO) return el("p", { class: "muted" }, "Two-step sign-in works on the clinic PC; it is not part of the demo.");
  const st = await api("/api/twofactor");
  if (!st.ok) return box;
  if (st.data.on) {
    box.append(el("p", {}, `On. Changing accounts, restoring, the Sync key, corrections, plugins and whole-register downloads ask for a code ` +
      `from your authenticator app. ${st.data.recovery_left} recovery codes left.`),
      builderBtn("Turn off two-step sign-in", async () => {
        const code = prompt("Type the code from your authenticator app to turn two-step sign-in off.");
        if (!code) return;
        const r = await api("/api/twofactor/off", { code });
        if (!r.ok) return showErr(msg, r);
        clinicAccounts();
      }), msg);
    return box;
  }
  const notice = el("p", { class: "notice" }, "Not set up. Nepal's EMR directive (2081, §46(10)) asks for two-factor sign-in for " +
    "sensitive matters. Set it up with any authenticator app on your phone (Google Authenticator, Microsoft Authenticator " +
    "or similar). It works with no internet.");
  const begin = builderBtn("Set up two-step sign-in", async () => {
    const r = await api("/api/twofactor/start", {});
    if (!r.ok) return showErr(msg, r);
    notice.hidden = begin.hidden = true;
    const code = el("input", { class: "i", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 7 });
    const qr = el("div", { class: "twostep-qr" });
    qr.innerHTML = r.data.qr;  // made on this PC from the secret (snap.qr_svg)
    const step = el("div", { class: "stack" },
      el("ol", {}, el("li", {}, "Open the authenticator app on your phone and add an account by scanning this QR."),
        el("li", {}, "If you can't scan, type this key in the app: ", el("b", { class: "mono" }, r.data.secret)),
        el("li", {}, "Type the 6-digit code the app shows now, and click Turn on.")),
      qr, el("label", { class: "f" }, el("span", {}, "Code from the app"), el("span", { class: "ne" }, "एपको कोड"), code),
      builderBtn("Turn on", async () => {
        const done = await api("/api/twofactor/confirm", { code: code.value });
        if (!done.ok) return showErr(msg, done);
        step.replaceChildren(el("p", {}, el("b", {}, "Two-step sign-in is on. "),
          "Print or write down these recovery codes now. Each works once if your phone is lost. They will not be shown again."),
          el("ul", { class: "recovery-codes mono" }, ...done.data.recovery_codes.map((c) => el("li", {}, c))),
          builderBtn("Print recovery codes", () => window.print()),
          builderBtn("Done", () => clinicAccounts()));
      }));
    box.append(step);
  });
  box.append(notice, begin, msg);
  return box;
}

// Plugins (R5a, docs/plugin-api.md): separate programs on this PC that use Aangan's local API with one role each.
const PLUGIN_ROLES = { doctor: "Doctor", staff: "Staff", read_only: "Read-only" };
async function pluginsSection() {
  const box = el("section", {}, el("h2", {}, "Plugins ", el("span", { class: "muted ne" }, "प्लगइनहरू")));
  if (window.DEMO || document.documentElement.classList.contains("remote"))
    return box.appendChild(el("p", { class: "muted" }, "Plugins are added on the clinic PC.")), box;
  const list = await api("/api/plugins");
  if (!list.ok) return box;
  box.append(el("p", {}, "A plugin is a separate program on this PC, such as billing, pharmacy stock or a lab link. " +
    "It can read and save only what the role you give it can, and everything it does is in the audit trail. " +
    "Aangan can't see what a plugin does with what it reads, so add only programs the clinic trusts."));
  const msg = el("div", { role: "alert" });
  for (const p of list.data) {
    const state = p.disabled_at ? `switched off ${p.disabled_at.replace("T", " ")}`
      : p.last_used_at ? `last used ${p.last_used_at.replace("T", " ")}` : "not used yet";
    box.append(el("div", { class: "stack account-row plugin-row" },
      el("b", {}, p.name), el("div", { class: "muted" }, `${PLUGIN_ROLES[p.role] || p.role} · ${state}`),
      p.purpose ? el("div", {}, p.purpose) : null,
      p.disabled_at ? null : el("div", {}, builderBtn("Switch off", async () => {
        if (!confirm(`Switch off ${p.name}? Its key stops working at once.`)) return;
        const r = await api(`/api/plugins/${p.id}/off`, {});
        if (!r.ok) return showErr(msg, r);
        clinicAccounts();
      }))));
  }
  const name = el("input", { class: "i", maxlength: 60, autocomplete: "off" });
  const purpose = el("input", { class: "i", maxlength: 200, autocomplete: "off" });
  const role = builderSelect(PLUGIN_ROLES, "read_only", () => {});
  const shown = el("div", { class: "stack" });
  const add = el("details", {}, el("summary", {}, "Add a plugin"), el("div", { class: "stack account-row" },
    el("div", { class: "grid" }, builderLabel("Plugin name", name), builderLabel("What it is for", purpose),
      builderLabel("Role", role)),
    el("div", {}, builderBtn("Add plugin", async () => {
      const r = await api("/api/plugins", { name: name.value, purpose: purpose.value, role: role.value });
      if (!r.ok) return showErr(msg, r);
      add.hidden = true;
      shown.replaceChildren(el("p", {}, el("b", {}, `${r.data.name} is added. `),
        "Copy this key into the plugin's own settings now. Aangan keeps only a fingerprint of it and will not show it again."),
        el("p", { class: "mono plugin-key" }, r.data.key),
        builderBtn("Done", () => clinicAccounts()));
    }))));
  box.append(add, shown, msg);
  return box;
}
