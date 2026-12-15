"""Render an animated assembly GIF (pieces slide into place in site order)."""
import os
import numpy as np
from PIL import Image, ImageDraw

from generate_luban_lock import VOXELS, ORDER, eroded_grid, grid_to_tris
from render_preview import render, proj_bounds, COLORS, STEP_LABEL, font, BG, INK, SUB, NAMES

U, C = 10.0, 0.15
OUT = 'preview'
os.makedirs(OUT, exist_ok=True)

VIEW = (1.0, -1.35, 0.80)
DIRV = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0),
        '+z': (0, 0, 1), '-z': (0, 0, -1)}
# approach direction = motion while arriving (from verify_lock.py collision-free dirs)
APPROACH = {'256': '+z', '928': '-y', '824': '-z', '975': '-y', '1024': '-z', 'key': '+x'}
TRAVEL = 95.0
MOVE_FRAMES, HOLD_FRAMES, LAST_HOLD = 9, 5, 10
FRAME_MS = 80

assembled = {}
for step, name in ORDER:
    cuts, filled = eroded_grid(VOXELS[name], U, C)
    assembled[name] = grid_to_tris(cuts, filled)

all_tris = [t for name in assembled for t in assembled[name]]
b = proj_bounds(all_tris, VIEW)
m = 0.16 * max(b[1] - b[0], b[3] - b[2])
BOUNDS = (b[0] - m, b[1] + m, b[2] - m, b[3] + m)

W, H = 640, 520
HEAD, FOOT = 52, 68
RW, RH = W, H - HEAD - FOOT


def shift(tris, vec):
    v = np.array(vec, float)
    return [tuple(tuple(np.array(p, float) + v) for p in tri) for tri in tris]


def compose(tris_list, caption, counter, hint=''):
    img = Image.new('RGB', (W, H), BG)
    img.paste(render(tris_list, (RW, RH), VIEW, bounds=BOUNDS), (0, HEAD))
    d = ImageDraw.Draw(img)
    d.text((22, 12), '六根鲁班锁 · 拼装动画', font=font(22, True), fill=INK)
    tw = d.textlength(counter, font=font(18))
    d.text((W - 22 - tw, 15), counter, font=font(18), fill=SUB)
    d.text((22, HEAD + RH + 8), caption, font=font(21, True), fill=INK)
    if hint:
        tw = d.textlength(hint, font=font(15))
        d.text((W - 22 - tw, HEAD + RH + 14), hint, font=font(15), fill=SUB)
    return img


def build_frames():
    frames = []
    names = [n for _, n in ORDER]
    for i, name in enumerate(names):
        placed = names[:i]
        vec = tuple(TRAVEL * x for x in DIRV[APPROACH[name]])
        caption = STEP_LABEL[i]
        counter = f'{i + 1} / 6'
        for k in range(MOVE_FRAMES):
            t = k / MOVE_FRAMES
            e = t * t * (3 - 2 * t)
            off = tuple((1 - e) * x for x in vec)
            tl = [(assembled[n], COLORS[n]) for n in placed]
            tl.append((shift(assembled[name], off), COLORS[name]))
            frames.append(compose(tl, caption, counter))
        tl = [(assembled[n], COLORS[n]) for n in placed + [name]]
        hold = LAST_HOLD if i == len(names) - 1 else HOLD_FRAMES
        hint = f'已就位：{len(placed) + 1} / 6'
        for k in range(hold):
            frames.append(compose(tl, caption, counter, hint))
    tl = [(assembled[n], COLORS[n]) for n in names]
    for k in range(10):
        frames.append(compose(tl, '拼装完成！拆解倒序：先抽钥匙 1 号', '6 / 6'))
    return frames


if __name__ == '__main__':
    frames = build_frames()
    pal = [f.convert('P', palette=Image.ADAPTIVE, colors=256, dither=Image.NONE) for f in frames]
    out = os.path.join(OUT, 'assembly.gif')
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=FRAME_MS, loop=0,
                optimize=True)
    print(f'wrote {out}: {len(frames)} frames, {os.path.getsize(out) / 1024:.0f} KB')
