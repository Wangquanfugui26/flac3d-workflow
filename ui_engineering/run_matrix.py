import os, subprocess, sys, time
from pathlib import Path

base = Path(os.environ["LOCALAPPDATA"]) / "Flac3dWorkflow"
out = Path("build/engineering-matrix")
out.mkdir(exist_ok=True)
for w, h in [(1920, 1080), (1366, 768)]:
    for d in (100, 125, 150):
        for tag in ["qt"]:
            if len(sys.argv) > 1 and tag not in sys.argv[1:]:
                continue
            dest = out / f"{tag}-{w}-{d}"
            exe = base / ("ui-preview" if tag == "qt" else "0.20.0") / "Scripts/python.exe"
            env = os.environ.copy()
            if tag == "tk":
                env.pop("PYTHONPATH", None)
            print("start", time.strftime("%T"), dest, flush=True)
            child = subprocess.run(
                [str(exe), "-u", "ui_engineering/benchmark.py", tag, str(w), str(h), str(d), str(dest)],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=140,
            )
            print(child.stdout[-1700:], flush=True)
            print("exit", child.returncode, time.strftime("%T"), flush=True)
            child.check_returncode()
print("done")
