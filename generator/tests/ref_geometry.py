"""独立的几何参考实现：逐角度采样 + 多边形裁剪，算出转动中「真实侵入」的格。

用它交叉校验 `lubanlock.pieces.turn_swept_cells` 的判据：两边的算法完全不同
（这里是 Sutherland–Hodgman 裁剪，那边是边法向支持区间 + Lipschitz 区间认证），
只有算法不同而结果仍包含，才算验证。约定与 pieces 一致：
格 (i,j) 在转动平面占 [i,i+1]×[j,j+1]，打印方格内缩 play/2，故边长为 1−play。
"""
import math

QUARTER = math.pi / 2.0


def square(cx, cy, half, theta=0.0):
    """中心 (cx,cy)、半边长 half、绕心转 theta 的正方形顶点（逆时针，裁剪要绕向）。"""
    ct, st = math.cos(theta), math.sin(theta)
    pts = []
    for sx, sy in ((1, -1), (1, 1), (-1, 1), (-1, -1)):
        rx, ry = ct * sx - st * sy, st * sx + ct * sy
        pts.append((cx + half * rx, cy + half * ry))
    return pts


def _clip(subject, clip):
    """凸多边形裁剪：返回 subject ∩ clip 的顶点；相离时为空表。"""
    out = list(subject)
    n = len(clip)
    for i in range(n):
        if not out:
            return []
        a, b = clip[i], clip[(i + 1) % n]
        kept, prev = [], out[-1]
        din = (b[0] - a[0]) * (prev[1] - a[1]) - (b[1] - a[1]) * (prev[0] - a[0])
        for p in out:
            d = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            if d >= 0:
                if din < 0:
                    kept.append(_hit(prev, p, a, b))
                kept.append(p)
            elif din >= 0:
                kept.append(_hit(prev, p, a, b))
            prev, din = p, d
        out = kept
    return out


def _hit(p, q, a, b):
    """线段 p→q 与裁剪边 a→b 所在直线的交点。"""
    ux, uy = q[0] - p[0], q[1] - p[1]
    vx, vy = b[0] - a[0], b[1] - a[1]
    den = ux * vy - uy * vx
    if den == 0:
        return q
    t = ((a[0] - p[0]) * vy - (a[1] - p[1]) * vx) / den
    return (p[0] + t * ux, p[1] + t * uy)


def overlaps(a, b):
    """两个闭正方形是否有公共点（含仅边界相切）。"""
    return bool(_clip(a, b)) or bool(_clip(b, a))


def swept_cells_bruteforce(cells, axis, sense, pivot2, play, steps=180):
    """动件绕轴线转 sense·90° 全过程侵入的格集合（采样 steps 个角度）。

    沿轴坐标在转动中不变，所以逐格只需在面内做二维判定。
    """
    b, c = (axis + 1) % 3, (axis + 2) % 3
    half = 0.5 * (1.0 - play)
    pb, pc = pivot2[b] / 2.0, pivot2[c] / 2.0
    out = set()
    for k in range(steps + 1):
        theta = sense * QUARTER * k / steps
        ct, st = math.cos(theta), math.sin(theta)
        for cell in cells:
            du, dv = cell[b] + 0.5 - pb, cell[c] + 0.5 - pc
            cu, cv = pb + ct * du - st * dv, pc + st * du + ct * dv
            sq = square(cu, cv, half, theta)
            xs = [p[0] for p in sq]
            ys = [p[1] for p in sq]
            for i1 in range(math.floor(min(xs)), math.ceil(max(xs)) + 1):
                for i2 in range(math.floor(min(ys)), math.ceil(max(ys)) + 1):
                    if not overlaps(sq, square(i1 + 0.5, i2 + 0.5, half)):
                        continue
                    q = list(cell)
                    q[b], q[c] = i1, i2
                    out.add((q[0], q[1], q[2]))
    return frozenset(out)


def squares_clear_over_arc(mu, mv, su, sv, sense, play, steps=90):
    """动方格（心 (mu,mv)）绕原点转 sense·90° 全程与静方格（心 (su,sv)）是否分离。

    逐角度采样 + 凸裁剪，直接判「这两个方格撞没撞」，用来复核 pieces._arc_clears
    的区间认证（那边是解析下界，判「通」必须与这里一致）。
    """
    half = 0.5 * (1.0 - play)
    stat = square(su, sv, half)
    for k in range(steps + 1):
        theta = sense * QUARTER * k / steps
        ct, st = math.cos(theta), math.sin(theta)
        if overlaps(square(ct * mu - st * mv, st * mu + ct * mv, half, theta), stat):
            return False
    return True


def turn_is_clear(cells, others, axis, sense, pivot2, play, steps=90):
    """整件绕轴线转 sense·90° 全程是否与 others 的每个格都不相撞（逐格两两判定）。

    沿轴坐标在转动中不变，两格沿轴不同就不可能相交（方格的沿轴区间互不重叠），
    所以只在同层的格对里做二维判定。
    """
    b, c = (axis + 1) % 3, (axis + 2) % 3
    pb, pc = pivot2[b] / 2.0, pivot2[c] / 2.0
    for cell in cells:
        mu, mv = cell[b] + 0.5 - pb, cell[c] + 0.5 - pc
        for o in others:
            if o[axis] != cell[axis]:
                continue
            su, sv = o[b] + 0.5 - pb, o[c] + 0.5 - pc
            if not squares_clear_over_arc(mu, mv, su, sv, sense, play, steps):
                return False
    return True
