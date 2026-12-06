import pytest

from reelcut.studio import results
from reelcut.studio.performance import LogEntry, append, load_log
from reelcut.studio.spec import ReelSpec, save_spec


def row(slug, views, platform="tiktok", hook="", likes=0, posted_at=None):
    return LogEntry(slug=slug, platform=platform, views=views, likes=likes, date="2026-12-06", hook=hook,
                    title=slug.upper(), posted_at=posted_at)


@pytest.mark.parametrize("views,expected", [(2000, "winner"), (1999, "solid"), (800, "solid"), (799, "below par"),
                                            (400, "below par"), (399, "flop"), (0, "flop")])
def test_verdict_thresholds(views, expected):
    assert results.verdict(views, 1000) == expected


def test_verdict_edges():
    assert results.verdict(10, None) is None
    assert results.verdict(0, 0) == "solid" and results.verdict(5, 0) == "winner"


def test_no_verdicts_until_three_posts():
    two = [row("a", 100), row("b", 900)]
    assert results.median_views(two) is None
    assert {p["verdict"] for p in results.per_post(two)} == {None}


def test_per_post_verdicts():
    posts = [row("a", 100), row("b", 1000), row("c", 2500, platform="youtube")]
    by_slug = {p["slug"]: p for p in results.per_post(posts)}
    assert results.median_views(posts) == 1000
    assert (by_slug["a"]["verdict"], by_slug["b"]["verdict"], by_slug["c"]["verdict"]) == ("flop", "solid", "winner")
    assert by_slug["c"]["ratio"] == 2.5


def test_per_platform_and_per_reel():
    posts = [row("a", 100, likes=5), row("b", 300), row("a", 1000, platform="youtube", likes=50)]
    assert results.per_platform(posts) == [
        {"platform": "youtube", "posts": 1, "views": 1000, "avg_views": 1000, "likes": 50, "best": "a"},
        {"platform": "tiktok", "posts": 2, "views": 400, "avg_views": 200, "likes": 5, "best": "b"}]
    reels = results.per_reel(posts)
    assert [(r["slug"], r["views"], r["likes"], r["platforms"]) for r in reels] == [
        ("a", 1100, 55, ["tiktok", "youtube"]), ("b", 300, 0, ["tiktok"])]
    assert reels[0]["title"] == "A"


def test_top_hooks_are_unique_and_ranked():
    posts = [row("a", 100, hook="Same hook"), row("b", 900, hook="Same hook"), row("c", 500, hook="Other"), row("d", 50)]
    assert results.top_hooks(posts) == [{"hook": "Same hook", "slug": "b", "platform": "tiktok", "views": 900},
                                        {"hook": "Other", "slug": "c", "platform": "tiktok", "views": 500}]
    assert len(results.top_hooks(posts, n=1)) == 1


def test_summary_uses_the_latest_numbers(studio):
    append(studio, row("a", 100))
    append(studio, row("a", 700))
    s = results.summary(studio)
    assert [p["views"] for p in s["posts"]] == [700]
    assert s["needs"] == 2 and s["median"] is None
    assert (s["best_times"], s["best_times_source"]) == (["09:00", "12:30", "19:00"], "settings")


def test_results_api(client, studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo", platform="youtube", texts=[{"text": "Watch this", "at": 0.0}]), revision=False)
    status, data = client.post("/api/log", {"slug": "demo", "views": "1500", "likes": 40, "date": "2026-12-05"})
    assert status == 200 and data["entry"]["platform"] == "youtube" and data["entry"]["views"] == 1500
    assert data["entry"]["hook"] == "Watch this"
    assert load_log(studio)[0].likes == 40
    status, data = client.get("/api/results")
    assert status == 200 and data["reels"][0]["slug"] == "demo" and data["hooks"][0]["hook"] == "Watch this"
    assert client.post("/api/log", {"slug": "demo", "views": -3})[0] == 400
    assert client.post("/api/log", {"slug": "demo"})[0] == 400
    assert client.post("/api/log", {"slug": "nope", "views": 3})[0] == 400


def test_per_post_with_zero_median():
    posts = [row("a", 0), row("b", 0), row("c", 5)]
    by_slug = {p["slug"]: p for p in results.per_post(posts)}
    assert by_slug["c"]["verdict"] == "winner" and by_slug["c"]["ratio"] is None and by_slug["a"]["verdict"] == "solid"


def test_summary_survives_hand_edited_log_lines(client, studio):
    append(studio, row("a", 100))
    with (studio / "performance" / "log.jsonl").open("ab") as f:
        f.write(b'{"slug":"b","platform":"tiktok","views":5,"date":"2026-12-06","posted_at":"garbage"}\n')
        f.write(b'\xff\xfe not utf-8\n')
    append(studio, row("c", 300))
    s = results.summary(studio)
    assert sorted(p["slug"] for p in s["posts"]) == ["a", "c"]
    status, data = client.get("/api/results")
    assert status == 200 and len(data["posts"]) == 2
