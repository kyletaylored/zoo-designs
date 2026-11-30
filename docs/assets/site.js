// Variant tabs and part switching for design pages.

// Zoo exports models with a near-white default material; repaint them as matte
// gray filament so they read against the light viewer background.
const FILAMENT = [0.1, 0.105, 0.115, 1]; // linear RGB ~ #5a5c5f
document.querySelectorAll("model-viewer").forEach((mv) => {
  mv.addEventListener("load", () => {
    for (const m of mv.model?.materials ?? []) {
      const pbr = m.pbrMetallicRoughness;
      pbr.setBaseColorFactor(FILAMENT);
      pbr.setMetallicFactor(0);
      pbr.setRoughnessFactor(0.62);
    }
  });
});
document.querySelectorAll('[role="tablist"]').forEach((list) => {
  const tabs = [...list.querySelectorAll('[role="tab"]')];
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((t) => {
        const on = t === tab;
        t.setAttribute("aria-selected", String(on));
        document.getElementById(t.dataset.target).hidden = !on;
      });
    });
  });
});

document.querySelectorAll(".variant").forEach((section) => {
  const viewer = section.querySelector("model-viewer");
  const label = section.querySelector(".viewer-label span");
  const assemblyBtn = section.querySelector(".show-assembly");
  const parts = [...section.querySelectorAll(".part")];

  const show = (btn) => {
    viewer.poster = btn.dataset.poster;
    viewer.src = btn.dataset.src;
    label.textContent = btn.dataset.label;
    parts.forEach((p) => p.setAttribute("aria-pressed", String(p === btn)));
    if (assemblyBtn) assemblyBtn.hidden = btn === assemblyBtn;
  };

  parts.forEach((p) => {
    p.setAttribute("aria-pressed", "false");
    p.addEventListener("click", () => show(p));
  });
  if (assemblyBtn) {
    assemblyBtn.hidden = true;
    assemblyBtn.addEventListener("click", () => show(assemblyBtn));
  }
});
