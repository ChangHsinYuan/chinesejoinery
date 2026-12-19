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
from lubanlock.disasm import XYZ, _orientations
from lubanlock.exporter import PIECE_PALETTE, _assembly_steps
from lubanlock.pieces import bbox_span
from lubanlock.printability import piece_report

NAME = sys.argv[1] if len(sys.argv) > 1 else 'examples/generated_seed0'
EX = NAME if os.path.isabs(NAME) else os.path.join(ROOT, NAME)
OUT = os.path.join(EX, 'preview')
os.makedirs(OUT, exist_ok=True)

BG = (247, 245, 240)
INK = (45, 42, 38)
SUB = (120, 112, 102)
PALETTE = PIECE_PALETTE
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
print_cfg = (puzzle.get('provenance') or {}).get('print') or {}
UNIT = float(print_cfg.get('unit_mm', UNIT))
CLEARANCE = float(print_cfg.get('clearance_mm', CLEARANCE))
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
span_sorted = [sorted(bbox_span(cells), reverse=True) for cells in pieces]
raw_sz = [max(s[i] for s in span_sorted) * UNIT for i in range(3)]
d.text((36, 18), f'{pid_title} · 零件一览（打印姿态，按生成顺序）', font=font(30, True), fill=INK)
d.text((36, 60),
       f'侵蚀 {CLEARANCE:g} mm / 面 · 毛料 ≤ {raw_sz[2]:.0f} × {raw_sz[1]:.0f} × {raw_sz[0]:.0f} mm'
       f' · 长轴沿 X 平放',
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
bridge_thr = ((puzzle.get('provenance') or {}).get('print') or {}).get('max_bridge_cm2') or 0.0
thr_note = ('阈值 0，无支撑可打印' if bridge_thr <= 0
            else f'阈值 {bridge_thr:g}，悬空面需支撑或放宽桥接')
d.text((36, head + ch * rows + 12),
       f'bridge = 悬空面积（{thr_note}）；全部闭合网格、朝向一致', font=font(17), fill=SUB)
canvas.save(os.path.join(OUT, '03_parts_overview.png'))

# ---------- 4. assembly steps (from GIF plan) ----------
anim = _assembly_steps(puzzle, unit=UNIT)
steps = anim['steps']
tiles = []
placed = []
state = {}
for pos, (idx, off) in enumerate(anim['initial']):
    state[idx] = (tuple(off), anim['initial_r'][pos])
if anim['initial']:
    placed = [idx for idx, _ in anim['initial']]
    tiles.append({'kind': 'initial', 'group': list(placed), 'placed': list(placed),
                  'state': dict(state)})
for step in steps:
    if step['kind'] == 'place':
        placed = placed + list(step['group'])
    for pos, idx in enumerate(step['group']):
        state[idx] = (tuple(step['to'][pos]), step['r_to'][pos])
    tiles.append({'kind': step['kind'], 'group': step['group'],
                  'placed': list(placed), 'step': step, 'state': dict(state)})

orient_cache = {}


def orientation_piece(idx, r):
    """第 idx 件在朝向 r 的三角；r=0 直接复用装配态网格。"""
    if r == 0:
        return assembled[ids[idx]]
    key = (idx, r)
    if key not in orient_cache:
        table = _orientations(pieces[idx], True)
        cuts, filled = eroded_grid(table[r], UNIT, CLEARANCE)
        orient_cache[key] = grid_to_tris(cuts, filled)
    return orient_cache[key]


def state_tris(st):
    out = []
    for j in sorted(st):
        off, r = st[j]
        tris = orientation_piece(j, r)
        if any(off):
            tris = [[(p[0] + off[0], p[1] + off[1], p[2] + off[2]) for p in t]
                    for t in tris]
        out.append((tris, colors[j]))
    return out


cw, ch = 480, 520
rows4 = max(1, math.ceil(len(tiles) / cols))
seq_parts = []
if anim['initial']:
    seq_parts.append(' + '.join(ids[j] for j, _ in anim['initial']))
for step in steps:
    if step['kind'] == 'place':
        seq_parts.append(' + '.join(ids[j] for j in step['group']))
f_seq = font(18)
maxw = cw * cols - 72
seq_lines = ['顺序：' + seq_parts[0]] if seq_parts else ['顺序：']
for tok in seq_parts[1:]:
    cand = seq_lines[-1] + ' → ' + tok
    if probe.textlength(cand, font=f_seq) <= maxw:
        seq_lines[-1] = cand
    else:
        seq_lines.append('　　　→ ' + tok)
head4 = head + 26 * (len(seq_lines) - 1)
canvas = Image.new('RGB', (cw * cols, ch * rows4 + head4 + foot), BG)
d = ImageDraw.Draw(canvas)
if anim['source'] == 'solver':
    src_label = '由逃逸拆解倒序'
elif anim['source'] == 'plan':
    src_label = '由拆解计划倒序'
else:
    has_turn = any(st['kind'] == 'turn' for st in steps)
    src_label = '由通用拆解倒序（v2 内核' + ('，含转动步' if has_turn else '') + '）'
d.text((36, 18), f'{pid_title} · 拼装步骤（{src_label}）', font=font(30, True), fill=INK)
for li, line in enumerate(seq_lines):
    d.text((36, 60 + li * 26), line, font=f_seq, fill=SUB)
step_no = 0
for ti, tile in enumerate(tiles):
    r, c = divmod(ti, cols)
    x0, y0 = c * cw, head4 + r * ch
    img = render(state_tris(tile['state']), (cw - 40, 360), view, bounds=bounds)
    paste_center(canvas, img, (x0 + 20, y0 + 4, x0 + cw - 20, y0 + 364))
    if tile['kind'] == 'initial':
        names = '、'.join(ids[j] for j in tile['group'])
        title_txt = f'起始 · {names} 号先就位'
        sub_txt = f'拆解最后剩下的件 · 已就位 {len(tile["placed"])}/{n}'
        swatch = tile['group']
    else:
        step_no += 1
        step = tile['step']
        names = '、'.join(ids[j] for j in step['group'])
        vec_txt = '(%+d,%+d,%+d)' % tuple(-v for v in step['vec'])
        if step['kind'] == 'turn':
            tn = step['turn']
            ang = '顺时针' if tn['sense'] < 0 else '逆时针'
            title_txt = f'第{step_no}步 · {names} 绕 {XYZ[tn["axis"]]} 轴{ang}转 90°'
            sub_txt = (f'转轴过 {XYZ[(tn["axis"] + 1) % 3]}={tn["pivot2"][(tn["axis"] + 1) % 3] / 2:g} '
                       f'{XYZ[(tn["axis"] + 2) % 3]}={tn["pivot2"][(tn["axis"] + 2) % 3] / 2:g}'
                       f'（图示为转完后的朝向）'
                       f'· 已就位 {len(tile["placed"])}/{n}')
        elif step['kind'] == 'slide':
            title_txt = f'第{step_no}步 · {names} 一起滑回 {step["cells"]} 格'
            sub_txt = (f'滑回方向 {vec_txt}（脱出方向 {step["direction"]} 的反向）'
                       f'· 已就位 {len(tile["placed"])}/{n}')
        elif len(step['group']) == 1:
            title_txt = f'第{step_no}步 · 放入 {names} 号'
            sub_txt = (f'滑入方向 {vec_txt}（脱出方向 {step["direction"]} 的反向）'
                       f'· 已就位 {len(tile["placed"])}/{n}')
        else:
            title_txt = (f'第{step_no}步 · 同时放入 {names} 号'
                         f'（{len(step["group"])} 件一起）')
            sub_txt = (f'共同滑入方向 {vec_txt}（脱出方向 {step["direction"]} 的反向）'
                       f'· 已就位 {len(tile["placed"])}/{n}')
        swatch = step['group'] if step['kind'] == 'place' else []
    ft = font(22, True)
    if d.textlength(title_txt, font=ft) > cw - 48:
        ft = font(18, True)
    d.text((x0 + 24, y0 + 372), title_txt, font=ft, fill=INK)
    fs = font(15)
    if d.textlength(sub_txt, font=fs) > cw - 48:
        fs = font(13)
    d.text((x0 + 24, y0 + 406), sub_txt, font=fs, fill=SUB)
    for si, j in enumerate(swatch[:4]):
        bx = x0 + 24 + si * 32
        d.rectangle([bx, y0 + 438, bx + 28, y0 + 466], fill=colors[j], outline=INK)
dof = puzzle['labels']['dof_assembled']
movers = [(pid, m) for pid, m in dof.items() if m]
esc = [(pid, dname) for pid, m in dof.items() for dname, lim in m.items()
       if lim is None]
parts = []
if esc:
    parts.append('装配态直接脱出：' + '、'.join(f'{pid} {d}' for pid, d in esc))
elif movers:
    parts.append(f'装配态无直接脱出（proper），{len(movers)} 件可滑动')
else:
    parts.append('装配态卡死')
lvl = puzzle['solution'].get('level')
if lvl is not None:
    parts.append(f'level = {lvl}')
gen = puzzle['solution'].get('general') or {}
if gen.get('status') == 'ok':
    turns = sum(1 for st in (gen.get('steps') or []) if st.get('direction') == 'turn')
    note = f'通用拆解 {gen.get("total_moves", gen.get("moves"))} 步（{gen.get("moves_text")}）'
    if turns:
        note += f'，含 {turns} 个转动步'
    parts.append(note)
elif gen.get('status') == 'stuck':
    parts.append('通用拆解卡死')
footer = '；'.join(parts)
d.text((36, head4 + ch * rows4 + 12), footer, font=font(16), fill=SUB)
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
