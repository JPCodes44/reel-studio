"""`reelcut mcp`: Reel Studio as an MCP server (JSON-RPC over stdin/stdout, standard library only).

Three kinds of tools, together everything the app does:
  - one per window route (ROUTES below; a test fails when a route has no entry), sent to the running
    Reel Studio over HTTP so the open window, its jobs and its lock stay the one owner of the workspace.
    With no Reel Studio running, the same server is started inside this process.
  - one per `reelcut` command (cli_*), made from the argument parser, so new commands and flags appear by themselves.
  - the open window itself (ui_*): pages, selection, playback, and any control by CSS selector.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

PROTOCOL = "2025-06-18"
MAX_TEXT = 200_000
CLI_TIMEOUT_S = 3600
CLI_SKIP = {"app", "mcp"}  # servers, not actions

S, N, I, B = {"type": "string"}, {"type": "number"}, {"type": "integer"}, {"type": "boolean"}
PLATFORM_LIST = {"type": "array", "items": S}
SLUG = {**S, "description": "the reel's name: its folder under reels/"}
REL = {**S, "description": "a file in the media folder, relative to it"}
BOARD = {**S, "description": "the storyboard's name: its folder under storyboards/"}
AGENT = {**S, "enum": ["claude", "codex"], "description": "which coding agent's terminal to open"}
WAIT = {**N, "description": "seconds to wait for the job to finish before answering (default 0: answer at once "
                            "with the running job; follow it with job_wait)"}


@dataclass(frozen=True)
class Route:
    name: str
    method: str
    path: str
    description: str
    props: dict[str, Any] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    job: bool = False  # starts a job: takes wait_seconds
    reply: str = "json"  # json, image (the bytes as a picture) or path (the file's place on disk)


def _r(name: str, method: str, path: str, description: str, props: dict[str, Any] | None = None,
       required: tuple[str, ...] = (), **kw: Any) -> Route:
    return Route(name, method, path, description, props or {}, required, **kw)


# Routes only the page itself uses: its command channel, and the media list as a script.
INTERNAL = {"/api/ui/next", "/api/ui/result", "/boot/media.js", "/api/ui/command", "/media/scrub"}

ROUTES: tuple[Route, ...] = (
    # ---- the app ----
    _r("ping", "GET", "/api/ping", "Is Reel Studio answering."),
    _r("theme", "GET", "/api/theme", "The window's colors (from the desktop theme)."),
    _r("modal_usage", "GET", "/api/modal", "Modal spend this month against the monthly credit (the header's meter).",
       {"refresh": {"type": "boolean", "description": "Ask Modal now instead of using the last answer."}}),
    _r("higgsfield_credits", "GET", "/api/higgsfield", "Higgsfield credits left this month (the header's meter): plan, balance, "
       "allotment (the month's subscription grant), spent since it, left, fraction_left, and when it resets. connected is "
       "false with no Higgsfield sign-in on this computer; error says why the numbers couldn't be read.",
       {"refresh": {**B, "description": "ask Higgsfield now instead of reusing the last two minutes' answer"}}),
    _r("jobs_list", "GET", "/api/jobs", "Every job (render, download, transcribe, silences, sending) with status and progress."),
    _r("job_get", "GET", "/api/job", "One job: status (running, done, failed), progress, message, result.", {"id": S}, ("id",)),
    # ---- reels ----
    _r("reels_list", "GET", "/api/reels", "Every reel, newest first: slug, title, platform, status (draft, linted, rendered, "
       "scheduled, posted, broken), error and warning counts, whether it changed since its render, and the path of its video."),
    _r("reel_get", "GET", "/api/reel", "One reel in full: its spec (clips, texts, overlays, captions, music, look, post), "
       "lint issues, caption text, safe zone, video and poster.", {"slug": SLUG}, ("slug",)),
    _r("reel_new_from_media", "POST", "/api/reel/new", "Starts a reel from one media file: the whole video, or the cut of "
       "a .reel project. Returns the new slug. (An empty named reel: cli_new.)", {"file": REL}, ("file",)),
    _r("reel_set_spec", "POST", "/api/reel/spec", "Replaces a reel's whole spec, validated first; the old one is kept as a "
       "revision. Read it with reel_get, change it, send it back. With create, makes a reel that doesn't exist yet.",
       {"slug": SLUG, "spec": {"type": "object"}, "create": B}, ("slug", "spec")),
    _r("reel_patch", "POST", "/api/reel/patch", "Changes one field of a reel, as the inspector does. path is dotted: title, "
       "look, post.caption, post.hashtags, post.first_comment, captions.y|style|source, texts.N.text|at|duration|x|y|size|"
       "color|entrance|style, clips.N.start|end|speed|zoom|pan_x|pan_y|volume|transition|transition_seconds, "
       "overlays.N.at|duration|start|x|y|scale, music.volume|start|duck. Anything else: reel_set_spec.",
       {"slug": SLUG, "path": S, "value": {}}, ("slug", "path", "value")),
    _r("reel_clips", "POST", "/api/reel/clips", "Edits the timeline. op add: file (media file) or reel (another reel's "
       "rendered video), optional index. op move: from, to. op remove: index. op trim: index, start, end (source seconds). "
       "op split: index, at (source seconds). Clip indexes start at 0.",
       {"slug": SLUG, "op": {**S, "enum": ["add", "move", "remove", "trim", "split"]}, "file": REL,
        "reel": {**S, "description": "slug of a rendered reel to add as a clip"}, "index": I, "from": I, "to": I,
        "start": N, "end": N, "at": N}, ("slug", "op")),
    _r("reel_music", "POST", "/api/reel/music", "Makes a sound in the media folder (an MP3, say) the reel's music, keeping the "
       "volume and ducking it had. Without file, takes the music off.", {"slug": SLUG, "file": REL}, ("slug",)),
    _r("reel_render", "POST", "/api/reel/render", "Renders a reel to out/reel.mp4 (draft: 540x960 out/draft.mp4, faster). A job.",
       {"slug": SLUG, "draft": B}, ("slug",), job=True),
    _r("reel_transcribe", "POST", "/api/reel/transcribe", "Word timestamps for a reel's clips (words.json), for captions. A job.",
       {"slug": SLUG, "force": {**B, "description": "transcribe media that already has words again"}}, ("slug",), job=True),
    _r("reel_revise_with_agent", "POST", "/api/reel/agent", "Opens Claude Code or Codex in a terminal to revise a reel "
       "from a note.", {"slug": SLUG, "agent": AGENT, "note": S}, ("slug",)),
    _r("reel_new_with_agent", "POST", "/api/agent", "Opens Claude Code or Codex in a terminal to make a new reel from a brief.",
       {"task": {**S, "enum": ["new"]}, "brief": S, "agent": AGENT}, ("task",)),
    _r("reel_open_folder", "POST", "/api/reel/open", "Opens the reel's output folder in the file manager.", {"slug": SLUG}, ("slug",)),
    # ---- media ----
    _r("media_list", "GET", "/api/media", "The media folder: every video, photo, sound and .reel project with duration, "
       "size, words and silences found; plus the whisper model in use. filter and limit narrow the answer.",
       {"filter": {**S, "description": "only files whose path contains this"}, "limit": I}),
    _r("media_thumbnail", "GET", "/thumb", "A media file's thumbnail, as a picture.", {"rel": REL}, ("rel",), reply="image"),
    _r("media_file_path", "GET", "/media/file", "Where a media video, photo or sound is on disk (the page plays it from there).",
       {"rel": REL}, ("rel",), reply="path"),
    _r("media_peaks", "GET", "/api/media/peaks", "A media file's sound as waveform peaks (the timeline's audio row).",
       {"rel": REL}, ("rel",)),
    _r("media_download", "POST", "/api/media/download", "Downloads an Instagram or YouTube link as an MP4 into downloads/ "
       "in the media folder; with audio, only its sound, as an MP3. A job; its result names the file.",
       {"url": S, "audio": {**B, "description": "true: save only the sound, as an MP3"}}, ("url",), job=True),
    _r("media_transcribe", "POST", "/api/media/transcribe", "Word timestamps for one media file. A job.", {"rel": REL}, ("rel",), job=True),
    _r("media_silences", "POST", "/api/media/silences", "Finds the silences in a media file (<file>.silences.json). A job.",
       {"rel": REL, "threshold_db": {**N, "description": "-80..-5, default -35"},
        "min_silence": {**N, "description": "shortest silence in seconds, 0.1..5, default 0.4"}}, ("rel",), job=True),
    _r("media_open_folder", "POST", "/api/media/open", "Opens the media folder in the file manager."),
    _r("whisper_settings", "POST", "/api/settings/whisper", "Sets the whisper model file (empty: the one found by itself) "
       "and language.", {"model": S, "language": S}),
    # ---- storyboards ----
    _r("storyboards_list", "GET", "/api/storyboards", "Every storyboard (a reel planned scene by scene), newest change first: "
       "slug, title, scene count."),
    _r("storyboard_get", "GET", "/api/storyboard", "One storyboard: title, setup (the whole reel: idea, why, audience, "
       "hook, ending, where, look, tone, avoid, format, resolution (480p, 720p, 1080p or 4k), reference: the reel whose format this one takes, {url, title, by, poster, page, original} or null (watch url before making anything), its reference images, and characters with id, name, text, images), "
       "skills (the names of its ticked style skills: read each one's SKILL.md, from storyboard_skills, before making it), scenes (id, text: what happens, then length, camera, who, where, says, sound, onscreen, ai: true when the scene is left for the AI to imagine, and images), music (file, name), remix (the Remix page: the reference reel remade with Higgsfield Genjutsu; mode motion, swap or style, resolution, part, who, background, lighting, voice, style, keep, avoid, and images: the characters or objects to put in) and dir, its folder on disk; a scene's photos are in <dir>/images/ and the music in <dir>/music/.", {"slug": BOARD}, ("slug",)),
    _r("storyboard_new", "POST", "/api/storyboard/new", "Makes a storyboard with one empty scene. Returns its slug.", {"title": S}),
    _r("storyboard_save", "POST", "/api/storyboard/save", "Replaces a storyboard's title, scenes and, when given, setup and remix. Read it with "
       "storyboard_get, change it, send it back. A new scene needs a fresh id (lowercase letters and digits); images must "
       "be names already in the storyboard, and photos no scene uses any more are removed.",
       {"slug": BOARD, "title": S, "scenes": {"type": "array", "items": {"type": "object"}}, "setup": {"type": "object"}, "remix": {"type": "object"},
        "skills": {"type": "array", "items": S, "description": "names from storyboard_skills; given, they replace the ticked style skills and are turned on for Claude and Codex"}}, ("slug", "title", "scenes")),
    _r("storyboard_skills", "GET", "/api/storyboard/skills", "The style skills a storyboard can ask for (a script formula, a look, "
       "a production workflow): name, label, group, the line each adds to the storyboard's text, the path of its SKILL.md, and which "
       "of claude and codex have it turned on."),
    _r("storyboard_skills_open_folder", "POST", "/api/storyboard/skills/open", "Opens the folder the style skills are kept in; "
       "a folder with a SKILL.md added there becomes one more skill to tick."),
    _r("storyboard_trends", "GET", "/api/storyboard/trends", "Trending reel formats to use as a storyboard's reference reel, from MakeViral's "
       "free public template list (nothing is generated or charged): slug, name, summary, rank (1 = most used in the last two weeks), "
       "video (an mp4 to watch), poster, seconds, page, and creator and original (the reel the format comes from) when known. "
       "query searches by words; without it the most used come first. At most 50, and there is no second page. To use one, save it as "
       "setup.reference {url: its video, title: its name, by: creator, poster, page, original} with storyboard_save.",
       {"query": S, "limit": I}),
    _r("storyboard_creators", "GET", "/api/storyboard/creators", "The saved Instagram creators whose reels can be browsed as reference reels, "
       "and connected: whether creator lookup is set up on this computer.", {}),
    _r("storyboard_creators_edit", "POST", "/api/storyboard/creators", "Adds an Instagram creator to the saved list (a user name, @name or profile link; "
       "only business and creator accounts can be read), or with remove: true takes one off.",
       {"username": S, "remove": {"type": "boolean"}}, ("username",)),
    _r("storyboard_creator_reels", "GET", "/api/storyboard/creator", "One Instagram creator's recent reels, newest first, read with Instagram's official "
       "Business Discovery: url (the reel's page: what to save as a storyboard's setup.reference.url), video (a playable address that expires, or empty), "
       "poster, caption, views, likes, comments, posted. after takes the last answer's cursor for older ones; answers are reused for 30 minutes "
       "unless fresh is 1 (about 200 lookups an hour are allowed).",
       {"username": S, "after": S, "fresh": {**S, "enum": ["1"]}}, ("username",)),
    _r("storyboard_attach", "POST", "/api/storyboard/attach", "Copies an image from ~/Pictures or ~/Downloads into a "
       "storyboard and adds it to a scene, a character or the setup.",
       {"slug": BOARD, "scene": {**S, "description": "the id of the scene or character, refs for the setup's own reference photos, or remix for the Remix page's photos"}, "source": {**S, "enum": ["pictures", "downloads"]},
        "rel": {**S, "description": "the image, relative to that folder"}}, ("slug", "scene", "source", "rel")),
    _r("storyboard_import_image", "POST", "/api/storyboard/import", "Adds a picture from the web to a scene, a character or the "
       "setup: the first of sources (http or https addresses, or data: URLs) that turns out to be a picture is downloaded "
       "into the storyboard.",
       {"slug": BOARD, "scene": {**S, "description": "the id of the scene or character, refs for the setup's own reference photos, or remix for the Remix page's photos"},
        "sources": {"type": "array", "items": S}}, ("slug", "scene", "sources")),
    _r("storyboard_delete", "POST", "/api/storyboard/delete", "Moves a storyboard to .trash/storyboards/ in the workspace.",
       {"slug": BOARD}, ("slug",)),
    _r("storyboard_library", "GET", "/api/storyboard/library", "The images under ~/Pictures and ~/Downloads (or with kind audio, the sounds under ~/Videos, ~/Music and ~/Downloads), newest added first, a page at a time.",
       {"kind": {**S, "enum": ["image", "audio"]}, "source": {**S, "enum": ["pictures", "downloads", "music", "videos"]}, "offset": I, "limit": I}),
    _r("storyboard_set_music", "POST", "/api/storyboard/music", "Sets the one music track of a storyboard: copies a sound "
       "from ~/Videos, ~/Music or ~/Downloads into it. Without source and rel, takes the music off.",
       {"slug": BOARD, "source": {**S, "enum": ["videos", "music", "downloads"]}, "rel": {**S, "description": "the sound, relative to that folder"}}, ("slug",)),
    _r("storyboard_trim_music", "POST", "/api/storyboard/music/trim", "Chooses the part of a storyboard's music the reel uses: "
       "start and end in seconds into the track. Without end, it runs to the end of the track. The file itself is not cut.",
       {"slug": BOARD, "start": N, "end": N}, ("slug",)),
    _r("storyboard_music_peaks", "GET", "/api/storyboard/music/peaks", "A storyboard's music as a waveform: peaks per second, "
       "0..100 levels, and the track's length in seconds.", {"slug": BOARD}, ("slug",)),
    _r("storyboard_music_path", "GET", "/api/storyboard/music/file", "Where a storyboard's music is on disk.", {"slug": BOARD}, ("slug",), reply="path"),
    _r("storyboard_library_audio_path", "GET", "/api/storyboard/audio", "Where a library sound is on disk.",
       {"source": {**S, "enum": ["videos", "music", "downloads"]}, "rel": S}, ("source", "rel"), reply="path"),
    _r("storyboard_library_thumbnail", "GET", "/api/storyboard/thumb", "A library image's thumbnail, as a picture.",
       {"source": {**S, "enum": ["pictures", "downloads"]}, "rel": S}, ("source", "rel"), reply="image"),
    _r("storyboard_image_path", "GET", "/api/storyboard/image", "Where a scene's photo is on disk.",
       {"slug": BOARD, "name": S}, ("slug", "name"), reply="path"),
    # ---- schedule and posting ----
    _r("schedule_get", "GET", "/api/schedule", "A week of planned and sent posts from start (YYYY-MM-DD, default today), "
       "the suggested posting times, the next free one, and which ways of posting are set up.", {"start": S}),
    _r("schedule_add", "POST", "/api/schedule/add", "Plans a reel for a time. Nothing is sent yet.",
       {"slug": SLUG, "platforms": PLATFORM_LIST, "when": {**S, "description": "YYYY-MM-DDTHH:MM local (default: the next free posting time)"},
        "channel": {**S, "enum": ["direct", "postiz", "manual"]}, "note": S}, ("slug",)),
    _r("schedule_update", "POST", "/api/schedule/update", "Changes a planned post: when, platforms, note, channel, or status "
       "(planned or posted, to mark it by hand).",
       {"id": S, "when": S, "platforms": PLATFORM_LIST, "note": S, "channel": {**S, "enum": ["direct", "postiz", "manual"]},
        "status": {**S, "enum": ["planned", "posted"]}}, ("id",)),
    _r("schedule_delete", "POST", "/api/schedule/delete", "Removes a planned post, cancelling it where it is queued.", {"id": S}, ("id",)),
    _r("schedule_send_direct", "POST", "/api/schedule/direct", "PUBLISHES: sends a planned post straight to Instagram, at "
       "its time or now. A job. Only when the user asked for it to go out.", {"id": S, "now": B}, ("id",), job=True),
    _r("schedule_send_postiz", "POST", "/api/schedule/postiz", "PUBLISHES: sends a planned post through Postiz, at its time "
       "or now. A job. Only when the user asked for it to go out.", {"id": S, "now": B}, ("id",), job=True),
    _r("schedule_post_manually", "POST", "/api/schedule/manual", "For posting by hand: opens the reel's folder and returns "
       "its caption and first comment.", {"id": S}, ("id",)),
    # ---- settings and accounts ----
    _r("settings_get", "GET", "/api/settings", "Settings: default platforms, posting times, Postiz and the direct "
       "Instagram account. Keys and tokens are only hinted, never shown."),
    _r("settings_set", "POST", "/api/settings", "Changes settings. postiz: base_url, api_key, clear_key, channels, "
       "tiktok_method, tiktok_privacy, youtube_privacy. scheduler: url, key. Also default_platforms and slots (HH:MM list).",
       {"postiz": {"type": "object"}, "scheduler": {"type": "object"}, "default_platforms": PLATFORM_LIST,
        "slots": {"type": "array", "items": S}}),
    _r("postiz_channels", "POST", "/api/postiz/channels", "Asks Postiz which channels (accounts) it has."),
    _r("instagram_connect", "POST", "/api/direct/connect", "Checks an Instagram token with Instagram and keeps it for "
       "direct posting.", {"token": S}, ("token",)),
    _r("instagram_import_from_reelcut", "POST", "/api/direct/import", "Takes over the Instagram account and scheduler the old Reelcut uses."),
    _r("instagram_disconnect", "POST", "/api/direct/disconnect", "Forgets the direct Instagram account."),
    # ---- results ----
    _r("results_get", "GET", "/api/results", "The numbers: every logged post, totals, and what performs best."),
    _r("results_log", "POST", "/api/log", "Records a posted reel's numbers.",
       {"slug": SLUG, "views": I, "platform": S, "likes": I, "comments": I, "shares": I,
        "date": {**S, "description": "YYYY-MM-DD the numbers were read (default today)"}}, ("slug", "views")),
    # ---- workflows ----
    _r("workflows_list", "GET", "/api/workflows", "The prompt cards (Roblox stories and others) with their fields and options."),
    _r("workflow_render", "POST", "/api/workflows/render", "Fills a prompt card with values and returns the prompt.",
       {"id": S, "values": {"type": "object"}}, ("id",)),
    _r("workflow_run", "POST", "/api/workflows/run", "Fills a prompt card and opens Claude Code or Codex in a terminal with it.",
       {"id": S, "values": {"type": "object"}, "agent": AGENT}, ("id",)),
    # ---- the window ----
    _r("ui_state", "GET", "/api/ui/state", "What the open window shows: page, open dialog, toast, and on the Reels page the "
       "reel, tab, selected clip, playhead, playing or not, zoom and toggles. window_open tells whether a window is there."),
)

SEL = {**S, "description": "a CSS selector; the first visible match is used (find them with ui_snapshot or ui_query)"}


@dataclass(frozen=True)
class UiTool:
    name: str
    action: str
    description: str
    props: dict[str, Any] = field(default_factory=dict)
    required: tuple[str, ...] = ()


UI: tuple[UiTool, ...] = (
    UiTool("ui_navigate", "navigate", "Shows a page of the window.",
           {"view": {**S, "enum": ["reels", "schedule", "results", "media", "workflows", "storyboards"]}}, ("view",)),
    UiTool("ui_select_reel", "reels.select_reel", "Opens a reel on the Reels page.", {"slug": SLUG}, ("slug",)),
    UiTool("ui_reels_tab", "reels.tab", "Shows the Reels, the Media or the Audio list in the Reels page's side panel.",
           {"tab": {**S, "enum": ["reels", "media", "audio"]}}, ("tab",)),
    UiTool("ui_select_clip", "reels.select_clip", "Selects a clip on the timeline (-1: none) and moves the preview to it.",
           {"index": I}, ("index",)),
    UiTool("ui_playback", "reels.playback", "Plays or pauses the preview.",
           {"action": {**S, "enum": ["play", "pause", "toggle"]}}, ("action",)),
    UiTool("ui_seek", "reels.seek", "Moves the playhead to a time of the reel, in seconds.", {"seconds": N}, ("seconds",)),
    UiTool("ui_split_at_playhead", "reels.split", "Cuts the clip under the playhead in two, like the button."),
    UiTool("ui_reel_options", "reels.options", "Timeline zoom (1-20), the platform UI and safe zone overlays, and the Media filter.",
           {"zoom": N, "platform_ui": B, "safe_zone": B, "media_filter": S}),
    UiTool("ui_refresh", "reels.refresh", "Loads the open reel again from disk."),
    UiTool("ui_snapshot", "snapshot", "What a person could read and press right now: the open page's (or dialog's) text and "
           "every control with its id, classes and data- attributes, for ui_click and ui_set_value."),
    UiTool("ui_query", "query", "Describes the elements matching a CSS selector.", {"selector": S, "limit": I}, ("selector",)),
    UiTool("ui_click", "click", "Clicks any control of any page: a button, tab, row, card or link.", {"selector": SEL}, ("selector",)),
    UiTool("ui_set_value", "set_value", "Types into a field, picks an option, moves a slider or ticks a box, with the page "
           "reacting as if a person did.", {"selector": SEL, "value": {}}, ("selector", "value")),
    UiTool("ui_press_key", "press_key", "Presses a key in the window: ' ' plays or pauses, Delete removes the selected clip, "
           "Escape deselects. Goes to the focused element unless a selector is given.",
           {"key": S, "selector": SEL, "ctrl": B, "shift": B, "alt": B}, ("key",)),
    UiTool("ui_submit", "submit", "Submits a form of the page.", {"selector": SEL}, ("selector",)),
    UiTool("ui_reload", "reload", "Reloads the window's page (after the app's files changed)."),
)

INSTRUCTIONS = (
    "Reel Studio makes vertical reels from specs: each reel is reels/<slug>/spec.json in the workspace. "
    "Start with reels_list and reel_get. Edit with reel_clips, reel_patch or reel_set_spec, then reel_render "
    "(a job: pass wait_seconds or follow it with job_wait). cli_* tools are the `reelcut` commands "
    "(cli_frame renders one frame to check a look; cli_lint checks a spec). ui_* tools drive the open window; "
    "ui_state says whether one is open. Tools marked PUBLISHES post to real accounts: use them only when asked to post."
)


# ---- talking to Reel Studio ----
class Backend:
    """The running Reel Studio on 127.0.0.1:<port>; with none there, the same server inside this process."""

    def __init__(self, port: int) -> None:
        self.port = port
        self._own: Any = None
        self._lock = threading.Lock()

    def _start_own(self) -> None:
        from . import workspace
        from .app import make_server

        root = workspace.ensure()
        try:
            httpd, app = make_server(root, self.port)
        except OSError:  # the port is taken by something that isn't answering: any free one
            httpd, app = make_server(root, 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self._own, self.port = httpd, app.port

    def request(self, method: str, path: str, params: dict[str, Any], timeout: float = 120.0) -> tuple[int, str, bytes]:
        try:
            return self._once(method, path, params, timeout)
        except (ConnectionError, OSError):
            with self._lock:
                if self._own is None:
                    self._start_own()
            return self._once(method, path, params, timeout)

    def _once(self, method: str, path: str, params: dict[str, Any], timeout: float) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            headers = {"Host": f"127.0.0.1:{self.port}"}
            if method == "GET":
                query = urlencode({k: v for k, v in params.items() if v is not None})
                conn.request("GET", f"{path}?{query}" if query else path, headers=headers)
            else:
                headers.update({"X-RS": "1", "Content-Type": "application/json"})
                conn.request("POST", path, body=json.dumps(params), headers=headers)
            r = conn.getresponse()
            return r.status, r.getheader("Content-Type") or "", r.read()
        finally:
            conn.close()

    def json(self, method: str, path: str, params: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        status, _, raw = self.request(method, path, params, timeout)
        try:
            data = json.loads(raw)
        except ValueError:
            raise ToolError(f"Reel Studio answered HTTP {status}: {raw[:200].decode(errors='replace')}") from None
        if status >= 400 or data.get("ok") is False:
            raise ToolError("\n".join(str(e) for e in data.get("errors") or [f"HTTP {status}"]))
        return data


class ToolError(Exception):
    pass


def wait_job(backend: Backend, job_id: str, seconds: float) -> dict[str, Any]:
    end = time.monotonic() + max(0.0, seconds)
    while True:
        job = backend.json("GET", "/api/job", {"id": job_id})["job"]
        if job["status"] != "running" or time.monotonic() >= end:
            return job
        time.sleep(0.5)


# ---- the command line as tools ----
def _leaf_parsers(parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], argparse.ArgumentParser, str]]:
    out = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {a.dest: a.help or "" for a in action._choices_actions}
            for name, child in action.choices.items():
                if not prefix and name in CLI_SKIP:
                    continue
                nested = _leaf_parsers(child, (*prefix, name))
                out.extend(nested if nested else [((*prefix, name), child, helps.get(name, ""))])
    return out


def _cli_schema(action: argparse.Action) -> dict[str, Any]:
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        return {"type": "boolean"}
    kind = {int: "integer", float: "number"}.get(action.type, "string")  # type: ignore[arg-type]
    if getattr(action.type, "__name__", "") == "_seconds":
        kind = "number"
    elif getattr(action.type, "__name__", "") == "_width":
        kind = "integer"
    item: dict[str, Any] = {"type": kind}
    if action.choices:
        item["enum"] = list(action.choices)
    if isinstance(action, argparse._AppendAction) or action.nargs in ("*", "+"):
        return {"type": "array", "items": item}
    return item


def cli_tools() -> dict[str, dict[str, Any]]:
    from ..cli import build_parser

    tools: dict[str, dict[str, Any]] = {}
    for path, parser, text in _leaf_parsers(build_parser()):
        props: dict[str, Any] = {}
        required: list[str] = []
        actions = [a for a in parser._actions if not isinstance(a, argparse._HelpAction)]
        for a in actions:
            props[a.dest] = {**_cli_schema(a), **({"description": a.help} if a.help else {})}
            if not a.option_strings and a.nargs not in ("?", "*"):
                required.append(a.dest)
        publishes = path[0] == "post"
        tools["cli_" + "_".join(path)] = {
            "argv": list(path), "actions": actions,
            "description": f"`reelcut {' '.join(path)}`: {text or parser.description or ''}".strip()
                           + (" PUBLISHES to real accounts: only when the user asked for it to go out." if publishes else "")
                           + " Paths are as on the command line; returns what it printed.",
            "schema": {"type": "object", "properties": props, "required": required, "additionalProperties": False},
        }
    return tools


def cli_argv(tool: dict[str, Any], args: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    positional: list[str] = []
    for a in tool["actions"]:
        value = args.get(a.dest)
        if value is None:
            continue
        if not a.option_strings:
            positional.extend(str(v) for v in value) if isinstance(value, list) else positional.append(str(value))
        elif isinstance(a, argparse._StoreTrueAction):
            if value:
                flags.append(a.option_strings[-1])
        elif isinstance(value, list):
            for v in value:
                flags.extend([a.option_strings[-1], str(v)])
        else:
            flags.extend([a.option_strings[-1], str(value)])
    return [*tool["argv"], *flags, "--", *positional] if positional else [*tool["argv"], *flags]


def run_cli(argv: list[str]) -> tuple[str, bool]:
    try:
        done = subprocess.run([sys.executable, "-c", "import sys; from reelcut.cli import main; sys.exit(main())", *argv],
                              capture_output=True, text=True, timeout=CLI_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return f"reelcut {' '.join(argv)} did not finish within {CLI_TIMEOUT_S} s", True
    text = "\n".join(part for part in (done.stdout.strip(), done.stderr.strip()) if part)
    return text or ("done" if done.returncode == 0 else f"exit code {done.returncode}"), done.returncode != 0


# ---- the server ----
class Server:
    def __init__(self, port: int) -> None:
        self.backend = Backend(port)
        self.routes = {r.name: r for r in ROUTES}
        self.ui = {u.name: u for u in UI}
        self.cli = cli_tools()

    def tools(self) -> list[dict[str, Any]]:
        out = []
        for r in ROUTES:
            props = {**r.props, **({"wait_seconds": WAIT} if r.job else {})}
            tool: dict[str, Any] = {"name": r.name, "description": r.description,
                                    "inputSchema": {"type": "object", "properties": props, "required": list(r.required)}}
            if r.method == "GET":
                tool["annotations"] = {"readOnlyHint": True}
            out.append(tool)
        out.append({"name": "job_wait", "description": "Waits for a job to finish (up to timeout seconds, default 600) and returns it.",
                    "inputSchema": {"type": "object", "properties": {"id": S, "timeout": N}, "required": ["id"]},
                    "annotations": {"readOnlyHint": True}})
        for u in UI:
            out.append({"name": u.name, "description": u.description + " Needs the Reel Studio window open.",
                        "inputSchema": {"type": "object", "properties": u.props, "required": list(u.required)}})
        for name, t in self.cli.items():
            out.append({"name": name, "description": t["description"], "inputSchema": t["schema"]})
        return out

    def call(self, name: str, args: dict[str, Any]) -> list[dict[str, Any]]:
        if name == "job_wait":
            return _text(wait_job(self.backend, str(args.get("id", "")), float(args.get("timeout", 600))))
        if name in self.ui:
            u = self.ui[name]
            _require(u.required, args)
            return _text(self.backend.json("POST", "/api/ui/command", {"action": u.action, "args": args}))
        if name in self.cli:
            _require(self.cli[name]["schema"]["required"], args)
            text, failed = run_cli(cli_argv(self.cli[name], args))
            if failed:
                raise ToolError(text)
            return [{"type": "text", "text": text[:MAX_TEXT]}]
        if name not in self.routes:
            raise ToolError(f"there is no tool {name}")
        return self._route(self.routes[name], dict(args))

    def _route(self, r: Route, args: dict[str, Any]) -> list[dict[str, Any]]:
        _require(r.required, args)
        wait = float(args.pop("wait_seconds", 0) or 0)
        if r.reply == "path":
            from . import workspace

            self.backend.json("GET", "/api/ping", {})
            path = workspace.media_path(workspace.ensure(), str(args["rel"]))
            if not path.is_file():
                raise ToolError(f"media/{args['rel']} doesn't exist")
            return _text({"ok": True, "path": str(path)})
        if r.reply == "image":
            status, ctype, raw = self.backend.request("GET", r.path, args)
            if status != 200 or not ctype.startswith("image/"):
                raise ToolError(_error_text(raw, status))
            return [{"type": "image", "data": base64.b64encode(raw).decode(), "mimeType": ctype}]
        narrow = {k: args.pop(k, None) for k in ("filter", "limit")} if r.name == "media_list" else {}
        data = self.backend.json(r.method, r.path, args, timeout=900.0)
        if r.name == "media_list":
            data.pop("sidebar", None), data.pop("sounds", None)  # the same files again, shaped for the page
            q = str(narrow["filter"] or "").lower()
            files = [f for f in data["files"] if q in str(f.get("rel", "")).lower()]
            data["total"], data["files"] = len(files), files[:int(narrow["limit"])] if narrow["limit"] else files
        if r.job and wait > 0 and isinstance(data.get("job"), dict):
            data["job"] = wait_job(self.backend, data["job"]["id"], wait)
        return _text(data)

    # ---- JSON-RPC ----
    def handle(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:  # a notification: nothing to answer
            return None
        try:
            if method == "initialize":
                asked = (msg.get("params") or {}).get("protocolVersion")
                result: dict[str, Any] = {"protocolVersion": asked if isinstance(asked, str) else PROTOCOL,
                                          "capabilities": {"tools": {}},
                                          "serverInfo": {"name": "reel-studio", "version": _version()},
                                          "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                params = msg.get("params") or {}
                args = params.get("arguments") or {}
                try:
                    if not isinstance(args, dict):
                        raise ToolError("arguments must be an object")
                    result = {"content": self.call(str(params.get("name")), args), "isError": False}
                except (ToolError, ValueError, OSError) as e:
                    result = {"content": [{"type": "text", "text": str(e) or type(e).__name__}], "isError": True}
            elif method in ("resources/list", "prompts/list"):
                result = {method.split("/")[0]: []}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
        except Exception as e:  # noqa: BLE001 - the connection must survive any one request
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"unexpected error: {e}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def _require(names: Any, args: dict[str, Any]) -> None:
    missing = [n for n in names if args.get(n) is None]
    if missing:
        raise ToolError(f"missing {', '.join(missing)}")


def _text(data: Any) -> list[dict[str, Any]]:
    text = json.dumps(data, ensure_ascii=False)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + f"\n… cut at {MAX_TEXT} characters of {len(text)}: ask for less (a filter, a limit, one item)"
    return [{"type": "text", "text": text}]


def _error_text(raw: bytes, status: int) -> str:
    try:
        return "\n".join(str(e) for e in json.loads(raw).get("errors") or [f"HTTP {status}"])
    except ValueError:
        return f"HTTP {status}"


def _version() -> str:
    from .. import __version__

    return __version__


def serve(port: int, stdin: Any = None, stdout: Any = None) -> None:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    server = Server(port)
    write = threading.Lock()

    def answer(msg: dict[str, Any]) -> None:
        reply = server.handle(msg)
        if reply is not None:
            with write:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()

    calls: list[threading.Thread] = []
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            with write:
                stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n")
                stdout.flush()
            continue
        if isinstance(msg, dict):
            # Each call on its own thread: a long render wait doesn't hold up the next question.
            if msg.get("method") == "tools/call":
                calls.append(threading.Thread(target=answer, args=(msg,), daemon=True))
                calls[-1].start()
                calls = [t for t in calls if t.is_alive()]
            else:
                answer(msg)
    for t in calls:  # the client hung up: let what it asked for finish
        t.join()
