"""The baseline choices: the selected run sets, oldest batch first."""

from mantidprofiler_dashboard.app.main import baseline_options


def row(key, created_utc, batch="batch", image="image"):
    return {"key": key, "created_utc": created_utc, "batch": batch, "image": image}


NEW = row("new|img", "2026-12-15T10:00:00+00:00", batch="push · 2026-12-15", image="mantid@7bf359f")
OLD = row("old|img", "2026-12-01T16:44:19+00:00")


def test_oldest_first_and_chosen_by_default():
    options, value = baseline_options([NEW, OLD], None)
    assert [o["value"] for o in options] == ["old|img", "new|img"]
    assert options[1]["label"] == "push · 2026-12-15 · mantid@7bf359f"
    assert value == "old|img"


def test_keeps_the_choice_while_it_is_selected():
    assert baseline_options([NEW, OLD], "new|img")[1] == "new|img"


def test_falls_back_to_the_oldest_when_the_choice_is_deselected():
    assert baseline_options([NEW], "old|img")[1] == "new|img"


def test_nothing_selected():
    assert baseline_options([], "old|img") == ([], None)
