# Zoo Designs — Workspace Agent Rules

This repository is a general-purpose parametric 3D CAD workspace for **Zoo Design Studio** (https://zoo.dev) using **KCL (KittyCAD Language)**, focused on custom 3D-printable parts.

## Project Conventions
- **Target Printer**: Bambu Lab X1C (`0.4 mm` nozzle, `256 × 256 × 256 mm` build volume, sliced in Bambu Studio via `.step` / `.3mf` export).
- **Units**: All models use millimeters (`mm`) by default (`@settings(defaultLengthUnit = mm, kclVersion = 2.0)`).
- **Layout**:
  - `parts/<part-name>/` — Each custom part or assembly lives in its own standalone local Zoo Design Studio project folder under `parts/`, always including both `main.kcl` (entrypoint / assembled preview) and `project.toml` (copied from root `project.toml` with `base_unit = "mm"`).
  - `lib/` — Shared KCL constants and reusable parametric helpers (e.g., `lib/common.kcl`).
  - `exports/` — Local slicer exports (`.stl`, `.3mf`, `.step`), ignored by git.
- **Parametric First**: Keep all user-tunable dimensions, clearances, and hardware hole diameters as named parameters at the top of each `.kcl` file.

## Subagent & MCP Usage
- **Delegate 3D Modeling**: For designing, modifying, or troubleshooting 3D-printable parts, delegate to the `cad-3dprint-modeler` subagent (`.agents/agents/cad-3dprint-modeler.md`).
- **Use Zoo MCP & Visual Verification**: Always validate KCL code with `zoo-mcp` (`mock_execute_kcl`, `evaluate_kcl` / `execute_kcl`, `lint_and_fix_kcl`, `format_kcl`), consult `lookup_kcl_docs` / `get_kcl_doc` instead of guessing syntax, and capture a `snapshot` of critical mating faces (e.g., `bottom`, `top`, `isometric`) to visually verify cuts and grooves before handoff.
- **Zoo Cloud & Bambu Studio Export/Slicing**: When syncing parts to browser Zoo Design Studio via `project_write_file`, keep `main.kcl` as the cloud project's entrypoint. Export `.step` (and `.stl` via `zoo-mcp` `convert_cad_file` for CLI slicing) into `exports/<part-name>/` (gitignored), then run `scripts/bambu-slice.ps1` with local Bambu Studio CLI to generate a ready-to-print `.3mf` plate and report exact X1C print time, filament grams, plate count, and slicer warnings in the Print Brief.
- **No Secrets in Git**: Never write `ZOO_API_TOKEN` or other API keys into tracked repository files.
