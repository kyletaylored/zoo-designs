# Zoo Designs — Workspace Agent Rules

This repository is a general-purpose parametric 3D CAD workspace for **Zoo Design Studio** (https://zoo.dev) using **KCL (KittyCAD Language)**, focused on custom 3D-printable parts.

## Project Conventions
- **Target Printer**: Bambu Lab X1C (`0.4 mm` nozzle, `256 × 256 × 256 mm` build volume, sliced in Bambu Studio via `.step` / `.3mf` export).
- **Units**: All models use millimeters (`mm`) by default (`@settings(defaultLengthUnit = mm, kclVersion = 2.0)`).
- **Layout**:
  - `parts/<part-name>/` — Each custom part or assembly lives in its own standalone local Zoo Design Studio project folder under `parts/`, always including `main.kcl` (entrypoint / assembled preview), `project.toml` (copied from root `project.toml` with `base_unit = "mm"`), `.gitignore` (`thumbnail.png`), and `portfolio.json` (portfolio site manifest — see below). Parts made in SolidCraft need no `main.kcl` or `project.toml`.
  - `lib/` — Shared KCL constants and reusable parametric helpers (e.g., `lib/common.kcl`).
  - `exports/` — Local slicer exports (`.stl`, `.3mf`, `.step`), ignored by git.
- **Parametric First**: Keep all user-tunable dimensions, clearances, and hardware hole diameters as named parameters at the top of each `.kcl` file.

## Subagent & MCP Usage
- **Delegate 3D Modeling**: For designing, modifying, or troubleshooting 3D-printable parts, delegate to the `cad-3dprint-modeler` subagent (`.agents/agents/cad-3dprint-modeler.md`).
- **Use Zoo MCP & Visual Verification**: Always validate KCL code with `zoo-mcp` (`mock_execute_kcl`, `evaluate_kcl` / `execute_kcl`, `lint_and_fix_kcl`, `format_kcl`), consult `lookup_kcl_docs` / `get_kcl_doc` instead of guessing syntax, and capture a `snapshot` of critical mating faces (e.g., `bottom`, `top`, `isometric`) to visually verify cuts and grooves before handoff.
- **Zoo Cloud & Bambu Studio Export/Slicing**: When syncing parts to browser Zoo Design Studio via `project_write_file`, keep `main.kcl` as the cloud project's entrypoint. Export `.step` (and `.stl` via `zoo-mcp` `convert_cad_file` for CLI slicing) into `exports/<part-name>/` (gitignored), then run `scripts/bambu-slice.ps1` with local Bambu Studio CLI to generate a ready-to-print `.3mf` plate and report exact X1C print time, filament grams, plate count, and slicer warnings in the Print Brief.
- **No Secrets in Git**: Never write `ZOO_API_TOKEN` or other API keys into tracked repository files.

## Portfolio Site (`portfolio.json`)
Every part is published to https://kyletaylored.com/zoo-designs/ (GitHub Pages from `docs/`, built by `scripts/build-site.py`). **Whenever you add a new part, add a variant, rename/add/remove a printable `.kcl` component, or re-slice, create or update `parts/<part-name>/portfolio.json` in the same change.**
- **Schema** (see `parts/shelf-spool-holder/portfolio.json` or `parts/pvc-prop-stand/portfolio.json` as examples):
  - `title`, `summary` (1–2 sentences; used as the meta description, so keep it under ~160 characters), `description` (array of paragraphs), `category` and `tags` (see *Categories & tags* below), `added` (`YYYY-MM-DD` date the part was first created), `specs` (object of key facts, always including `"Printer"`).
  - `variants[]`: each with `id` (kebab-case), `name`, `description`, either `assembly` (assembled preview `.kcl`, e.g. `main.kcl`) or `hero` (single-part `.kcl` to feature), `components[]` (`{ "file", "name", "count" }` for every printable `.kcl` with exact print quantities), and optional `print` (`{ "plates", "time", "filament_g" }` copied from the `bambu-slice.ps1` results).
  - Parts made in another tool set `"tool"` (e.g. `"SolidCraft"`; the default is Zoo Design Studio). Their variants name a committed `"image"` (a picture in the part folder) in place of `assembly` / `hero`, their `components[].file` is just a label, and the page has no 3D viewer, downloads or source link.
  - Optional: `"publish": false` to hide a part (e.g., templates or work-in-progress); `seo` (`{ "title", "description", "keywords": [] }`) to override generated metadata.
- **Categories & tags** (required; they drive the filters and search on the index page, and the build fails on a published part without them):
  - `category`: exactly one of `Workshop` (tools, printer and shop accessories), `Desk & Home` (everyday household and office items), `Props` (stage, costume and decor pieces), `Display` (trophies, stands, signage for showing things off), `Templates` (starter files). Add a new category only when none fits, and add it to this list in the same change.
  - `tags`: 3–5 labels (published parts) for what the part is for and how it's built (e.g. `Lighting`, `Dovetail joinery`, `Snap-fit`, `Support-free`, `Multi-part`, `Multi-color`). Reuse existing tags with the same spelling and capitalization (check the other `parts/*/portfolio.json`) before inventing one, and don't repeat the category as a tag.
- For Zoo parts, every `file` referenced must exist in the part folder and execute cleanly — the site renders each one to `.png` + `.glb` with the `zoo` CLI.
- **Build & publish**: Run `python scripts/build-site.py` (renders only changed parts; `--html-only` skips rendering) and commit the updated `docs/` alongside the part. The `Build Portfolio Site` GitHub Action (`.github/workflows/build-site.yml`) also rebuilds `docs/` on pushes to `main`. Never hand-edit generated files in `docs/` (only `docs/assets/site.css` / `site.js` are hand-maintained).
