"""The order of the selected run sets, and the baseline choices."""

from mantidprofiler_dashboard.app.main import baseline_options, selection_order


def row(key, created_utc, batch="batch", image="image"):
    return {"key": key, "created_utc": created_utc, "batch": batch, "image": image}


NEW = row("new|img", "2026-12-15T10:00:00+00:00", batch="push · 2026-12-15", image="mantid@7bf359f")
OLD = row("old|img", "2026-12-01T16:44:19+00:00")


def test_in_selection_order_and_the_oldest_chosen_by_default():
    options, value = baseline_options([NEW, OLD], None)
    assert [o["value"] for o in options] == ["new|img", "old|img"]
    assert options[0]["label"] == "push · 2026-12-15 · mantid@7bf359f"
    assert value == "old|img"


def test_keeps_the_choice_while_it_is_selected():
    assert baseline_options([NEW, OLD], "new|img")[1] == "new|img"


def test_falls_back_to_the_oldest_when_the_choice_is_deselected():
    assert baseline_options([NEW], "old|img")[1] == "new|img"


def test_nothing_selected():
    assert baseline_options([], "old|img") == ([], None)


def keys(rows):
    return [r["key"] for r in rows]


def test_newly_selected_rows_go_last():
    assert keys(selection_order([NEW], [OLD, NEW])) == ["new|img", "old|img"]


def test_deselected_rows_leave_and_the_rest_keep_their_place():
    third = row("third|img", "2026-12-10T00:00:00+00:00")
    assert keys(selection_order([NEW, OLD, third], [third, NEW])) == ["new|img", "third|img"]


def test_rows_selected_together_keep_the_order_given():
    assert keys(selection_order([], [OLD, NEW])) == ["old|img", "new|img"]
