#!/usr/bin/env python3
"""Build the static portfolio site for this repo into docs/ (served by GitHub Pages).

Every folder in parts/ that has a portfolio.json gets a page. For each variant's
assembly file and each component file, the Zoo CLI renders an isometric PNG and
exports a .glb for the interactive 3D viewer. Renders are cached by a hash of the
part's .kcl sources, so only changed parts are re-rendered (editing portfolio.json
only rebuilds HTML).

Parts made in another tool (e.g. "tool": "SolidCraft") are not rendered: each
variant names a committed picture in "image", which is copied to docs/ as is. Such
pages have no 3D viewer, model downloads or source link.

Usage:
    python scripts/build-site.py            # render changed parts, rebuild HTML & SEO
    python scripts/build-site.py --force    # re-render everything
    python scripts/build-site.py --html-only  # rebuild HTML, SEO & sitemap from cached renders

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
from collections import Counter
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "parts"
OUT = ROOT / "docs"
ASSETS = OUT / "assets"
SITE_TITLE = "Zoo Designs"
SITE_TAGLINE = "Parametric 3D-Printable CAD Models"
KCL_TOOL = "Zoo Design Studio"
SITE_AUTHOR = "Kyle Taylor"
SITE_URL = os.environ.get("SITE_URL", "https://kyletaylored.com/zoo-designs/").rstrip("/") + "/"
SITE_INTRO = (
    "Parametric, 3D-printable parts modeled in code. "
    "Every design here prints without supports on a Bambu Lab X1C."
)
BASE_KEYWORDS = [
    "3D printing",
    "parametric CAD",
    "Bambu Lab X1C",
    "support-free 3D prints",
    "3D printable models",
]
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
# Minimal PNG helpers (8-bit RGB/RGBA, non-interlaced) so no Pillow is needed
# --------------------------------------------------------------------------- #
def png_dimensions(path: Path) -> tuple[int, int] | None:
    if not path.exists():
        return None
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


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
        if not meta.get("category") or not meta.get("tags"):
            sys.exit(f"{meta_path.relative_to(ROOT)}: published parts need a \"category\" and \"tags\".")
        meta["slug"] = meta_path.parent.name
        meta["dir"] = meta_path.parent
        if meta.get("tool", KCL_TOOL) != KCL_TOOL and not all(v.get("image") for v in meta["variants"]):
            sys.exit(f"{meta_path.relative_to(ROOT)}: every variant of a non-Zoo part needs an \"image\".")
        parts.append(meta)
    parts.sort(key=lambda p: p.get("added", ""), reverse=True)
    return parts


def source_hash(part_dir: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(part_dir.glob("*.kcl")):
        h.update(f.name.encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def stem(kcl: str) -> str:
    return Path(kcl).stem


def render_files(part: dict) -> list[str]:
    files = []
    for v in part["variants"]:
        if v.get("assembly"):
            files.append(v["assembly"])
        elif v.get("hero"):
            files.append(v["hero"])
        files.extend(c["file"] for c in v["components"])
    return list(dict.fromkeys(files))


def tool_name(part: dict) -> str:
    return part.get("tool", KCL_TOOL)


def is_kcl(part: dict) -> bool:
    return tool_name(part) == KCL_TOOL


def copy_images(part: dict) -> None:
    out_dir = ASSETS / part["slug"]
    out_dir.mkdir(parents=True, exist_ok=True)
    for v in part["variants"]:
        shutil.copyfile(part["dir"] / v["image"], out_dir / Path(v["image"]).name)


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
# HTML & SEO Metadata
# --------------------------------------------------------------------------- #
def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def dedupe(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        clean = item.strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            out.append(clean)
    return out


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


def image_name(variant: dict) -> str:
    """File name, under docs/assets/<slug>/, of the variant's picture."""
    if variant.get("image"):
        return Path(variant["image"]).name
    return f"{stem(hero_file(variant))}.png"


def hero_file(variant: dict) -> str:
    return variant.get("assembly") or variant.get("hero") or variant["components"][0]["file"]


def pieces_label(n: int, adj: str = "") -> str:
    word = "piece" if n == 1 else "pieces"
    return f"{n} {adj} {word}".replace("  ", " ").strip()


def piece_count(variant: dict) -> int:
    return sum(c["count"] for c in variant["components"])


def json_ld_tag(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{raw}</script>'


def page(
    title: str,
    body: str,
    root: str,
    *,
    site_url: str,
    canonical_path: str = "",
    description: str = "",
    keywords: list[str] | None = None,
    og_type: str = "website",
    image_rel: str = "",
    image_alt: str = "",
    published: str = "",
    tags: list[str] | None = None,
    json_ld: dict | None = None,
) -> str:
    desc_raw = description or SITE_INTRO
    desc = esc(desc_raw)
    canonical = f"{site_url}{canonical_path}"
    kw_list = dedupe((keywords or []) + BASE_KEYWORDS)
    kw_meta = f'\n<meta name="keywords" content="{esc(", ".join(kw_list))}">' if kw_list else ""

    image_tags = ""
    twitter_card = "summary"
    if image_rel:
        img_url = f"{site_url}{image_rel}"
        alt = esc(image_alt or title)
        dims = png_dimensions(OUT / image_rel)
        dim_tags = ""
        if dims:
            dim_tags = (
                f'\n<meta property="og:image:width" content="{dims[0]}">'
                f'\n<meta property="og:image:height" content="{dims[1]}">'
            )
        image_tags = (
            f'\n<meta property="og:image" content="{esc(img_url)}">'
            f'\n<meta property="og:image:type" content="image/png">'
            f'{dim_tags}'
            f'\n<meta property="og:image:alt" content="{alt}">'
            f'\n<meta name="twitter:image" content="{esc(img_url)}">'
            f'\n<meta name="twitter:image:alt" content="{alt}">'
        )
        twitter_card = "summary_large_image"

    article_tags = ""
    if og_type == "article":
        if published:
            article_tags += f'\n<meta property="article:published_time" content="{esc(published)}">'
        for t in tags or []:
            article_tags += f'\n<meta property="article:tag" content="{esc(t)}">'

    ld_block = f"\n{json_ld_tag(json_ld)}" if json_ld else ""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{desc}">{kw_meta}
<meta name="author" content="{esc(SITE_AUTHOR)}">
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
<meta name="theme-color" content="#f5f3ee" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#151513" media="(prefers-color-scheme: dark)">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(SITE_TITLE)}">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{esc(canonical)}">{image_tags}{article_tags}
<meta name="twitter:card" content="{twitter_card}">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{desc}">
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{root}assets/site.css">
<script type="module" src="{MODEL_VIEWER}"></script>{ld_block}
</head>
<body>
<header class="site-header">
  <a class="wordmark" href="{root or './'}"><span class="mark" aria-hidden="true"></span>{esc(SITE_TITLE)}</a>
  <nav><a href="{root}#designs">Designs</a><a href="{repo_url()}">Source</a></nav>
</header>
{body}
<footer class="site-footer">
  <p>Modeled in <a href="https://zoo.dev">Zoo Design Studio</a> and <a href="https://solidcraft.io">SolidCraft</a>. Built by <code>scripts/build-site.py</code>.</p>
</footer>
<script src="{root}assets/site.js" defer></script>
</body>
</html>
"""


def filter_link(key: str, value: str) -> str:
    return f"?{key}={quote(value)}"


def card_html(p: dict, img: str) -> str:
    v = p["variants"][0]
    n_var = len(p["variants"])
    n_pcs = piece_count(v)
    meta = pieces_label(n_pcs) + (f" · {n_var} variants" if n_var > 1 else "")
    tags = "".join(
        f'<li><a href="{filter_link("tag", t)}" data-tag="{esc(t)}">{esc(t)}</a></li>' for t in p["tags"]
    )
    search = " ".join(
        [p["title"], p["summary"], p["category"], *p["tags"]]
        + [x["name"] for x in p["variants"]]
        + [c["name"] for x in p["variants"] for c in x["components"]]
    ).lower()
    return f"""<article class="card" data-title="{esc(p['title'])}" data-category="{esc(p['category'])}"
  data-tags="{esc('|'.join(p['tags']))}" data-added="{esc(p.get('added', ''))}" data-pieces="{n_pcs}" data-search="{esc(search)}">
  <div class="plate"><img src="{img}" alt="{esc(p['title'])} render" loading="lazy"></div>
  <div class="card-body">
    <p class="eyebrow">{esc(p['category'])}</p>
    <h2><a class="card-link" href="{p['slug']}/">{esc(p['title'])}</a></h2>
    <p class="summary">{esc(p['summary'])}</p>
    <p class="meta">{esc(meta)}</p>
    <ul class="tags">{tags}</ul>
  </div>
</article>"""


def controls_html(parts: list[dict]) -> str:
    categories = Counter(p["category"] for p in parts)
    tags = Counter(t for p in parts for t in p["tags"])

    def chip(kind: str, value: str, label: str, n: int) -> str:
        return (
            f'<button type="button" class="chip" data-{kind}="{esc(value)}" aria-pressed="false">'
            f"{esc(label)} <span>{n}</span></button>"
        )

    cat_chips = chip("category", "", "All", len(parts)) + "".join(
        chip("category", c, c, n) for c, n in sorted(categories.items())
    )
    tag_chips = "".join(
        chip("tag", t, t, n) for t, n in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    )
    return f"""<section class="controls" aria-label="Find a design" hidden>
  <div class="controls-row">
    <input id="search" type="search" placeholder="Search designs, parts, tags" aria-label="Search designs" autocomplete="off">
    <label class="sort">Sort
      <select id="sort">
        <option value="newest">Newest</option>
        <option value="oldest">Oldest</option>
        <option value="name">Name</option>
        <option value="fewest">Fewest pieces</option>
        <option value="most">Most pieces</option>
      </select>
    </label>
  </div>
  <div class="chips categories" role="group" aria-label="Category">{cat_chips}</div>
  <div class="chips tag-filter" role="group" aria-label="Tags">{tag_chips}</div>
  <p class="results"><span id="count" role="status"></span> <button type="button" id="clear" hidden>Clear filters</button></p>
</section>"""


def index_html(parts: list[dict], site_url: str, repo: str) -> str:
    cards = []
    item_list = []
    all_tags: list[str] = []
    featured_img = ""
    featured_alt = ""

    for idx, p in enumerate(parts, start=1):
        v = p["variants"][0]
        img = f"assets/{p['slug']}/{image_name(v)}"
        if not featured_img:
            featured_img = img
            featured_alt = f"{p['title']} — 3D CAD render"
        p_tags = p["tags"]
        all_tags.extend(p_tags)
        all_tags.append(p["title"])
        cards.append(card_html(p, img))
        part_url = f"{site_url}{p['slug']}/"
        model_entry: dict = {
            "@type": "3DModel",
            "@id": f"{part_url}#model",
            "name": p["title"],
            "description": p["summary"],
            "url": part_url,
            "image": f"{site_url}{img}",
            "isAccessibleForFree": True,
        }
        if p.get("added"):
            model_entry["datePublished"] = p["added"]
        if p_tags:
            model_entry["keywords"] = ", ".join(p_tags)
        item_list.append({"@type": "ListItem", "position": idx, "url": part_url, "item": model_entry})

    body = f"""<main>
<section class="intro">
  <h1>Things I design to print.</h1>
  <p>{esc(SITE_INTRO)}</p>
</section>
{controls_html(parts)}
<section id="designs" class="grid" aria-label="Designs">
{chr(10).join(cards)}
</section>
<p class="empty" hidden>No designs match those filters.</p>
</main>"""

    home_title = f"{SITE_TITLE} · {SITE_TAGLINE}"
    website_node: dict = {
        "@type": "WebSite",
        "@id": f"{site_url}#website",
        "name": SITE_TITLE,
        "alternateName": home_title,
        "url": site_url,
        "description": SITE_INTRO,
        "inLanguage": "en-US",
        "author": {"@type": "Person", "name": SITE_AUTHOR},
    }
    if repo:
        website_node["sameAs"] = [repo]

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            website_node,
            {
                "@type": "CollectionPage",
                "@id": f"{site_url}#collection",
                "url": site_url,
                "name": home_title,
                "description": SITE_INTRO,
                "isPartOf": {"@id": f"{site_url}#website"},
                "mainEntity": {
                    "@type": "ItemList",
                    "numberOfItems": len(item_list),
                    "itemListElement": item_list,
                },
            },
        ],
    }

    return page(
        home_title,
        body,
        "",
        site_url=site_url,
        canonical_path="",
        description=SITE_INTRO,
        keywords=all_tags,
        og_type="website",
        image_rel=featured_img,
        image_alt=featured_alt,
        json_ld=ld,
    )


def variant_html(p: dict, v: dict, repo: str, active: bool) -> str:
    base = f"../assets/{p['slug']}"
    hidden = "" if active else " hidden"
    stats = ""
    pr = v.get("print")
    if pr:
        stats = f"""<dl class="stats">
  <div><dt>Plates</dt><dd>{pr['plates']}</dd></div>
  <div><dt>Print time</dt><dd>{esc(pr['time'])}</dd></div>
  <div><dt>Filament</dt><dd>{pr['filament_g']} g</dd></div>
</dl>"""
    desc = f'<p class="variant-desc">{esc(v["description"])}</p>' if v.get("description") else ""
    if not is_kcl(p):
        names = "".join(
            f'<li><span class="part-name">{esc(c["name"])}</span> <span class="qty">×{c["count"]}</span></li>'
            for c in v["components"]
        )
        return f"""<section class="variant" id="variant-{esc(v['id'])}" role="tabpanel" aria-label="{esc(v['name'])}"{hidden}>
  <div class="viewer-wrap">
    <img class="still" src="{base}/{image_name(v)}" alt="{esc(p['title'])} ({esc(v['name'])})">
  </div>
  <div class="variant-info">
    {desc}
    {stats}
    <div class="parts-head"><h3>Parts to print</h3><span>{pieces_label(piece_count(v))}</span></div>
    <ul class="parts plain">{names}</ul>
  </div>
</section>"""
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
    hero_name = next((c["name"] for c in v["components"] if c["file"] == hero_file(v)), "Part")
    assembly_label = "Assembly" if v.get("assembly") else hero_name
    assembly_btn = ""
    if v.get("assembly"):
        assembly_btn = f"""<button class="show-assembly" type="button" data-src="{base}/{hero}.glb" data-poster="{base}/{hero}.png" data-label="Assembly">Show assembly</button>"""
    return f"""<section class="variant" id="variant-{esc(v['id'])}" role="tabpanel" aria-label="{esc(v['name'])}"{hidden}>
  <div class="viewer-wrap">
    <model-viewer src="{base}/{hero}.glb" poster="{base}/{hero}.png" alt="3D model of {esc(p['title'])} ({esc(v['name'])})"
      camera-controls touch-action="pan-y" camera-orbit="35deg 62deg auto" shadow-intensity="0.8" exposure="1.0"
      interaction-prompt="none" loading="lazy" reveal="auto"></model-viewer>
    <p class="viewer-label"><span>{esc(assembly_label)}</span> · drag to orbit</p>
  </div>
  <div class="variant-info">
    {desc}
    {stats}
    <div class="parts-head"><h3>Parts to print</h3><span>{pieces_label(piece_count(v))}</span></div>
    <ul class="parts">{"".join(rows)}</ul>
    {assembly_btn}
  </div>
</section>"""


def part_html(p: dict, site_url: str, repo: str) -> str:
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
    specs += f"<div><dt>Modeled in</dt><dd>{esc(tool_name(p))}</dd></div>"
    src_url = f"{repo}/tree/main/parts/{p['slug']}" if repo and is_kcl(p) else ""
    src = f'<a href="{src_url}">View KCL source</a>' if src_url else ""
    chips = f'<li><a href="../{filter_link("category", p["category"])}">{esc(p["category"])}</a></li>' + "".join(
        f'<li><a href="../{filter_link("tag", t)}">{esc(t)}</a></li>' for t in p["tags"]
    )
    body = f"""<main class="detail">
<nav class="crumbs"><a href="../">All designs</a></nav>
<header class="detail-head">
  <h1>{esc(p['title'])}</h1>
  <p class="lede">{esc(p['summary'])}</p>
  <ul class="tags">{chips}</ul>
</header>
{tabs}
{variants}
<section class="about">
  <div class="prose">{desc}<p class="source-link">{src}</p></div>
  <dl class="specs">{specs}</dl>
</section>
</main>"""

    seo = p.get("seo", {})
    page_title = seo.get("title") or f"{p['title']} · {SITE_TITLE}"
    page_desc = seo.get("description") or p["summary"]
    p_tags = p.get("tags", [])
    part_keywords = (
        ([tool_name(p), "KCL", "KittyCAD Language"] if is_kcl(p) else [tool_name(p)])
        + seo.get("keywords", [])
        + [p["title"]]
        + p_tags
        + [v["name"] for v in p["variants"]]
        + list(p.get("specs", {}).values())
    )

    v0 = p["variants"][0]
    hero_img_rel = f"assets/{p['slug']}/{image_name(v0)}"
    part_url = f"{site_url}{p['slug']}/"

    encodings = []
    seen_glb = set()
    for v in p["variants"] if is_kcl(p) else []:
        hs = stem(hero_file(v))
        glb_url = f"{site_url}assets/{p['slug']}/{hs}.glb"
        if glb_url not in seen_glb:
            seen_glb.add(glb_url)
            encodings.append(
                {
                    "@type": "MediaObject",
                    "name": f"{p['title']} ({v['name']})",
                    "contentUrl": glb_url,
                    "encodingFormat": "model/gltf-binary",
                }
            )

    props = [
        {"@type": "PropertyValue", "name": k, "value": val}
        for k, val in p.get("specs", {}).items()
    ]
    if v0.get("print"):
        pr = v0["print"]
        props.append({"@type": "PropertyValue", "name": "Print time", "value": pr["time"]})
        props.append({"@type": "PropertyValue", "name": "Filament", "value": f"{pr['filament_g']} g"})

    model_ld: dict = {
        "@type": "3DModel",
        "@id": f"{part_url}#model",
        "name": p["title"],
        "description": " ".join([p["summary"]] + p.get("description", [])),
        "url": part_url,
        "image": f"{site_url}{hero_img_rel}",
        "author": {"@type": "Person", "name": SITE_AUTHOR},
        "isAccessibleForFree": True,
        "inLanguage": "en-US",
        "encoding": encodings,
    }
    if p.get("added"):
        model_ld["datePublished"] = p["added"]
    if p_tags:
        model_ld["keywords"] = ", ".join(p_tags)
    if props:
        model_ld["additionalProperty"] = props
    if src_url:
        model_ld["isBasedOn"] = {
            "@type": "SoftwareSourceCode",
            "name": f"{p['title']} KCL parametric CAD source",
            "codeRepository": src_url,
            "programmingLanguage": "KCL (KittyCAD Language)",
        }

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BreadcrumbList",
                "@id": f"{part_url}#breadcrumb",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": SITE_TITLE, "item": site_url},
                    {"@type": "ListItem", "position": 2, "name": p["title"], "item": part_url},
                ],
            },
            model_ld,
        ],
    }

    return page(
        page_title,
        body,
        "../",
        site_url=site_url,
        canonical_path=f"{p['slug']}/",
        description=page_desc,
        keywords=part_keywords,
        og_type="article",
        image_rel=hero_img_rel,
        image_alt=f"{p['title']} — 3D CAD render",
        published=p.get("added", ""),
        tags=p_tags,
        json_ld=ld,
    )


def sitemap_xml(parts: list[dict], site_url: str) -> str:
    dates = [p["added"] for p in parts if p.get("added")]
    latest = max(dates) if dates else ""
    urls = [
        f"  <url>\n    <loc>{esc(site_url)}</loc>"
        + (f"\n    <lastmod>{esc(latest)}</lastmod>" if latest else "")
        + "\n  </url>"
    ]
    for p in parts:
        loc = f"{site_url}{p['slug']}/"
        lastmod = f"\n    <lastmod>{esc(p['added'])}</lastmod>" if p.get("added") else ""
        urls.append(f"  <url>\n    <loc>{esc(loc)}</loc>{lastmod}\n  </url>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )


def robots_txt(site_url: str) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {site_url}sitemap.xml\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="re-render every part")
    ap.add_argument("--html-only", action="store_true", help="skip rendering; rebuild HTML, SEO & sitemap only")
    ap.add_argument("--site-url", default=SITE_URL, help="canonical public base URL for SEO & sitemap")
    args = ap.parse_args()

    site_url = args.site_url.rstrip("/") + "/"
    parts = load_parts()
    for p in parts:
        if not is_kcl(p):
            copy_images(p)
    if not args.html_only:
        env = zoo_env()
        print("Rendering:")
        for p in filter(is_kcl, parts):
            render_part(p, env, args.force)

    repo = repo_url()
    OUT.mkdir(exist_ok=True)
    (OUT / ".nojekyll").write_text("")
    (OUT / "index.html").write_text(index_html(parts, site_url, repo), encoding="utf-8")
    (OUT / "sitemap.xml").write_text(sitemap_xml(parts, site_url), encoding="utf-8")
    (OUT / "robots.txt").write_text(robots_txt(site_url), encoding="utf-8")
    for p in parts:
        d = OUT / p["slug"]
        d.mkdir(exist_ok=True)
        (d / "index.html").write_text(part_html(p, site_url, repo), encoding="utf-8")
    print(f"Wrote {len(parts)} design pages, sitemap.xml, and robots.txt to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
