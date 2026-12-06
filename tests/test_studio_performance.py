import datetime as dt

import pytest

from reelcut.cli import main
from reelcut.studio import performance
from reelcut.studio.performance import LogEntry, append, best_slots, hook_of, latest, load_log, make_entry
from reelcut.studio.schedule import ScheduleEntry, save_schedule
from reelcut.studio.spec import ReelSpec, save_spec

NOW = dt.datetime(2026, 12, 6, 12, 0)


def make_reel(root, slug="demo"):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               texts=[{"text": "Late text", "at": 5.0}, {"text": "Hook\nline", "at": 0.5}],
                               post={"caption": "Caption"}), revision=False)


def entry(slug="demo", platform="tiktok", views=100, posted_at=None, hook=""):
    return LogEntry(slug=slug, platform=platform, views=views, date="2026-12-06", posted_at=posted_at, hook=hook)


def test_log_and_latest(studio):
    append(studio, entry(views=100))
    append(studio, entry(platform="youtube", views=40))
    append(studio, entry(views=250))  # newer numbers for the same post
    rows = latest(load_log(studio))
    assert sorted((r.platform, r.views) for r in rows) == [("tiktok", 250), ("youtube", 40)]


def test_bad_lines_are_skipped(studio):
    path = performance.log_path(studio)
    path.write_text('not json\n{"slug": "demo"}\n\n' + entry().model_dump_json() + "\n")
    assert [e.views for e in load_log(studio)] == [100]


def test_log_entry_checks():
    with pytest.raises(ValueError):
        entry(views=-1)
    with pytest.raises(ValueError):
        LogEntry(slug="demo", platform="tiktok", views=1, date="yesterday")


def test_hook_of():
    assert hook_of(ReelSpec(title="t", texts=[{"text": "Late", "at": 5.0}, {"text": "Big\n hook", "at": 0.5}])) == "Big hook"
    assert hook_of(ReelSpec(title="t", texts=[{"text": "Late", "at": 5.0}], post={"caption": "First line\nmore"})) == "First line"
    assert hook_of(ReelSpec(title="t")) == ""


def test_make_entry_reads_the_reel_and_the_schedule(studio):
    make_reel(studio)
    save_schedule(studio, [
        ScheduleEntry(slug="demo", platforms=["tiktok"], when="2026-12-01T19:00", status="posted"),
        ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-01T09:00", status="queued"),  # future
        ScheduleEntry(slug="demo", platforms=["youtube"], when="2026-12-02T09:00", status="posted"),
    ])
    e = make_entry(studio, "demo", 500, likes=20, clock=lambda: NOW)
    assert (e.platform, e.views, e.likes, e.date) == ("tiktok", 500, 20, "2026-12-06")
    assert (e.posted_at, e.hook, e.title) == ("2026-12-01T19:00", "Hook line", "Demo reel")
    assert make_entry(studio, "demo", 5, platform="facebook", clock=lambda: NOW).posted_at is None
    with pytest.raises(ValueError, match="no reel named nope"):
        make_entry(studio, "nope", 1)


def test_best_slots():
    rows = [entry(slug="a", views=1000, posted_at="2026-12-01T19:00"), entry(slug="b", views=800, posted_at="2026-12-02T19:30"),
            entry(slug="c", views=100, posted_at="2026-12-03T09:00"), entry(slug="d", views=300, posted_at="2026-12-04T12:30")]
    assert best_slots(rows) == ["19:00", "12:00", "09:00"]
    assert best_slots(rows, n=1) == ["19:00"]
    assert best_slots(rows[:2] + [entry(slug="e")]) == []  # only two posts have a posting time


def test_suggest_slots_falls_back_to_settings(studio):
    assert performance.suggest_slots(studio) == (["09:00", "12:30", "19:00"], "settings")
    for i, hour in enumerate((9, 12, 19)):
        append(studio, entry(slug=f"r{i}", views=100 * (i + 1), posted_at=f"2026-12-0{i + 1}T{hour:02d}:00"))
    assert performance.suggest_slots(studio) == (["19:00", "12:00", "09:00"], "performance")


def test_log_command(studio, capsys):
    make_reel(studio)
    assert main(["log", "demo", "1200", "--likes", "30", "--date", "2026-12-05"]) == 0
    assert "Logged 1200 views for demo on tiktok" in capsys.readouterr().out
    (e,) = load_log(studio)
    assert (e.platform, e.views, e.likes, e.date) == ("tiktok", 1200, 30, "2026-12-05")
    assert main(["log", "demo", "lots"]) == 1
    assert main(["log", "nope", "5"]) == 1
