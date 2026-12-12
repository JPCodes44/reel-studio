"""The Reel Studio commands of `reelcut`. cli.py adds these parsers and dispatches through COMMANDS."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Callable
from pathlib import Path

from . import schedule, workspace
from .lint import has_errors, lint
from .render import frame_reel, render_reel
from .performance import append, make_entry
from .settings import load_settings
from .spec import PLATFORMS, load_spec, new_reel
from .words import find_silences, media_rel_of, transcribe_media, transcribe_reel


def add_parsers(sub) -> None:
    p = sub.add_parser("lint", help="check a Reel Studio reel (errors block rendering)")
    p.add_argument("slug")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("render", help="render a Reel Studio reel to reels/<slug>/out/reel.mp4")
    p.add_argument("slug")
    p.add_argument("--draft", action="store_true", help="540x960, faster, to out/draft.mp4")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("transcribe", help="word timestamps with whisper-cli: a reel (reels/<slug>/words.json) or a media file")
    p.add_argument("target", help="a reel name, or a file in media/")
    p.add_argument("--force", action="store_true", help="re-transcribe media that already has words")

    p = sub.add_parser("silences", help="find silences in a media file (writes <file>.silences.json)")
    p.add_argument("file")
    p.add_argument("--db", type=float, default=-35.0, help="silence threshold in dB")
    p.add_argument("--min", type=float, default=0.4, help="shortest silence in seconds")

    p = sub.add_parser("remix-finish", help="put a Genjutsu remix back on the reel's clock: sync its beats, smooth it with RIFE, "
                                            "the reel's frame rate, length and sound")
    p.add_argument("reel", help="the reel that was remixed (the source cut)")
    p.add_argument("result", help="the remix to finish (Genjutsu's result, or an upscaled copy)")
    p.add_argument("-o", "--out", required=True, help="where to write the finished MP4")
    p.add_argument("--no-smooth", action="store_true", help="sync only, no RIFE in-between frames (for an upscaled copy)")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("app", help="run the Reel Studio window server (127.0.0.1)")
    p.add_argument("--port", type=int, default=8766)

    p = sub.add_parser("mcp", help="Reel Studio as an MCP server on stdin/stdout, for Claude Code, Codex and other agents")
    p.add_argument("--port", type=int, default=8766, help="where Reel Studio runs (started here when it isn't)")

    p = sub.add_parser("log", help="record a posted reel's numbers in performance/log.jsonl")
    p.add_argument("slug")
    p.add_argument("views", type=int)
    p.add_argument("--platform", choices=PLATFORMS, help="default: the reel's platform")
    p.add_argument("--likes", type=int, default=0)
    p.add_argument("--comments", type=int, default=0)
    p.add_argument("--shares", type=int, default=0)
    p.add_argument("--date", help="YYYY-MM-DD the numbers were read (default: today)")

    p = sub.add_parser("schedule", help="plan posts in schedule.json")
    ssub = p.add_subparsers(dest="schedule_command", required=True, parser_class=type(p))
    q = ssub.add_parser("add", help="plan a reel for a time")
    q.add_argument("slug")
    q.add_argument("when", nargs="?", help="YYYY-MM-DDTHH:MM, local time (default: the next free posting time)")
    q.add_argument("--platform", action="append", choices=PLATFORMS, dest="platforms",
                   help="repeat for several (default: the reel's platform)")
    q.add_argument("--manual", action="store_true", help="you post it yourself, not through Postiz")
    q.add_argument("--via", choices=["direct", "postiz"],
                   help="direct: straight to Instagram (default once an account is connected); postiz: through Postiz")
    q.add_argument("--note", default="")
    ssub.add_parser("list", help="show planned posts")
    q = ssub.add_parser("remove", help="remove a planned post (cancels it in Postiz when queued there)")
    q.add_argument("id")

    p = sub.add_parser("post", help="send a rendered reel now, or for later with --when: straight to Instagram "
                                    "once an account is connected, else through Postiz")
    p.add_argument("slug")
    p.add_argument("--platform", action="append", choices=PLATFORMS, dest="platforms",
                   help="repeat for several (default: the reel's platform)")
    p.add_argument("--when", help="YYYY-MM-DDTHH:MM, local time (default: post now)")
    p.add_argument("--via", choices=["direct", "postiz"], help="how it goes out (default: direct once an Instagram "
                                                               "account is connected, else postiz)")

    sub.add_parser("context", help="write .context/pack.md (and AGENTS.md/CLAUDE.md if missing) for the AI")
    p = sub.add_parser("icon", help="draw the Reel Studio app icon")
    p.add_argument("--out", help="PNG path (default: assets/icon.png in the repo)")


def new_slug(args: argparse.Namespace) -> int:
    path = new_reel(workspace.ensure(), args.project, args.platform, args.force)
    print(f"Made {path}")
    return 0


def frame_slug(args: argparse.Namespace) -> int:
    print(frame_reel(workspace.ensure(), args.project, args.seconds, args.width))
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    spec = load_spec(workspace.reel_dir(root, args.slug) / "spec.json")
    issues = lint(spec, root, args.slug)
    if args.json:
        print(json.dumps({"ok": not has_errors(issues), "issues": [i.as_dict() for i in issues]}))
    else:
        for i in issues:
            print(f"{i.level}: {i}")
        if not issues:
            print("No problems.")
    return 1 if has_errors(issues) else 0


def cmd_render(args: argparse.Namespace) -> int:
    root = workspace.ensure()

    def show(p: float) -> None:
        if not args.json:
            print(f"\r{p * 100:5.1f}%", end="", file=sys.stderr, flush=True)

    result = render_reel(root, args.slug, draft=args.draft, progress=show)
    if not args.json:
        print(file=sys.stderr)
    for w in result.warnings:
        print(f"reelcut: warning: {w}", file=sys.stderr)
    if args.json:
        print(json.dumps(result.as_dict()))
    elif result.ok:
        print(f"Rendered {result.output}")
    else:
        for e in result.errors:
            print(f"reelcut: {e}", file=sys.stderr)
    return 0 if result.ok else 1


def cmd_transcribe(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    settings = load_settings(root)
    if workspace.SLUG.fullmatch(args.target) and (root / "reels" / args.target / "spec.json").is_file():
        n = transcribe_reel(root, args.target, settings, force=args.force)
        print(f"Wrote reels/{args.target}/words.json ({n} words)")
    else:
        print(transcribe_media(root, media_rel_of(root, args.target), settings))
    return 0


def cmd_silences(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    print(find_silences(root, media_rel_of(root, args.file), threshold_db=args.db, min_silence=args.min))
    return 0


def cmd_app(args: argparse.Namespace) -> int:
    from .app import serve

    serve(workspace.ensure(), args.port)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp import serve

    serve(args.port)
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    entry = make_entry(root, args.slug, args.views, platform=args.platform, likes=args.likes,
                       comments=args.comments, shares=args.shares, date=args.date)
    append(root, entry)
    print(f"Logged {entry.views} views for {entry.slug} on {entry.platform}")
    return 0


def _entry_line(e: schedule.ScheduleEntry) -> str:
    manual = "  (manual)" if e.channel == "manual" else "  (direct)" if e.channel == "direct" else ""
    return f"{e.id}  {e.when}  {e.status:<8}  {e.slug}  {', '.join(e.platforms)}{manual}"


def _via(root: Path, asked: str | None) -> str:
    """How a post goes out: what was asked for, else direct once an Instagram account is connected, else Postiz."""
    return asked or ("direct" if load_settings(root).direct.instagram.token else "postiz")


def cmd_schedule(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    if args.schedule_command == "add":
        entry = schedule.add(root, args.slug, args.platforms or [], args.when,
                             channel="manual" if args.manual else _via(root, getattr(args, "via", None)), note=args.note)
        print(_entry_line(entry))
        return 0
    entries = schedule.load_schedule(root)
    if args.schedule_command == "list":
        for e in entries:
            print(_entry_line(e))
        if not entries:
            print("Nothing planned.")
        return 0
    entry = schedule.cancel_and_remove(root, args.id)
    print(f"Removed {entry.id}")
    return 0


def cmd_post(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    when = args.when or schedule.minutes(dt.datetime.now())
    via = _via(root, args.via)
    entry = schedule.add(root, args.slug, args.platforms or [], when, channel=via)
    try:
        send = schedule.send_direct if via == "direct" else schedule.send_to_postiz
        sent = send(root, entry, now=args.when is None)
    except Exception as e:  # never leave a ghost "planned" entry behind
        sent = entry.model_copy(deep=True)
        sent.status, sent.error = "failed", f"{e} (if it was already taken, check there before retrying)"
        schedule.add_event(sent, f"Failed: {e}")
    schedule.upsert(root, sent)
    if sent.status == "failed":
        print(f"reelcut: {sent.error}", file=sys.stderr)
        return 1
    verb = "Posted" if sent.status == "posted" else f"Queued for {sent.when}:"
    print(f"{verb} {sent.slug} on {', '.join(sent.platforms)} ({sent.id})")
    return 0


def cmd_remix_finish(args: argparse.Namespace) -> int:
    from .remixfinish import finish

    r = finish(Path(args.reel), Path(args.result), Path(args.out), smooth=not args.no_smooth)
    if args.json:
        print(r.json())
    else:
        print(f"{r.out}: {r.duration:.2f} s at {r.fps:g} fps, {r.frames} frames{', smoothed with RIFE' if r.smoothed else ''}")
        print(f"beats synced: {len(r.anchors)}, largest drift {r.drift_before_ms} ms before, {r.drift_after_ms} ms after")
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    from .context import ensure_agents_md, write_pack

    root = workspace.ensure()
    ensure_agents_md(root)
    print(write_pack(root))
    return 0


def cmd_icon(args: argparse.Namespace) -> int:
    from .icon import DEFAULT, make_icon

    print(make_icon(Path(args.out) if args.out else DEFAULT))
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {"lint": cmd_lint, "render": cmd_render, "transcribe": cmd_transcribe,
                                                        "silences": cmd_silences, "app": cmd_app, "mcp": cmd_mcp,
                                                        "log": cmd_log, "schedule": cmd_schedule, "post": cmd_post,
                                                        "context": cmd_context, "icon": cmd_icon,
                                                        "remix-finish": cmd_remix_finish}
