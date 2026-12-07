"""A Godot project as macless sees it: its name, bundle ID, orientation, colours and icon.

Every value comes from the project itself (project.godot, the iOS export preset). An optional macless.toml next to
project.godot overrides any of them:

    name = "Moonwake"                 # the name under the icon
    bundle_id = "com.example.moonwake"
    preset = "iOS"                    # which export preset makes the pack
    orientation = "landscape"         # landscape | portrait | all
    icon = "art/icon_1024.png"
    background = "#101820"            # launch screen + icon background
    version = "0.3"
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from macless.console import MaclessError
from macless.godot import Preset, parse_cfg, parse_value, read_presets

LANDSCAPE = ["UIInterfaceOrientationLandscapeLeft", "UIInterfaceOrientationLandscapeRight"]
PORTRAIT = ["UIInterfaceOrientationPortrait"]
ALL = ["UIInterfaceOrientationPortrait", "UIInterfaceOrientationLandscapeLeft",
       "UIInterfaceOrientationLandscapeRight"]

# display/window/handheld/orientation: Godot's ScreenOrientation enum
_GODOT_ORIENTATION = {0: "landscape", 1: "portrait", 2: "landscape", 3: "portrait", 4: "landscape",
                      5: "portrait", 6: "all"}

DEFAULT_BG = (0.0, 0.0, 0.0)


def find_project(start: Path) -> Path:
    """The folder holding project.godot: `start` or the nearest parent, like git finds its repository."""
    start = start.resolve()
    for d in (start, *start.parents):
        if (d / "project.godot").is_file():
            return d
    raise MaclessError(f"No Godot project here ({start}).",
                       hint="Run macless inside your game's folder, or pass --project PATH.")


def parse_color(value) -> tuple[float, float, float]:
    if isinstance(value, tuple):
        return (float(value[0]), float(value[1]), float(value[2]))
    s = str(value).strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", s)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    parts = [p for p in re.split(r"[,\s]+", s) if p]
    if len(parts) >= 3:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    raise MaclessError(f"Couldn't read the colour {value!r}", hint='Write it as "#101820" or "0.06, 0.09, 0.12".')


# Letters that don't break down into an ASCII letter plus accents.
_NO_DECOMPOSITION = str.maketrans({"ı": "i", "İ": "I", "ß": "ss", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE",
                                   "đ": "d", "Đ": "D", "ł": "l", "Ł": "L", "œ": "oe", "Œ": "OE", "þ": "th"})


def slug(text: str) -> str:
    """ASCII letters and digits only: for the executable's file name and bundle ID suggestions."""
    t = text.translate(_NO_DECOMPOSITION)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "", t)
    return t or "Game"


def valid_bundle_id(b: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", b or ""))


@dataclass
class Project:
    root: Path
    name: str
    executable: str
    bundle_id: str
    preset: str
    orientation: str
    background: tuple[float, float, float]
    icon: Path | None
    version: str
    etc2_astc: bool
    toml: dict

    @property
    def orientations(self) -> list[str]:
        return {"landscape": LANDSCAPE, "portrait": PORTRAIT}.get(self.orientation, ALL)


def ios_presets(root: Path) -> list[Preset]:
    return [p for p in read_presets(root) if p.platform == "iOS"]


def load(root: Path, require_preset: bool = True) -> Project:
    root = find_project(root)
    if require_preset and any(root.glob("*.csproj")):
        raise MaclessError("This is a C# project. Godot's C# on iOS compiles your code to native code at export, "
                           "and that step needs a Mac, so macless can't build it.",
                           hint="GDScript projects (and GDExtensions with iOS dynamic libraries) work.")
    settings = parse_cfg((root / "project.godot").read_text(encoding="utf-8"))
    app = settings.get("application", {})
    rendering = settings.get("rendering", {})
    display = settings.get("display", {})

    toml_path = root / "macless.toml"
    toml = tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.is_file() else {}

    presets = ios_presets(root)
    preset: Preset | None = None
    if toml.get("preset"):
        preset = next((p for p in presets if p.name == toml["preset"]), None)
        if preset is None:
            raise MaclessError(f"No iOS export preset named {toml['preset']!r} in export_presets.cfg",
                               hint="Fix `preset` in macless.toml, or run `macless init`.")
    elif presets:
        preset = presets[0]
    elif require_preset:
        raise MaclessError("This project has no iOS export preset.",
                           hint="Run `macless init` (adds one), or add it in Godot: Project → Export → Add → iOS.")

    name = toml.get("name") or parse_value(app.get("config/name")) or root.name
    bundle_id = toml.get("bundle_id") or (preset.option("application/bundle_identifier") if preset else "") or ""
    if require_preset and not valid_bundle_id(bundle_id):
        raise MaclessError(f"The iOS preset has no usable bundle ID ({bundle_id!r}).",
                           hint="Set Project → Export → iOS → Bundle Identifier (like com.yourname.game), "
                                "or `bundle_id` in macless.toml.")

    if "orientation" in toml:
        orientation = str(toml["orientation"]).lower()
        if orientation not in ("landscape", "portrait", "all"):
            raise MaclessError(f"orientation must be landscape, portrait or all (got {orientation!r})")
    else:
        orientation = _GODOT_ORIENTATION.get(parse_value(display.get("window/handheld/orientation")) or 0, "landscape")

    if "background" in toml:
        bg = parse_color(toml["background"])
    elif preset and preset.option("storyboard/use_custom_bg_color") and preset.option("storyboard/custom_bg_color"):
        bg = parse_color(preset.option("storyboard/custom_bg_color"))
    elif app.get("boot_splash/bg_color"):
        bg = parse_color(parse_value(app["boot_splash/bg_color"]))
    else:
        bg = DEFAULT_BG

    icon_res = toml.get("icon") or parse_value(app.get("config/icon")) or ""
    icon = res_path(root, icon_res) if icon_res else None

    version = str(toml.get("version") or (preset.option("application/short_version") if preset else "") or "1.0")
    # iPhones need textures imported as ETC2/ASTC; Godot's default is off, and the iOS export refuses without it.
    etc2_astc = bool(parse_value(rendering.get("textures/vram_compression/import_etc2_astc")))

    return Project(root=root, name=name, executable=slug(name), bundle_id=bundle_id,
                   preset=preset.name if preset else "", orientation=orientation, background=bg, icon=icon,
                   version=version, etc2_astc=etc2_astc, toml=toml)


def res_path(root: Path, path: str) -> Path:
    if path.startswith("res://"):
        return root / path[len("res://"):]
    p = Path(path)
    return p if p.is_absolute() else root / p
