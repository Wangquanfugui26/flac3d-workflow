"""Bundle unmodified native captures, original regression data and actual solver results locally."""

import json
from pathlib import Path
from PIL import Image
import numpy as np
from flac3d_workflow.comparison_view import read_result

ROOT = Path(__file__).resolve().parent.parent
DEST = Path.home() / "FLAC3D-Workflow" / "V4工程验收"


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def verify():
    pairs = read(DEST / "字体对照/glyphs.json")
    final = read(DEST / "迁移后/glyphs.json")
    assert len(pairs) == len(final) == 6
    data = {"measures": {}, "jobs": {}}
    records = {}
    hits = values = colors = 0
    for key, (original, after) in pairs.items():
        assert len(original) == len(after) == 6
        data["measures"][key] = {}
        for scene, m in after.items():
            assert m == final[key][1][scene], (key, scene)
            data["measures"][key][scene] = dict(raster=m["raster"], viewport=m["viewport"], dpi=m["dpi"])
            for variant in ("original", "type"):
                name = f"{variant}-{key}-{scene}.png"
                with Image.open(DEST / "字体对照" / name) as img:
                    assert list(img.size) == m["raster"]
                    img.verify()
            if scene != "log":
                assert (DEST / "字体对照" / f"type-{key}-{scene}.png").read_bytes() == (
                    DEST / "迁移后" / f"final-{key}-{scene}.png"
                ).read_bytes(), (key, scene)
        baseline = read(ROOT / f"build/compare-bench/V4/qt-{key}/benchmark.json")
        current = read(ROOT / f"build/engineering-matrix/qt-{key}/benchmark.json")
        for field in (
            "pick",
            "cut_pick",
            "profile_pick",
            "profile_cut",
            "pointer",
            "road_legend",
            "profile_legend",
            "axes",
            "ok",
            "effective",
            "fit",
            "checks",
            "matched",
            "cut_matched",
        ):
            assert current[field] == baseline[field], (key, field)
        for field in ("masked_ids", "masked_cap", "rails", "units", "missing", "objects", "viewport"):
            assert current["workspace"][field] == baseline["workspace"][field], field
        assert not current["errors"] and current["fit"] and all(current["ok"])
        for field in ("pick", "cut_pick", "profile_pick", "profile_cut"):
            for i, j, *v in current[field]:
                assert i == j
                hits += 1
                if v:
                    assert v[0] == v[1]
                    values += 1
        colors += len(current["road_legend"]) + len(current["profile_legend"])
        records[key] = current
    assert (hits, values, colors) == (720, 288, 384)
    print("V4 vs Qt", hits, values, colors)
    (DEST / "regression.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf8"
    )
    for file in ("scene.py", "results.py", "classic.py"):
        assert (ROOT / "ui_cae_v4" / file).read_bytes() == (ROOT / "ui_engineering" / file).read_bytes()
    for key in ("road", "slope"):
        loc = DEST / "Qt实算"
        entry = read(loc / (key + ".json"))
        job = Path(entry["path"])
        assert read(job / "qt-run.json")["origin"] == "B"
        a, b = read_result(entry["reference"]), read_result(job)
        assert a.raw == b.raw and a.kind == b.kind and a.stats["zones"] == b.stats["zones"]
        for k, (u, v) in entry["metrics"].items():
            assert a.stats[k] == u == b.stats[k] == v, (key, k)
        assert entry["stress"] == entry["referenceStress"]
        for obj, keys in (
            ("motion", ("zone_ids", "point_ids", "xyz")),
            ("volume", ("ids", "faces")),
            ("data", ("ids", "xy", "steps")),
        ):
            for field in keys:
                np.testing.assert_array_equal(getattr(a, obj)[field], getattr(b, obj)[field])
        delta = {}
        for obj in ("data", "volume"):
            for field in ("final", "values", "stress"):
                x, y = (getattr(r, obj)[field] for r in (a, b))
                if obj == "volume" or field == "stress":
                    np.testing.assert_array_equal(x, y)
                else:
                    np.testing.assert_allclose(x, y, atol=2e-13, rtol=0.0)
                delta[obj + "." + field] = float(np.max(np.abs(x - y)))
        for tag in ("result", "running", "probe", "log", "plot"):
            with Image.open(loc / f"{key}-{tag}.png") as img:
                img.verify()
        assert (loc / f"{key}-probe.csv").stat().st_size > 100
        data["jobs"][key] = {k: entry[k] for k in ("metrics", "probe", "stress", "zones")}
        print(key, entry["path"], delta)
        (loc / f"{key}-check.json").write_text(json.dumps(delta, indent=2), encoding="utf8")
    rect = read(loc / "rect.json")
    a = read_result(Path(rect["source"]).parent)
    b = read_result(rect["path"])
    assert a.raw == b.raw and a.road and b.road
    for k, (u, v) in rect["metrics"].items():
        assert a.stats[k] == u == b.stats[k] == v
    for k in ("ids", "final", "stress", "values"):
        np.testing.assert_array_equal(a.volume[k], b.volume[k])
    with Image.open(loc / "rect-result.png") as img:
        img.verify()
    data["rect"] = rect["metrics"]
    template = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    (DEST / "实机对照.html").write_text(template.replace("__DATA__", json.dumps(data)), encoding="utf8")
    print("Verified", len(data["measures"]) * 6, "captures per version and three real runs")


if __name__ == "__main__":
    verify()
