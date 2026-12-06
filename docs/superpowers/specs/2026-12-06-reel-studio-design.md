# Reel Studio — design

Date: 2026-12-06
Status: approved direction (user: "AI writes, app previews", reuse the part-1 engine, "ok do")

Replaces the sub-projects 2-7 plan in `2026-12-06-reelcut-python-rewrite-design.md`. Sub-project 1
(the core model and the render engine) stays and is the renderer. The old C++ app is no longer
the reference for features: this is a new app built the way `~/CarouselStudio` works, for reels.

## Goal

A small local app for making vertical reels. Claude Code or Codex writes each reel as a validated
JSON spec. A deterministic Python renderer (the existing engine) turns it into an MP4. An app window
previews reels, shows problems, schedules and posts them, and logs results that feed back into what
the AI writes next. There is no drag-and-drop timeline.

```
context/*.md + performance/ ─► reel context ─► .context/pack.md ─► Claude/Codex writes reels/<slug>/spec.json
media/ ─► reelcut transcribe / silences ─► reels/<slug>/words.json ───────────────┘          │
                           reelcut lint ─► reelcut render ◄─────────────────────────────────┘
                                                 │
                 reels/<slug>/out/reel.mp4 + poster.jpg + caption.txt ─► Reel Studio window
                                                 │
                    post via Postiz ─► reelcut log <slug> <views> ─► next context pack learns from it
```

## Decisions

| Topic | Decision |
| --- | --- |
| Authoring | AI writes `reels/<slug>/spec.json`; the user gives feedback or makes small tweaks (text, timing numbers) in the window |
| Renderer | The part-1 engine: spec → `core.model.Project` → `export.export` / `render_frame` |
| Window | Like CarouselStudio: stdlib `ThreadingHTTPServer` on 127.0.0.1 + single-page UI, opened with `omarchy-webapp-install`, theme from the current Omarchy theme |
| Pages | Reels, Schedule, Results, Media (defaults chosen for the user), Workflows (user asked: all the Roblox prompts) |
| Posting | Postiz (public API), like CarouselStudio, for TikTok, Instagram, YouTube and Facebook; plus "copy caption + open file" for manual posting |
| Repo | `~/reelcut-py`, package `reelcut`, command `reelcut`; workspace (reels, media, context) at `~/ReelStudio` by default, overridable with `REELCUT_HOME` |
| Port | 8766 (CarouselStudio uses 8765) |

## Workspace layout (`~/ReelStudio`)

```
context/            brand.md, voice.md, what-works.md (user-written notes for the AI)
media/              source clips, music, images (any subfolders)
reels/<slug>/
  spec.json         the reel, written by the AI, validated by ReelSpec
  words.json        word timestamps from transcription (optional)
  out/reel.mp4      the render; out/poster.jpg; out/caption.txt
  revisions/        previous spec.json copies, one per save
performance/log.jsonl   one line per posted reel: slug, platform, views, likes, date
schedule.json       scheduled posts
settings.json       Postiz URL/key, channel ids, default platform (mode 600)
.context/pack.md    generated brief for the AI
```

## Reel spec (pydantic, schema 1)

An AI-friendly format, deliberately simpler than the engine's project file:

- `title`, `platform` (instagram|facebook|youtube|tiktok), `fps` (30 default)
- `clips`: ordered list of `{file, start, end, speed=1, zoom=1, pan_x=0, pan_y=0, transition?, volume=1}`;
  `file` is relative to `media/`; times in source seconds
- `overlays`: `{file, at, duration, x, y, scale}` picture-in-picture clips or images
- `texts`: `{text, at, duration, x, y, size, style (one of the engine's text styles), color, entrance}`
- `captions`: `{source: "words.json" | "none", style, y}` — burned-in word captions from the transcript
- `music`: `{file, start=0, volume, duck=true}` or null
- `look`: name from the engine's 20 looks, or null
- `post`: `{caption, hashtags[], first_comment?}`

Validation (`reelcut lint`) checks: files exist, times in range, total length within the platform
limit, text inside the platform safe zone, caption length per platform, no empty reel. Lint errors
block render; warnings show in the window.

## Commands (`reelcut …`)

- `context` → writes `.context/pack.md`: the spec schema, examples, available media with durations
  and transcripts, looks/styles list, safe zones, and what performed best from `performance/`.
- `new <slug>` → empty spec skeleton; `lint <slug>`; `render <slug> [--draft]` (draft = 540x960 fast);
  `frame <slug> <t>` → PNG
- `transcribe <file>` (whisper-cli, word timestamps) and `silences <file>` (ffmpeg silencedetect)
- `log <slug> <views> [--platform --likes]`; `schedule add|list|remove`; `post <slug>`
- `app [--port]` → the window server; `bin/reel-studio` launcher; `bin/install-omarchy-app`
- Existing part-1 commands (export, frame, photos, import, probe) stay.

## Window

- **Reels**: grid of reels (poster, title, status: draft/linted/rendered/scheduled/posted). Open one:
  phone-sized video player with the platform UI and safe-zone overlay toggle, lint issues, caption
  with copy button, editable text fields and timing numbers (saved to spec.json with a revision),
  Render / Draft render with progress, "Revise with Claude" / "Revise with Codex" (opens the agent in
  a terminal with the slug and the user's note, like CarouselStudio's agents).
- **Schedule**: next 7 days, best-time slots from performance data, click a post for details,
  Post now / Schedule via Postiz / mark as posted manually.
- **Results**: per-reel and per-platform views, a verdict per post, top hooks.
- **Media**: files in `media/` with duration and thumbnail; Transcribe and Find silences buttons
  run in the background and save results next to the reel or media file.

- **Workflows**: one card per Roblox prompt workflow: Viral Roblox story, Town story ("In this
  town"), and BlockFrame. Each card has the form fields the old app's card had (ported from
  `~/reelcut/src/ViralRobloxWorkflow.js`, `TownWorkflow.js`, `BlockFrameWorkflow.js`, read-only),
  fills the prompt template live, and offers Copy prompt / Run in Claude / Run in Codex (opens the
  agent in a terminal in the workspace, like the Revise buttons). Definitions live in
  `reelcut/workflows/*.toml` + template files so new workflows are added without code changes.
  BlockFrame's prompt text (the user's purchased course material) is included in the repo as
  workflow template files, copied from `~/.claude/skills/blockframe-video/prompts/`. The user asked
  for this; it is fine only because `JPCodes44/reelcut-py` is a private repo — keep it private.

Long work (render, transcribe) runs in background threads with a job id, progress polled by the
page, a log file, and a timeout. The page never blocks.

Security as in CarouselStudio: bind 127.0.0.1, reject foreign Host headers, state-changing requests
need an `X-RS` header.

## Out of scope

The daemon, MCP server, Qt UI, native platform uploaders, scheduler DB, songs, Higgsfield, stats
scraping and the old-app feature list. The old C++ Reelcut stays installed and untouched.

## Testing

pytest: spec validation and spec → Project conversion (golden), lint rules, context pack contents,
schedule/log files, HTTP API (status codes, guard header, Host check), Postiz client against
recorded responses (never live posting), a slow end-to-end `new → lint → render` on tiny synthetic
media.
