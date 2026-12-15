"""Render preview images of the generated Luban lock STLs (orthographic flat-shaded)."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from generate_luban_lock import VOXELS, ORDER, eroded_grid, grid_to_tris, print_pose

U, C = 10.0, 0.15
OUT = 'preview'
os.makedirs(OUT, exist_ok=True)

BG = (247, 245, 240)
INK = (45, 42, 38)
SUB = (120, 112, 102)
COLORS = {
    '256': (217, 139, 74),
    '928': (140, 90, 60),
    '824': (91, 140, 90),
    '975': (74, 123, 166),
    '1024': (192, 80, 77),
    'key': (232, 193, 112),
}
WOOD = (196, 148, 96)
NAMES = {'256': '256 号', '928': '928 号', '824': '824 号', '975': '975 号',
         '1024': '1024 号', 'key': '钥匙 1 号'}
STEP_LABEL = [
    '第1步 · 立放 256 号',
    '第2步 · 沿长度推入 928 号',
    '第3步 · 向下落入 824 号',
    '第4步 · 从侧面推入 975 号',
    '第5步 · 向下落入 1024 号',
    '第6步 · 推入钥匙 1 号 → 锁住',
]

# geometry: assembled-coordinate tris (eroded) and print-pose tris
assembled = {}
poses = {}
for step, name in ORDER:
    cuts, filled = eroded_grid(VOXELS[name], U, C)
    tris = grid_to_tris(cuts, filled)
    assembled[name] = tris
    poses[name] = print_pose(tris)[0]


def font(sz, bold=False):
    path = 'C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc'
    return ImageFont.truetype(path, sz)


def _basis(view, up_hint=(0, 0, 1)):
    v = np.array(view, float); v /= np.linalg.norm(v)
    uh = np.array(up_hint, float)
    right = np.cross(uh, v); right /= np.linalg.norm(right)
    upc = np.cross(v, right)
    return v, right, upc


def proj_bounds(tris, view, up_hint=(0, 0, 1)):
    v, right, upc = _basis(view, up_hint)
    pts = np.array([p for t in tris for p in t], float)
    sx, sy = pts @ right, pts @ upc
    return sx.min(), sx.max(), sy.min(), sy.max()


def render(tris_list, size, view, bounds=None, up_hint=(0, 0, 1), ss=2, pad=0.07,
           bg=BG, light=(0.35, -0.55, 0.78)):
    v, right, upc = _basis(view, up_hint)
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
    L = np.array(light, float); L /= np.linalg.norm(L)
    items = []
    for tris, rgb in tris_list:
        for a, b, c in tris:
            a = np.array(a, float); b = np.array(b, float); c = np.array(c, float)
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


# ---------- 1. parts overview (print pose) ----------
def parts_overview():
    cw, ch = 480, 520
    cols, rows = 3, 2
    head, foot = 96, 54
    canvas = Image.new('RGB', (cw * cols, ch * rows + head + foot), BG)
    d = ImageDraw.Draw(canvas)
    d.text((40, 22), '六根鲁班锁 · 零件一览（按拼装顺序）', font=font(34, True), fill=INK)
    d.text((40, 68), '打印姿态（长轴沿 X 平放）· 原始毛料 20 × 20 × 60 mm', font=font(19), fill=SUB)
    view = (0.45, -1.0, 0.70)
    for i, (step, name) in enumerate(ORDER):
        r, c = divmod(i, cols)
        x0, y0 = c * cw, head + r * ch
        tris = poses[name]
        img = render([(tris, COLORS[name])], (cw - 40, 340), view)
        paste_center(canvas, img, (x0 + 20, y0 + 6, x0 + cw - 20, y0 + 346))
        pts = np.array([p for t in tris for p in t])
        ext = pts.max(0) - pts.min(0)
        vol = None
        d.text((x0 + 30, y0 + 366), f'第{i+1}步 · {NAMES[name]}', font=font(25, True), fill=INK)
        d.text((x0 + 30, y0 + 404),
               f'{ext[0]:.1f} × {ext[1]:.1f} × {ext[2]:.1f} mm', font=font(19), fill=SUB)
        # color swatch
        d.rectangle([x0 + cw - 64, y0 + 372, x0 + cw - 34, y0 + 402], fill=COLORS[name], outline=INK)
    d.text((40, head + ch * rows + 16),
           f'STL 已按 {C} mm/面向内侵蚀（配合间隙 {2*C:.1f} mm）· 单位：毫米 · 直接导入切片软件即可',
           font=font(19), fill=SUB)
    canvas.save(os.path.join(OUT, 'parts_overview.png'))
    print('wrote parts_overview.png')


# ---------- 2. assembly steps ----------
def assembly_steps():
    cw, ch = 500, 520
    cols, rows = 3, 2
    head, foot = 96, 54
    canvas = Image.new('RGB', (cw * cols, ch * rows + head + foot), BG)
    d = ImageDraw.Draw(canvas)
    d.text((40, 22), '六根鲁班锁 · 拼装步骤（站点给定顺序）', font=font(34, True), fill=INK)
    d.text((40, 68), '256 → 928 → 824 → 975 → 1024 → 钥匙 1 号（拆解则倒序，先抽钥匙）',
           font=font(19), fill=SUB)
    view = (1.0, -1.35, 0.80)
    all_tris = [t for name in assembled for t in assembled[name]]
    bounds = proj_bounds(all_tris, view)
    placed = []
    for i, (step, name) in enumerate(ORDER):
        placed.append(name)
        r, c = divmod(i, cols)
        x0, y0 = c * cw, head + r * ch
        tl = [(assembled[n], COLORS[n]) for n in placed]
        img = render(tl, (cw - 40, 380), view, bounds=bounds)
        paste_center(canvas, img, (x0 + 20, y0 + 6, x0 + cw - 20, y0 + 386))
        d.text((x0 + 26, y0 + 396), STEP_LABEL[i], font=font(23, True), fill=INK)
        d.text((x0 + 26, y0 + 432),
               f'已就位：{" · ".join(NAMES[n] for n in placed)}', font=font(16), fill=SUB)
    d.text((40, head + ch * rows + 16),
           '每步均经程序验证无碰撞；全部就位后只有钥匙（1 号）能沿长度方向抽动', font=font(19), fill=SUB)
    canvas.save(os.path.join(OUT, 'assembly_steps.png'))
    print('wrote assembly_steps.png')


# ---------- 3. assembled hero renders ----------
def assembled_heroes():
    view = (1.0, -1.35, 0.80)
    all_tris = [t for name in assembled for t in assembled[name]]
    bounds = proj_bounds(all_tris, view)
    size = (1100, 900)
    tl = [(assembled[name], COLORS[name]) for _, name in ORDER]
    render(tl, size, view, bounds=bounds).save(os.path.join(OUT, 'assembled_colored.png'))
    tl = [(all_tris, WOOD)]
    render(tl, size, view, bounds=bounds).save(os.path.join(OUT, 'assembled_wood.png'))
    print('wrote assembled_colored.png, assembled_wood.png')


if __name__ == '__main__':
    parts_overview()
    assembly_steps()
    assembled_heroes()
