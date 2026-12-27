"""Run live acceptance tests and optionally fast-forward both public branches."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    ("origin", "master", "git@atomgit.com:wangfugui26/flac3d-workflow.git"),
    ("github", "main", "https://github.com/Wangquanfugui26/flac3d-workflow.git"),
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def preflight(commit):
    if git("status", "--porcelain") or git("rev-parse", "HEAD") != commit:
        raise SystemExit("Commit reviewed changes first. HEAD and the working tree must stay unchanged.")
    restricted = {".sav", ".exe", ".dll", ".lic", ".key", ".pem", ".pfx"}
    for path in git("ls-files", "-z").split("\0"):
        if Path(path).suffix.lower() in restricted:
            raise SystemExit(f"Review restricted release file: {path}")
    for remote, branch, url in TARGETS:
        if git("remote", "get-url", "--push", "--all", remote) != url:
            raise SystemExit(f"Unexpected push destination for {remote}")
        tip = git("ls-remote", "--exit-code", url, f"refs/heads/{branch}").split()[0]
        git("merge-base", "--is-ancestor", tip, commit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Push only after all tests pass")
    args = parser.parse_args()
    exe = Path(os.environ.get("FLAC3D_CONSOLE", ""))
    if not exe.is_absolute() or not exe.is_file():
        raise SystemExit("Set FLAC3D_CONSOLE to the full path of the licensed console.")
    commit = git("rev-parse", "HEAD")
    if args.publish:
        preflight(commit)
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "results.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs",
                        f"--junitxml={report}"], check=True, cwd=ROOT)
        tree = ElementTree.parse(report)
        required = {"test_profile_console", "test_desktop_console", "test_four_benches", "test_roadway", "test_backend_console", "test_refinement", "test_mixed_batch", "test_invalid_script",
                    "test_fos_console", "test_no_reduction_after_cycle_limit"}
        names = {test.get("name") for test in tree.iter("testcase")}
        if tree.find(".//skipped") is not None or not required <= names:
            raise SystemExit("Missing or skipped tests. Nothing published.")
    if args.publish:
        preflight(commit)
        for remote, branch, _ in TARGETS:
            git("push", remote, f"{commit}:refs/heads/{branch}")
        for remote, branch, url in TARGETS:
            if git("ls-remote", "--exit-code", url, f"refs/heads/{branch}").split()[0] != commit:
                raise SystemExit(f"Remote verification failed for {remote}. Check both branches.")
            print(f"Verified {remote}/{branch} {commit}")


if __name__ == "__main__":
    main()
