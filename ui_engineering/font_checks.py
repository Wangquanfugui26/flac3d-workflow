"""Read native Qt glyph runs and available widths, without changing the captured state."""

from pathlib import Path
import json, shutil
from PySide6 import QtGui as G
from typography import width, DATA
from PIL import Image


def families(text, f):
    line = G.QTextLayout(text, f)
    line.beginLayout()
    line.createLine()
    line.endLayout()
    return sorted(set(r.rawFont().familyName() for r in line.glyphRuns()))


def inspect(a):
    s = a.s
    basic = families("Project 8 边坡", a.steps["项目"].font())
    numeric = families("MPa -10983.7 应力", a.log.font())
    assert basic == ["Microsoft YaHei UI", "Segoe UI"], basic
    assert numeric == ["Consolas", "Microsoft YaHei UI"], numeric
    assert len({width(str(i)) for i in range(10)}) == 1
    grid = a.scroll
    checks = {}
    for name, label, pad in (
        ("coordinates", a.coords, 18),
        ("result", a.summary, 18),
        ("header", a.readout, 12),
        ("object", a.prophead, 6),
        ("step", a.stepval, 4),
        ("position", a.cutpos, 4),
    ):
        if not label.isVisible():
            continue
        checks[name] = label.width() - pad - label.fontMetrics().horizontalAdvance(label.text())
    for name, c in (("point", a.points), ("variable", a.variable), ("field", a.field_box)):
        if c.isVisible():
            checks[name] = c.width() - 29 - c.fontMetrics().horizontalAdvance(c.currentText())
    assert all(m >= -1 for m in checks.values()), (checks, a.size(), a.stage)
    count = 0
    if grid.isVisible():
        for (_, name), r in grid.values.items():
            v = r.text(1)
            if DATA.search(v):
                room = grid.columnWidth(1) - 10 - (r.parent().data(0, 257) or 0)
                if "→" not in v:
                    assert width(v) <= room + 1, (name, v, room, width(v))
                count += 1
    if s.selected is not None and a.stage == "结果":
        assert str(s.surface()["ids"][s.selected]) in a.prophead.text()
    return dict(basic=basic, numeric=numeric, slack=checks, numericRows=count)


def report(folder, after="type"):
    output = (
        Path.home() / "FLAC3D-Workflow" / "V4工程验收" / ("字体对照" if after == "type" else "迁移后")
    )
    output.mkdir(parents=True, exist_ok=True)
    all_records = {}
    for w in (1366, 1920):
        for z in (100, 125, 150):
            tag = f"{w}-{z}"

            def read(key):
                return json.loads(
                    (folder / f"{key}-{tag}" / "measurements.json").read_text(encoding="utf-8")
                )

            base, rev = read("original"), read(after)
            assert len(rev) == 6
            for name, row in rev.items():
                assert row["fonts"]["numeric"]
                assert {k: v for k, v in row.items() if k != "fonts"} == base[name], (tag, name)
                for v in ("original", after):
                    f = folder / f"{v}-{tag}" / (name + ".png")
                    with Image.open(f) as im:
                        assert list(im.size) == row["raster"]
                        im.verify()
                    shutil.copyfile(f, output / f"{v}-{tag}-{name}.png")
            all_records[tag] = [base, rev]
            print(tag, "identical state and viewport", rev["tunnel"]["fonts"])
    (output / "glyphs.json").write_text(
        json.dumps(all_records, ensure_ascii=False, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    import sys

    report(Path(__file__).resolve().parents[1] / "build/font-review", *sys.argv[1:])
