/* The live demo's four accounts, one per role, printed on the demo's sign-in page.
 * In the demo the sign-in shows what each role may do; real accounts on the clinic PC come in the accounts phase.
 */
"use strict";
window.DEMO_ACCOUNTS = [
  { user: "owner", password: "demo", role: "owner", name: "Demo Owner", title: "Owner",
    can: "Everything, and changes the clinic's forms (Forms PIN 123456)." },
  { user: "doctor", password: "demo", role: "doctor", name: "Demo Doctor", title: "Doctor",
    can: "Reads and writes the clinical record: visits, medicines, notes." },
  { user: "staff", password: "demo", role: "staff", name: "Demo Staff", title: "Staff",
    can: "Registers patients, records vitals, lab reports and papers." },
  { user: "student", password: "demo", role: "readonly", name: "Demo Student", title: "Read-only",
    can: "Looks at everything, changes nothing (a student or an auditor)." },
];

// What a role may not do, in the words the screen shows; null when it may.
window.DEMO_REFUSE = function (role, method, path, body) {
  const admin = path.startsWith("/api/admin/");
  if (admin && role !== "owner" && !/^\/api\/admin\/(status|logout)$/.test(path)) return "Only the owner changes the forms.";
  if (path.startsWith("/api/reports/") && !["owner", "doctor"].includes(role)) return "Reports are for doctors and the clinic owner.";
  if (path === "/api/reports/csv" && role !== "owner") return "Only the clinic owner can open this.";
  if (method !== "POST" || path === "/api/admin/logout") return null;
  if (role === "readonly") return "This is a read-only account: it can look at everything but change nothing.";
  if (path.startsWith("/api/corrections") && role !== "owner") return "Only the clinic owner approves corrections.";
  // directive 2081 §35: at a clinic, a correction from another role waits for the owner; the demo has one register
  // and no waiting list per person, so only the owner corrects saved visits here
  if (/^\/api\/encounter\/\d+(\/void)?$/.test(path) && role !== "owner")
    return "In the demo, only the owner corrects a saved visit. At a clinic, other people's corrections wait for the owner's approval.";
  if (role === "staff" && /^\/api\/encounter(\/\d+)?$/.test(path)) {
    let form = "";
    try { form = JSON.parse(body || "{}").form || ""; } catch (e) {}
    if (form === "follow_up") return "Follow-up visits are written by a doctor. Staff register patients and record vitals, lab reports and papers.";
  }
  return null;
};
