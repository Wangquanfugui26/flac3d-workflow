"""Write one auditable record per run, using only the current console stream."""
import csv
import math
import re
from pathlib import Path


def read_metrics(log):
    metrics = {}
    for name, value in re.findall(r"^(zones|stop_cycle|crest_z_m)=(\S+)", log, re.M):
        try:
            number = float(value) if name == "crest_z_m" else int(value)
            if math.isfinite(number):
                metrics[name] = number
        except ValueError:
            continue
    return metrics


def write_summary(root, models, results):
    path = Path(root) / "summary.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted({key for _, params in models for key in params})
    fields = ["case", "status", "ratio_average", "zones", "stop_cycle", "crest_z_m",
              "seconds", "log"] + ["input_" + key for key in keys]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for (_, params), result in zip(models, results):
            case = Path(result.output_dir).name
            row = dict(case=case, status=result.status, ratio_average=result.ratio,
                       seconds=round(result.duration_seconds, 3),
                       log=f"{case}/solver.log" if result.log_content else "")
            if result.status in ("converged", "cycle_limit"):
                row.update(read_metrics(result.log_content))
            for key, value in params.items():
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    value = "'" + value
                row["input_" + key] = value
            writer.writerow(row)
    return path
