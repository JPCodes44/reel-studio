# Reelcut in Python — design

Date: 2026-12-06
Status: approved in brainstorming, awaiting spec review

## Goal

Replace the C++/Qt/QML Reelcut (`~/reelcut`, ~16k lines C++, ~13k QML, ~1.3k JS) with a Python
rewrite, including a new UI, and make it the Reelcut that Omarchy launches. The C++ version is too
buggy: crashes and freezes, unreliable MCP automation, unreliable posting and scheduling, and a
preview that disagrees with export.

This is a **clean break**: new project format, new config location, new MCP API. A one-time
importer brings old projects and accounts across. Every existing feature is kept.

## Decisions

| Topic | Decision |
| --- | --- |
| UI toolkit | PySide6 Widgets + libmpv (python-mpv) for preview |
| Architecture | Pure core library + `reelcutd` daemon; UI and MCP are separate clients |
| Compatibility | Clean break, with `reelcut import` for old `.reel` files and `~/.config/reelcut` |
| Scope | All features: editor, posting + scheduler, stats, songs, Higgsfield, workflows, placeholders/remix, clip library, downloads |
| Runtime | uv venv pinned to Python 3.13 (system is 3.15, unsupported by PySide6 wheels) |
| Repo | `~/reelcut-py`; `~/reelcut` stays untouched as the fallback until cutover |

## Sub-projects (build order)

Each gets its own implementation plan.

1. **Core + headless export**: model, Commands/undo, timeline math, render graph, text rasterizer, importer, `reelcut export`.
2. **Daemon + MCP**: `reelcutd` (RPC, projects, job queue), `reelcut mcp`.
3. **Editor UI**: Edit page: preview, timeline, inspector, social chrome, job tray, post dialog.
4. **Media services**: whisper, silence cutting, segmentation, downloads, clip library/inbox.
5. **Posting + scheduler**: IG/FB/YT/TikTok, accounts, scheduler DB, Convex sync, Schedule page.
6. **Extras**: Stats, Songs, Higgsfield, workflows, credits/Modal meters and their pages.
7. **Cutover**: side-by-side entry, import, skills/memories updated, launcher switch.

Sub-projects 1, 2 and 5 cover the parts that fail most today and come before most of the UI.

## 1. Structure and stack

```
reelcut/
  core/            no Qt, no side effects beyond explicit file writes
    model.py         dataclasses, schema v1 JSON, validation
    edits.py         Command types with apply/invert
    timeline.py      split, trim, speed, track placement, snapping
    render/          project → ffmpeg invocation; text rasterizer
    importer.py      old .reel + ~/.config/reelcut → new format
  daemon/
    server.py        JSON-RPC 2.0 on $XDG_RUNTIME_DIR/reelcut.sock + event stream
    projects.py      open projects, atomic save, backups, file lock
    jobs.py          persistent job queue (SQLite), child processes
    scheduler.py     due-post runner, reconciliation, Convex sync
  services/        posting, whisper, silence, segmentation, downloads, songs, higgsfield, stats, library
  mcp/             MCP stdio server mapped onto RPC
  ui/              PySide6 Widgets + libmpv
  workflows/       workflow prompt definitions (*.toml + templates)
  cli.py           reelcut [open|export|import|daemon|mcp]
```

Stack: PySide6, python-mpv, ffmpeg 9.1 (h264_nvenc on the RTX 5070), libass, whisper-cli, Pillow, numpy,
OpenCV (segmentation), httpx, yt-dlp, SQLite, the official `mcp` SDK, pytest and pytest-qt.

State: projects are `.reel` files next to the media. App state is in `~/.local/state/reelcut-py/`
(`reelcut.db`, `jobs/<id>.log`, `backups/`, `cache/`). Config and accounts are in
`~/.config/reelcut-py/`. Private prompt text is in `~/.config/reelcut-py/private/`, never in the repo.

Rules:
- The UI thread never runs ffmpeg, network calls or file scans. All slow work goes through the daemon.
- Every job is a child process with a timeout and a log file, and it survives UI restarts. On daemon
  start, jobs left `running` are resumed if their kind supports it, otherwise marked `failed` with a reason.
- The core is deterministic. The same project always produces the same render invocation.

## 2. Data model and edits

The `.reel` file is JSON with `"schema": 1`. Contents:

- **Stable ids** on every item (`clip_…`, `trk_…`, `txt_…`, `fx_…`, `ph_…`). Nothing is addressed by index.
- `tracks`: track 0 is the main sequence. Its clips butt together and each carries an optional
  transition (kind, seconds) into the next. Tracks 1..n are overlays, where each item has `start`, a box
  (`x`, `y`, `scale`, as fractions of the frame), its own clip fields and z-order by track order.
- Clip fields: `path`, `in`, `out`, `speed` (0.25–4), `zoom`, `pan_x`, `pan_y`, `audio`, `still`,
  `motion` (none/zoom/pan…), `body` effect plus amount, `grade` (wheels), `source` metadata (w, h, duration).
- `texts`: text, start/end, x/y, size, animation (none/fade/pop/slide), style (plain/fisheye + bulge),
  font, bold, italic, outline, shadow, no-shadow, letter spacing (+ default flag), thickness, align, colors.
- `effects`: kind (13 kinds), start, end, intensity, speed.
- `captions`: words (text, start, end), style (highlight/pop/bold/box), x, y, scale, auto-position.
- `music`: path, volume, offset, duck.
- `look`: filter + amount, exposure, contrast, saturation, temperature, LUT path, grade wheels.
- `post`: caption, hashtags, platform preview, per-platform title.
- `placeholders`: shot list, per-shot refilm flag, chosen video, done state.
- `fps`: 30 by default, 60 allowed. The output frame is always 1080×1920.
- Media paths are stored relative to the `.reel` file, with an absolute fallback.

Values outside their documented ranges are rejected with a clear error and never clamped silently.

**Commands**: every change is a typed Command (`AddClips`, `SplitClip`, `TrimClip`, `MoveItem`,
`SetProps(id, {...})`, `AddText`, `RemoveItem`, `SetCaptions`, `SetLook`, …) with `apply(project)` and
`invert(project)`. One undo history per open project, shared by UI and MCP. Several Commands can be
applied atomically as one undo step. After every apply:
- atomic save (write temp file + fsync + rename)
- a rolling backup (last 20 versions per project)
- a `project.changed` event listing the affected ids

**Importer**: `reelcut import old.reel [new.reel]` maps indexes to ids, and clips + layers + rows to tracks.
`reelcut import --config` copies IG/FB/YT/MiniMax/Modal/Higgsfield accounts, settings and schedule JSON
into the new config and database. Old files are never written.

## 3. Daemon API and MCP

JSON-RPC 2.0 over `$XDG_RUNTIME_DIR/reelcut.sock`, started by systemd user socket activation
(`reelcut.socket` / `reelcut.service`), or spawned by any client if it isn't running.

Namespaces:
- `project.*`: open, create, close, get (whole or by id), apply (list of Commands), undo, redo, list_open
- `media.*`: probe, frame (PNG of the composed frame at t, rendered by the export graph), waveform, thumbnails
- `jobs.*`: start(kind, args), get, list, cancel, log. Kinds: export, export_photos, transcribe,
  cut_silences, segment, download, song, higgsfield, upload, stats_fetch
- `post.*`: validate, publish(targets, file, text, when?), scheduled.list/cancel/reschedule/retry,
  accounts.list/connect/disconnect/test
- `schedule.*` (daily plan, slots, placeholders), `stats.*`, `library.*`, `settings.*`, `workflows.*`
- `events.subscribe`: project.changed, job.progress, job.done, post.status

Errors are typed (`not_found`, `invalid`, `conflict`, `busy`, `auth`, `upstream`, `timeout`) and carry
a human-readable message. Each call has a server-side deadline (default 10 s). Anything longer is a job.

**MCP** (`reelcut mcp`, stdio, about 40 tools): project_open/create/get, edit (Commands, the same schema
as the UI), undo, redo, preview_frame, probe, job_start/status/cancel/log, post_validate, publish,
scheduled_*, accounts_*, schedule_*, stats_*, library_*, workflows_*. Results say `done` or
`queued` with a job id. `publish` requires `confirm: true`. MCP never needs the UI to be running.

The UI keeps a local mirror of each open project, patches it from events, and resyncs after reconnecting.

## 4. Export and preview

There is one render path for preview, still frames and export.

`core/render` builds an ffmpeg invocation:
- Track 0: trim, setpts for speed, framing (cover + zoom + pan, slow zoom/pan on stills), joined with
  `concat` at cuts and `xfade` for the 15 transitions.
- Overlay tracks: scale, then `overlay` with `enable=between()`, in z-order.
- Look: grade + filter + LUT through `lut3d` (tetrahedral), exposure/contrast/saturation/temperature.
- Effects: one filter chain per kind, switched on with `enable`.
- Body effects: a mask video per clip from the segmentation job (cached by content hash), composited in.
- Text and captions: one generated ASS subtitle file drawn by libass (`ass` filter). It holds the four
  caption styles and plain text with font, bold, italic, outline, shadow, spacing, thickness, box,
  alignment and the fade/pop/slide entrances. Fisheye text, which ASS can't bend, is rendered by a
  Python rasterizer (Pillow + numpy) as a transparent PNG and overlaid with alpha fades. Preview
  uses the same graph, so preview and export still share one render path.
- Audio: clip and overlay audio, music with `sidechaincompress` ducking, `loudnorm` I=-14 TP=-1.5
  LRA=11, resampled to 48 kHz.
- Output: 1080×1920 at the project fps, h264_nvenc (falling back to libx264 if NVENC fails), AAC.
  Photo export: one 1080×1920 JPG per slide.

Preview: the timeline is split into ~2 s segments, each keyed by a hash of every input that affects it.
Dirty segments re-render in the background as 540×960 NVENC proxies with the same graph. mpv plays the
segments as a gapless EDL. While a segment is updating, an exact `media.frame` still is shown with a
marker. Drags on text, captions or framing draw a live Qt outline over mpv, and the segment
re-renders when the drag ends.

Errors: the graph is validated before ffmpeg runs (missing media, empty timeline, bad values). stderr
goes to the job log, and the last ffmpeg error line is returned in the job result. An export that
produces no file, or the wrong duration, is a failure.

## 5. Services

All services are plain modules called from daemon jobs. Every HTTP request has a timeout.

**Posting**: instagram, facebook and youtube each implement `validate`, `publish` and `status`.
- Resumable uploads (YouTube resumable upload, Meta chunked upload). Retries with backoff cover only
  network errors and 5xx. Auth and validation errors fail at once with the platform's own message.
- One job per platform, so one platform failing doesn't block the others.
- Facebook Reels: 3–90 s, scheduled 10 min–29 days ahead. YouTube Shorts: up to 3 min, `#Shorts` appended.
- TikTok: export, open the upload page, copy the caption to the clipboard.
- Tokens are in `~/.config/reelcut-py/accounts.json` (mode 600). A failed refresh shows a "reconnect" status.

**Scheduler**: a SQLite `scheduled_posts` table with states
`scheduled → publishing → published | failed`, and every transition timestamped.
- Facebook and YouTube are scheduled natively: the daemon stores the remote id and polls status.
- Instagram uses the existing Convex backend (`~/reelcut/scheduler`, unchanged), synced by the daemon.
- Reconciliation runs at start and every 5 minutes. Anything in `publishing` for more than 30 minutes
  is checked against the platform and resolved. Failures raise a desktop notification.
- Daily plans, slots, placeholders and schedule videos are stored in the same database.

**Other job kinds**: whisper-cli transcription with word timestamps, silence cutting (`silencedetect`),
OpenCV segmentation masks, yt-dlp downloads, the clip library/inbox (folder scan + SQLite index), songs
(ACE-Step on Modal with generate/cover/extend/repaint, MiniMax with generate/cover), Higgsfield, stats
fetch (every few hours, into SQLite), and Modal usage/credits.

**Workflows**: Town, Viral Roblox, BlockFrame, Carousel, Render and Song prompt builders become
`workflows/*.toml` with templates, filled in by the daemon. BlockFrame's private text is loaded from
`~/.config/reelcut-py/private/`.

## 6. UI

A main window with a left nav: Edit, Schedule, Stats, Songs, Workflows, Library, Settings.

- **Edit**: mpv preview with a toggleable social chrome and safe-zone overlay for each platform.
  The inspector depends on the selection (clip, text, captions, effect, look, music, post). The
  timeline is a `QGraphicsView` with tracks, trim handles, snapping, Ctrl+scroll zoom and drag between
  tracks. Every shortcut from the current README is kept.
- **Job tray**: progress, cancel and "open log" for every job.
- **Post dialog**: validate, then publish. Natural-language scheduling (`tomorrow 9am`, `fri 18:30`),
  per-platform checks shown before posting.
- Theme colours are read from the current Omarchy theme.
- An uncaught exception shows a dialog with a copyable traceback. Reopening the window resyncs from
  the daemon, and no work is lost.

## Testing

- Core: unit tests for every Command (apply then invert gives back the original), timeline math,
  validation, the importer against real old `.reel` files, golden filtergraphs.
- Render: smoke renders of tiny synthetic clips checking duration, streams and loudness, plus SSIM
  against reference frames for each transition, effect, look and text style.
- Daemon: RPC contract tests, crash/restart recovery, cancellation, a killed-mid-upload case.
- Services: recorded HTTP fixtures (no live posting in tests), scheduler state machine including
  stuck-in-publishing.
- MCP: end-to-end create → edit → export → probe.
- UI: pytest-qt smoke tests for each page, plus a screenshot check of Edit.

## Cutover

1. Side by side: a "Reelcut (Python)" desktop entry. The C++ build stays the default.
2. `reelcut import` for projects and `reelcut import --config` for accounts and schedules.
3. Update the skills and memories that call `mcp__reelcut__*` (remix pipeline, town/Roblox,
   BlockFrame, carousel) to the new tools, and register the new MCP server.
4. Switch `~/.local/share/applications/reelcut.desktop` and `~/.local/bin/reelcut` to the Python
   version. The C++ build stays available as `reelcut-legacy`.

## Out of scope

- Album artwork generation (not in the current app).
- Changes to the Convex scheduler backend.
- Packaging for other distributions.
