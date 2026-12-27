"""Import surface coordinates only. DXF dimensions and annotations never become geometry."""

import math
from pathlib import Path


def points(text):
    rows = []
    for i, line in enumerate(text.strip().splitlines(), 1):
        if not line.strip():
            continue
        pair = line.strip().replace("，", ",").split(",")
        if len(pair) == 1:
            pair = line.split()
        if not rows and "".join(pair).lower().replace(" ", "") in ("xz", "xy"):
            continue
        try:
            x, z = map(float, pair)
        except ValueError:
            raise ValueError(f"第 {i} 行需要两个坐标 X, Z") from None
        if not math.isfinite(x) or not math.isfinite(z):
            raise ValueError(f"第 {i} 行坐标无效")
        rows.append((x, z))
    if not 2 <= len(rows) <= 60:
        raise ValueError("请提供 2 至 60 个地表折点")
    if rows[-1][0] < rows[0][0]:
        rows.reverse()
    for i, ((x, z), (a, b)) in enumerate(zip(rows, rows[1:]), 1):
        if a <= x:
            raise ValueError(f"第 {i} 段存在竖直面或回折，请按横坐标顺序描绘地表")
        if abs(b - z) > 3 * (a - x):
            raise ValueError(f"第 {i} 段过陡，当前网格要求高差不超过水平距离的 3 倍")
    zs = [z for _, z in rows]
    span, rise = rows[-1][0] - rows[0][0], max(zs) - min(zs)
    if not (1 <= rise <= 300 and 1 <= span <= 1500):
        raise ValueError("请检查比例与单位，支持高差 1–300 m、水平跨度 1–1500 m")
    if any(a - x < max(span / 500, 0.05) for (x, _), (a, _) in zip(rows, rows[1:])):
        raise ValueError("存在过短线段，请合并相邻折点后再计算")
    return tuple(rows)


def coordinates(rows):
    return "\n".join(f"{x:.12g}, {z:.12g}" for x, z in rows)


def dxf_lines(path):
    import ezdxf

    doc = ezdxf.readfile(path)
    units = int(doc.header.get("$INSUNITS", 0))
    lines = []
    for entity in doc.modelspace().query("LWPOLYLINE POLYLINE LINE"):
        if entity.dxftype() == "LINE":
            pts = (entity.dxf.start, entity.dxf.end)
        elif entity.dxftype() == "LWPOLYLINE":
            if entity.closed or entity.has_arc:
                continue
            pts = list(entity.vertices_in_wcs())
        else:
            if (
                entity.is_closed
                or not entity.is_2d_polyline
                or any(v.dxf.bulge for v in entity.vertices)
            ):
                continue
            pts = list(entity.points_in_wcs())
        if len(pts) >= 2 and all(abs(p.z - pts[0].z) < 1e-7 for p in pts):
            lines.append(
                (
                    f"{entity.dxf.layer}   /   {entity.dxf.handle}   ·   {len(pts)} 点",
                    [(p.x, p.y) for p in pts],
                )
            )
    if not lines:
        raise ValueError("没有可用的 XY 平面直线或开放折线。请将地表合并为无圆弧的开放多段线。")
    return lines, {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 7: 1000.0}.get(units)


def read_csv(path):
    return coordinates(points(Path(path).read_text(encoding="utf-8-sig")))
