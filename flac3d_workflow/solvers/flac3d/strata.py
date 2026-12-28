"""Compile numeric layer geometry and verify the solver material assignment."""

import math
import numpy as np


def rock(p):
    law = p["law"]
    if law == "弹性":
        return "elastic", ""
    if law == "Drucker-Prager":
        phi = math.radians(p["friction"])
        psi = math.radians(p["dilation"])

        def outer(a):
            return 2 * math.sqrt(3) / (3 - math.sin(a))

        k = outer(phi) * p["cohesion"] * math.cos(phi)
        return (
            "drucker-prager",
            f" cohesion-drucker {k} friction-drucker {outer(phi) * math.sin(phi)} dilation-drucker {outer(psi) * math.sin(psi)} tension {p['tensile']}",
        )
    return (
        "mohr-coulomb",
        f" cohesion {p['cohesion']} friction {p['friction']} dilation {p['dilation']} tension {p['tensile']}",
    )


def height_code(line):
    text = [f"        zz={line[0][1]}"]
    for (x, z), (u, v) in zip(line, line[1:]):
        text.append(f"        zz=zz+({v - z})*math.max(0.0,math.min(1.0,(xx-({x}))/{u - x}))")
    return text


def fit_code(plan, base):
    lines = [
        "        local zz=0.0",
        "        local prev_z=0.0",
        "        local new_z=0.0",
        "        local iz=gp.pos.z(g)",
    ]
    start = 0
    for layer in plan.layers:
        lines.extend(height_code(layer.roof) if layer.roof else [f"        zz={base}+top"])
        lines.extend(
            [
                f"        new_z=new_z+(zz-prev_z)*math.max(0.0,math.min(1.0,(iz-{start}.0)/{layer.rows}.0))",
                "        prev_z=zz",
            ]
        )
        start += layer.rows
    return lines + ["        gp.pos.z(g)=new_z"]


def group(i):
    return f"M{i:02d}"


def reduced(rock, factor):
    r = dict(rock)
    r["cohesion"] /= factor
    r["friction"] = math.degrees(math.atan(math.tan(math.radians(r["friction"])) / factor))
    r["dilation"] = min(r["dilation"], r["friction"])
    return r


def commands(plan, factor=None):
    lines = []
    if factor is None:
        lines.extend(
            [
                "fish define classify_layers",
                "    loop foreach local zn zone.list",
                "        local xx=0.0",
                "        local hz=0.0",
                "        local zz=0.0",
                "        loop local ii (1,8)",
                "            xx=xx+gp.pos.x(zone.gp(zn,ii))/8.0",
                "            hz=hz+gp.pos.z(zone.gp(zn,ii))/8.0",
                "        endloop",
                "        zone.group(zn,'Strata')='M00'",
            ]
        )
        for i, l in enumerate(plan.layers[:-1]):
            lines += height_code(l.roof)
            lines.extend(
                [
                    "        if hz >= zz-1.0e-7",
                    f"            zone.group(zn,'Strata')='{group(i + 1)}'",
                    "        endif",
                ]
            )
        lines.extend(["    endloop", "end", "[classify_layers]"])
    for i, l in enumerate(plan.layers):
        selector = f" range group '{group(i)}'"
        if factor is None:
            p = l.rock
            model, props = rock(p)
            lines.extend(
                [
                    f"zone cmodel assign {model}" + selector,
                    f"zone property young {p['young']} poisson {p['poisson']}" + props + selector,
                    f"zone initialize density {p['density']}" + selector,
                ]
            )
        else:
            p = reduced(l.rock, factor)
            lines.append(
                f"zone property cohesion {p['cohesion']} friction {p['friction']} dilation {p['dilation']}"
                + selector
            )
    lines.extend(
        [
            "fish define audit_strata",
            "    loop foreach local zn zone.list",
            "        local rec=string.build('MAT,%1,%2,%3,%4',zone.id(zn),zone.group(zn,'Strata'),zone.model(zn),zone.density(zn))",
            "        rec=rec+string.build(',%1,%2',zone.prop(zn,'bulk'),zone.prop(zn,'shear'))",
            "        if zone.model(zn)='mohr-coulomb'",
            "            rec=rec+string.build(',%1,%2,%3,%4',zone.prop(zn,'cohesion'),zone.prop(zn,'friction'),zone.prop(zn,'dilation'),zone.prop(zn,'tension'))",
            "        endif",
            "        if zone.model(zn)='drucker-prager'",
            "            rec=rec+string.build(',%1,%2,%3,%4',zone.prop(zn,'cohesion-drucker'),zone.prop(zn,'friction-drucker'),zone.prop(zn,'dilation-drucker'),zone.prop(zn,'tension'))",
            "        endif",
            "        io.out(rec)",
            "    endloop",
            "end",
            "[audit_strata]",
        ]
    )
    return "\n".join(lines)


def audit(log, plan, expected, factor=None):
    if plan is None:
        return {}
    records = {}
    for line in log.splitlines():
        if not line.startswith("MAT,"):
            continue
        _, zid, key, model, *values = line.split(",")
        i = int(key[1:])
        if not 0 <= i < len(plan.layers) or key != group(i) or int(zid) in records:
            raise ValueError("地层单元编号不匹配")
        layer = plan.layers[i]
        p = layer.rock if factor is None else reduced(layer.rock, factor)
        law, props = rock(p)
        nu = p["poisson"]
        compare = [p["density"], p["young"] / (3 * (1 - 2 * nu)), p["young"] / (2 * (1 + nu))]
        compare.extend(map(float, props.split()[1::2]))
        if (
            law != model
            or len(values) != len(compare)
            or not np.allclose(list(map(float, values)), compare, rtol=1e-5, atol=1e-7)
        ):
            raise ValueError(f"{layer.name} 单元 {zid} 的求解器材料参数与输入不一致")
        records[int(zid)] = i
    if len(records) != expected or len(set(records.values())) != len(plan.layers):
        raise ValueError(f"地层校验只收到 {len(records)}/{expected} 个单元")
    return records
