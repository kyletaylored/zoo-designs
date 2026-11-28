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
- **Fit type**: Press fit (`0.10 mm`), snug (`0.20 mm`), or loose (`0.35 mm`) clearance per side.

If only minor details are missing, pick sensible FDM defaults (0.4 mm nozzle, 0.2 mm layer height, mm units) and expose them as top-level parameters.

## 2. Place Files in the Standard Layout
- Create each standalone part or assembly in `parts/<kebab-case-name>/main.kcl`.
- Put multi-part subcomponents in `parts/<kebab-case-name>/<component>.kcl`.
- Reuse shared constants from `lib/common.kcl` when helpful.
- Never commit binary exports (`.stl`, `.3mf`, `.step`) — those belong in `exports/` (gitignored).

## 3. Author Parametric KCL
- Start with `@settings(defaultLengthUnit = mm, kclVersion = 2.0)`.
- Define all dimensions at the top of the file.
- Keep the primary flat base on the `XY` plane (`Z = 0`) and extrude in `+Z`.
- Prefer 45° bottom chamfers over fillets on bed-contact edges.
- Use `zoo-mcp` (`list_kcl_docs`, `get_kcl_doc`, `search_kcl_samples`) whenever verifying KCL syntax.

## 4. Validate with Zoo MCP
Run the verification loop via `zoo-mcp`:
1. `mock_execute_kcl` — fast syntax and logic check.
2. `execute_kcl` — full geometry engine execution.
3. `lint_and_fix_kcl` — catch KCL warnings and anti-patterns.
4. `format_kcl` — normalize code formatting.

## 5. Hand Off to Zoo Design Studio & Slicer
Summarize the overall bounding dimensions, exposed parameters, recommended print orientation, support requirements, and wall/infill settings so the user can open the file in Zoo Design Studio and export `.step` or `.3mf` to `exports/` for slicing.
