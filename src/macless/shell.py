"""The app shell: Godot's iOS engine, compiled once on a Mac (by this project's CI) and reused by everyone.

An iOS build of a Godot game is two things: the engine (native code that has to be compiled with Xcode) and the
game pack (every script, scene and asset, which Godot exports on any OS). The engine only changes when Godot's
version does. So macless downloads a prebuilt, unsigned app for your Godot version once, drops your game's pack,
name, icon and colours into it, and signs it on your PC.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import stat
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from macless import config
from macless.console import MaclessError, debug, human_size, ok, step, warn
from macless.godot import ICON_FILES, GodotVersion, parse_cfg, parse_value
from macless.nib import recolor_launch_screen
from macless.project import Project, res_path

REPO = os.environ.get("MACLESS_SHELL_REPO", "cuneydi33/macless")


@dataclass
class Shell:
    app: Path
    executable: str
    godot: str  # the Godot version it was built from, "" if unknown

    @classmethod
    def at(cls, app: Path) -> Shell:
        info = plistlib.loads((app / "Info.plist").read_bytes())
        meta_file = app.parent / "shell.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
        return cls(app=app, executable=info["CFBundleExecutable"], godot=meta.get("godot", ""))


def shell_tag(version: GodotVersion) -> str:
    return f"shell-{version.tag}"


def shell_url(version: GodotVersion) -> str:
    return f"https://github.com/{REPO}/releases/download/{shell_tag(version)}/macless-shell-{version.tag}.zip"


def _find_app(folder: Path) -> Path | None:
    apps = sorted(folder.glob("*.app")) or sorted(folder.glob("*/*.app")) or sorted(folder.glob("Payload/*.app"))
    return apps[0] if apps else None


def _extract(zip_path: Path, dest: Path) -> None:
    with zipfile.ZipFile(zip_path) as z:
        for member in z.infolist():
            target = (dest / member.filename).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise MaclessError(f"Refusing to unpack {member.filename} outside {dest}")
            z.extract(member, dest)
            mode = member.external_attr >> 16
            if mode and not member.is_dir() and os.name != "nt":
                os.chmod(target, stat.S_IMODE(mode))


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "macless"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, last = 0, 0.0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total and time.monotonic() - last > 0.5:
                    last = time.monotonic()
                    print(f"\r  {human_size(done)} / {human_size(total)}", end="", flush=True)
            if total:
                print(f"\r  {human_size(done)} / {human_size(total)}")
    except urllib.error.HTTPError as e:
        raise MaclessError(f"Download failed ({e.code}): {url}") from None
    except urllib.error.URLError as e:
        raise MaclessError(f"Download failed: {e.reason}") from None


def ensure_shell(version: GodotVersion, override: str | None = None) -> Shell:
    """The shell to build from: --shell PATH (an .app folder, .zip or .ipa), else the cached/downloaded one."""
    if override:
        p = Path(override).expanduser()
        if p.is_dir() and p.suffix == ".app":
            return Shell.at(p)
        if p.is_file() and p.suffix in (".zip", ".ipa"):
            dest = config.shells_dir() / ("custom-" + hashlib.sha256(str(p.resolve()).encode()).hexdigest()[:10])
            stamp = dest / ".source-mtime"
            if not stamp.is_file() or stamp.read_text() != str(p.stat().st_mtime_ns):
                shutil.rmtree(dest, ignore_errors=True)
                dest.mkdir(parents=True)
                _extract(p, dest)
                stamp.write_text(str(p.stat().st_mtime_ns))
            app = _find_app(dest)
            if app:
                return Shell.at(app)
        raise MaclessError(f"--shell must be a .app folder, or a .zip/.ipa holding one (got {p})")

    dest = config.shells_dir() / shell_tag(version)
    app = _find_app(dest) if dest.is_dir() else None
    if app:
        return Shell.at(app)

    url = shell_url(version)
    step(f"Downloading the Godot {version.tag} iOS app shell (once per Godot version)")
    with tempfile.TemporaryDirectory(prefix="macless-") as tmp:
        zip_path = Path(tmp) / "shell.zip"
        try:
            _download(url, zip_path)
        except MaclessError as e:
            raise MaclessError(
                f"There's no prebuilt app shell for Godot {version.tag} yet ({e}).",
                hint=f"Check https://github.com/{REPO}/releases for the versions there are, open an issue asking "
                     "for yours, or build your own (docs/custom-shell.md) and pass --shell PATH.") from None
        sha_file = Path(tmp) / "shell.zip.sha256"
        try:
            _download(url + ".sha256", sha_file)
            want = sha_file.read_text().split()[0].lower()
            got = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            if want != got:
                raise MaclessError(f"The downloaded shell's checksum doesn't match ({got} vs {want}).",
                                   hint="Try again; if it keeps happening, open an issue.")
        except MaclessError as e:
            if "checksum" in str(e):
                raise
            warn("No checksum file next to the shell; skipping the check")
        partial = dest.with_name(dest.name + ".partial")
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir(parents=True)
        _extract(zip_path, partial)
        shutil.rmtree(dest, ignore_errors=True)
        partial.rename(dest)
    app = _find_app(dest)
    if not app:
        raise MaclessError(f"The shell download for {version.tag} holds no .app")
    ok(f"App shell for Godot {version.tag} ready")
    return Shell.at(app)


# ---------------------------------------------------------------------------------------------------------------
# Assembling the game's app
# ---------------------------------------------------------------------------------------------------------------


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)  # a 1 GB pack is "copied" instantly when it's on the same drive
    except OSError:
        shutil.copy2(src, dst)


def gdextension_frameworks(project: Project) -> list[Path]:
    """The iOS dynamic libraries of the project's GDExtensions (the ios-arm64 slice of each)."""
    found: list[Path] = []
    for ext in project.root.rglob("*.gdextension"):
        if ".godot" in ext.parts:
            continue
        libs = parse_cfg(ext.read_text(encoding="utf-8", errors="replace")).get("libraries", {})
        ios = {k: parse_value(v) for k, v in libs.items() if k.startswith("ios")}
        if not ios:
            continue
        key = next((k for k in ios if "release" in k), None) or next(iter(ios))
        value = str(ios[key])
        # res:// paths start at the project; others are relative to the .gdextension file.
        path = res_path(project.root, value) if value.startswith("res://") else ext.parent / value
        if path.suffix == ".xcframework":
            slices = [d for d in path.glob("ios-arm64*") if "simulator" not in d.name]
            items = [x for s in slices for x in s.iterdir() if x.suffix in (".framework", ".dylib")]
            if not items and any(x.suffix == ".a" for s in slices for x in s.iterdir()):
                warn(f"{ext.name}: a static library can't be added to a prebuilt app; it needs a custom shell "
                     "(docs/custom-shell.md)")
            found += items[:1]
        elif path.suffix in (".framework", ".dylib") and path.exists():
            found.append(path)
        elif path.suffix == ".a":
            warn(f"{ext.name}: a static library can't be added to a prebuilt app; it needs a custom shell")
        else:
            debug(f"{ext.name}: no iOS library at {path}")
    return found


def assemble(project: Project, shell: Shell, pack: Path, icons: Path, out_dir: Path) -> Path:
    """Shell + pack + the game's name, bundle ID, icon, orientation and colours = the game's unsigned .app."""
    app = out_dir / f"{project.executable}.app"
    shutil.rmtree(app, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Assets.car holds the shell project's icon and launch image: the game brings its own icon files.
    shutil.copytree(shell.app, app, ignore=shutil.ignore_patterns(
        "*.pck", "_CodeSignature", "embedded.mobileprovision", "Assets.car"))
    if shell.executable != project.executable:
        os.replace(app / shell.executable, app / project.executable)
    _link_or_copy(pack, app / f"{project.executable}.pck")
    for f in ICON_FILES:
        if (icons / f).is_file():
            shutil.copy2(icons / f, app / f)

    for fw in gdextension_frameworks(project):
        target = app / "Frameworks" / fw.name
        target.parent.mkdir(exist_ok=True)
        if fw.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(fw, target, ignore=shutil.ignore_patterns("_CodeSignature"))
        else:
            shutil.copy2(fw, target)
        debug(f"framework {fw.name}")

    plist_path = app / "Info.plist"
    p = plistlib.loads(plist_path.read_bytes())
    p.update({
        "CFBundleExecutable": project.executable,
        "CFBundleName": project.name[:15],
        "CFBundleDisplayName": project.name,
        "CFBundleIdentifier": project.bundle_id,
        "CFBundleShortVersionString": project.version,
        # A new build number every minute: iOS then always takes the new install.
        "CFBundleVersion": str(int(time.time()) // 60),
        "UISupportedInterfaceOrientations": project.orientations,
        "UISupportedInterfaceOrientations~ipad": project.orientations,
        # Development builds: the game's user:// folder shows in the Files app and can be pulled over USB.
        "UIFileSharingEnabled": True,
        "LSSupportsOpeningDocumentsInPlace": True,
    })
    p["CFBundleIcons"] = {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"]}}
    p["CFBundleIcons~ipad"] = {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60", "AppIcon76x76",
                                                                              "AppIcon83.5x83.5"]}}
    if project.orientation == "portrait":
        p["UIInterfaceOrientation"] = "UIInterfaceOrientationPortrait"
    else:
        p.pop("UIInterfaceOrientation", None)
    plist_path.write_bytes(plistlib.dumps(p, fmt=plistlib.FMT_BINARY))

    storyboard = p.get("UILaunchStoryboardName")
    if storyboard and not recolor_launch_screen(app, storyboard, project.background):
        debug("launch screen colour not found; left as it is")
    return app


def make_ipa(app: Path, out: Path) -> Path:
    """An unsigned .ipa (Payload/Name.app), for signing tools like Sideloadly or AltStore."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(app.rglob("*")):
            arc = Path("Payload") / app.name / f.relative_to(app)
            info = zipfile.ZipInfo(arc.as_posix() + ("/" if f.is_dir() else ""),
                                   date_time=time.localtime(f.stat().st_mtime)[:6])
            executable = f.name == app.stem or f.is_dir() or f.suffix == ".dylib"
            info.external_attr = ((0o40755 if f.is_dir() else (0o100755 if executable else 0o100644)) << 16)
            if f.is_dir():
                z.writestr(info, b"")
            else:
                info.compress_type = zipfile.ZIP_STORED if f.suffix == ".pck" else zipfile.ZIP_DEFLATED
                with open(f, "rb") as src, z.open(info, "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    return out
