"""The Scripts table: each script's change against the baseline, and which scripts the figures use."""

import math

import pandas as pd

from mantidprofiler_dashboard.analysis.compare import script_changes
from mantidprofiler_dashboard.app.main import chosen_scripts, script_columns, script_rows, unticked_scripts
from mantidprofiler_dashboard.figures.compare import change_color

BASE = ("b1", "img")
NEW = ("b2", "img")
CATALOG_COLUMNS = ["session", "runner_image", "script", "handler_status", "elapsed_seconds", "duration_s"]


def catalog(*runs):
    return pd.DataFrame(runs, columns=CATALOG_COLUMNS)


CATALOG = catalog(
    ("b1", "img", "M.A", None, None, 10.0),
    ("b1", "img", "M.B", None, None, 20.0),
    ("b2", "img", "M.A", None, None, 11.0),
    ("b2", "img", "M.A", None, None, 13.0),  # repeats: their mean counts
    ("b2", "img", "M.B", "FAILED", None, None),  # no successful repeat
    ("b2", "img", "M.C", None, None, 5.0),  # not in the baseline
)


def test_changes_against_the_baseline():
    changes = script_changes(CATALOG, [BASE, NEW], BASE).set_index(["session", "script"])
    assert changes.loc[("b1", "M.A"), "change"] == 0.0
    assert math.isclose(changes.loc[("b2", "M.A"), "change"], 0.2)
    assert changes.loc[("b2", "M.A"), ["n_ok", "n_runs"]].tolist() == [2, 2]
    assert math.isnan(changes.loc[("b2", "M.B"), "change"])
    assert changes.loc[("b2", "M.B"), ["n_ok", "n_runs"]].tolist() == [0, 1]
    assert math.isnan(changes.loc[("b2", "M.C"), "change"])


def test_no_change_across_clocks():
    changes = script_changes(
        catalog(("b1", "img", "a.py", None, 10.0, None), ("b2", "img", "a.py", None, 10.0, 12.0)), [NEW], BASE
    )
    assert math.isnan(changes["change"].iloc[0])


SELECTED = [
    {"key": "b1|img", "session": "b1", "runner_image": "img", "image": "img", "batch": "old · 2026-12-01"},
    {"key": "b2|img", "session": "b2", "runner_image": "img", "image": "img", "batch": "new · 2026-12-02"},
]


def test_rows_comparable_first_with_a_cell_per_run_set():
    rows = script_rows(script_changes(CATALOG, [BASE, NEW], BASE), SELECTED, "b1|img")
    assert [(r["name"], r["comparable"]) for r in rows] == [("A", True), ("B", False), ("C", False)]
    a, b, c = rows
    assert (a["c0_text"], a["c1_text"]) == ("baseline", "20.0% slower")
    assert a["c1_tip"] == "2 of 2 repeats successful"
    assert a["c1_style"]["backgroundColor"] == change_color(0.2)[0]
    assert (b["c1"], b["c1_text"]) == (None, "not compared")
    assert "c0" not in c  # the baseline has no runs of it: an empty cell
    assert c["tip"] == "M.C: no run set to compare with the baseline"


def test_with_the_baseline_alone_its_timed_scripts_are_comparable():
    rows = script_rows(script_changes(CATALOG, [BASE], BASE), SELECTED[:1], "b1|img")
    assert [r["comparable"] for r in rows] == [True, True]


def test_columns_name_the_batch_when_two_run_sets_share_an_image():
    columns = script_columns(SELECTED, "b1|img")
    assert [c["headerName"] for c in columns] == ["Script", "img · old (baseline)", "img · new"]


def test_figures_use_the_ticked_scripts_the_filter_shows():
    ticked = [{"script": "M.A"}, {"script": "M.B"}]
    assert chosen_scripts(ticked, None) == {"M.A", "M.B"}
    assert chosen_scripts(ticked, [{"script": "M.B"}, {"script": "M.C"}]) == {"M.B"}
    assert chosen_scripts(None, None) == set()
    assert chosen_scripts({"ids": ["M.A", "M.B"]}, None) == {"M.A", "M.B"}  # as show_scripts sets it


def test_unticked_scripts_are_kept_while_their_run_sets_are_away():
    rows = [{"script": "M.A", "comparable": True}, {"script": "M.B", "comparable": True}]
    assert unticked_scripts(["M.B", "M.Z"], rows, [{"script": "M.B"}]) == ["M.A", "M.Z"]


def test_scripts_that_cant_be_compared_are_not_unticked():
    rows = [{"script": "M.A", "comparable": True}, {"script": "M.C", "comparable": False}]
    assert unticked_scripts(["M.C"], rows, {"ids": ["M.A"]}) == ["M.C"]  # kept from before, not added
    assert unticked_scripts([], rows, {"ids": ["M.A"]}) == []


def test_colours_follow_the_change_scale():
    assert change_color(0.5)[0] == "rgb(215, 48, 39)" == change_color(0.1)[0]  # 10% slower or worse
    assert change_color(-0.5)[0] == "rgb(0, 104, 55)"
    assert change_color(0.5)[1] == "#ffffff"  # white text on the dark ends
    assert change_color(0.0)[1] != "#ffffff"
