# Model Shop

A general-purpose parametric 3D CAD repository for designing custom **3D-printable parts** in **[Zoo Design Studio](https://zoo.dev)** using **KCL (KittyCAD Language)**, paired with the **Zoo MCP Server** and a dedicated Antigravity 3D-printing CAD subagent (`cad-3dprint-modeler`). Some designs are built in **[SolidCraft](https://solidcraft.io)** instead (for example `parts/puzzle-box/`).

## Project Structure

```text
model-shop/
├── project.toml                        # Zoo Design Studio settings (mm base unit)
├── AGENTS.md                           # Always-on Antigravity workspace rules
├── lib/
│   └── common.kcl                      # Shared 3D-printing tolerances & metric hardware constants
├── parts/
│   └── example-mounting-plate/
│       └── main.kcl                    # Starter parametric 3D-printable part
├── exports/                            # Local .stl / .3mf / .step exports (gitignored)
└── .agents/
    ├── agents/
    │   └── cad-3dprint-modeler.md      # Specialized 3D-printing CAD subagent
    ├── skills/
    │   └── zoo-kcl-3dprint/SKILL.md    # KCL + DfAM workflow skill
    └── plugins/
        └── zoo-mcp/                    # Workspace MCP plugin for `uvx zoo-mcp`
            ├── plugin.json
            └── mcp_config.json
```

## Quick Start

### 1. Open in Zoo Design Studio
1. Install and launch **[Zoo Design Studio](https://zoo.dev/design-studio)**.
2. Open this folder (`model-shop`) as a local project.
3. Open `parts/example-mounting-plate/main.kcl` to inspect the live 3D geometry.
4. When ready to print, export `.step` or `.3mf` from Zoo Design Studio into `exports/`.

### 2. Set Up the Zoo MCP Server

The workspace already includes the `zoo-mcp` plugin configuration at `.agents/plugins/zoo-mcp/mcp_config.json`, which launches `uvx zoo-mcp`.

1. **Get a Zoo API Token**:
   - Visit [zoo.dev/account/developer](https://zoo.dev/account/developer), sign in, and generate an API token.
2. **Set `ZOO_API_TOKEN` in your Windows User Environment** (keeps your token out of git):
   ```powershell
   [Environment]::SetEnvironmentVariable("ZOO_API_TOKEN", "YOUR_ZOO_API_TOKEN_HERE", "User")
   ```
   Restart Antigravity after setting the environment variable so the MCP server inherits it.

> **Alternative (Global MCP Config):** If you prefer to configure `zoo-mcp` globally across all workspaces instead of via the environment variable, add this to `%USERPROFILE%\.gemini\config\mcp_config.json`:
> ```json
> {
>   "mcpServers": {
>     "zoo-mcp": {
>       "command": "uvx",
>       "args": ["zoo-mcp"],
>       "env": {
>         "ZOO_API_TOKEN": "YOUR_ZOO_API_TOKEN_HERE"
>       }
>     }
>   }
> }
> ```

3. **Verify**:
   - Confirm `uvx` is installed (`uvx --version`).
   - In Antigravity, open **Additional Options (...) > MCP Servers** and confirm `zoo-mcp` is connected with its KCL tools (`execute_kcl`, `mock_execute_kcl`, `format_kcl`, `lint_and_fix_kcl`, `get_kcl_doc`, `search_kcl_samples`, etc.).

### 3. Using the 3D-Printing CAD Subagent

The custom subagent `cad-3dprint-modeler` (defined in `.agents/agents/cad-3dprint-modeler.md`) is pre-configured with:
- **Design for Additive Manufacturing (DfAM)** defaults (0.4 mm nozzle, 0.2 mm layer height, 45° overhang rule, bottom chamfers, FDM clearances, M2–M5 clearance holes & heat-set insert bores).
- **Zoo MCP validation** (automatically checks docs, runs `mock_execute_kcl` / `execute_kcl`, lints, and formats).
- **Print Brief** output with dimensions, parameters, and slicer recommendations.

Just describe the part you want in chat, e.g.:
- *"Design a 3D-printable under-desk cable clip for 8 mm cables with two M3 screw holes."*
- *"Create a parametric Gridfinity-style tray for 4 AA batteries in `parts/battery-tray/main.kcl`."*

## Portfolio Site

The designs are published as a static portfolio at **https://kyletaylored.com/model-shop/**, served by GitHub Pages from `docs/` on `main`.

- Each part folder that should appear on the site has a `portfolio.json` (title, summary, specs, variants, components to print with their counts, and optional `seo` overrides). Set `"publish": false` to hide a part.
- **Automated GitHub Action (`.github/workflows/build-site.yml`)**: Pushing changes under `parts/`, `lib/`, or `scripts/build-site.py` to `main` automatically rebuilds `docs/` (including Open Graph / Twitter Cards, `Schema.org` `3DModel` JSON-LD, `sitemap.xml`, and `robots.txt`) and commits any updated site files back to `main`. Add `ZOO_API_TOKEN` under **Settings → Secrets and variables → Actions** so CI can also render new `.png` / `.glb` assets with the `zoo` CLI.
- **Local rebuild**:

  ```powershell
  python scripts/build-site.py
  ```

  This renders an isometric PNG and an interactive `.glb` for each assembly and component with the `zoo` CLI (needs `ZOO_API_TOKEN`), caches renders by source hash so only changed parts re-render, and regenerates the HTML, SEO metadata, and `sitemap.xml`. Use `--force` to re-render everything or `--html-only` to skip rendering.
- Styles and page behavior live in `docs/assets/site.css` and `docs/assets/site.js`.
