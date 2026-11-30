#!/usr/bin/env python3
"""Build the static portfolio site for this repo into docs/ (served by GitHub Pages).

Every folder in parts/ that has a portfolio.json gets a page. For each variant's
assembly file and each component file, the Zoo CLI renders an isometric PNG and
exports a .glb for the interactive 3D viewer. Renders are cached by a hash of the
part's .kcl sources + portfolio.json, so only changed parts are re-rendered.

Usage:
    python scripts/build-site.py            # render changed parts, rebuild HTML
    python scripts/build-site.py --force    # re-render everything
    python scripts/build-site.py --html-only  # rebuild HTML from cached renders

Needs the `zoo` CLI and a ZOO_API_TOKEN (read from the environment, or on
Windows from the user-level environment variable). The token is never written
to any file.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "parts"
OUT = ROOT / "docs"
ASSETS = OUT / "assets"
SITE_TITLE = "Zoo Designs"
SITE_INTRO = (
    "Parametric, 3D-printable parts modeled in code with KCL in Zoo Design Studio. "
    "Every design here prints without supports on a Bambu Lab X1C."
)
MODEL_VIEWER = "https://ajax.googleapis.com/ajax/libs/model-viewer/4.0.0/model-viewer.min.js"


# --------------------------------------------------------------------------- #
# Zoo CLI
# --------------------------------------------------------------------------- #
def zoo_env() -> dict:
    env = dict(os.environ)
    if not env.get("ZOO_API_TOKEN") and sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                env["ZOO_API_TOKEN"] = winreg.QueryValueEx(key, "ZOO_API_TOKEN")[0]
        except OSError:
            pass
    if not env.get("ZOO_API_TOKEN"):
        sys.exit("ZOO_API_TOKEN is not set. Run `zoo auth login` or set the variable.")
    return env


def run_zoo(args: list[str], cwd: Path, env: dict) -> None:
    result = subprocess.run(["zoo", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-6:])
        raise RuntimeError(f"zoo {' '.join(args)} failed in {cwd.name}:\n{tail}")


def render(part_dir: Path, kcl: str, png: Path, glb: Path, env: dict) -> None:
    png.parent.mkdir(parents=True, exist_ok=True)
    run_zoo(["kcl", "snapshot", kcl, str(png), "--angle", "iso"], part_dir, env)
    autocrop_png(png)
    with tempfile.TemporaryDirectory() as tmp:
        run_zoo(["kcl", "export", "--output-format=glb", "--deterministic", kcl, tmp], part_dir, env)
        produced = next(Path(tmp).glob("*.glb"))
        shutil.move(str(produced), glb)


# --------------------------------------------------------------------------- #
# Minimal PNG autocrop (8-bit RGB/RGBA, non-interlaced) so no Pillow is needed
# --------------------------------------------------------------------------- #
def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def autocrop_png(path: Path, pad_ratio: float = 0.06, threshold: int = 18) -> None:
    data = path.read_bytes()
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat += chunk
        pos += 12 + length
    width, height, depth, color, _, _, interlace = ihdr
    if depth != 8 or color not in (2, 6) or interlace:
        return  # unsupported layout: leave the render uncropped
    bpp = 4 if color == 6 else 3
    stride = width * bpp
    raw = zlib.decompress(idat)
    rows, prev = [], bytearray(stride)
    for y in range(height):
        ftype = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        for i in range(stride):
            left = line[i - bpp] if i >= bpp else 0
            up = prev[i]
            ul = prev[i - bpp] if i >= bpp else 0
            if ftype == 1:
                line[i] = (line[i] + left) & 0xFF
            elif ftype == 2:
                line[i] = (line[i] + up) & 0xFF
            elif ftype == 3:
                line[i] = (line[i] + ((left + up) >> 1)) & 0xFF
            elif ftype == 4:
                line[i] = (line[i] + _paeth(left, up, ul)) & 0xFF
        rows.append(line)
        prev = line

    bg = rows[0][:bpp]

    def is_bg(row: bytearray, x: int) -> bool:
        px = row[x * bpp : x * bpp + bpp]
        if bpp == 4 and px[3] < 10:
            return True
        return all(abs(px[c] - bg[c]) <= threshold for c in range(3))

    xs, ys = [], []
    for y in range(0, height, 2):
        row = rows[y]
        for x in range(0, width, 2):
            if not is_bg(row, x):
                xs.append(x)
                ys.append(y)
    if not xs:
        return
    pad = int(max(max(xs) - min(xs), max(ys) - min(ys)) * pad_ratio) + 4
    x0, x1 = max(min(xs) - pad, 0), min(max(xs) + pad, width - 1)
    y0, y1 = max(min(ys) - pad, 0), min(max(ys) + pad, height - 1)
    w, h = x1 - x0 + 1, y1 - y0 + 1
    out_raw = b"".join(b"\x00" + bytes(rows[y][x0 * bpp : (x1 + 1) * bpp]) for y in range(y0, y1 + 1))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(out_raw, 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


# --------------------------------------------------------------------------- #
# Part discovery & rendering
# --------------------------------------------------------------------------- #
def load_parts() -> list[dict]:
    parts = []
    for meta_path in sorted(PARTS.glob("*/portfolio.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("publish", True) is False:
            continue
        meta["slug"] = meta_path.parent.name
        meta["dir"] = meta_path.parent
        parts.append(meta)
    parts.sort(key=lambda p: p.get("added", ""), reverse=True)
    return parts


def source_hash(part_dir: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(list(part_dir.glob("*.kcl")) + [part_dir / "portfolio.json"]):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def stem(kcl: str) -> str:
    return Path(kcl).stem


def render_files(part: dict) -> list[str]:
    files = []
    for v in part["variants"]:
        if v.get("assembly"):
            files.append(v["assembly"])
        files.extend(c["file"] for c in v["components"])
    return list(dict.fromkeys(files))


def render_part(part: dict, env: dict, force: bool) -> None:
    out_dir = ASSETS / part["slug"]
    stamp = out_dir / ".source-hash"
    digest = source_hash(part["dir"])
    files = render_files(part)
    cached = all((out_dir / f"{stem(f)}.png").exists() and (out_dir / f"{stem(f)}.glb").exists() for f in files)
    if not force and cached and stamp.exists() and stamp.read_text().strip() == digest:
        print(f"  {part['slug']}: up to date")
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        print(f"  {part['slug']}: rendering {f}")
        render(part["dir"], f, out_dir / f"{stem(f)}.png", out_dir / f"{stem(f)}.glb", env)
    stamp.write_text(digest + "\n")


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def repo_url() -> str:
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()
    except OSError:
        return ""
    if url.startswith("git@github.com:"):
        url = "https://github.com/" + url.split(":", 1)[1]
    return url.removesuffix(".git")


def hero_file(variant: dict) -> str:
    return variant.get("assembly") or variant.get("hero") or variant["components"][0]["file"]


def piece_count(variant: dict) -> int:
    return sum(c["count"] for c in variant["components"])


def page(title: str, body: str, root: str, description: str = "") -> str:
    desc = esc(description or SITE_INTRO)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{root}assets/site.css">
<script type="module" src="{MODEL_VIEWER}"></script>
</head>
<body>
<header class="site-header">
  <a class="wordmark" href="{root}"><span class="mark" aria-hidden="true"></span>{esc(SITE_TITLE)}</a>
  <nav><a href="{root}#designs">Designs</a><a href="{repo_url()}">Source</a></nav>
</header>
{body}
<footer class="site-footer">
  <p>Modeled in <a href="https://zoo.dev">Zoo Design Studio</a> with KCL. Rendered by <code>scripts/build-site.py</code>.</p>
</footer>
<script src="{root}assets/site.js" defer></script>
</body>
</html>
"""


def index_html(parts: list[dict]) -> str:
    cards = []
    for p in parts:
        v = p["variants"][0]
        img = f"assets/{p['slug']}/{stem(hero_file(v))}.png"
        n_var = len(p["variants"])
        meta = f"{piece_count(v)} printed pieces" + (f" · {n_var} variants" if n_var > 1 else "")
        tags = "".join(f"<li>{esc(t)}</li>" for t in p.get("tags", []))
        cards.append(
            f"""<a class="card" href="{p['slug']}/">
  <div class="plate"><img src="{img}" alt="{esc(p['title'])} render" loading="lazy"></div>
  <div class="card-body">
    <p class="eyebrow">{esc(meta)}</p>
    <h2>{esc(p['title'])}</h2>
    <p>{esc(p['summary'])}</p>
    <ul class="tags">{tags}</ul>
  </div>
</a>"""
        )
    body = f"""<main>
<section class="intro">
  <h1>Things I design to print.</h1>
  <p>{esc(SITE_INTRO)}</p>
</section>
<section id="designs" class="grid" aria-label="Designs">
{chr(10).join(cards)}
</section>
</main>"""
    return page(SITE_TITLE, body, "")


def variant_html(p: dict, v: dict, repo: str, active: bool) -> str:
    base = f"../assets/{p['slug']}"
    hero = stem(hero_file(v))
    rows = []
    for c in v["components"]:
        s = stem(c["file"])
        src = f"{repo}/blob/main/parts/{p['slug']}/{c['file']}" if repo else ""
        rows.append(
            f"""<li>
  <button class="part" type="button" data-src="{base}/{s}.glb" data-poster="{base}/{s}.png" data-label="{esc(c['name'])}">
    <span class="thumb"><img src="{base}/{s}.png" alt="" loading="lazy"></span>
    <span class="part-name">{esc(c['name'])}</span>
    <span class="qty">×{c['count']}</span>
  </button>
  <a class="src" href="{src}" title="KCL source">{esc(c['file'])}</a>
</li>"""
        )
    stats = ""
    pr = v.get("print")
    if pr:
        stats = f"""<dl class="stats">
  <div><dt>Plates</dt><dd>{pr['plates']}</dd></div>
  <div><dt>Print time</dt><dd>{esc(pr['time'])}</dd></div>
  <div><dt>Filament</dt><dd>{pr['filament_g']} g</dd></div>
</dl>"""
    hero_name = next((c["name"] for c in v["components"] if c["file"] == hero_file(v)), "Part")
    assembly_label = "Assembly" if v.get("assembly") else hero_name
    assembly_btn = ""
    if v.get("assembly"):
        assembly_btn = f"""<button class="show-assembly" type="button" data-src="{base}/{hero}.glb" data-poster="{base}/{hero}.png" data-label="Assembly">Show assembly</button>"""
    hidden = "" if active else " hidden"
    return f"""<section class="variant" id="variant-{esc(v['id'])}" role="tabpanel" aria-label="{esc(v['name'])}"{hidden}>
  <div class="viewer-wrap">
    <model-viewer src="{base}/{hero}.glb" poster="{base}/{hero}.png" alt="3D model of {esc(p['title'])}"
      camera-controls touch-action="pan-y" camera-orbit="35deg 62deg auto" shadow-intensity="0.8" exposure="1.0"
      interaction-prompt="none" loading="lazy" reveal="auto"></model-viewer>
    <p class="viewer-label"><span>{esc(assembly_label)}</span> · drag to orbit</p>
  </div>
  <div class="variant-info">
    {f'<p class="variant-desc">{esc(v["description"])}</p>' if v.get("description") else ""}
    {stats}
    <div class="parts-head"><h3>Parts to print</h3><span>{piece_count(v)} pieces</span></div>
    <ul class="parts">{"".join(rows)}</ul>
    {assembly_btn}
  </div>
</section>"""


def part_html(p: dict, repo: str) -> str:
    tabs = ""
    if len(p["variants"]) > 1:
        btns = "".join(
            f'<button role="tab" type="button" aria-selected="{"true" if i == 0 else "false"}" '
            f'data-target="variant-{esc(v["id"])}">{esc(v["name"])}</button>'
            for i, v in enumerate(p["variants"])
        )
        tabs = f'<div class="tabs" role="tablist" aria-label="Variants">{btns}</div>'
    variants = "\n".join(variant_html(p, v, repo, i == 0) for i, v in enumerate(p["variants"]))
    desc = "".join(f"<p>{esc(d)}</p>" for d in p.get("description", []))
    specs = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(val)}</dd></div>" for k, val in p.get("specs", {}).items())
    src = f'<a href="{repo}/tree/main/parts/{p["slug"]}">View KCL source</a>' if repo else ""
    body = f"""<main class="detail">
<nav class="crumbs"><a href="../">All designs</a></nav>
<header class="detail-head">
  <h1>{esc(p['title'])}</h1>
  <p class="lede">{esc(p['summary'])}</p>
</header>
{tabs}
{variants}
<section class="about">
  <div class="prose">{desc}<p class="source-link">{src}</p></div>
  <dl class="specs">{specs}</dl>
</section>
</main>"""
    return page(f"{p['title']} · {SITE_TITLE}", body, "../", p["summary"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="re-render every part")
    ap.add_argument("--html-only", action="store_true", help="skip rendering; rebuild HTML only")
    args = ap.parse_args()

    parts = load_parts()
    if not args.html_only:
        env = zoo_env()
        print("Rendering:")
        for p in parts:
            render_part(p, env, args.force)

    repo = repo_url()
    OUT.mkdir(exist_ok=True)
    (OUT / ".nojekyll").write_text("")
    (OUT / "index.html").write_text(index_html(parts), encoding="utf-8")
    for p in parts:
        d = OUT / p["slug"]
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(part_html(p, repo), encoding="utf-8")
    print(f"Wrote {len(parts)} design pages to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
