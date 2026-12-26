#!/usr/bin/env python3
"""Twist-maze puzzle gift box, built in SolidCraft.

A cup (Core) with a maze cut around its outside, and a sleeve (Sleeve) with one
hidden pin inside its mouth. Twist and slide the sleeve until the pin finds the
way out.

    python parts/puzzle-box/build.py           # build, check, export
    python parts/puzzle-box/build.py --seed 7  # a particular maze

Writes puzzle-box.sc and SOLUTION.txt here, and STEP/3MF/STL/PNG into
exports/puzzle-box/. Needs the SolidCraft app (solidcraft-cli).
"""
import argparse
import json
import math
import os
import random
import subprocess
import sys
from pathlib import Path

# --- Parameters (mm) ---------------------------------------------------------
PARAMS = {
    "bore_d": 56,        # inside diameter: a gift card (54 wide) or rolled bills fit
    "cavity_depth": 90,  # inside depth: a gift card is 85.6 long
    "cavity_floor": 5,
    "core_wall": 4,      # includes the maze depth
    "groove_d": 2,       # maze depth
    "groove_w": 5,       # maze channel width
    "clearance": 0.3,    # radial gap between core and sleeve
    "sleeve_wall": 3,
    "flange_h": 8,       # grip at the bottom of the core
    "pin_z": 6,          # pin centre above the sleeve mouth
    "row_pitch": 10.5,   # vertical distance between maze rows
    "flute_depth": 1.2,  # spiral grooves round the outside
}
FLUTES, FLUTE_R, FLUTE_TWIST = 9, 3.0, 90  # count, groove radius (mm), turn over the height (deg)
TOP_CHAMFER = 1.0
ROOF_DROP = 1.5          # roofs start this far down, so the pin has as little play as with flat ones
COLS, ROWS = 12, 8       # maze cells around and up: more is more annoying
PIN_BASE_R, PIN_TIP_R, PIN_LEN, PIN_EMBED = 2.3, 0.6, 2.4, 0.5
CHAMFER = 0.6

ROOT = Path(__file__).resolve().parent.parent.parent
HERE = Path(__file__).resolve().parent
OUT = ROOT / "exports" / "puzzle-box"
CLI = os.environ.get("SOLIDCRAFT_CLI") or os.path.expandvars(
    r"%LOCALAPPDATA%\Programs\SolidCraft\solidcraft-cli.exe")

P = PARAMS
CORE_R = P["bore_d"] / 2 + P["core_wall"]
SLEEVE_IR = CORE_R + P["clearance"]
SLEEVE_OR = SLEEVE_IR + P["sleeve_wall"]
CORE_TOP = P["cavity_floor"] + P["cavity_depth"]
CEILING = CORE_TOP + 1
STEP_DEG = 360 / COLS
HALF_W_DEG = math.degrees(P["groove_w"] / 2 / CORE_R)


def row_z(row):
    return P["flange_h"] + P["pin_z"] + row * P["row_pitch"]


# --- Maze --------------------------------------------------------------------
def neighbours(cell):
    c, r = cell
    yield ((c + 1) % COLS, r)
    yield ((c - 1) % COLS, r)
    if r + 1 < ROWS:
        yield (c, r + 1)
    if r:
        yield (c, r - 1)


def carve(seed):
    """Depth-first 'perfect' maze: exactly one route between any two cells."""
    rng = random.Random(seed)
    start = (0, 0)
    seen, stack, edges, parent = {start}, [start], set(), {start: None}
    while stack:
        here = stack[-1]
        options = [n for n in neighbours(here) if n not in seen]
        if not options:
            stack.pop()
            continue
        nxt = rng.choice(options)
        seen.add(nxt)
        parent[nxt] = here
        edges.add(frozenset((here, nxt)))
        stack.append(nxt)

    def route(cell):
        path = []
        while cell:
            path.append(cell)
            cell = parent[cell]
        return path[::-1]

    best = max((route((c, ROWS - 1)) for c in range(COLS)), key=len)
    return edges, best


def pick_seed():
    def score(seed):
        edges, path = carve(seed)
        downhill = sum(b[1] < a[1] for a, b in zip(path, path[1:]))
        forks = sum(sum(frozenset((a, n)) in edges for n in neighbours(a)) > 2 for a in path)
        return len(path) + 2 * downhill + 3 * forks

    return max(range(2000), key=score)


def runs(edges):
    """Merge passages into long cuts: (col_from, col_to, row_from, row_to)."""
    out = []
    for r in range(ROWS):
        open_ = [frozenset(((c, r), ((c + 1) % COLS, r))) in edges for c in range(COLS)]
        first_wall = open_.index(False)  # a perfect maze never closes a full ring
        c = 0
        while c < COLS:
            a = (first_wall + 1 + c) % COLS
            n = 0
            while c + n < COLS and open_[(a + n) % COLS]:
                n += 1
            if n:
                out.append((a, a + n, r, r))
            c += n + 1
    for c in range(COLS):
        r = 0
        while r < ROWS - 1:
            n = 0
            while r + n < ROWS - 1 and frozenset(((c, r + n), (c, r + n + 1))) in edges:
                n += 1
            if n:
                out.append((c, c, r, r + n))
            r += n + 1
    return out


# --- SolidCraft commands -----------------------------------------------------
def C(command, **params):
    return {"command": command, "params": params}


def flutes(body):
    """Twisted grooves over the whole height, so base and sleeve line up when closed."""
    height = CEILING + P["sleeve_wall"] + 2
    centre = SLEEVE_OR + FLUTE_R - P["flute_depth"]
    cmds = [C("sketch.create", plane="XY", offset="-1 mm", name=f"Flute{body}Sk")]
    for i in range(FLUTES):
        a = 2 * math.pi * i / FLUTES
        x, y = centre * math.cos(a), centre * math.sin(a)
        cmds.append(C("sketch.circle.center", center=[x, y], radius=FLUTE_R))
    cmds += [
        C("sketch.finish"),
        C("sketch.create", plane="XZ", name=f"Axis{body}Sk"),
        C("sketch.line", points=[[0, 1], [0, 1 - height]]),  # XZ sketch y is -Z
        C("sketch.finish"),
        C("solid.sweep", sketch=f"Flute{body}Sk", path_sketch=f"Axis{body}Sk", path=["l1"],
          twist=FLUTE_TWIST, operation="cut", targets=[body], name=f"Flutes{body}"),
    ]
    return cmds


def blank_commands():
    """The core before the maze is cut into it."""
    cmds = [C("parameters.add", name=k, expression=f"{v} mm") for k, v in P.items()]
    for name, expr in [
        ("core_r", "bore_d / 2 + core_wall"),
        ("sleeve_ir", "core_r + clearance"),
        ("sleeve_or", "sleeve_ir + sleeve_wall"),
        ("core_top", "cavity_floor + cavity_depth"),
    ]:
        cmds.append(C("parameters.add", name=name, expression=expr))
    return cmds + [
        C("solid.cylinder", radius="core_r", height="core_top", body_name="Core", name="CoreBody"),
        C("solid.cylinder", radius="sleeve_or", height="flange_h", operation="join",
          targets=["Core"], name="Flange"),
        C("solid.cylinder", diameter="bore_d", height="cavity_depth + 1 mm", base=[0, 0, "cavity_floor"],
          operation="cut", targets=["Core"], name="Cavity"),
        C("solid.chamfer", edges=[[SLEEVE_OR, 0, 0]], distance=CHAMFER, name="FootChamfer"),
    ] + flutes("Core")


def build_commands(edges, path):
    exit_col = path[-1][0]
    cmds = blank_commands()

    def groove(name, angle, sweep, z0, z1):
        t = math.radians(angle)
        cmds.extend([
            C("sketch.create", name=name + "Sk",
              plane={"origin": [0, 0, 0], "x_dir": [math.cos(t), math.sin(t), 0], "y_dir": [0, 0, 1]}),
            C("sketch.line", closed=True, points=[
                ["core_r - groove_d", z0], ["core_r + 1 mm", z0],
                # the roof rises 45 degrees outwards, so it prints without support
                ["core_r + 1 mm", f"{z1} + groove_d + 1 mm"], ["core_r - groove_d", z1]]),
            C("sketch.finish"),
            C("solid.revolve", sketch=name + "Sk", axis="Z", angle=sweep, direction="symmetric",
              operation="cut", targets=["Core"], name=name),
        ])

    def z_low(row):
        return f"flange_h + pin_z + {row} * row_pitch - groove_w / 2"

    def z_high(row):
        return f"flange_h + pin_z + {row} * row_pitch + groove_w / 2 - {ROOF_DROP} mm"

    for i, (c0, c1, r0, r1) in enumerate(runs(edges)):
        groove(f"Run{i}", (c0 + c1) / 2 * STEP_DEG, (c1 - c0) * STEP_DEG + 2 * HALF_W_DEG,
               z_low(r0), z_high(r1))
    groove("Exit", exit_col * STEP_DEG, 2 * HALF_W_DEG, z_low(ROWS - 1), "core_top + 1 mm")

    return cmds + [
        C("solid.cylinder", radius="sleeve_or", height=CEILING + P["sleeve_wall"] - P["flange_h"],
          base=[0, 0, "flange_h"], body_name="Sleeve", name="SleeveBody"),
        C("solid.cylinder", radius="sleeve_ir", height=CEILING - P["flange_h"] + 1,
          base=[0, 0, "flange_h - 1 mm"], operation="cut", targets=["Sleeve"], name="SleeveBore"),
        C("solid.cone", radius=PIN_BASE_R, top_radius=PIN_TIP_R, height=PIN_LEN,
          base=[SLEEVE_IR + PIN_EMBED, 0, "flange_h + pin_z"], axis=[-1, 0, 0],
          operation="join", targets=["Sleeve"], name="Pin"),
        C("solid.chamfer", edges=[[SLEEVE_OR, 0, CEILING + P["sleeve_wall"]]], distance=TOP_CHAMFER,
          body="Sleeve", name="TopChamfer"),
        *flutes("Sleeve"),
        C("browser.visibility", folder="sketches", visible=False),
        C("body.print_face", body="Core", point=[CORE_R - 1, 0, 0]),
        C("body.print_face", body="Sleeve", point=[0, 0, CEILING + P["sleeve_wall"]]),
    ]


def cli(*args):
    p = subprocess.run([CLI, *args], capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        sys.exit(f"solidcraft-cli {args[0]} failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    return p.stdout


def run_script(name, commands, *args):
    script = OUT / f"{name}.json"
    script.write_text(json.dumps({"commands": commands}), encoding="utf-8")
    cli("run", str(script), *args, "--quiet")
    script.unlink()


def volume_of(design, body):
    return next(b for b in json.loads(cli("eval", str(design)))["bodies"] if b["name"] == body)


# --- Checks ------------------------------------------------------------------
def groove_volume(edges, exit_col):
    """Expected maze volume, worked out on the unrolled cylinder."""
    rects = []
    for c0, c1, r0, r1 in runs(edges):
        rects.append((c0 * STEP_DEG - HALF_W_DEG, c1 * STEP_DEG + HALF_W_DEG,
                      row_z(r0) - P["groove_w"] / 2, row_z(r1) + P["groove_w"] / 2 - ROOF_DROP))
    rects.append((exit_col * STEP_DEG - HALF_W_DEG, exit_col * STEP_DEG + HALF_W_DEG,
                  row_z(ROWS - 1) - P["groove_w"] / 2, CORE_TOP))
    split = []
    for a0, a1, z0, z1 in rects:
        a0, a1 = a0 % 360, a0 % 360 + (a1 - a0)
        split.append((a0, min(a1, 360), z0, z1))
        if a1 > 360:
            split.append((0, a1 - 360, z0, z1))
    xs = sorted({v for r in split for v in r[:2]})

    def area(rise):
        """Unrolled maze area at `rise` mm above the maze floor (roofs slope 45 deg)."""
        tall = [(a0, a1, z0, min(z1 + rise, CORE_TOP)) for a0, a1, z0, z1 in split]
        zs = sorted({v for r in tall for v in r[2:]})
        total = 0
        for a, b in zip(xs, xs[1:]):
            for z0, z1 in zip(zs, zs[1:]):
                m, n = (a + b) / 2, (z0 + z1) / 2
                if any(r[0] < m < r[1] and r[2] < n < r[3] for r in tall):
                    total += math.radians(b - a) * (z1 - z0)
        return total

    # Simpson's rule over the depth; exact while neighbouring channels stay apart.
    depth = P["groove_d"]
    inner = CORE_R - depth
    return depth / 6 * (inner * area(0) + 4 * (inner + depth / 2) * area(depth / 2) + CORE_R * area(depth))


def walk_pin(design, edges, path):
    """Put a copy of the pin everywhere it should and should not be able to go."""
    free, blocked = {}, {}
    for r in range(ROWS):
        for c in range(COLS):
            free[f"cell{c}_{r}"] = (c * STEP_DEG, row_z(r))
            around = frozenset(((c, r), ((c + 1) % COLS, r)))
            (free if around in edges else blocked)[f"h{c}_{r}"] = ((c + .5) * STEP_DEG, row_z(r))
            if r + 1 < ROWS:
                up = frozenset(((c, r), (c, r + 1)))
                (free if up in edges else blocked)[f"v{c}_{r}"] = (c * STEP_DEG, row_z(r) + P["row_pitch"] / 2)
    # Halfway between the top row and the rim: only the exit slot may be open.
    lip_z = (row_z(ROWS - 1) + CORE_TOP) / 2
    for c in range(COLS):
        (free if c == path[-1][0] else blocked)[f"exit{c}"] = (c * STEP_DEG, lip_z)

    cmds = [C("solid.cone", radius=PIN_BASE_R, top_radius=PIN_TIP_R, height=PIN_LEN,
              base=[SLEEVE_IR + PIN_EMBED, 0, row_z(0)], axis=[-1, 0, 0],
              operation="new", body_name="Probe")]
    for name, (angle, z) in {**free, **blocked}.items():
        cmds.append(C("solid.move", bodies=["Probe"], copy=True, body_name=name,
                      origin=[0, 0, 0], axis=[0, 0, 1], angle=angle, translate=[0, 0, z - row_z(0)]))
    probed = OUT / "probe.sc"
    run_script("probe", cmds, "--in", str(design), "--save", str(probed))
    reply = json.loads(cli("exec", "--in", str(probed), "inspect.interference",
                           json.dumps({"bodies": list(free) + list(blocked), "against": ["Core"],
                                       "budget_s": 600})))
    probed.unlink()
    hit = {i[k] for i in reply["interferences"] for k in ("a", "b")} - {"Core"}
    return {
        "positions_open": len(free), "positions_wall": len(blocked),
        "open_but_blocked": sorted(hit & set(free)),
        "wall_but_passable": sorted(set(blocked) - hit),
        "unchecked": len(reply.get("unchecked", [])),
    }


def solution_text(seed, path):
    words = []
    for (c0, r0), (c1, r1) in zip(path, path[1:]):
        if r1 != r0:
            move = "PULL (sleeve away from the base)" if r1 > r0 else "PUSH (sleeve toward the base)"
        else:
            # Pin angle increasing = sleeve turns counter-clockwise seen from its closed end.
            move = "TURN counter-clockwise" if (c1 - c0) % COLS == 1 else "TURN clockwise"
        if words and words[-1][0] == move:
            words[-1][1] += 1
        else:
            words.append([move, 1])
    words.append(["PULL the sleeve off", 0])
    lines = [f"Puzzle box solution, maze seed {seed}. Keep this from the recipient.",
             "Hold the base, look down on the closed end of the sleeve, start fully closed.",
             f"One turn step = {STEP_DEG:g} deg (one hour on a clock face); one pull step = {P['row_pitch']} mm.",
             "To close: run the list backwards with every move reversed.", ""]
    for i, (move, n) in enumerate(words, 1):
        lines.append(f"{i:2}. {move}" + (f" x{n}" if n else ""))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int)
    args = ap.parse_args()
    seed = pick_seed() if args.seed is None else args.seed
    edges, path = carve(seed)
    OUT.mkdir(parents=True, exist_ok=True)
    design, blank = HERE / "puzzle-box.sc", OUT / "blank.sc"

    run_script("build", build_commands(edges, path), "--save", str(design))
    run_script("blank", blank_commands(), "--save", str(blank))
    core = volume_of(design, "Core")
    fit = json.loads(cli("exec", "--in", str(design), "inspect.interference", "{}"))
    built = volume_of(blank, "Core")["volume_mm3"] - core["volume_mm3"]
    expected = groove_volume(edges, path[-1][0])
    walk = walk_pin(design, edges, path)
    blank.unlink()
    report = {
        "seed": seed, "route_cells": len(path), "of_cells": COLS * ROWS,
        "core_closed": core["closed"], "sleeve_closed": volume_of(design, "Sleeve")["closed"],
        "maze_volume_built": round(built, 2), "maze_volume_expected": round(expected, 2),
        "core_vs_sleeve": {"count": fit["count"], "unchecked": len(fit.get("unchecked", []))},
        "pin_walk": walk,
    }
    print(json.dumps(report, indent=1))
    ok = (abs(built - expected) < 0.001 * expected and not fit["count"] and not fit.get("unchecked")
          and not walk["open_but_blocked"] and not walk["wall_but_passable"] and not walk["unchecked"])
    if not ok:
        sys.exit("CHECKS FAILED: nothing exported.")

    (HERE / "SOLUTION.txt").write_text(solution_text(seed, path), encoding="utf-8")
    for body, stem in (("Core", "core"), ("Sleeve", "sleeve")):
        cli("exec", "--in", str(design), "file.export", json.dumps(
            {"path": str(OUT / f"{stem}.stl"), "bodies": [body], "lay_on_print_faces": True}))
    cli("exec", "--in", str(design), "file.export", json.dumps({"path": str(OUT / "puzzle-box.step")}))
    cli("exec", "--in", str(design), "file.export", json.dumps(
        {"path": str(OUT / "puzzle-box.3mf"), "lay_on_print_faces": True}))
    cli("snapshot", str(design), "--out", str(OUT / "closed.png"), "--view", "iso", "--no-grid", "--no-axes")
    cli("snapshot", str(design), "--out", str(OUT / "maze.png"), "--view", "front", "--no-grid", "--no-axes",
        "--body", "Sleeve:opacity=0.15")


if __name__ == "__main__":
    main()
