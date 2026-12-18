/* A live share is held in this panel. Only a doctor-approved copy goes into the clinic record. */
const ABHILEKH_SOURCE = "Shared by the patient · from Abhilekh";

function abhilekhShareContents(messages) {
  const words = (pairs) => pairs.filter(([, value]) => value != null && value !== "")
    .flatMap(([label, value]) => [el("dt", {}, label), el("dd", {}, String(value))]);
  return messages.flatMap((message) => {
    if (message.kind === "told") {
      return el("div", { class: "stack" }, el("h3", {}, message.told.source), el("div", { class: "muted" }, message.told.date),
        el("dl", {}, ...message.told.answers.flatMap((answer) => words([
          [CONCEPTS[answer.code]?.name_en || answer.code, answer.answer], ["As told", answer.note],
        ]))));
    }
    return message.papers.map((paper) => el("div", { class: "stack" },
      el("h3", {}, paper.title || "Shared paper"),
      el("div", { class: "muted" }, [paper.facility, paper.clinician, paper.date_as_written].filter(Boolean).join(" · ")),
      ...(paper.results || []).map((result) => el("dl", {}, ...words([
        [result.test, [result.value, result.unit].filter(Boolean).join(" ")],
        ["Range on the paper", result.range], ["Flag on the paper", result.flag],
      ]))),
      ...(paper.medicines || []).map((medicine) => el("dl", {}, ...words([
        ["Medicine as written", medicine.as_written], ["Strength", medicine.strength],
        ["Dose", medicine.dose], ["Duration", medicine.duration],
      ])))));
  });
}

function archivedAbhilekhShares(records) {
  return el("section", {}, el("h2", {}, ABHILEKH_SOURCE),
    ...records.map((record) => el("details", {},
      el("summary", {}, "Saved by " + record.saved_by + " · " + fmtDate(record.saved_at.slice(0, 10))),
      ...abhilekhShareContents(record.messages))));
}

function abhilekhSharePanel(patient, id, clinicNumber) {
  const url = el("input", { class: "i", type: "url", autocomplete: "off", spellcheck: "false" });
  const feedback = el("p", { class: "muted", role: "status" });
  const live = el("div", { class: "stack" });
  const scan = el("div");
  const panel = el("details", {}, el("summary", {}, el("b", {}, "Open an Abhilekh share · अभिलेखबाट साझा गरिएको खोल्नुहोस्")));
  const button = (label, action) => el("button", { class: "btn small", type: "button", onclick: action }, label);
  let version = 0, timer, camera;
  // R4.3: a share from a check-in at the desk is ready here, for the doctor to open.
  const fromDesk = typeof takeCheckinShare === "function" ? takeCheckinShare() : null;
  if (fromDesk) {
    url.value = fromDesk.url;
    panel.open = true;
    feedback.textContent = "From the check-in at the desk" + (fromDesk.name ? " (" + fromDesk.name + ")" : "") + ". Check it is this patient, then open it.";
  }

  function clearShare() {
    clearTimeout(timer);
    live.replaceChildren();
    return ++version;
  }
  function stopCamera() {
    camera?.getTracks().forEach((track) => track.stop());
    camera = null;
    scan.replaceChildren();
  }
  function errors(response) {
    return response.data?.errors?.join(" ") || "The share could not be opened.";
  }
  function active(current) {
    return current === version && panel.isConnected && panel.open;
  }
  function watch(share, current) {
    const remaining = Date.parse(share.expires_at) - Date.now();
    if (!active(current)) return;
    if (remaining <= 0) {
      clearShare();
      feedback.textContent = "This share has run out of time.";
      return;
    }
    timer = setTimeout(async () => {
      if (!active(current)) return;
      if (Date.now() >= Date.parse(share.expires_at)) return watch(share, current);
      try {
        const r = await api("/api/abhilekh-share", { action: "check", url: share.open_url });
        if (!active(current)) return;
        if (r.ok) return watch(share, current);
        feedback.textContent = errors(r);
      } catch {
        feedback.textContent = "Could not confirm that this share is still open.";
      }
      if (active(current)) clearShare();
    }, Math.min(remaining, 15000));
  }
  async function openShare() {
    stopCamera();
    const current = clearShare();
    feedback.textContent = "Opening the share…";
    try {
      const r = await api("/api/abhilekh-share", { action: "open", url: url.value });
      if (!active(current)) return;
      if (!r.ok) { feedback.textContent = errors(r); return; }
      const share = r.data;
      url.value = "";
      if (fromDesk && share.open_url === fromDesk.url) sessionStorage.removeItem("aangan.checkinShare"); // opened: it does not follow to other pages
      feedback.textContent = "";
      const original = el("a", { class: "btn small", href: share.open_url, target: "_blank", rel: "noopener noreferrer" }, "Open the original share in Abhilekh");
      live.replaceChildren(el("h3", {}, ABHILEKH_SOURCE),
        el("div", { class: "muted" }, "View until " + new Date(share.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })),
        ...abhilekhShareContents(share.messages),
        ...(share.other_papers ? [el("p", { class: "muted" }, "Open the original share to see the rest of the papers.")] : []),
        el("div", { class: "row" }, original,
          share.allow_save && share.messages.length ? button("Save shared text to this record", async (event) => {
            const patientLabel = [patient, clinicNumber].filter(Boolean).join(" · ");
            if (!confirm("Keep a copy of the shared text and results in the record for " + patientLabel + "?")) return;
            const save = event.currentTarget;
            save.disabled = true;
            try {
              const saved = await api("/api/abhilekh-share", {
                action: "save", url: share.open_url, patient_id: Number(id), fingerprint: share.fingerprint,
              });
              if (!active(current)) return;
              if (saved.ok) { clearShare(); await showPatient(id); return; }
              feedback.textContent = errors(saved);
            } catch {
              if (active(current)) feedback.textContent = "Could not save the share.";
            } finally {
              save.disabled = false;
            }
          }) : null));
      watch(share, current);
    } catch {
      if (active(current)) feedback.textContent = "Could not open the share.";
    }
  }
  function scanCode(image, width, height) {
    const canvas = el("canvas");
    const scale = Math.min(1, 1000 / Math.max(width, height));
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return jsQR(ctx.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height)?.data;
  }
  async function startCamera() {
    stopCamera();
    const video = el("video", { muted: true, playsinline: true, class: "abhilekh-camera" });
    scan.append(video, button("Stop camera", stopCamera));
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      if (!panel.isConnected || !panel.open || !video.isConnected) { stream.getTracks().forEach((track) => track.stop()); return; }
      camera = video.srcObject = stream;
      await video.play();
      function frame() {
        if (camera !== stream) return;
        if (!video.isConnected || !panel.open) { stopCamera(); return; }
        const code = video.videoWidth && scanCode(video, video.videoWidth, video.videoHeight);
        if (code) { url.value = code; openShare(); }
        else setTimeout(frame, 150);
      }
      frame();
    } catch {
      if (video.isConnected) { stopCamera(); feedback.textContent = "Camera unavailable. Choose a QR image or paste the link."; }
    }
  }
  const file = el("input", { type: "file", accept: "image/*", hidden: true, onchange: async () => {
    const input = file.files[0];
    file.value = "";
    if (!input) return;
    try {
      const bitmap = await createImageBitmap(input);
      let code;
      try { code = scanCode(bitmap, bitmap.width, bitmap.height); } finally { bitmap.close(); }
      if (code && panel.isConnected && panel.open) { url.value = code; await openShare(); return; }
    } catch { /* Image input can fail to decode. */ }
    if (panel.open) feedback.textContent = "No QR code was found in that image.";
  } });
  panel.append(el("div", { class: "stack" },
    el("label", { class: "f" }, "Abhilekh share link", url),
    el("div", { class: "row" }, button("Open link", openShare), button("Scan QR", startCamera),
      button("Choose QR image", () => file.click()), file),
    feedback, scan, live));
  panel.addEventListener("toggle", () => {
    if (!panel.open) { clearShare(); stopCamera(); url.value = ""; feedback.textContent = ""; }
  });
  return panel;
}
