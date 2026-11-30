---
name: zoo-kcl-3dprint
description: >-
  Use this skill when creating, modifying, validating, or organizing 3D-printable
  CAD parts in KCL for Zoo Design Studio. Covers project layout, DfAM checks,
  and the Zoo MCP validation loop.
---

# Zoo Design Studio (KCL) 3D Printing Workflow

Follow this procedure when building or iterating on a custom 3D-printable part in this repository.

## 1. Clarify Functional Requirements (If Underspecified)
Before modeling, ensure you know:
- **Purpose & mating interface**: What does the part attach to or hold?
- **Critical dimensions**: Bounding envelope, hole spacing, wall thickness, or mating part dimensions.
- **Hardware**: Screw sizes (M2–M5), nuts, heat-set inserts, magnets, or bearings.
- **Fit type (Bambu Lab X1C tested)**: Press fit (`0.10 mm`), confirmed snug sliding fit (`0.18 mm` per side), or loose clearance (`0.30 mm`).

If only minor details are missing, pick sensible Bambu Lab X1C defaults (0.4 mm nozzle, 0.2 mm layer height, mm units, `250 mm` safe build span) and expose them as top-level parameters.

## 2. Place Files in the Standard Layout
- Create each standalone part or assembly in `parts/<kebab-case-name>/main.kcl` (or `params.kcl` + per-part `.kcl` files for multi-part assemblies).
- Reuse shared constants from `lib/common.kcl` when helpful.
- Never commit binary exports (`.stl`, `.3mf`, `.step`) — those belong in `exports/<part-name>/` (gitignored).

## 3. Author Parametric KCL
- Start with `@settings(defaultLengthUnit = mm, kclVersion = 2.0)`.
- Define all dimensions at the top of the file (or in a shared `params.kcl`).
- Keep the primary flat base on the `XY` plane (`Z = 0`) and extrude in `+Z`.
- Prefer 45° bottom chamfers over fillets on bed-contact edges.
- For slanted grooves/cutters, prefer `loft` between offset planes over `rotate`/`translate`, and chain intersecting boolean cuts into sequential `subtract(...)` calls with tiny non-coplanar offsets (`0.02–0.1 mm`).
- Use `zoo-mcp` (`lookup_kcl_docs`, `get_kcl_doc`, `search_kcl_samples`) whenever verifying KCL syntax.

## 4. Validate & Visually Verify with Zoo MCP
Run the verification loop via `zoo-mcp`:
1. `mock_execute_kcl` — fast syntax and logic check.
2. `evaluate_kcl` / `execute_kcl` — full geometry engine execution.
3. `lint_and_fix_kcl` and `format_kcl` — fix warnings and normalize formatting.
4. `snapshot` (`bottom`, `top`, `isometric` with `highlight_edges = true`) — visually inspect the rendered image to verify every groove, bevel, and mating feature cut cleanly.

## 5. Sync to Zoo Cloud & Export for Bambu Studio
- If the user is reviewing in browser Zoo Design Studio, push updated files with `project_write_file` (keep `main.kcl` as the cloud project's entrypoint).
- Export `.step` files into `exports/<part-name>/` using `zoo kcl export --output-format=step` (renaming each `output.step` to `<part>.step`) for direct import into Bambu Studio.
- Summarize the overall bounding dimensions, exposed parameters, recommended print orientation, support requirements, and wall/infill settings in a concise Print Brief.
