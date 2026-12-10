"use strict";

function initDisplayPreferences() {
  const control = document.getElementById("text-size");
  const status = document.getElementById("text-size-status");
  const storageKey = "aangan.text-size";
  const localPC = !window.DEMO && !window.REMOTE;
  const allowed = ["small", "standard", "large"];
  let saving = Promise.resolve();
  let selected = 0;

  function apply(value) {
    const size = allowed.includes(value) ? value : "standard";
    control.value = size;
    document.documentElement.dataset.textSize = size;
    try { localStorage.setItem(storageKey, size); } catch { /* settings storage may be turned off */ }
  }
  try { apply(localStorage.getItem(storageKey)); } catch { apply("standard"); }

  if (localPC) {
    fetch("/api/display-preferences").then((response) => response.json()).then((prefs) => {
      if (!selected && prefs.text_size) apply(prefs.text_size);
    }).catch(() => {});
  }
  control.addEventListener("change", () => {
    const size = control.value;
    const choice = ++selected;
    apply(size);
    status.textContent = "";
    if (!localPC) return;
    saving = saving.then(async () => {
      try {
        const response = await fetch("/api/display-preferences", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text_size: size }),
        });
        if (!response.ok) throw new Error();
        if (choice === selected) status.textContent = "Text size saved.";
      } catch {
        if (choice === selected) status.textContent = "Text size set for this browser.";
      }
    });
  });
}
