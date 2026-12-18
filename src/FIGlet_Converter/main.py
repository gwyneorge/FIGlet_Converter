#!/usr/bin/env python3

from __future__ import annotations

import argparse
import sys
from font_parser import (
    DEFAULT_FONT,
    FontError,
    font_directories,
    list_fonts,
    load_font,
)
from render import render



class InputError(Exception):
    """Raised when there is no usable input text."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="figlet-converter",
        description="Render text as ASCII art using FIGlet fonts.",
        epilog=(
            "examples:\n"
            '  %(prog)s "Hello"\n'
            '  %(prog)s -f doom "Hello"\n'
            '  echo "Hello" | %(prog)s\n'
            "  %(prog)s --list"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "text",
        nargs="*",
        metavar="TEXT",
        help="text to render (reads from stdin when omitted)",
    )
    parser.add_argument(
        "-f",
        "--font",
        default=DEFAULT_FONT,
        metavar="FONT",
        help="font name or path (default: %(default)s)",
    )
    parser.add_argument(
        "-d",
        "--font-dir",
        action="append",
        metavar="DIR",
        help="additional directory to search for fonts (repeatable)",
    )
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="list available fonts and exit",
    )
    return parser


def read_input(parts: list[str]) -> str:
    """Return the text from arguments, or from stdin when none were given."""
    if parts:
        text = " ".join(parts)
    else:
        if sys.stdin.isatty():
            raise InputError(
                "no input text (provide TEXT arguments or pipe text via stdin)"
            )
        text = sys.stdin.read()
        text = text.rstrip("\r\n")

    if not text.strip():
        raise InputError("no input text")

    return text


def list_available_fonts(directories: list) -> int:
    """Print every font found in ``directories``."""
    seen: set[str] = set()
    names: list[str] = []

    for directory in directories:
        for name in list_fonts(directory):
            key = name.lower()
            if key not in seen:
                seen.add(key)
                names.append(name)

    if not names:
        print("error: no font files found", file=sys.stderr)
        return 1

    for name in sorted(names, key=str.lower):
        print(name)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    directories = font_directories(args.font_dir)

    if args.list:
        return list_available_fonts(directories)

    try:
        font = load_font(args.font, directories)
        text = read_input(args.text)
    except (FontError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    output = render(text, font)

    try:
        sys.stdout.write(output + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
