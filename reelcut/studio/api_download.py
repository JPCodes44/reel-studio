"""Download boxes on the Reels page: an Instagram or YouTube link becomes an MP4 in the media folder's downloads/,
or with audio an MP3 of its sound."""

from __future__ import annotations

from typing import Any

from . import download, routes
from .routes import App
from .workspace import media_dir, media_rel


@routes.post("/api/media/download")
def media_download(app: App, body: dict[str, Any]) -> dict[str, Any]:
    url, audio = download.check_url(body.get("url")), bool(body.get("audio"))

    def work(job: Any) -> dict[str, Any]:
        path = download.fetch(url, media_dir(app.root) / download.FOLDER, progress=job.set_progress, log=job.write, audio=audio)
        return {"ok": True, "rel": media_rel(app.root, path), "message": path.name}

    return {"ok": True, "job": app.jobs.start("download-mp3" if audio else "download", url, work, download.TIMEOUT_S).view()}
