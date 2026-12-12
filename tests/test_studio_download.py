import stat

import pytest

from reelcut.studio import download
from reelcut.studio.workspace import media_dir

FAKE = """#!/bin/sh
# Stands in for yt-dlp: the last argument is the link, the first -P the folder.
for a in "$@"; do url="$a"; [ "$a" = "-x" ] && audio=1; done
while [ "$1" != "-P" ]; do shift; done
dest="$2"
case "$url" in
  *private*) echo "WARNING: something minor"; echo "ERROR: [Instagram] abc: This reel is private"; exit 1 ;;
esac
if [ -n "$audio" ]; then
  echo "RSPROG  50.0%"; printf 'sound' > "$dest/Clip-abc.mp3"; echo "RSFILE $dest/Clip-abc.mp3"; exit 0
fi
echo "RSPROG  50.0%"; echo "RSPROG 100.0%"; echo "RSPROG  40.0%"; echo "RSPROG 100.0%"
printf 'video' > "$dest/Clip-abc.mp4"
echo "RSFILE $dest/Clip-abc.mp4"
"""


@pytest.fixture
def fake_ytdlp(tmp_path, monkeypatch):
    script = tmp_path / "fake-yt-dlp"
    script.write_text(FAKE)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(download, "BIN", str(script))


@pytest.mark.parametrize("url", ["https://www.instagram.com/reel/abc/", "https://youtube.com/shorts/abc",
                                 "https://m.youtube.com/watch?v=abc", "youtu.be/abc", " https://youtu.be/abc "])
def test_links_accepted(url):
    assert download.check_url(url).startswith("https://")


@pytest.mark.parametrize("url", ["", None, "https://example.com/v.mp4", "https://notyoutube.com/watch?v=a",
                                 "https://youtube.com.evil.net/watch?v=a", "file:///etc/passwd", "ftp://youtu.be/abc",
                                 "--exec=rm", "https://www.instagram.com/"])
def test_links_refused(url):
    with pytest.raises(download.DownloadError):
        download.check_url(url)


def test_command_ends_with_the_link_after_a_separator(tmp_path):
    cmd = download.command("https://youtu.be/abc", tmp_path)
    assert cmd[-2:] == ["--", "https://youtu.be/abc"] and "--no-playlist" in cmd and "--ignore-config" in cmd


def test_fetch_reports_progress_and_the_file(tmp_path, fake_ytdlp):
    seen, lines = [], []
    path = download.fetch("https://youtu.be/abc", tmp_path / "downloads", progress=seen.append, log=lines.append)
    assert path == tmp_path / "downloads/Clip-abc.mp4" and path.read_text() == "video"
    assert seen == sorted(seen) and seen[0] == 0.25 and 0.9 < seen[-1] < 1  # two downloads, each one half
    assert not any(line.startswith("RSPROG") for line in lines)


def test_fetch_gives_the_reason_it_failed(tmp_path, fake_ytdlp):
    with pytest.raises(download.DownloadError, match="This reel is private"):
        download.fetch("https://www.instagram.com/reel/private/", tmp_path / "downloads")


def test_fetch_without_ytdlp(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "BIN", "no-such-yt-dlp")
    with pytest.raises(download.DownloadError, match="isn't installed"):
        download.fetch("https://youtu.be/abc", tmp_path)


def test_download_route(client, studio, fake_ytdlp):
    status, data = client.post("/api/media/download", {"url": "https://youtu.be/abc"})
    assert status == 200 and data["job"]["kind"] == "download"
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done" and job["result"]["rel"] == "downloads/Clip-abc.mp4"
    assert (media_dir(studio) / "downloads/Clip-abc.mp4").is_file()


def test_download_route_failure_and_bad_link(client, fake_ytdlp):
    _, data = client.post("/api/media/download", {"url": "https://www.instagram.com/reel/private/"})
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "failed" and "private" in job["message"]
    status, data = client.post("/api/media/download", {"url": "https://example.com/x"})
    assert status >= 400 and "Instagram and YouTube" in data["errors"][0]


def test_audio_command_asks_for_an_mp3(tmp_path):
    cmd = download.command("https://youtu.be/abc", tmp_path, audio=True)
    assert cmd[cmd.index("--audio-format") + 1] == "mp3" and "-x" in cmd and "--merge-output-format" not in cmd
    assert "-x" not in download.command("https://youtu.be/abc", tmp_path)


def test_fetch_audio_is_one_download(tmp_path, fake_ytdlp):
    seen = []
    path = download.fetch("https://youtu.be/abc", tmp_path / "downloads", progress=seen.append, audio=True)
    assert path.name == "Clip-abc.mp3" and seen == [0.5]


def test_download_route_as_mp3(client, studio, fake_ytdlp):
    status, data = client.post("/api/media/download", {"url": "https://youtu.be/abc", "audio": True})
    assert status == 200 and data["job"]["kind"] == "download-mp3"
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done" and job["result"]["rel"] == "downloads/Clip-abc.mp3"
