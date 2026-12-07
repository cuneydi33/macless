"""Repaint a compiled launch screen without Xcode.

Godot's launch storyboard is a single coloured view (plus an image view). Compiled, its .nib keeps the colour twice:
as text ("0.071 0.244 0.309") and as three little-endian float32s (some Xcode versions add float64 copies). Swapping
all of them for the game's own background colour means the very first frame on the phone is the game's colour,
never the colour of whichever project the app shell was built from.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

_TEXT = re.compile(rb"(?<![\d.])([01]\.\d{3,}) ([01]\.\d{3,}) ([01]\.\d{3,})(?![\d.])")


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def find_color(data: bytes) -> tuple[float, float, float] | None:
    m = _TEXT.search(data)
    if not m:
        return None
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)))


def recolor(data: bytes, new: tuple[float, float, float]) -> bytes:
    """`data` with its launch colour (found from the text copy) replaced by `new`. Unchanged if none is found.

    The text copy keeps its length (same number of decimals per component), so nothing else in the file moves.
    """
    m = _TEXT.search(data)
    if m is None:
        return data
    old = tuple(float(g) for g in m.groups())
    new = tuple(min(1.0, max(0.0, c)) for c in new)  # type: ignore[assignment]
    digits = [len(g) - 2 for g in m.groups()]
    text = b" ".join(b"%.*f" % (d, c) for d, c in zip(digits, new, strict=True))
    out = data[:m.start()] + text + data[m.end():]
    for a, b in zip(old, new, strict=True):
        out = out.replace(struct.pack("<f", a), struct.pack("<f", b))
        for a64 in {a, _f32(a)}:
            out = out.replace(struct.pack("<d", a64), struct.pack("<d", b))
    return out


def recolor_launch_screen(app: Path, storyboard: str, color: tuple[float, float, float]) -> int:
    """Recolour every nib of the app's launch storyboard; returns how many changed."""
    changed = 0
    for nib in (app / f"{storyboard}.storyboardc").glob("*.nib"):
        data = nib.read_bytes()
        new = recolor(data, color)
        if new != data:
            nib.write_bytes(new)
            changed += 1
    return changed
