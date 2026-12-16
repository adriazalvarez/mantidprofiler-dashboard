"""The compare page's table: one row per batch and runner image."""

import pandas as pd

from mantidprofiler_dashboard.app.main import run_set_rows

IMAGE_A = "ghcr.io/fiaisis/mantid@sha256:7bf359f7996be5cb879e586f63c7c49b62dce6015e8a30b198810406d636ca22"
IMAGE_B = "sample.local/mantid:B"

# as RunStore.sessions() gives them: newest first
SESSIONS = [
    {"session_id": "new", "label": "push · 3f2c9a4", "created_utc": "2026-12-15T10:00:00+00:00"},
    {"session_id": "old", "label": "Dummy script", "created_utc": "2026-12-01T16:44:19+00:00"},
]


def catalog(*runs):
    """A catalog with one row per (session, runner_image) run, repeats included."""
    return pd.DataFrame(runs, columns=["session", "runner_image"])


def test_one_row_per_batch_and_image_newest_batch_first():
    rows = run_set_rows(
        SESSIONS,
        catalog(("old", IMAGE_B), ("old", IMAGE_A), ("old", IMAGE_B), ("new", IMAGE_A), ("new", IMAGE_A)),
    )
    assert [(r["session"], r["image"]) for r in rows] == [
        ("new", "mantid@7bf359f"),
        ("old", "mantid:B"),  # a batch's images in the order its runs first use them
        ("old", "mantid@7bf359f"),
    ]
    assert rows[0] == {
        "key": f"new|{IMAGE_A}",
        "session": "new",
        "runner_image": IMAGE_A,
        "batch": "push · 3f2c9a4 · 2026-12-15",
        "created_utc": "2026-12-15T10:00:00+00:00",
        "image": "mantid@7bf359f",
    }


def test_runs_without_an_image_make_a_row_of_their_own():
    rows = run_set_rows(SESSIONS, catalog(("old", None), ("old", IMAGE_B), ("old", None)))
    assert [(r["runner_image"], r["image"]) for r in rows] == [("", "image not recorded"), (IMAGE_B, "mantid:B")]


def test_no_runs_no_rows():
    assert run_set_rows(SESSIONS, catalog()) == []
