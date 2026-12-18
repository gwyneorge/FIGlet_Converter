"""Rendering of text with a parsed FIGlet font."""

from __future__ import annotations
from font_parser import FigletFont

# Layout bits (from the FIGlet header's full-layout field).
SM_EQUAL = 1  # smush equal chars (not hardblanks)
SM_LOWLINE = 2  # smush '_' with any char in the hierarchy
SM_HIERARCHY = 4  # hierarchy: |, /\, [], {}, (), <>
SM_PAIR = 8  # opposite pairs: [] -> |, {} -> |, () -> |
SM_BIGX = 16  # big X: /\ -> |, \/ -> Y, >< -> X
SM_HARDBLANK = 32  # hardblank + hardblank -> hardblank
SM_KERN = 64  # horizontal fitting (kerning)
SM_SMUSH = 128  # horizontal smushing

_HIERARCHY = {
    "|": 1,
    "/": 2,
    "\\": 2,
    "[": 3,
    "]": 3,
    "{": 4,
    "}": 4,
    "(": 5,
    ")": 5,
    "<": 6,
    ">": 6,
}

_UNDERSCORE_TARGETS = set("|/\\[]{}()<>")
_OPPOSITE_PAIRS = {"[": "]", "]": "[", "{": "}", "}": "{", "(": ")", ")": "("}


def _smush_characters(
    left: str,
    right: str,
    font: FigletFont,
    previous_width: int,
    current_width: int,
) -> str | None:
    """Combine two touching characters, or return ``None`` if not possible."""
    if left == " ":
        return right
    if right == " ":
        return left

    # Very narrow glyphs are never smushed.
    if previous_width < 2 or current_width < 2:
        return None

    layout = font.layout

    # Kerning only: non-space characters never merge.
    if not (layout & SM_SMUSH):
        return None

    hardblank = font.hardblank

    # Universal smushing: no specific rules; the added (right) character wins.
    if (layout & 63) == 0:
        if left == hardblank:
            return right
        if right == hardblank:
            return left
        return right

    if layout & SM_HARDBLANK:
        if left == hardblank and right == hardblank:
            return left

    if left == hardblank or right == hardblank:
        return None

    if layout & SM_EQUAL and left == right:
        return left

    if layout & SM_LOWLINE:
        if left == "_" and right in _UNDERSCORE_TARGETS:
            return right
        if right == "_" and left in _UNDERSCORE_TARGETS:
            return left

    if layout & SM_HIERARCHY:
        left_class = _HIERARCHY.get(left)
        right_class = _HIERARCHY.get(right)
        if left_class is not None and right_class is not None:
            if left_class != right_class:
                return left if left_class > right_class else right

    if layout & SM_PAIR:
        if _OPPOSITE_PAIRS.get(left) == right:
            return "|"

    if layout & SM_BIGX:
        if left == "/" and right == "\\":
            return "|"
        if left == "\\" and right == "/":
            return "Y"
        if left == ">" and right == "<":
            return "X"

    return None


def _smush_amount(
    buffer: list[str],
    glyph: list[str],
    font: FigletFont,
    previous_width: int,
    current_width: int,
) -> int:
    """How many columns the new glyph can overlap the current line."""
    if (font.layout & (SM_SMUSH | SM_KERN)) == 0:
        return 0

    max_smush = current_width

    for row in range(font.height):
        line_left = buffer[row]
        line_right = glyph[row] if row < len(glyph) else ""

        # Last non-space column of the existing line (1-based-ish like FIGlet).
        linebd = len(line_left.rstrip(" ")) - 1
        if linebd < 0:
            linebd = 0

        if linebd < len(line_left):
            left_char = line_left[linebd]
        else:
            linebd = 0
            left_char = ""

        # First non-space column of the incoming glyph.
        charbd = len(line_right) - len(line_right.lstrip(" "))
        if charbd < len(line_right):
            right_char = line_right[charbd]
        else:
            charbd = len(line_right)
            right_char = ""

        amount = charbd + len(line_left) - 1 - linebd

        if left_char == "" or left_char == " ":
            amount += 1
        elif right_char != "" and _smush_characters(
            left_char, right_char, font, previous_width, current_width
        ) is not None:
            amount += 1

        if amount < max_smush:
            max_smush = amount

    return max_smush


def _add_glyph(
    buffer: list[str],
    glyph: list[str],
    font: FigletFont,
    previous_width: int,
    current_width: int,
) -> list[str]:
    """Append a glyph to the current line buffer using FIGlet's layout."""
    max_smush = _smush_amount(
        buffer, glyph, font, previous_width, current_width
    )

    new_rows: list[str] = []
    for row in range(font.height):
        add_left = buffer[row]
        add_right = glyph[row] if row < len(glyph) else ""

        for column in range(max_smush):
            index = len(add_left) - max_smush + column
            if 0 <= index < len(add_left):
                left_char = add_left[index]
            else:
                left_char = ""

            right_char = add_right[column] if column < len(add_right) else ""
            smushed = _smush_characters(
                left_char, right_char, font, previous_width, current_width
            )

            if smushed is not None and 0 <= index < len(add_left):
                add_left = (
                    add_left[:index] + smushed + add_left[index + 1 :]
                )

        new_rows.append(add_left + add_right[max_smush:])

    return new_rows


def render_line(line: str, font: FigletFont) -> list[str]:
    """Render a single line of text and return its ``font.height`` rows."""
    buffer = [""] * font.height
    previous_width = 0

    for character in line:
        glyph = font.glyph(character)
        current_width = max((len(row) for row in glyph), default=0)

        buffer = _add_glyph(
            buffer, glyph, font, previous_width, current_width
        )
        previous_width = current_width

    return buffer


def render(text: str, font: FigletFont) -> str:
    """Render ``text`` with ``font``, preserving line breaks."""
    lines = text.split("\n")
    output: list[str] = []

    for index, line in enumerate(lines):
        if line.endswith("\r"):
            line = line[:-1]

        if not line:
            # Do not emit a block of blank rows for a trailing newline.
            if index < len(lines) - 1:
                output.append("")
            continue

        for row in render_line(line, font):
            output.append(row.replace(font.hardblank, " ").rstrip())

    return "\n".join(output)
