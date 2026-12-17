"""Render the 5 preview PNGs for a generator example dir (needs numpy + Pillow).

Usage (from generator/):
    python scripts/render_preview.py [example_dir_name]
    e.g. python scripts/render_preview.py examples/generated_burr9_seed0

Reads <example_dir>/puzzle.json (and assembly.gif if present), writes
<example_dir>/preview/01..05_*.png.
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lubanlock import assembled_cells, eroded_grid, grid_to_tris, load_puzzle
from lubanlock.exporter import _approach_animation_plan
from lubanlock.pieces import bbox_span
from lubanlock.printability import piece_report

NAME = sys.argv[1] if len(sys.argv) > 1 else 'examples/generated_seed0'
EX = NAME if os.path.isabs(NAME) else os.path.join(ROOT, NAME)
OUT = os.path.join(EX, 'preview')
os.makedirs(OUT, exist_ok=True)

BG = (247, 245, 240)
INK = (45, 42, 38)
SUB = (120, 112, 102)
PALETTE = [
    (217, 139, 74), (140, 90, 60), (91, 140, 90),
    (74, 123, 166), (192, 80, 77), (232, 193, 112),
    (146, 94, 158), (86, 156, 148), (176, 112, 132),
]
UNIT = 10.0
CLEARANCE = 0.15


def font(sz, bold=False):
    path = 'C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc'
    return ImageFont.truetype(path, sz)


def _basis(view, up_hint=(0, 0, 1)):
    v = np.array(view, float)
    v /= np.linalg.norm(v)
    uh = np.array(up_hint, float)
    right = np.cross(uh, v)
    right /= np.linalg.norm(right)
    upc = np.cross(v, right)
    return v, right, upc


def proj_bounds(tris, view):
    v, right, upc = _basis(view)
    pts = np.array([p for t in tris for p in t], float)
    sx, sy = pts @ right, pts @ upc
    return sx.min(), sx.max(), sy.min(), sy.max()


def render(tris_list, size, view, bounds=None, ss=2, pad=0.07, bg=BG,
           light=(0.35, -0.55, 0.78)):
    v, right, upc = _basis(view)
    W, H = size[0] * ss, size[1] * ss
    img = Image.new('RGB', (W, H), bg)
    draw = ImageDraw.Draw(img)
    if bounds is None:
        all_pts = np.array([p for tris, _ in tris_list for t in tris for p in t], float)
        sx, sy = all_pts @ right, all_pts @ upc
        bounds = (sx.min(), sx.max(), sy.min(), sy.max())
    minx, maxx, miny, maxy = bounds
    scale = min(W * (1 - 2 * pad) / (maxx - minx), H * (1 - 2 * pad) / (maxy - miny))
    cx = W / 2 - scale * (minx + maxx) / 2
    cy = H / 2 + scale * (miny + maxy) / 2
    L = np.array(light, float)
    L /= np.linalg.norm(L)
    items = []
    for tris, rgb in tris_list:
        for a, b, c in tris:
            a = np.array(a, float)
            b = np.array(b, float)
            c = np.array(c, float)
            n = np.cross(b - a, c - a)
            ln = np.linalg.norm(n)
            if ln < 1e-12:
                continue
            n /= ln
            if float(n @ v) <= 1e-6:
                continue
            inten = 0.45 + 0.55 * max(0.0, float(n @ L))
            col = tuple(int(min(255, ch * inten)) for ch in rgb)
            depth = float(((a + b + c) / 3) @ v)
            poly = [(cx + scale * float(p @ right), cy - scale * float(p @ upc))
                    for p in (a, b, c)]
            items.append((depth, poly, col))
    items.sort(key=lambda it: it[0])
    for _, poly, col in items:
        draw.polygon(poly, fill=col)
    return img.resize(size, Image.LANCZOS)


def paste_center(canvas, img, box):
    x0, y0, x1, y1 = box
    canvas.paste(img, (x0 + (x1 - x0 - img.width) // 2, y0 + (y1 - y0 - img.height) // 2))


puzzle = load_puzzle(os.path.join(EX, 'puzzle.json'))
pid_title = puzzle['id']
ids = [p['id'] for p in puzzle['pieces']]
n = len(ids)
cols = 3
rows = math.ceil(n / cols)
pieces = assembled_cells(puzzle)
colors = [PALETTE[i % len(PALETTE)] for i in range(n)]

assembled = {}
poses = {}
print_info = dict(puzzle['provenance'].get('printability') or {})
for pid, cells in zip(ids, pieces):
    cuts, filled = eroded_grid(cells, UNIT, CLEARANCE)
    assembled[pid] = grid_to_tris(cuts, filled)
    rep = piece_report(cells, UNIT, CLEARANCE)
    poses[pid] = rep['pose_tris']
    if pid not in print_info:
        print_info[pid] = {k: v for k, v in rep.items() if k != 'pose_tris'}

view = (1.0, -1.35, 0.80)
all_tris = [t for pid in ids for t in assembled[pid]]
bounds = proj_bounds(all_tris, view)
tl = [(assembled[pid], colors[i]) for i, pid in enumerate(ids)]

# ---------- 1. assembled colored + legend ----------
W = 1000
img1 = render(tl, (W, 820), view, bounds=bounds)
probe = ImageDraw.Draw(Image.new('RGB', (1, 1)))
f_leg = font(18)
x, lrow, pos = 30, 0, []
for i, pid in enumerate(ids):
    w_item = 26 + 8 + int(probe.textlength(pid, font=f_leg)) + 24
    if x + w_item > W - 20 and x > 30:
        x = 30
        lrow += 1
    pos.append((x, lrow))
    x += w_item
leg_h = 16 + (lrow + 1) * 36
canvas = Image.new('RGB', (W, 820 + leg_h), BG)
canvas.paste(img1, (0, 0))
d = ImageDraw.Draw(canvas)
d.text((30, 16), f'{pid_title} · 装配态（彩色={n} 件）', font=font(26, True), fill=INK)
for i, pid in enumerate(ids):
    lx, r = pos[i]
    y = 820 + 10 + r * 36
    d.rectangle([lx, y + 4, lx + 26, y + 30], fill=colors[i], outline=INK)
    d.text((lx + 34, y), pid, font=f_leg, fill=INK)
canvas.save(os.path.join(OUT, '01_assembled_colored.png'))

view2 = (-1.0, -1.2, 0.55)
bounds2 = proj_bounds(all_tris, view2)
render(tl, (W, 820), view2, bounds=bounds2).save(os.path.join(OUT, '02_assembled_view2.png'))

# ---------- 3. parts overview (print pose) ----------
cw, ch = 460, 500
head, foot = 92, 50
canvas = Image.new('RGB', (cw * cols, ch * rows + head + foot), BG)
d = ImageDraw.Draw(canvas)
raw_long = max(max(bbox_span(cells)) for cells in pieces) * UNIT
d.text((36, 18), f'{pid_title} · 零件一览（打印姿态，按生成顺序）', font=font(30, True), fill=INK)
d.text((36, 60),
       f'侵蚀 {CLEARANCE} mm / 面 · 原始毛料 20 × 20 × {raw_long:.0f} mm · 长轴沿 X 平放',
       font=font(18), fill=SUB)
pview = (0.45, -1.0, 0.70)
for i, pid in enumerate(ids):
    r, c = divmod(i, cols)
    x0, y0 = c * cw, head + r * ch
    img = render([(poses[pid], colors[i])], (cw - 40, 330), pview)
    paste_center(canvas, img, (x0 + 20, y0 + 4, x0 + cw - 20, y0 + 334))
    rep = print_info[pid]
    d.text((x0 + 28, y0 + 350), f'第{i + 1}件 · {pid} 号（{rep["voxels"]} 格）', font=font(22, True), fill=INK)
    d.text((x0 + 28, y0 + 386),
           f'{rep["size_mm"][0]:.1f} × {rep["size_mm"][1]:.1f} × {rep["size_mm"][2]:.1f} mm · '
           f'{rep["volume_cm3"]:.2f} cm³', font=font(17), fill=SUB)
    d.text((x0 + 28, y0 + 414),
           f'床面 {rep["bed_contact_cm2"]:.2f} cm² · 桥接 {rep["bridge_cm2"]:.2f} cm² · 三角 {rep["tris"]}',
           font=font(16), fill=SUB)
    d.rectangle([x0 + cw - 58, y0 + 356, x0 + cw - 30, y0 + 384], fill=colors[i], outline=INK)
d.text((36, head + ch * rows + 12),
       'bridge = 悬空面积（阈值 0）；全部闭合网格、朝向一致、可直接切片打印', font=font(17), fill=SUB)
canvas.save(os.path.join(OUT, '03_parts_overview.png'))

# ---------- 4. assembly steps (from GIF plan) ----------
plan = _approach_animation_plan(puzzle)
cw, ch = 480, 520
canvas = Image.new('RGB', (cw * cols, ch * rows + head + foot), BG)
d = ImageDraw.Draw(canvas)
d.text((36, 18), f'{pid_title} · 拼装步骤（由逃逸拆解倒序）', font=font(30, True), fill=INK)
d.text((36, 60), '顺序：' + ' → '.join(ids[idx] for idx, _ in plan), font=font(18), fill=SUB)
placed = []
for step, (idx, vec) in enumerate(plan):
    placed.append(idx)
    r, c = divmod(step, cols)
    x0, y0 = c * cw, head + r * ch
    step_tl = [(assembled[ids[j]], colors[j]) for j in placed]
    img = render(step_tl, (cw - 40, 360), view, bounds=bounds)
    paste_center(canvas, img, (x0 + 20, y0 + 4, x0 + cw - 20, y0 + 364))
    vec_txt = '(%+d,%+d,%+d)' % vec
    d.text((x0 + 24, y0 + 372), f'第{step + 1}步 · 放入 {ids[idx]} 号', font=font(22, True), fill=INK)
    d.text((x0 + 24, y0 + 406),
           f'滑入方向 {vec_txt}（沿脱出方向的反方向）· 已就位 {step + 1}/{n}', font=font(15), fill=SUB)
    d.rectangle([x0 + 24, y0 + 436, x0 + 52, y0 + 464], fill=colors[idx], outline=INK)
dof = puzzle['labels']['dof_assembled']
movers = [(pid, m) for pid, m in dof.items() if m]
if len(movers) == 1:
    mpid, mm = movers[0]
    axes = '/'.join(sorted({dname[1] for dname in mm}))
    footer = (f'装配态仅 {mpid} 号可沿 ±{axes} 脱出，其余 {n - 1} 件卡死；'
              f'level = {puzzle["solution"]["level"]}')
else:
    footer = f'装配态可动 {len(movers)} 件；level = {puzzle["solution"]["level"]}'
d.text((36, head + ch * rows + 12), footer, font=font(17), fill=SUB)
canvas.save(os.path.join(OUT, '04_assembly_steps.png'))

# ---------- 5. GIF contact sheet ----------
gif_path = os.path.join(EX, 'assembly.gif')
if os.path.isfile(gif_path):
    im = Image.open(gif_path)
    nf = im.n_frames
    pick = sorted({min(nf - 1, round(k * (nf - 1) / 11)) for k in range(12)})
    tw, th = 320, 260
    sheet = Image.new('RGB', (tw * 4, th * 3), BG)
    for k, fi in enumerate(pick):
        im.seek(fi)
        fr = im.convert('RGB').resize((tw, th), Image.LANCZOS)
        r, c = divmod(k, 4)
        sheet.paste(fr, (c * tw, r * th))
    sheet.save(os.path.join(OUT, '05_gif_frames.png'))
    print('gif frames', nf, 'picked', pick)
else:
    print('no assembly.gif, skip 05_gif_frames.png')

print('wrote', sorted(os.listdir(OUT)), '->', OUT)
