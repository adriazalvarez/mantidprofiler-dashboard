"""comparison_warnings: reasons to doubt a comparison, per run set."""

import pandas as pd

from mantidprofiler_dashboard.analysis.compare import comparison_warnings

COLUMNS = ["session", "runner_image", "script", "handler_status", "elapsed_seconds", "duration_s", "host", "nthreads"]
BASE = ("b1", "img")
NEW = ("b2", "img")


def catalog(*runs):
    return pd.DataFrame(runs, columns=COLUMNS)


def run(session, script, duration=10.0, elapsed=None, status=None, host="node", nthreads=8):
    return (session, "img", script, status, elapsed, duration, host, nthreads)


def kinds(warnings, run_set=NEW):
    return {w["kind"]: w["items"] for w in warnings if w["run_set"] == run_set}


def test_a_clean_comparison_has_no_warnings():
    runs = [run(s, "a.py") for s in ("b1", "b2") for _ in range(3)]
    assert comparison_warnings(catalog(*runs), [BASE, NEW], BASE) == []


def test_scripts_left_out_and_why():
    runs = [
        *[run("b1", "a.py") for _ in range(2)],
        *[run("b1", "b.py") for _ in range(2)],
        *[run("b1", "c.py") for _ in range(2)],
        *[run("b2", "a.py", duration=None, elapsed=9.0) for _ in range(2)],  # not profiled: other clock
        *[run("b2", "b.py", status="FAILED") for _ in range(2)],  # no time: missing
        *[run("b2", "d.py") for _ in range(2)],  # not in the baseline
    ]  # c.py: missing in b2
    found = kinds(comparison_warnings(catalog(*runs), [BASE, NEW], BASE))
    assert found["missing"] == ["b.py", "c.py"]
    assert found["not in baseline"] == ["d.py"]
    assert found["different clock"] == ["a.py"]


def test_failed_repeats_in_every_run_set():
    runs = [
        run("b1", "a.py"),
        run("b1", "a.py", status="FAILED"),  # one of two failed
        run("b1", "b.py"),  # one repeat only, as asked: no warning
        run("b2", "a.py", duration=10.0),
        run("b2", "a.py", duration=12.0),  # spread 2 / 11 = 18%: shown by the error bars, not warned about
        run("b2", "b.py"),
    ]
    warnings = comparison_warnings(catalog(*runs), [BASE, NEW], BASE)
    assert kinds(warnings, BASE) == {"failed repeats": ["a.py"]}
    assert kinds(warnings, NEW) == {}


def test_a_script_with_no_successful_repeat_is_missing_not_failed():
    runs = [run("b1", "a.py"), run("b2", "a.py", status="FAILED"), run("b2", "a.py", status="FAILED")]
    assert kinds(comparison_warnings(catalog(*runs), [BASE, NEW], BASE)) == {"missing": ["a.py"]}


def test_a_different_machine():
    runs = [run("b1", "a.py", nthreads=8), run("b1", "a.py", nthreads=8)]
    runs += [run("b2", "a.py", nthreads=16), run("b2", "a.py", nthreads=16)]
    warning = next(w for w in comparison_warnings(catalog(*runs), [BASE, NEW], BASE) if w["kind"] == "machine")
    assert (warning["items"], warning["baseline_items"]) == (["16 CPUs"], ["8 CPUs"])


def test_other_hosts_with_the_same_cpu_count_are_not_flagged():
    runs = [run("b1", "a.py", host="run-1"), run("b1", "a.py", host="run-2")]
    runs += [run("b2", "a.py", host="run-3"), run("b2", "a.py", host="run-4")]  # FIA: a new host every run
    assert "machine" not in kinds(comparison_warnings(catalog(*runs), [BASE, NEW], BASE))


def test_runs_without_a_machine_recorded_are_not_flagged():
    runs = [run("b1", "a.py"), run("b1", "a.py"), run("b2", "a.py", nthreads=None), run("b2", "a.py", nthreads=None)]
    assert "machine" not in kinds(comparison_warnings(catalog(*runs), [BASE, NEW], BASE))


def test_warning_lines_name_the_warning_and_shorten_long_lists():
    from mantidprofiler_dashboard.app.main import warning_lines

    warnings = [
        {"run_set": NEW, "kind": "missing", "items": [f"Module.Test{i}" for i in range(7)]},
        {"run_set": NEW, "kind": "failed repeats", "items": ["Module.Single"]},
        {"run_set": NEW, "kind": "machine", "items": ["16 CPUs"], "baseline_items": ["8 CPUs"]},
    ]
    lines = warning_lines(warnings, {NEW: "mantid:7.0.0 · push"})
    assert [name for name, _ in lines] == ["MissingScripts", "FailedRepeats", "DifferentCPUCounts"]
    assert ["".join(text for text, _ in sentence) for _, sentence in lines] == [
        "mantid:7.0.0 · push has no successful run of 7 scripts (Test0, Test1, Test2, Test3, Test4 and 2 more) "
        "that the baseline has. They are left out of its comparison.",
        "mantid:7.0.0 · push has repeats of Single that failed or recorded no time. Only the successful ones count.",
        "mantid:7.0.0 · push ran with 16 CPUs, while the baseline ran with 8 CPUs. Its times may not compare.",
    ]


def test_warning_lines_bold_the_run_set_scripts_and_machines():
    from mantidprofiler_dashboard.app.main import warning_lines

    warnings = [
        {"run_set": NEW, "kind": "missing", "items": ["Module.A", "Module.B"]},
        {"run_set": NEW, "kind": "machine", "items": ["16 CPUs"], "baseline_items": ["8 CPUs"]},
    ]
    bold = [[text for text, is_bold in sentence if is_bold] for _, sentence in warning_lines(warnings, {NEW: "b2"})]
    assert bold == [["b2", "A", "B"], ["b2", "16 CPUs", "8 CPUs"]]
