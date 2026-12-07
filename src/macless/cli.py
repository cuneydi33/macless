"""The `macless` command."""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import sys
from pathlib import Path

from macless import __version__, config, console, device, doctor, project, shell, signing
from macless.appstore import AppStoreConnect
from macless.config import Config
from macless.console import MaclessError, Timer, bold, fail, human_size, human_time, info, ok, step, warn
from macless.godot import (
    add_ios_preset,
    export_pack,
    find_godot,
    godot_version,
    is_default_godot_icon,
    render_icons,
    set_cfg_value,
)

EPILOG = """\
everyday loop:
  macless run                 export, install and start your game on the iPhone
  macless run -- --level 3    ...passing arguments to the game (OS.get_cmdline_user_args())

first time:
  macless setup               connect your Apple developer account (once per computer)
  macless init                get a Godot project ready for iOS (once per game)
  macless doctor              check everything

docs: https://github.com/cuneydi33/macless
"""


def _split_game_args(argv: list[str]) -> tuple[list[str], list[str]]:
    if "--" in argv:
        i = argv.index("--")
        return argv[:i], argv[i + 1:]
    return argv, []


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-p", "--project", default=".", help="the Godot project folder (default: here)")
    common.add_argument("--godot", help="path to the Godot editor binary")
    common.add_argument("--udid", help="which iPhone, when more than one is plugged in")
    common.add_argument("-v", "--verbose", action="store_true", help="show what's happening under the hood")

    building = argparse.ArgumentParser(add_help=False)
    building.add_argument("--shell", help="use this app shell (.app folder, .zip or .ipa) instead of the prebuilt one")
    building.add_argument("--no-pack", action="store_true", help="reuse the last exported pack")
    building.add_argument("--fresh-profile", action="store_true", help="remake the provisioning profile")

    parser = argparse.ArgumentParser(
        prog="macless", description="Put your Godot game on a real iPhone from Windows or Linux. No Mac.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"macless {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    s = sub.add_parser("setup", parents=[common], help="connect your Apple developer account (once)")
    s.add_argument("--key-id", help="App Store Connect API key ID")
    s.add_argument("--issuer-id", help="App Store Connect issuer ID")
    s.add_argument("--key-file", help="the AuthKey_XXXXXXXXXX.p8 file")
    s.add_argument("--p12", help="reuse a development certificate you already have (.p12 with its private key)")
    s.add_argument("--p12-password", default=os.environ.get("MACLESS_P12_PASSWORD"),
                   help="its password (or set MACLESS_P12_PASSWORD)")
    s.add_argument("--new-cert", action="store_true", help="make a new development certificate")

    s = sub.add_parser("init", parents=[common], help="get a Godot project ready for iOS (once per game)")
    s.add_argument("--bundle-id", help="the app's bundle ID, like com.yourname.game")
    s.add_argument("-y", "--yes", action="store_true", help="don't ask, use the suggested values")

    sub.add_parser("run", parents=[common, building], help="export + install + launch (the everyday command)")
    sub.add_parser("install", parents=[common, building], help="export + install, don't launch")
    s = sub.add_parser("ipa", parents=[common, building],
                       help="build an unsigned .ipa (for Sideloadly/AltStore with a free Apple ID)")
    s.add_argument("-o", "--output", help="where to write it (default: ./NAME.ipa)")
    sub.add_parser("pack", parents=[common], help="only export the game pack")
    sub.add_parser("launch", parents=[common], help="start the installed game")
    s = sub.add_parser("logs", parents=[common], help="stream the game's log from the phone (Ctrl+C stops)")
    s.add_argument("-m", "--match", help="only lines containing this text")
    s.add_argument("--all", action="store_true", help="also the iOS frameworks' lines, not just the game's own")
    s = sub.add_parser("files", parents=[common], help="the game's user:// folder on the phone: ls, pull, push")
    s.add_argument("action", choices=["ls", "pull", "push"])
    s.add_argument("paths", nargs="*")
    s = sub.add_parser("doctor", parents=[common], help="check that everything is in place")
    s.add_argument("--fix", action="store_true", help="also fix what can be fixed from here")
    sub.add_parser("devices", parents=[common], help="list the iPhones plugged in")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    argv, game_args = _split_game_args(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    console.VERBOSE = getattr(args, "verbose", False)
    try:
        return COMMANDS[args.command](args, game_args) or 0
    except MaclessError as e:
        fail(str(e))
        if e.hint:
            info(e.hint)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


# ---------------------------------------------------------------------------------------------------------------
# setup
# ---------------------------------------------------------------------------------------------------------------


def _ask(prompt: str, default: str = "") -> str:
    if not sys.stdin.isatty():
        if default:
            return default
        raise MaclessError(f"{prompt} is needed", hint="Pass it as an option (see `macless setup --help`).")
    shown = f" [{default}]" if default else ""
    try:
        answer = input(f"  {prompt}{shown}: ").strip()
    except EOFError:
        print()
        if default:
            return default
        raise MaclessError(f"{prompt} is needed", hint="Pass it as an option (see `macless setup --help`).") from None
    return answer or default


def _guess_key_file() -> str:
    home = Path.home()
    for pattern in (".appstoreconnect/private_keys/AuthKey_*.p8", ".appstoreconnect/AuthKey_*.p8",
                    "private_keys/AuthKey_*.p8", "Downloads/AuthKey_*.p8", "Desktop/AuthKey_*.p8"):
        found = sorted(glob.glob(str(home / pattern)), key=os.path.getmtime, reverse=True)
        if found:
            return found[0]
    return ""


def cmd_setup(args, _game_args) -> int:
    cfg = Config.load()
    if args.godot:
        cfg.godot = str(Path(args.godot).resolve())
        ok(f"Godot: {cfg.godot}")

    key = cfg.appstore
    if args.key_file or args.key_id or args.issuer_id or not key.complete:
        if not key.complete:
            print(bold("Connect your Apple developer account"))
            info("macless uses an App Store Connect API key to make your signing certificate and profiles.")
            info("Make one at https://appstoreconnect.apple.com/access/integrations/api (role: Admin or Developer).")
            info("Step-by-step with pictures: https://github.com/cuneydi33/macless/blob/main/docs/setup.md\n")
        key_file = args.key_file or _ask("Path to the AuthKey_XXXXXXXXXX.p8 file", _guess_key_file() or key.key_file)
        src = Path(key_file).expanduser()
        if not src.is_file():
            raise MaclessError(f"No such file: {src}")
        guessed_id = src.stem.replace("AuthKey_", "") if src.stem.startswith("AuthKey_") else ""
        key.key_id = args.key_id or _ask("Key ID", guessed_id or key.key_id)
        key.issuer_id = args.issuer_id or _ask("Issuer ID (top of the API keys page)", key.issuer_id)
        # Keep our own copy: a key left in Downloads tends to disappear.
        dest = config.home() / f"AuthKey_{key.key_id}.p8"
        if src.resolve() != dest.resolve():
            config.write_secret(dest, src.read_bytes())
        key.key_file = str(dest)

    asc = AppStoreConnect(key)
    step("Checking the key with App Store Connect")
    asc.certificates()
    ok("App Store Connect key works")
    cfg.appstore = key
    cfg.save()

    if args.p12:
        if not args.p12_password:
            args.p12_password = _ask(".p12 password")
        identity = signing.import_p12(Path(args.p12).expanduser(), args.p12_password)
        if signing.certificate_on_account(asc, identity) is None:
            raise MaclessError("That certificate isn't on this Apple account (or was revoked).")
        ok(f"Using certificate {identity.common_name}")
    elif args.new_cert or signing.load_identity() is None:
        identity = signing.create_certificate(asc)
    else:
        identity, _ = signing.ensure_identity(asc)
        ok(f"Certificate {identity.common_name} (expires {identity.expires:%Y-%m-%d})")
    cfg.team_id = identity.team_id
    cfg.save()

    try:
        dev = device.pick_device(args.udid)
        signing.ensure_device(asc, dev.udid, dev.name)
        ok(f"{dev} is registered")
    except MaclessError as e:
        warn(f"{e} The iPhone gets registered on the first `macless run` instead.")

    print()
    ok(bold("Setup done.") + " Next, in your game's folder: `macless init`, then `macless run`.")
    return 0


# ---------------------------------------------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------------------------------------------

TOML_TEMPLATE = """# macless settings for this game. Everything is optional: by default macless reads your
# project.godot and iOS export preset. Uncomment a line to override it.
# Docs: https://github.com/cuneydi33/macless#configuration

# name = "{name}"
# bundle_id = "{bundle}"
# preset = "{preset}"
# orientation = "{orientation}"   # landscape | portrait | all
# icon = "res://icon.png"     # PNG or SVG, drawn on `background`
# background = "{bg}"     # launch screen colour (and behind the icon)
# version = "1.0"
"""


def cmd_init(args, _game_args) -> int:
    root = project.find_project(Path(args.project))
    p = project.load(root, require_preset=False)
    cfg = Config.load()
    print(bold(f"Getting {p.name} ready for iOS"))

    if not p.preset:
        suggestion = f"com.{(cfg.team_id or 'yourname').lower()}.{project.slug(p.name).lower()}"
        bundle = args.bundle_id or (suggestion if args.yes else _ask("Bundle ID", suggestion))
        if not project.valid_bundle_id(bundle):
            raise MaclessError(f"{bundle!r} isn't a valid bundle ID", hint="Use reverse-domain style: com.you.game")
        add_ios_preset(root, "iOS", bundle, cfg.team_id, p.background)
        ok(f"Added an iOS export preset (bundle ID {bundle})")
    else:
        ok(f"iOS export preset \"{p.preset}\" is there")
        if args.bundle_id:
            warn("--bundle-id ignored: the preset already has one (change it in Project → Export)")

    if not p.etc2_astc:
        path = root / "project.godot"
        path.write_text(set_cfg_value(path.read_text(encoding="utf-8"), "rendering",
                                      "textures/vram_compression/import_etc2_astc", "true"), encoding="utf-8")
        ok("Turned on ETC2/ASTC texture import (iOS needs it; Godot re-imports textures on the next export)")

    p = project.load(root)
    toml = root / "macless.toml"
    if not toml.exists():
        bg = "#" + "".join(f"{round(c * 255):02x}" for c in p.background)
        toml.write_text(TOML_TEMPLATE.format(name=p.name, bundle=p.bundle_id, preset=p.preset,
                                             orientation=p.orientation, bg=bg), encoding="utf-8")
        ok("Wrote macless.toml (all optional overrides)")
    if p.icon and is_default_godot_icon(p.icon):
        warn("Your app icon is still Godot's robot: set your own in Project Settings → Application → Config → Icon")
    print()
    ok(bold("Ready.") + " Plug in your iPhone and run `macless run`.")
    return 0


# ---------------------------------------------------------------------------------------------------------------
# building
# ---------------------------------------------------------------------------------------------------------------


class Build:
    """The shared front half of run / install / ipa."""

    def __init__(self, args):
        self.args = args
        self.cfg = Config.load()
        self.project = project.load(Path(args.project))
        self.godot = find_godot(args.godot, self.cfg.godot)
        self.version = godot_version(self.godot)
        self.out = config.build_dir(self.project.bundle_id)
        self.pack_path = self.out / f"{self.project.executable}.pck"

    def pack(self) -> None:
        p = self.project
        if getattr(self.args, "no_pack", False) and self.pack_path.is_file():
            info(f"Reusing the last pack ({human_size(self.pack_path.stat().st_size)})")
            return
        step(f"Exporting {p.name} with Godot {self.version.tag} (preset \"{p.preset}\")")
        with Timer() as t:
            export_pack(self.godot, p.root, p.preset, self.pack_path)
        ok(f"Pack {human_size(self.pack_path.stat().st_size)} in {human_time(t.seconds)}")

    def icons(self) -> Path:
        p = self.project
        icons = self.out / "icons"
        if p.icon and p.icon.is_file():
            stamp = f"{p.icon.resolve()}|{p.icon.stat().st_mtime_ns}|{p.background}"
            stamp_file = icons / ".stamp"
            if not (stamp_file.is_file() and stamp_file.read_text(encoding="utf-8") == stamp):
                render_icons(self.godot, p.icon, icons, p.background)
                stamp_file.write_text(stamp, encoding="utf-8")
        else:
            warn("No app icon found (Project Settings → Application → Config → Icon); the home screen shows a blank")
        return icons

    def app(self) -> Path:
        sh = shell.ensure_shell(self.version, self.args.shell)
        if sh.godot and sh.godot != self.version.tag:
            warn(f"The app shell was built from Godot {sh.godot} but your editor is {self.version.tag}; "
                 "the game may not start. Use the same version for both.")
        self.pack()
        icons = self.icons()
        return shell.assemble(self.project, sh, self.pack_path, icons, self.out)


def _install(args, launch: bool, game_args: list[str]) -> int:
    with Timer() as total:
        b = Build(args)
        p = b.project
        dev = device.pick_device(args.udid)
        ok(f"iPhone: {dev}")
        asc = AppStoreConnect(b.cfg.appstore)
        identity, cert = signing.ensure_identity(asc)
        if args.fresh_profile:
            (config.profiles_dir() / f"{p.bundle_id}.mobileprovision").unlink(missing_ok=True)
        profile = signing.ensure_profile(asc, identity, cert, p.bundle_id, p.name, dev.udid, dev.name)
        app = b.app()
        step(f"Signing and installing {p.name} on {dev.name}")
        with Timer() as t:
            device.sign_and_install(app, identity.p12, identity.password, profile, dev)
        ok(f"Installed {p.bundle_id} in {human_time(t.seconds)}")
        if launch:
            mode = device.developer_mode(dev)
            if mode is False:
                warn("Installed, but the iPhone's Developer Mode is off, so it can't open the game yet.")
                info(device.DEVELOPER_MODE_HINT)
                return 1
            step("Launching")
            device.launch(dev, p.bundle_id, game_args)
            ok(f"{p.name} is running on {dev.name}")
    info(f"Done in {human_time(total.seconds)}. Logs: `macless logs`")
    return 0


def cmd_run(args, game_args) -> int:
    return _install(args, True, game_args)


def cmd_install(args, game_args) -> int:
    return _install(args, False, game_args)


def cmd_ipa(args, _game_args) -> int:
    b = Build(args)
    app = b.app()
    out = Path(args.output or f"{b.project.executable}.ipa").resolve()
    step("Packing the .ipa")
    shell.make_ipa(app, out)
    ok(f"{out} ({human_size(out.stat().st_size)}), unsigned")
    info("Sign and install it with Sideloadly or AltStore (a free Apple ID works; apps then expire after 7 days).")
    return 0


def cmd_pack(args, _game_args) -> int:
    Build(args).pack()
    return 0


def _installed_project(args) -> project.Project:
    return project.load(Path(args.project))


def cmd_launch(args, game_args) -> int:
    p = _installed_project(args)
    dev = device.pick_device(args.udid)
    device.launch(dev, p.bundle_id, game_args)
    ok(f"{p.name} is running on {dev.name}")
    return 0


def cmd_logs(args, _game_args) -> int:
    p = _installed_project(args)
    dev = device.pick_device(args.udid)
    info(f"{p.name}'s log on {dev.name} (Ctrl+C stops)")
    return device.logs(dev, p.executable, args.match, args.all)


def cmd_files(args, _game_args) -> int:
    p = _installed_project(args)
    device.files(device.pick_device(args.udid), p.bundle_id, args.action, args.paths)
    return 0


def cmd_doctor(args, _game_args) -> int:
    return doctor.run(Path(args.project), args.godot, args.udid, args.fix)


def cmd_devices(args, _game_args) -> int:
    devices = device.list_devices()
    if not devices:
        warn("No iPhone plugged in.")
        info(device.DRIVER_HINT)
        return 1
    width = shutil.get_terminal_size().columns
    for d in devices:
        print(f"{d.udid}  {d}"[:width])
    return 0


COMMANDS = {"setup": cmd_setup, "init": cmd_init, "run": cmd_run, "install": cmd_install, "ipa": cmd_ipa,
            "pack": cmd_pack, "launch": cmd_launch, "logs": cmd_logs, "files": cmd_files, "doctor": cmd_doctor,
            "devices": cmd_devices}
