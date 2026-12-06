"""The Reel Studio commands of `reelcut`. cli.py adds these parsers and dispatches through COMMANDS."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable

from . import workspace
from .lint import has_errors, lint
from .render import frame_reel, render_reel
from .spec import load_spec, new_reel


def add_parsers(sub) -> None:
    p = sub.add_parser("lint", help="check a Reel Studio reel (errors block rendering)")
    p.add_argument("slug")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("render", help="render a Reel Studio reel to reels/<slug>/out/reel.mp4")
    p.add_argument("slug")
    p.add_argument("--draft", action="store_true", help="540x960, faster, to out/draft.mp4")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("app", help="run the Reel Studio window server (127.0.0.1)")
    p.add_argument("--port", type=int, default=8766)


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


def cmd_app(args: argparse.Namespace) -> int:
    from .app import serve

    serve(workspace.ensure(), args.port)
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {"lint": cmd_lint, "render": cmd_render, "app": cmd_app}
