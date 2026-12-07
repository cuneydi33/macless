"""Terminal output: short, coloured status lines and one error type that the CLI turns into a clean exit."""

from __future__ import annotations

import contextlib
import os
import sys
import time

_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
if _COLOR and os.name == "nt":
    os.system("")  # turns on ANSI escape handling in the classic Windows console

VERBOSE = False

for _stream in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):
        _stream.reconfigure(errors="replace")  # never crash on a character the console's code page lacks


def _symbols() -> dict[str, str]:
    try:
        "→✓✗·".encode(sys.stdout.encoding or "ascii")
        return {"step": "→", "ok": "✓", "fail": "✗", "dot": "·"}
    except (UnicodeEncodeError, LookupError):
        return {"step": ">", "ok": "+", "fail": "x", "dot": "-"}


_SYM = _symbols()


class MaclessError(Exception):
    """A failure the user can act on. `hint` says what to do about it."""

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def _paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def bold(text: str) -> str:
    return _paint("1", text)


def dim(text: str) -> str:
    return _paint("2", text)


def step(text: str) -> None:
    print(_paint("36", _SYM["step"] + " ") + text, flush=True)


def ok(text: str) -> None:
    print(_paint("32", _SYM["ok"] + " ") + text, flush=True)


def warn(text: str) -> None:
    print(_paint("33", "! ") + text, flush=True)


def fail(text: str) -> None:
    print(_paint("31", _SYM["fail"] + " ") + text, file=sys.stderr, flush=True)


def info(text: str) -> None:
    print("  " + text, flush=True)


def debug(text: str) -> None:
    if VERBOSE:
        print(dim(f"  {_SYM['dot']} " + text), flush=True)


class Timer:
    """`with Timer() as t: ...` then `t.seconds`; for the "done in 12 s" lines."""

    def __enter__(self) -> Timer:
        self.start = time.monotonic()
        self.seconds = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.seconds = time.monotonic() - self.start


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} GB"


def human_time(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{int(seconds // 60)} min {int(seconds % 60)} s"
