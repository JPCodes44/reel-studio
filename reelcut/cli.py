"""The reelcut command."""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
from pathlib import Path

from . import __version__
from .core import constants as C
from .core import ops, projectfile
from .core.edits import History
from .core.importer import import_file
from .core.render.fonts import FontError
from .core.model import Project, ValidationError
from .export import ExportError, export, export_photos, render_frame
from .media import MediaError, clip_from_file, probe
from .studio import commands as studio


class _ArgError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    """Usage mistakes are ordinary failures: exit 1 and a `reelcut:` line, not argparse's exit 2."""

    def error(self, message):
        raise _ArgError(message)


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("seconds must be a finite number, 0 or more")
    return value


def _width(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("width must be a positive whole number")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="reelcut", description="Make vertical reels.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    sub = parser.add_subparsers(dest="command", parser_class=_Parser)

    p = sub.add_parser("new", help="make a project from media files, or a Reel Studio reel when only a name is given")
    p.add_argument("project", help="a .reel path, or a reel name (slug) when no media files follow")
    p.add_argument("clips", nargs="*")
    p.add_argument("--force", action="store_true", help="replace an existing project or reel")
    p.add_argument("--platform", choices=C.PLATFORMS, default="instagram", help="for a new Reel Studio reel")

    p = sub.add_parser("export", help="render a project to an MP4 without the window")
    p.add_argument("project")
    p.add_argument("output")
    p.add_argument("--json", action="store_true", help="print one JSON line for scripts")
    p.add_argument("--accent", default=C.DEFAULT_ACCENT, help="caption highlight color")
    p.add_argument("--cpu", action="store_true", help="encode with libx264 only")

    p = sub.add_parser("frame", help="render one frame to a PNG (a reel name and no output: reels/<slug>/out/)")
    p.add_argument("project")
    p.add_argument("seconds", type=_seconds)
    p.add_argument("output", nargs="?")
    p.add_argument("--width", type=_width, default=540)

    p = sub.add_parser("photos", help="export one 1080x1920 JPG per clip (TikTok photo posts)")
    p.add_argument("project")
    p.add_argument("folder")

    p = sub.add_parser("import", help="convert a project from the old C++ Reelcut")
    p.add_argument("old")
    p.add_argument("new", nargs="?")
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("probe", help="show what a media file holds")
    p.add_argument("file")
    studio.add_parsers(sub)
    return parser


def _fail(message: str, as_json: bool = False) -> int:
    print(f"reelcut: {message}", file=sys.stderr)
    if as_json:
        print(json.dumps({"ok": False, "error": message}))
    return 1


def _new(args) -> int:
    if not args.clips:
        return studio.new_slug(args)
    if Path(args.project).exists() and not args.force:
        raise FileExistsError(f"{args.project} already exists (use --force to replace it)")
    history = History(Project())
    history.apply(ops.add_clips(history.project, [clip_from_file(c) for c in args.clips]))
    projectfile.save(history.project, args.project)
    print(f"Made {args.project} with {len(args.clips)} clip(s)")
    return 0


def _export(args) -> int:
    project = projectfile.load(args.project)
    encoders = ("libx264",) if args.cpu else ("h264_nvenc", "libx264")
    result = export(project, args.output, accent=args.accent, encoders=encoders)
    for warning in result.warnings:
        print(f"reelcut: warning: {warning}", file=sys.stderr)
    if args.json:
        print(json.dumps({"ok": True, "output": result.output, "encoder": result.encoder,
                          "duration": round(result.duration, 3), "warnings": result.warnings}))
    else:
        print(f"Exported {result.output} ({result.encoder})")
    return 0


def _frame(args) -> int:
    if args.output is None:
        return studio.frame_slug(args)
    png = render_frame(projectfile.load(args.project), args.seconds, args.width)
    Path(args.output).write_bytes(png)
    return 0


def _photos(args) -> int:
    for path in export_photos(projectfile.load(args.project), args.folder):
        print(path)
    return 0


def _import(args) -> int:
    print(f"Wrote {import_file(args.old, args.new, args.force)}")
    return 0


def _probe(args) -> int:
    print(json.dumps(dataclasses.asdict(probe(args.file)), indent=1))
    return 0


COMMANDS = {"new": _new, "export": _export, "frame": _frame, "photos": _photos, "import": _import, "probe": _probe,
            **studio.COMMANDS}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser.parse_args(argv)
    except _ArgError as e:
        return _fail(str(e), "export" in argv and "--json" in argv)
    if args.version:
        print(f"reelcut {__version__}")
        return 0
    if not args.command:
        parser.print_help()
        return 0
    as_json = getattr(args, "json", False)
    try:
        return COMMANDS[args.command](args)
    except (ValidationError, ExportError, MediaError, FontError, FileExistsError, ValueError, OSError) as e:
        return _fail(str(e), as_json)
    except Exception as e:  # the contract is exit 1 and a message, never a traceback
        return _fail(f"unexpected error: {e}", as_json)


if __name__ == "__main__":
    raise SystemExit(main())
