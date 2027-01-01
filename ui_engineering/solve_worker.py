"""Isolated process for one invocation of the installed 0.20 workstation backend."""

import json
import os
from pathlib import Path
import sys


def progress(stage, message):
    print(json.dumps([stage, str(message)], ensure_ascii=True), flush=True)


def own_process_tree():
    """Closing the worker must also close only the FLAC3D instances it spawned."""
    if os.name != "nt":
        return None
    from ctypes import (
        WinDLL,
        Structure,
        byref,
        sizeof,
        c_size_t,
        c_int64,
        c_uint64,
        get_last_error,
        WinError,
    )
    from ctypes.wintypes import HANDLE, DWORD, BOOL, LPVOID

    class Limits(Structure):
        _fields_ = [
            ("process_time", c_int64),
            ("job_time", c_int64),
            ("flags", DWORD),
            ("minimum", c_size_t),
            ("maximum", c_size_t),
            ("active", DWORD),
            ("affinity", c_size_t),
            ("priority", DWORD),
            ("scheduling", DWORD),
        ]

    class Extended(Structure):
        _fields_ = [("basic", Limits), ("io", c_uint64 * 6), ("memory", c_size_t * 4)]

    win = WinDLL("kernel32", use_last_error=True)
    for name, result, args in [
        ("CreateJobObjectW", HANDLE, [LPVOID, LPVOID]),
        ("SetInformationJobObject", BOOL, [HANDLE, DWORD, LPVOID, DWORD]),
        ("GetCurrentProcess", HANDLE, []),
        ("AssignProcessToJobObject", BOOL, [HANDLE, HANDLE]),
    ]:
        fn = getattr(win, name)
        fn.restype = result
        fn.argtypes = args
    job = win.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (
        job
        and win.SetInformationJobObject(job, 9, byref(limits), sizeof(limits))
        and win.AssignProcessToJobObject(job, win.GetCurrentProcess())
    ):
        raise WinError(get_last_error())
    # The worker's non-inheritable handle is released by Windows at process exit.
    return job


def validate_input(kind, params):
    """Do not let form defaults silently replace an incomplete exported case."""
    from flac3d_workflow.cases import defaults, CASES
    from flac3d_workflow.comparison_view import validate_project

    if not isinstance(params, dict) or kind not in CASES:
        raise ValueError("请使用已导出的工程输入 JSON")
    missing = defaults(kind).keys() - params.keys()
    if kind == "profile" and "points" not in params:
        missing.add("points")
    if missing:
        raise ValueError("缺少输入参数 " + ", ".join(sorted(missing)))
    validate_project(kind, params)


def watch_owner(root, owner_pid):
    # The environment launcher can be a separate process from the Python worker.
    # Watch the actual GUI owner. Closing this private job also ends its console.
    from ctypes import WinDLL
    from ctypes.wintypes import HANDLE, DWORD, BOOL

    win = WinDLL("kernel32", use_last_error=True)
    win.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
    win.OpenProcess.restype = HANDLE
    win.WaitForSingleObject.argtypes = [HANDLE, DWORD]
    win.WaitForSingleObject.restype = DWORD
    owner = win.OpenProcess(0x00100000, False, owner_pid)  # SYNCHRONIZE
    if not owner:
        raise RuntimeError("无法监视求解窗口")
    stop = root.with_suffix(".stop")

    def watch():
        while win.WaitForSingleObject(owner, 150) == 258:
            if stop.exists():
                break
        os._exit(2)

    from threading import Thread

    Thread(target=watch, daemon=True).start()


def run():
    request = json.loads(sys.stdin.buffer.read())
    kind, params = request["kind"], request["params"]
    root = Path(request["folder"])
    executable = Path(request["executable"])
    if not executable.is_file() or "console" not in executable.stem.lower():
        raise ValueError("请选择 FLAC3D 控制台程序")
    if root.exists():
        raise FileExistsError("输出目录已存在，未覆盖")
    own_process_tree()
    if os.name == "nt":
        watch_owner(root, request["owner"])
    from flac3d_workflow.solvers import resolve
    from flac3d_workflow.comparison_view import read_result

    validate_input(kind, params)
    backend = resolve("flac3d")
    backend.require("workstation")
    progress("start", executable.name)
    backend.workstation(kind, params, root, str(executable), lambda m: progress("stage", m))
    progress("stage", "核验输入、体单元索引和归档结果")
    actual = read_result(root)
    actual.check()
    if actual.kind != kind or actual.raw != params:
        raise ValueError("求解输入与归档不一致")
    progress("completed", actual.stats["zones"])


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        progress("error", str(exc) or type(exc).__name__)
        sys.exit(1)
