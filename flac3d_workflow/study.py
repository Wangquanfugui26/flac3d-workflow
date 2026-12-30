"""Run, checkpoint and resume complete one-at-a-time studies on a solver backend."""

from dataclasses import asdict
from datetime import datetime
import csv
import json
from pathlib import Path
import tempfile
from uuid import uuid4

from . import __version__
from .cases import prepare
from .core.study import Design, PARAMETERS, summarize, mesh_status
from .core.strata import plan_for
from .core.joint import joint_jobs, analyze_joint
from .solvers import resolve


def write_atomic(path, emit, encoding="utf8"):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding=encoding, newline="", dir=path.parent, delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            emit(f)
        except Exception:
            f.close()
            tmp.unlink()
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save_json(path, obj):
    write_atomic(path, lambda f: json.dump(obj, f, ensure_ascii=False, allow_nan=False, indent=2))


def save_table(path, rows):
    def write(f):
        csv.writer(f).writerows(rows)

    write_atomic(path, write, "utf-8-sig")


def save_cases(path, records):
    rows = [
        [
            "case",
            "mesh",
            "nx",
            "ny",
            "nz",
            "zones",
            "parameter",
            "unit",
            "input",
            "sign",
            "Fs",
            "stable",
            "unstable",
            "gravity_ratio",
        ]
    ]
    for row in records:
        unit = PARAMETERS[row["key"]][1] if row["sign"] else ""
        rows.append(
            [
                row["name"],
                row["mesh"],
                *row["shape"],
                row["zones"],
                row["key"],
                unit,
                row["value"],
                row["sign"],
                row["fs"],
                row["lo"],
                row["hi"],
                row["gravity_ratio"],
            ]
        )
    save_table(path / "cases.csv", rows)


def save_tables(path, result):
    save_table(
        path / "sensitivity.csv",
        [["mesh", "parameter", "S", "lower", "upper", "abs_rank_point", "direction"]]
        + [
            [e["mesh"], e["key"], e["value"], e["lo"], e["hi"], e["rank"], e["direction"]]
            for e in result["effects"]
        ],
    )
    save_table(
        path / "drift.csv",
        [["parameter", "S_range", "lower", "upper"]]
        + [[e["key"], e["spread"], e["lo"], e["hi"]] for e in result["drift"]],
    )
    save_table(
        path / "mesh.csv",
        [["case", "previous_mesh", "mesh", "change_pct", "min_pct", "max_pct", "status"]]
        + [
            [s["name"], s["mesh"] - 1, s["mesh"], s["change"], s["lo"], s["hi"], s["state"]]
            for s in result["steps"]
        ],
    )


def make_study(path, design, *, joint=False):
    joint_jobs(design) if joint else design.jobs()
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    save_json(
        path / ("joint.json" if joint else "study.json"),
        dict(
            format=1,
            version=__version__,
            solver="flac3d",
            created=datetime.now().isoformat(timespec="seconds"),
            design=asdict(design),
        ),
    )
    return path


def load_design(path, *, joint=False):
    info = json.loads(
        (Path(path) / ("joint.json" if joint else "study.json")).read_text(encoding="utf8")
    )
    if info.get("format") != 1 or info.get("solver") != "flac3d":
        raise ValueError("无法识别的研究方案")
    design = Design(**info["design"])
    joint_jobs(design) if joint else design.jobs()
    return design


def solve_job(backend, folder, design, job, executable):
    """Publish one verified result or leave its failed attempt separate."""
    target = folder / job.name
    project = dict(kind=design.kind, params=job.params)
    spec = prepare(design.kind, job.params)
    plan = plan_for(spec, job.params)
    cached = target.exists()
    if cached:
        previous = json.loads((target / "project.json").read_text(encoding="utf8"))
        if previous != project:
            raise ValueError(f"{job.name} 输入不一致，请新建研究")
        report = backend.study_case(spec, plan, target, executable, design.resolution, restore=True)
        row = job.record(report)
    else:
        attempt = folder / (job.name + ".partial-" + uuid4().hex[:8])
        report = backend.study_case(spec, plan, attempt, executable, design.resolution)
        row = job.record(report)
        save_json(attempt / "project.json", project)
        attempt.rename(target)
    return row, cached


def run_study(
    path, executable, progress=lambda *args: None, stop=lambda: False, *, review=False, joint=False
):
    """Only finish a report for a complete matrix. Never rerun a stored script."""
    from .study_report import export_report

    path = Path(path)
    design = load_design(path, joint=joint)
    jobs = joint_jobs(design) if joint else design.jobs()
    backend = resolve()
    backend.require("study_case")
    records = []
    for j in jobs:
        if stop():
            return None
        if review and not (path / j.name / "fos.json").is_file():
            raise ValueError(f"{j.name} 缺少结果，无法复核")
        progress("start", j.name, None)
        try:
            row, restored = solve_job(backend, path, design, j, executable)
        except Exception as exc:
            raise RuntimeError(f"{j.name} · {exc}") from exc
        records.append(row)
        if not restored:
            save_cases(path, records)
        progress("verified" if restored else "done", j.name, row)
    result = analyze_joint(design, records) if joint else summarize(design, records)
    if review:
        if result != json.loads((path / "results.json").read_text(encoding="utf8")):
            raise ValueError("汇总与原始日志不符，请复核原工程后重新汇总")
        return result
    progress("report", "", None)
    save_cases(path, records)
    if joint:
        from .joint_report import export_joint

        export_joint(path, result)
    else:
        save_tables(path, result)
        export_report(path, result)
    save_json(path / "results.json", result)
    return result


def refinement_plan(design, result):
    """Deduplicate both ends of unresolved transitions. Never mix resolutions in one difference."""
    from dataclasses import replace

    fine = replace(design, resolution=max(0.001, design.resolution / 5))
    lookup = {(j.mesh, j.key, j.sign): j for j in fine.jobs()}
    chosen = []
    if fine.resolution < design.resolution:
        for step in result["steps"]:
            if step["state"] != "待辨别":
                continue
            b = next(j for j in lookup.values() if j.name == step["name"])
            chosen.append((lookup[b.mesh - 1, b.key, b.sign], b))
    names = {j.name for pair in chosen for j in pair}
    return fine, [j for j in lookup.values() if j.name in names], chosen


def refine_study(
    path, executable, result, progress=lambda *args: None, stop=lambda: False, *, review=False
):
    """Supplement only mesh decisions. Primary effects keep their common resolution."""
    from .core.study import step_change

    path = Path(path)
    design = load_design(path)
    if asdict(design) != result["design"] or result != json.loads(
        (path / "results.json").read_text(encoding="utf8")
    ):
        raise ValueError("研究方案与结果不一致，请重新打开")
    fine, jobs, pairs = refinement_plan(design, result)
    if not jobs:
        raise ValueError("无需进一步复核，或已到最小搜索分辨率")
    directory = path / "precision"
    if not review:
        directory.mkdir(exist_ok=True)
    data = {}
    backend = resolve()
    for k, j in enumerate(jobs, 1):
        if stop():
            return None
        if review and not (directory / j.name / "fos.json").is_file():
            raise ValueError("加精结果缺失，请重新复核")
        progress("precision", j.name, (k, len(jobs)))
        data[j.name], _ = solve_job(backend, directory, fine, j, executable)
    changes = {b.name: step_change(data[a.name], data[b.name], design.tolerance) for a, b in pairs}
    steps = [{**s, **changes.get(s["name"], {})} for s in result["steps"]]
    status = mesh_status(steps)
    output = dict(
        resolution=fine.resolution, records=list(data.values()), changes=changes, status=status
    )
    if review:
        if output != json.loads((directory / "refined.json").read_text(encoding="utf8")):
            raise ValueError("加精复核与求解日志不一致")
    else:
        save_cases(directory, output["records"])
        save_table(
            directory / "comparison.csv",
            [
                [
                    "case",
                    "original_min_pct",
                    "original_max_pct",
                    "new_change_pct",
                    "new_min_pct",
                    "new_max_pct",
                    "status",
                ]
            ]
            + [
                [old["name"], old["lo"], old["hi"], new["change"], new["lo"], new["hi"], new["state"]]
                for old, new in zip(result["steps"], steps)
                if old["name"] in changes
            ],
        )
        save_json(directory / "refined.json", output)
    return output
