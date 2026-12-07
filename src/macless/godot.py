"""Everything that talks to Godot: finding the editor, reading project files, exporting the pack, drawing icons."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from macless.console import MaclessError, debug

# ---------------------------------------------------------------------------------------------------------------
# Godot's text config format (project.godot, export_presets.cfg)
# ---------------------------------------------------------------------------------------------------------------


def _unbalanced(text: str) -> bool:
    """True while a value is still open: an unclosed string, bracket, brace or parenthesis."""
    depth, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
    return in_str or depth > 0


def parse_cfg(text: str) -> dict[str, dict[str, str]]:
    """Godot ConfigFile text -> {section: {key: raw value text}}. Keys before any section go under ""."""
    out: dict[str, dict[str, str]] = {"": {}}
    section = ""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]") and "=" not in line:
            section = line[1:-1]
            out.setdefault(section, {})
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        while _unbalanced(value) and i < len(lines):
            value += "\n" + lines[i]
            i += 1
        out[section][key.strip()] = value.strip()
    return out


def parse_value(raw: str | None):
    """The few Godot value types macless needs: strings, numbers, bools, Color(...)."""
    if raw is None:
        return None
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return _unescape(raw[1:-1])
    if raw in ("true", "false"):
        return raw == "true"
    m = re.fullmatch(r"Color\(([^)]*)\)", raw)
    if m:
        return tuple(float(x) for x in m.group(1).split(","))
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def gd_string(s: str) -> str:
    """A Python string as a Godot/GDScript string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def set_cfg_value(text: str, section: str, key: str, raw_value: str) -> str:
    """Set `key=raw_value` in `[section]` of a Godot config file's text, keeping everything else as it was."""
    lines = text.splitlines()
    header = f"[{section}]"
    start = next((i for i, line in enumerate(lines) if line.strip() == header), None)
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", header, "", f"{key}={raw_value}"]
        return "\n".join(lines) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    for i in range(start + 1, end):
        if lines[i].split("=", 1)[0].strip() == key:
            lines[i] = f"{key}={raw_value}"
            return "\n".join(lines) + "\n"
    insert = end
    while insert > start + 1 and not lines[insert - 1].strip():
        insert -= 1
    lines.insert(insert, f"{key}={raw_value}")
    return "\n".join(lines) + "\n"


@dataclass
class Preset:
    index: int
    name: str
    platform: str
    options: dict[str, str]
    export_path: str = ""

    def option(self, key: str):
        return parse_value(self.options.get(key))


def read_presets(project_dir: Path) -> list[Preset]:
    path = project_dir / "export_presets.cfg"
    if not path.is_file():
        return []
    cfg = parse_cfg(path.read_text(encoding="utf-8"))
    presets = []
    for section, values in cfg.items():
        m = re.fullmatch(r"preset\.(\d+)", section)
        if not m:
            continue
        presets.append(Preset(index=int(m.group(1)), name=parse_value(values.get("name")) or "",
                              platform=parse_value(values.get("platform")) or "",
                              options=cfg.get(section + ".options", {}),
                              export_path=parse_value(values.get("export_path")) or ""))
    return sorted(presets, key=lambda p: p.index)


IOS_PRESET_TEMPLATE = """
[preset.{index}]

name="{name}"
platform="iOS"
runnable=true
advanced_options=false
dedicated_server=false
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter=""
export_path=""
patches=PackedStringArray()
encryption_include_filters=""
encryption_exclude_filters=""
seed=0
encrypt_pck=false
encrypt_directory=false
script_export_mode=2

[preset.{index}.options]

custom_template/debug=""
custom_template/release=""
architectures/arm64=true
application/app_store_team_id="{team}"
application/bundle_identifier="{bundle}"
application/signature=""
application/short_version="1.0"
application/version="1"
application/min_ios_version="16.0"
application/targeted_device_family=2
storyboard/image_scale_mode=0
storyboard/use_custom_bg_color=true
storyboard/custom_bg_color={bg}
"""


def add_ios_preset(project_dir: Path, name: str, bundle_id: str, team_id: str, bg: tuple[float, ...]) -> None:
    """Append a minimal iOS export preset (Godot fills in every option left out with its default)."""
    path = project_dir / "export_presets.cfg"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    index = max((p.index for p in read_presets(project_dir)), default=-1) + 1
    color = "Color({:g}, {:g}, {:g}, 1)".format(*bg[:3])
    block = IOS_PRESET_TEMPLATE.format(index=index, name=name, bundle=bundle_id, team=team_id or "", bg=color)
    path.write_text(text.rstrip() + ("\n" if text.strip() else "") + block, encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------
# The Godot editor binary
# ---------------------------------------------------------------------------------------------------------------


def _candidates() -> list[str]:
    found: list[str] = []
    for name in ("godot", "godot4", "Godot", "godot.exe"):
        p = shutil.which(name)
        if p:
            found.append(p)
    home = Path.home()
    patterns = [
        "Godot_v4*_win64*.exe", "Godot_v4*_linux*.x86_64", "Godot_v4*/Godot_v4*_win64*.exe",
        "Godot_v4*/Godot_v4*_linux*.x86_64",
    ]
    roots = [Path("C:/"), home, home / "Desktop", home / "Downloads", home / "Documents", home / "Applications",
             home / "Programs", home / "bin", Path("C:/Program Files"), Path("C:/Program Files/Godot"),
             home / "AppData/Local/Programs", home / ".local/bin", Path("/opt"), Path("/opt/godot")]
    for root in roots:
        for pat in patterns:
            found += sorted(glob.glob(str(root / pat)), reverse=True)
    steam = [Path("C:/Program Files (x86)/Steam/steamapps/common/Godot Engine"),
             home / ".local/share/Steam/steamapps/common/Godot Engine"]
    for s in steam:
        found += sorted(glob.glob(str(s / "godot*.exe"))) + sorted(glob.glob(str(s / "godot*.x86_64")))
    return found


def _prefer_console(path: str) -> str:
    """On Windows Godot ships a *_console.exe next to the GUI one; it writes to the terminal properly."""
    if path.lower().endswith(".exe") and "_console" not in path.lower():
        console = path[:-4] + "_console.exe"
        if os.path.isfile(console):
            return console
    return path


def find_godot(explicit: str | None = None, configured: str | None = None) -> str:
    for p in (explicit, os.environ.get("MACLESS_GODOT"), os.environ.get("GODOT"), configured):
        if p:
            if not os.path.isfile(p):
                raise MaclessError(f"Godot not found at {p}")
            return _prefer_console(p)
    for p in _candidates():
        if os.path.isfile(p):
            return _prefer_console(p)
    raise MaclessError("Couldn't find the Godot editor.",
                       hint="Pass --godot PATH, set MACLESS_GODOT, or run `macless setup --godot PATH` once.")


@dataclass(frozen=True)
class GodotVersion:
    number: str  # "4.7.2"
    status: str  # "stable", "beta1", "rc2" ...
    full: str

    @property
    def tag(self) -> str:
        """Godot's release naming: 4.7.2-stable, 4.6-beta1."""
        return f"{self.number}-{self.status}"


def parse_version(text: str) -> GodotVersion:
    line = text.strip().splitlines()[-1].strip() if text.strip() else ""
    m = re.match(r"^(\d+\.\d+(?:\.\d+)?)\.([a-z]+\d*)", line)
    if not m:
        raise MaclessError(f"Couldn't read Godot's version from {line!r}")
    return GodotVersion(m.group(1), m.group(2), line)


def godot_version(godot: str) -> GodotVersion:
    r = subprocess.run([godot, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60, cwd=tempfile.gettempdir())
    v = parse_version(r.stdout)
    if not v.number.startswith("4."):
        raise MaclessError(f"macless needs Godot 4 (found {v.full})")
    return v


# ---------------------------------------------------------------------------------------------------------------
# Exporting and icons
# ---------------------------------------------------------------------------------------------------------------


def _godot_errors(output: str) -> list[str]:
    keep = []
    for line in output.splitlines():
        s = line.strip()
        if s.startswith(("ERROR:", "SCRIPT ERROR:", "USER ERROR:")) or "export" in s.lower() and "fail" in s.lower():
            keep.append(s)
    return keep


def export_pack(godot: str, project_dir: Path, preset: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    cmd = [godot, "--headless", "--path", str(project_dir), "--export-pack", preset, str(out)]
    debug(" ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    debug((r.stdout + r.stderr)[-3000:])
    if r.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        errors = _godot_errors(r.stdout + r.stderr) or (r.stdout + r.stderr).strip().splitlines()[-15:]
        raise MaclessError("Godot couldn't export the pack:\n    " + "\n    ".join(errors[:25]),
                           hint="Open the project in the Godot editor once (it imports the assets), "
                                "and check Project → Export → your iOS preset for errors.")


ICON_FILES = {  # file name -> pixels; CFBundleIconFiles names them without the @2x/@3x/~ipad part
    "AppIcon60x60@2x.png": 120,
    "AppIcon60x60@3x.png": 180,
    "AppIcon76x76@2x~ipad.png": 152,
    "AppIcon83.5x83.5@2x~ipad.png": 167,
    "AppIcon1024.png": 1024,
}

_ICON_SCRIPT = """extends SceneTree
func _init() -> void:
	var src: String = @SRC@
	var img := Image.new()
	var err: int = OK
	if src.get_extension().to_lower() == "svg":
		var s := FileAccess.get_file_as_string(src)
		err = img.load_svg_from_string(s, 1.0)
		if err == OK:
			var k: float = 1024.0 / maxf(img.get_width(), img.get_height())
			err = img.load_svg_from_string(s, k)
	else:
		err = img.load(src)
	if err != OK or img.is_empty():
		printerr("MACLESS_ICON_ERROR ", err)
		quit(1)
		return
	img.convert(Image.FORMAT_RGBA8)
	var k2: float = 1024.0 / maxf(img.get_width(), img.get_height())
	img.resize(maxi(1, roundi(img.get_width() * k2)), maxi(1, roundi(img.get_height() * k2)), Image.INTERPOLATE_LANCZOS)
	var base := Image.create(1024, 1024, false, Image.FORMAT_RGBA8)
	base.fill(Color(@R@, @G@, @B@, 1.0))
	base.blend_rect(img, Rect2i(Vector2i.ZERO, img.get_size()), (Vector2i(1024, 1024) - img.get_size()) / 2)
	base.convert(Image.FORMAT_RGB8)
	for item in @SIZES@:
		var out: Image = base.duplicate()
		if item[1] != 1024:
			out.resize(item[1], item[1], Image.INTERPOLATE_LANCZOS)
		out.save_png(@DIR@.path_join(item[0]))
	quit()
"""


def render_icons(godot: str, icon: Path, out_dir: Path, bg: tuple[float, ...]) -> None:
    """Draw the app icon at every size iOS asks for, on an opaque background (iOS shows transparency as black)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in out_dir.glob("AppIcon*.png"):
        f.unlink()
    script = (_ICON_SCRIPT.replace("@SRC@", gd_string(icon.resolve().as_posix()))
              .replace("@DIR@", gd_string(out_dir.resolve().as_posix()))
              .replace("@R@", f"{bg[0]:.4f}").replace("@G@", f"{bg[1]:.4f}").replace("@B@", f"{bg[2]:.4f}")
              .replace("@SIZES@", json.dumps([[k, v] for k, v in ICON_FILES.items()])))
    with tempfile.TemporaryDirectory(prefix="macless-icon-") as tmp:
        gd = Path(tmp) / "icon.gd"
        gd.write_text(script, encoding="utf-8")
        # cwd is the empty temp folder, so Godot doesn't pick up a project.godot from where we stand.
        r = subprocess.run([godot, "--headless", "--script", str(gd)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=tmp, timeout=300)
    missing = [f for f in ICON_FILES if not (out_dir / f).is_file()]
    if missing:
        debug((r.stdout + r.stderr)[-2000:])
        raise MaclessError(f"Couldn't draw the app icon from {icon}",
                           hint="Use a PNG or SVG for the icon (set `icon` in macless.toml).")


def is_default_godot_icon(icon: Path) -> bool:
    """The robot head every new project starts with: a Godot logo on the home screen."""
    if icon.suffix.lower() != ".svg" or not icon.is_file():
        return False
    text = icon.read_text(encoding="utf-8", errors="replace").lower()
    return "#478cbf" in text and "#414042" in text
