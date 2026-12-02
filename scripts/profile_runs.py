"""Profile Mantid system tests and plain Python scripts, writing raw run folders for the dashboard.

Each target runs in its own child process, which mantidprofiler's monitors follow until it exits.
For system tests only the work is run (setUp, runTest, tearDown); validation and the required file
checks are left out, since the point is performance, not correctness. Classes whose skipTests()
returns True (shared base classes, disabled tests) are not run. Archive search is off, so a missing
data file fails at once instead of waiting on the ISIS archive.

Targets, given on the command line or one per line in a file passed with ``-f`` (``#`` comments):

    path/to/script.py          a plain script, run as __main__
    SomeModuleTest.SomeClass   one system test class
    SomeModuleTest             every system test class in that module

Output, one folder per target and repeat, ready for ``mantidprofiler-dashboard import``:

    <out>/<batch timestamp>/<label>/algotimeregister.out  mantidprofile.txt  mantiddisk.txt  run_meta.json  child.log

Needs mantid and mantidprofiler, which this repo's pixi environment provides:

    pixi run python scripts/profile_runs.py \\
        --mantid-src ~/mantid-linux/mantid --out runs_raw  ReflectometryISIS reduce.py
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

TIMINGS = "algotimeregister.out"
CPU_LOG = "mantidprofile.txt"
DISK_LOG = "mantiddisk.txt"
RUN_META = "run_meta.json"
SESSION_META = "session.json"  # in the batch folder, one per batch (= one session in the dashboard)
CHILD_LOG = "child.log"
LIST_MARK = "TESTCLASS:"
SKIP_MARK = "SKIPPED:"

SYSTEMTESTS = Path("Testing", "SystemTests")


# ---------------------------------------------------------------- parent: what to run


def read_targets(names: list[str], files: list[Path]) -> list[str]:
    targets = list(names)
    for f in files:
        lines = (line.split("#", 1)[0].strip() for line in f.read_text().splitlines())
        targets += [line for line in lines if line]
    return targets


def is_script(target: str) -> bool:
    return target.endswith(".py")


def find_test_module(mantid_src: Path, module: str) -> Path:
    tests_dir = mantid_src / SYSTEMTESTS / "tests"
    matches = sorted(tests_dir.rglob(f"{module}.py"))
    if not matches:
        raise SystemExit(f"system test module {module!r} not found under {tests_dir}")
    return matches[0]


def list_test_classes(mantid_src: Path, module: str) -> tuple[list[str], list[str]]:
    """Ask a child process for the test classes of a module (importing it needs mantid).
    Returns the classes to run and the classes whose skipTests() returns True."""
    out = subprocess.run(
        [sys.executable, __file__, "_list", str(mantid_src), module],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    # mantid logs to stdout too, so only the marked lines are class names
    lines = out.splitlines()
    run = [line.removeprefix(LIST_MARK) for line in lines if line.startswith(LIST_MARK)]
    skipped = [line.removeprefix(SKIP_MARK) for line in lines if line.startswith(SKIP_MARK)]
    return run, skipped


def expand(targets: list[str], mantid_src: Path | None) -> list[str]:
    """Turn ``Module`` into ``Module.Class`` for each of its test classes, leaving out the classes
    whose skipTests() returns True; check scripts exist."""
    expanded = []
    listed: dict[str, tuple[list[str], list[str]]] = {}  # module -> (run, skipped), one mantid start each
    for target in targets:
        if is_script(target):
            if not Path(target).is_file():
                raise SystemExit(f"script not found: {target}")
            expanded.append(str(Path(target).resolve()))
            continue
        if mantid_src is None:
            raise SystemExit(f"{target!r} looks like a system test: pass --mantid-src or set MANTID_SRC")
        module, _, cls = target.partition(".")
        if module not in listed:
            listed[module] = list_test_classes(mantid_src, module)
        run, skipped = listed[module]
        if cls:
            if cls in skipped:
                print(f"skipping {target}: its skipTests() returns True", file=sys.stderr)
            else:
                expanded.append(target)
            continue
        for name in skipped:
            print(f"skipping {module}.{name}: its skipTests() returns True", file=sys.stderr)
        if not run:
            print(f"warning: no system test classes to run in {module}", file=sys.stderr)
        expanded += [f"{module}.{c}" for c in run]
    return list(dict.fromkeys(expanded))  # a target given twice, e.g. as Module and Module.Class, runs once


def run_labels(targets: list[str]) -> dict[str, str]:
    """Each target's run folder name: its script or test class name, made unique within the batch."""
    names = {target: Path(target).stem if is_script(target) else target.split(".", 1)[1] for target in targets}
    shared = {name for name in names.values() if list(names.values()).count(name) > 1}
    labels: dict[str, str] = {}
    for target, name in names.items():
        label = target if name in shared and not is_script(target) else name  # Module.Class
        number = 1
        while label in labels.values():  # two scripts with the same name
            number += 1
            label = f"{name}-{number}"
        labels[target] = label
    return labels


# ---------------------------------------------------------------- parent: profiling one run


def profile_one(target: str, run_dir: Path, mantid_src: Path | None, interval: float | None) -> int:
    """Run one target in a child process under mantidprofiler's monitors, then complete run_meta.json.
    Returns the child's exit code."""
    from mantidprofiler.diskrecord import monitor as disk_monitor
    from mantidprofiler.psrecord import monitor as cpu_monitor

    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, __file__, "_child", target, str(run_dir), str(mantid_src or "")]
    started = time.time()
    with open(run_dir / CHILD_LOG, "w") as log:
        child = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=run_dir)
        disk = Thread(
            target=disk_monitor, args=(child.pid,), kwargs={"logfile": run_dir / DISK_LOG, "interval": interval}
        )
        disk.start()
        # mantidprofiler's CPU monitor also adds up the CPU, memory and threads of the child's own
        # child processes (e.g. multiprocessing)
        cpu_monitor(child.pid, logfile=run_dir / CPU_LOG, interval=interval)  # returns when the child exits
        disk.join()
        exit_code = child.wait()

    meta_path = run_dir / RUN_META
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}  # the child adds mantid details
    meta.update(
        label=run_dir.name,
        script=Path(target).name if is_script(target) else target,
        target=target,
        kind="script" if is_script(target) else "systemtest",
        host=socket.gethostname(),
        exit_code=exit_code,
        wall_s=round(time.time() - started, 3),
    )
    if exit_code != 0:
        meta["tags"] = sorted(set(meta.get("tags", [])) | {"failed"})
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    return exit_code


# ---------------------------------------------------------------- child: runs inside the profiled process


def add_systemtest_paths(mantid_src: Path, module: str) -> None:
    sys.path += [
        str(mantid_src / SYSTEMTESTS / "lib" / "systemtests"),
        str(mantid_src / "Framework" / "PythonInterface" / "test"),
        str(find_test_module(mantid_src, module).parent),
    ]


def configure_mantid(run_dir: Path, mantid_src: Path | None) -> None:
    from mantid.kernel import config  # does not start the framework; simpleapi does

    # skip the startup checks: they only add network calls and noise to the profile
    config["UpdateInstrumentDefinitions.OnStartup"] = "0"
    config["CheckMantidVersion.OnStartup"] = "0"
    # a missing file would otherwise wait minutes on the ISIS archive, and that wait would be profiled
    config["datasearch.searcharchive"] = "Off"
    config["performancelog.write"] = "On"
    config["performancelog.filename"] = str(run_dir / TIMINGS)
    config["defaultsave.directory"] = str(run_dir)
    if mantid_src is not None:
        # the same data paths runSystemTests.py uses (the file is written by cmake)
        data_dirs = mantid_src / SYSTEMTESTS / "scripts" / "datasearch-directories.txt"
        if data_dirs.exists():
            config["datasearch.directories"] = data_dirs.read_text().strip() + ";" + config["datasearch.directories"]


def write_child_meta(run_dir: Path) -> None:
    import mantid

    # The CPUs this process may run on: MultiThreaded.MaxCores and the MAX_THREAD header don't cap real
    # use. A container's CPU quota does not show here; give --nthreads to the importer then.
    meta = {"mantid_version": mantid.__version__, "nthreads": len(os.sched_getaffinity(0))}
    (run_dir / RUN_META).write_text(json.dumps(meta, indent=2) + "\n")


def run_systemtest(mantid_src: Path, target: str) -> None:
    import importlib

    module, cls_name = target.split(".", 1)
    add_systemtest_paths(mantid_src, module)
    test = getattr(importlib.import_module(module), cls_name)()
    test.setUp()
    try:
        test.runTest()
    finally:
        try:
            test.tearDown()
        finally:
            test.doCleanups()


def run_script(path: str) -> None:
    import runpy

    sys.path.insert(0, str(Path(path).parent))
    runpy.run_path(path, run_name="__main__")


def profiled_main(target: str, run_dir: Path, mantid_src: Path | None) -> None:
    configure_mantid(run_dir, mantid_src)
    write_child_meta(run_dir)
    if is_script(target):
        run_script(target)
    else:
        if mantid_src is None:
            raise SystemExit("system tests need --mantid-src")
        run_systemtest(mantid_src, target)


def list_classes_main(mantid_src: Path, module: str) -> None:
    import importlib
    import inspect

    from mantid.kernel import config

    # listing only: no startup checks, and no timings file left in the current folder
    config["UpdateInstrumentDefinitions.OnStartup"] = "0"
    config["CheckMantidVersion.OnStartup"] = "0"
    config["performancelog.write"] = "Off"

    add_systemtest_paths(mantid_src, module)
    import systemtesting

    mod = importlib.import_module(module)
    for name, obj in inspect.getmembers(mod, inspect.isclass):
        if obj.__module__ == module and systemtesting.isValidTestClass(obj):
            try:
                skip = bool(obj().skipTests())
            except Exception:  # noqa: BLE001 - if the check itself fails, run the test and let that show the problem
                skip = False
            print((SKIP_MARK if skip else LIST_MARK) + name)


# ---------------------------------------------------------------- command line


def write_session_meta(batch_dir: Path, started: datetime, args: argparse.Namespace, targets: list[str]) -> None:
    """The batch is one session in the dashboard: describe it for ``mantidprofiler-dashboard import``.
    A benchmark service would write the same file, adding e.g. commit_sha and runner_image."""
    batch_dir.mkdir(parents=True, exist_ok=True)
    session = {
        "created_utc": started.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "source": "profile_runs",
        "targets": targets,
        "repeat": args.repeat,
        "target_files": [str(f.resolve()) for f in args.file],
    }
    if args.session_label:
        session["label"] = args.session_label
    (batch_dir / SESSION_META).write_text(json.dumps(session, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="*", help="scripts (*.py), Module or Module.Class system tests")
    parser.add_argument("-f", "--file", type=Path, action="append", default=[], help="file listing targets")
    parser.add_argument("-o", "--out", type=Path, default=Path("runs_raw"), help="folder for the run folders")
    parser.add_argument("-n", "--repeat", type=int, default=1, help="separate runs per target")
    parser.add_argument(
        "--interval", type=float, help="sampling interval in seconds (default: CPU as fast as possible, disk 0.05)"
    )
    parser.add_argument(
        "--mantid-src",
        type=Path,
        default=os.environ.get("MANTID_SRC"),
        help="mantid source checkout, needed for system tests (default: $MANTID_SRC)",
    )
    parser.add_argument("--session-label", help="name of this batch's session in the dashboard")
    args = parser.parse_args(argv)

    mantid_src = args.mantid_src.expanduser().resolve() if args.mantid_src else None
    targets = expand(read_targets(args.targets, args.file), mantid_src)
    if not targets:
        parser.error("no targets given")

    started = datetime.now()
    batch_dir = args.out / started.strftime("%Y%m%dT%H%M%S")
    write_session_meta(batch_dir, started, args, targets)
    failed = []
    labels = run_labels(targets)
    for target in targets:
        for repeat in range(args.repeat):
            label = f"{labels[target]}_{repeat + 1}" if args.repeat > 1 else labels[target]
            run_dir = (batch_dir / label).resolve()
            print(f"running {target} -> {run_dir}", flush=True)
            if profile_one(target, run_dir, mantid_src, args.interval) != 0:
                failed.append(run_dir.name)
                print(f"  failed, see {run_dir / CHILD_LOG}", flush=True)

    print(f"{len(targets) * args.repeat - len(failed)} ok, {len(failed)} failed; runs in {batch_dir}")
    return 1 if failed else 0


# This file runs in three roles, each its own process. Started by you, it is the parent (main). The
# parent starts copies of this file with "_child", the process mantidprofiler watches (profile_one), so
# that only the work is measured and each run gets a fresh Mantid; and with "_list" to import a test
# module and print its classes (list_test_classes), which keeps Mantid out of the parent.
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "_child":
        profiled_main(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]) if sys.argv[4] else None)
    elif len(sys.argv) > 1 and sys.argv[1] == "_list":
        list_classes_main(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(main())
