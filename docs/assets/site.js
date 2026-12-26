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

// Index page: search, filter by category/tags, and sort. State lives in the URL.
const controls = document.querySelector(".controls");
if (controls) {
  const grid = document.getElementById("designs");
  const cards = [...grid.querySelectorAll(".card")];
  const search = document.getElementById("search");
  const sort = document.getElementById("sort");
  const count = document.getElementById("count");
  const clear = document.getElementById("clear");
  const empty = document.querySelector(".empty");
  const categoryChips = [...controls.querySelectorAll("[data-category]")];
  const tagChips = [...controls.querySelectorAll("[data-tag]")];

  const sorters = {
    newest: (a, b) => b.dataset.added.localeCompare(a.dataset.added),
    oldest: (a, b) => a.dataset.added.localeCompare(b.dataset.added),
    name: (a, b) => a.dataset.title.localeCompare(b.dataset.title),
    fewest: (a, b) => a.dataset.pieces - b.dataset.pieces,
    most: (a, b) => b.dataset.pieces - a.dataset.pieces,
  };

  const params = new URLSearchParams(location.search);
  const known = (chips, key, value) => chips.some((c) => c.dataset[key] === value);
  let category = params.get("category") ?? "";
  if (!known(categoryChips, "category", category)) category = "";
  const tags = new Set(params.getAll("tag").filter((t) => known(tagChips, "tag", t)));
  search.value = params.get("q") ?? "";
  if (Object.hasOwn(sorters, params.get("sort"))) sort.value = params.get("sort");

  const tokens = (text) => text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const index = new Map(cards.map((c) => [c, tokens(c.dataset.search)]));

  const update = () => {
    const words = tokens(search.value);
    // A word some design has in full matches only that word (or its plural), so "tape"
    // skips "tapered"; anything else is treated as the start of a word still being typed.
    const terms = words.map((w) => {
      const whole = [...index.values()].some((t) => t.includes(w));
      return whole ? (t) => t === w || t === `${w}s` : (t) => t.startsWith(w);
    });
    let shown = 0;
    for (const [i, card] of [...cards].sort(sorters[sort.value]).entries()) {
      const cardTags = card.dataset.tags.split("|");
      const match =
        (!category || card.dataset.category === category) &&
        [...tags].every((t) => cardTags.includes(t)) &&
        terms.every((term) => index.get(card).some(term));
      card.hidden = !match;
      if (match) shown++;
      // Move only out-of-place cards: re-inserting one drops keyboard focus inside it.
      if (grid.children[i] !== card) grid.insertBefore(card, grid.children[i] ?? null);
    }
    categoryChips.forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.category === category)));
    tagChips.forEach((c) => c.setAttribute("aria-pressed", String(tags.has(c.dataset.tag))));
    count.textContent = `${shown} of ${cards.length} designs`;
    clear.hidden = !(category || tags.size || words.length);
    empty.hidden = shown > 0;

    const next = new URLSearchParams();
    if (search.value.trim()) next.set("q", search.value.trim());
    if (category) next.set("category", category);
    tags.forEach((t) => next.append("tag", t));
    if (sort.value !== "newest") next.set("sort", sort.value);
    const query = next.toString();
    history.replaceState(null, "", (query ? `?${query}` : location.pathname) + location.hash);
  };

  const toggleTag = (tag) => {
    if (!tags.delete(tag)) tags.add(tag);
    update();
  };

  search.addEventListener("input", update);
  sort.addEventListener("change", update);
  categoryChips.forEach((c) =>
    c.addEventListener("click", () => {
      category = c.dataset.category;
      update();
    }),
  );
  tagChips.forEach((c) => c.addEventListener("click", () => toggleTag(c.dataset.tag)));
  grid.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-tag]");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    toggleTag(link.dataset.tag);
  });
  clear.addEventListener("click", () => {
    category = "";
    tags.clear();
    search.value = "";
    update();
  });

  controls.hidden = false;
  update();
}
