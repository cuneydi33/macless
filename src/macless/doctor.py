"""`macless doctor`: checks every piece the pipeline needs and says how to fix what's missing."""

from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path

from macless import config, device, project
from macless.config import Config
from macless.console import MaclessError, bold, fail, info, ok, warn
from macless.godot import find_godot, godot_version, is_default_godot_icon, parse_cfg, parse_value


def run(project_dir: Path, godot_arg: str | None, udid: str | None, fix: bool) -> int:
    problems = 0

    def bad(msg: str, hint: str = "") -> None:
        nonlocal problems
        problems += 1
        fail(msg)
        if hint:
            info(hint)

    print(bold("This computer"))
    ok(f"Python {sys.version.split()[0]}")
    try:
        ok(f"pymobiledevice3 {importlib.metadata.version('pymobiledevice3')}")
    except importlib.metadata.PackageNotFoundError:
        bad("pymobiledevice3 is missing", "pip install pymobiledevice3")
    try:
        ok(f"go-ios at {device.find_go_ios()}")
    except MaclessError as e:
        bad(str(e), e.hint or "")
    cfg = Config.load()
    godot = None
    try:
        godot = find_godot(godot_arg, cfg.godot)
        ok(f"Godot {godot_version(godot).tag} at {godot}")
    except MaclessError as e:
        bad(str(e), e.hint or "")

    print(bold("\nApple account"))
    if cfg.appstore.complete and Path(cfg.appstore.key_file).expanduser().is_file():
        ok(f"App Store Connect key {cfg.appstore.key_id}")
    else:
        bad("No App Store Connect API key", "Run `macless setup` (docs/setup.md shows where to get the key).")
    try:
        from macless import signing

        ident = signing.load_identity()
        if ident:
            ok(f"Development certificate {ident.common_name} (team {ident.team_id}, expires {ident.expires:%Y-%m-%d})")
        else:
            warn("No development certificate yet: `macless setup` makes one")
    except Exception as e:  # a broken .p12 shouldn't stop the other checks
        bad(f"Couldn't read the certificate in {config.cert_dir()}: {e}", "Run `macless setup --new-cert`.")

    print(bold("\niPhone"))
    try:
        dev = device.pick_device(udid)
        ok(f"{dev}  {dev.udid}")
        mode = device.developer_mode(dev)
        if mode is True:
            ok("Developer Mode is on")
        elif mode is False:
            if fix:
                device.reveal_developer_mode(dev)
                info("Asked the phone to show the Developer Mode switch.")
            bad("Developer Mode is off", device.DEVELOPER_MODE_HINT)
        else:
            warn("Couldn't read Developer Mode (unlock the phone?)")
    except MaclessError as e:
        bad(str(e), e.hint or "")

    print(bold("\nProject"))
    try:
        root = project.find_project(project_dir)
        p = project.load(root, require_preset=False)
        ok(f"{p.name} at {root}")
        if p.preset:
            ok(f"iOS export preset \"{p.preset}\", bundle ID {p.bundle_id or '(none)'}")
            if not project.valid_bundle_id(p.bundle_id):
                bad("The iOS preset needs a bundle ID", "Set it in Project → Export → iOS, or run `macless init`.")
        else:
            bad("No iOS export preset", "Run `macless init`.")
        if p.etc2_astc:
            ok("ETC2/ASTC texture import is on")
        else:
            bad("ETC2/ASTC texture import is off (iOS needs it)", "Run `macless init`, or turn on Project Settings → "
                "Rendering → Textures → VRAM Compression → Import ETC2 ASTC.")
        app = parse_cfg((root / "project.godot").read_text(encoding="utf-8")).get("application", {})
        shows_logo = parse_value(app.get("boot_splash/show_image")) is not False and not app.get("boot_splash/image")
        if shows_logo:
            warn("Players will see the Godot logo at startup (boot splash). To start on your own art: "
                 "Project Settings → Application → Boot Splash → set an Image, or turn Show Image off.")
        if p.icon and is_default_godot_icon(p.icon):
            warn("The app icon is Godot's default robot. Set your own in Project Settings → Application → Config "
                 "→ Icon, or `icon` in macless.toml.")
        if godot:
            ok(f"Orientation {p.orientation}, launch colour {_hex(p.background)}")
    except MaclessError as e:
        bad(str(e), e.hint or "")

    print()
    if problems:
        fail(f"{problems} thing{'s' if problems > 1 else ''} to fix")
        return 1
    ok(bold("All set. Run `macless run` in your game's folder."))
    return 0


def _hex(c: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(x * 255):02x}" for x in c)
