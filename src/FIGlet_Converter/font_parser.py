"""Parsing and discovery of FIGlet font files (``.flf`` and ``.tlf``)."""

from __future__ import annotations
import io
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

FONT_EXTENSIONS = (".flf", ".tlf")
DEFAULT_FONT = "standard"

# Characters that are not covered by the mandatory ASCII block but are present
# in most classic FIGlet fonts (the seven "German" characters).
_GERMAN_CODES = (196, 214, 220, 228, 246, 252, 223)

_CODE_TAG_RE = re.compile(r"^<0[xX]([0-9a-fA-F]+)>")


class FontError(Exception):
    """Base class for font related errors."""


class FontNotFoundError(FontError):
    """Raised when a requested font cannot be found."""


class FontParseError(FontError):
    """Raised when a font file cannot be parsed."""


@dataclass
class FigletFont:
    """A parsed FIGlet font."""

    name: str
    height: int
    baseline: int
    hardblank: str
    layout: int
    characters: dict[int, list[str]]

    @property
    def horizontal_mode(self) -> str:
        """Return ``"full"``, ``"kern"`` or ``"smush"`` for horizontal layout."""
        if self.layout & 128:
            return "smush"
        if self.layout & 64:
            return "kern"
        return "full"

    @property
    def smush_rules(self) -> int:
        """The six horizontal smushing rule bits (1-32)."""
        return self.layout & 63

    def glyph(self, character: str) -> list[str]:
        """Return the rows of ``character``, falling back to ``?`` or a space."""
        glyph = self.characters.get(ord(character))
        if glyph is None:
            glyph = self.characters.get(ord("?"))
        if glyph is None:
            glyph = self.characters.get(ord(" "), [" "] * self.height)
        return glyph


def parse_font(text: str, name: str = "<memory>") -> FigletFont:
    """Parse the contents of a FIGlet font file."""
    lines = text.splitlines()
    if not lines:
        raise FontParseError("font file is empty")

    header = lines[0]
    if not (header.startswith("flf2a") or header.startswith("tlf2a")):
        raise FontParseError("missing 'flf2a'/'tlf2a' signature")

    if len(header) < 7:
        raise FontParseError("font header is too short")

    hardblank = header[5]
    params = header[6:].split()
    if len(params) < 5:
        raise FontParseError("font header is missing required fields")

    try:
        height = int(params[0])
        baseline = int(params[1])
        old_layout = int(params[3])
        comment_lines = int(params[4])
        full_layout = int(params[6]) if len(params) > 6 else None
    except ValueError as exc:
        raise FontParseError(f"invalid font header: {exc}") from exc

    if height <= 0:
        raise FontParseError("font height must be positive")

    # Normalise the different header variants to the newer full-layout bitmask.
    if full_layout is not None:
        layout = full_layout
    elif old_layout == -1:
        layout = 0  # full width
    elif old_layout == 0:
        layout = 64  # kerning only
    else:
        layout = 128 | (old_layout & 31)  # smushing with the given rules

    position = 1 + comment_lines
    if position > len(lines):
        raise FontParseError("comment lines exceed the length of the file")

    characters: dict[int, list[str]] = {}
    endmark: str | None = None

    def read_glyph(start: int) -> tuple[list[str] | None, int]:
        """Read ``height`` rows for one character, stripping end marks."""
        nonlocal endmark
        if start + height > len(lines):
            return None, start

        rows: list[str] = []
        for row_index in range(height):
            raw = lines[start]
            start += 1

            if not raw:
                rows.append("")
                continue

            if endmark is None:
                trimmed = raw.rstrip()
                if not trimmed:
                    rows.append("")
                    continue
                endmark = trimmed[-1]

            # Tolerate trailing whitespace after the end mark.
            if raw.rstrip().endswith(endmark):
                raw = raw.rstrip()
                raw = raw[:-1]
                # The final row of a glyph carries a second end mark.
                if row_index == height - 1 and raw.endswith(endmark):
                    raw = raw[:-1]

            rows.append(raw)

        return rows, start

    # The mandatory ASCII range.
    for code in range(32, 127):
        glyph, position = read_glyph(position)
        if glyph is None:
            break
        characters[code] = glyph

    # Optional untagged German characters.
    if position < len(lines) and not _CODE_TAG_RE.match(lines[position].strip()):
        for code in _GERMAN_CODES:
            glyph, position = read_glyph(position)
            if glyph is None:
                break
            characters[code] = glyph

    # Optional code-tagged characters (e.g. ``<0x00C4>``).
    while position < len(lines):
        stripped = lines[position].strip()
        if not stripped:
            position += 1
            continue

        match = _CODE_TAG_RE.match(stripped)
        if not match:
            break

        code = int(match.group(1), 16)
        position += 1
        glyph, position = read_glyph(position)
        if glyph is None:
            break
        characters[code] = glyph

    if not characters:
        raise FontParseError("font does not contain any characters")

    return FigletFont(
        name=name,
        height=height,
        baseline=baseline,
        hardblank=hardblank,
        layout=layout,
        characters=characters,
    )


def load_font_file(path: str | Path) -> FigletFont:
    """Load and parse a font from ``path``."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise FontError(f"cannot read font '{path}': {exc}") from exc

    # Some compressed font distributions wrap the real font in a ZIP archive.
    if zipfile.is_zipfile(io.BytesIO(data)):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                members = [
                    name for name in archive.namelist() if not name.endswith("/")
                ]
                if not members:
                    raise FontParseError(f"archive '{path.name}' contains no font")
                data = archive.read(members[0])
        except (zipfile.BadZipFile, KeyError, OSError) as exc:
            raise FontError(f"cannot read font archive '{path}': {exc}") from exc

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")

    try:
        return parse_font(text, path.stem)
    except FontParseError as exc:
        raise FontParseError(f"cannot parse font '{path.name}': {exc}") from exc


def font_directories(extra: list[str] | None = None) -> list[Path]:
    """Return the directories searched for fonts, in priority order."""
    directories: list[Path] = []

    for value in extra or []:
        directories.append(Path(value).expanduser())

    env_value = os.environ.get("FIGLET_FONT_DIR")
    if env_value:
        directories.extend(
            Path(part).expanduser()
            for part in env_value.split(os.pathsep)
            if part
        )

    directories.append(Path.cwd() / "fonts")
    directories.append(Path(__file__).resolve().parent.parent / "fonts")

    unique: list[Path] = []
    seen: set[Path] = set()
    for directory in directories:
        try:
            key = directory.resolve()
        except OSError:
            key = directory
        if key not in seen:
            seen.add(key)
            unique.append(directory)

    return unique


def list_fonts(directory: str | Path) -> list[str]:
    """Return the font names (without extension) contained in ``directory``."""
    directory = Path(directory)
    if not directory.is_dir():
        return []

    names = {
        entry.stem
        for entry in directory.iterdir()
        if entry.is_file() and entry.suffix.lower() in FONT_EXTENSIONS
    }
    return sorted(names, key=str.lower)


def resolve_font(name: str, directories: list[Path] | None = None) -> Path:
    """Find a font file called ``name`` (or a direct path to one)."""
    directories = directories if directories is not None else font_directories()

    candidate = Path(name).expanduser()
    if candidate.is_file():
        return candidate

    if candidate.suffix.lower() in FONT_EXTENSIONS:
        filenames = [name]
    else:
        filenames = [name + extension for extension in FONT_EXTENSIONS]
    wanted = {filename.lower() for filename in filenames}

    for directory in directories:
        if not directory.is_dir():
            continue

        for filename in filenames:
            path = directory / filename
            if path.is_file():
                return path

        # Font names are matched case-insensitively (e.g. ``DOOM`` -> doom.flf).
        for entry in sorted(directory.iterdir()):
            if entry.is_file() and entry.name.lower() in wanted:
                return entry

    searched = ", ".join(str(directory) for directory in directories)
    raise FontNotFoundError(
        f"font not found: '{name}' (searched: {searched or 'no directories'})"
    )


def load_font(name: str = DEFAULT_FONT, directories: list[Path] | None = None) -> FigletFont:
    """Resolve and load the font called ``name``."""
    return load_font_file(resolve_font(name, directories))
