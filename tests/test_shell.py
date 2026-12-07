import plistlib
import zipfile

from macless import project, shell
from macless.godot import ICON_FILES, GodotVersion
from macless.nib import find_color


def _icons(tmp_path):
    icons = tmp_path / "icons"
    icons.mkdir()
    for f in ICON_FILES:
        (icons / f).write_bytes(b"png")
    return icons


def test_assemble(godot_project, fake_shell, tmp_path):
    p = project.load(godot_project)
    pack = tmp_path / "game.pck"
    pack.write_bytes(b"new pack")
    app = shell.assemble(p, shell.Shell.at(fake_shell), pack, _icons(tmp_path), tmp_path / "out")

    assert app.name == "MoonWakeUnicode.app"
    assert (app / "MoonWakeUnicode").read_bytes().startswith(b"\xcf\xfa\xed\xfe")
    assert (app / "MoonWakeUnicode.pck").read_bytes() == b"new pack"
    for gone in ("Shell", "Shell.pck", "Assets.car", "_CodeSignature", "embedded.mobileprovision"):
        assert not (app / gone).exists(), gone
    assert all((app / f).is_file() for f in ICON_FILES)

    info = plistlib.loads((app / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "MoonWakeUnicode"
    assert info["CFBundleDisplayName"] == "Moon Wake: Ünïcode"
    assert len(info["CFBundleName"]) <= 15
    assert info["CFBundleIdentifier"] == "com.example.moonwake"
    assert info["CFBundleShortVersionString"] == "0.3"
    assert info["UISupportedInterfaceOrientations"] == project.PORTRAIT
    assert info["UIInterfaceOrientation"] == "UIInterfaceOrientationPortrait"
    assert "CFBundleIconName" not in info["CFBundleIcons"]["CFBundlePrimaryIcon"]

    nib = (app / "Launch Screen.storyboardc" / "view.nib").read_bytes()
    assert find_color(nib) == (0.1, 0.2, 0.3)
    # the shell itself is untouched
    assert (fake_shell / "Shell.pck").read_bytes() == b"old pack"


def test_assemble_twice_replaces_the_old_app(godot_project, fake_shell, tmp_path):
    p = project.load(godot_project)
    pack = tmp_path / "game.pck"
    pack.write_bytes(b"1")
    out = tmp_path / "out"
    app = shell.assemble(p, shell.Shell.at(fake_shell), pack, _icons(tmp_path), out)
    (app / "stale.txt").write_text("x")
    app = shell.assemble(p, shell.Shell.at(fake_shell), pack, tmp_path / "icons", out)
    assert not (app / "stale.txt").exists()


def test_make_ipa(godot_project, fake_shell, tmp_path):
    p = project.load(godot_project)
    pack = tmp_path / "game.pck"
    pack.write_bytes(b"pack")
    app = shell.assemble(p, shell.Shell.at(fake_shell), pack, _icons(tmp_path), tmp_path / "out")
    ipa = shell.make_ipa(app, tmp_path / "Game.ipa")
    with zipfile.ZipFile(ipa) as z:
        names = z.namelist()
        assert "Payload/MoonWakeUnicode.app/Info.plist" in names
        assert "Payload/MoonWakeUnicode.app/MoonWakeUnicode.pck" in names
        exe = z.getinfo("Payload/MoonWakeUnicode.app/MoonWakeUnicode")
        assert (exe.external_attr >> 16) & 0o111


def test_custom_shell_from_zip(fake_shell, tmp_path):
    z = tmp_path / "custom.zip"
    with zipfile.ZipFile(z, "w") as out:
        for f in fake_shell.rglob("*"):
            if f.is_file():
                out.write(f, f.relative_to(fake_shell.parent))
    s = shell.ensure_shell(GodotVersion("4.7.2", "stable", ""), str(z))
    assert s.executable == "Shell" and s.app.name == "Shell.app"


def test_shell_url():
    v = GodotVersion("4.7.2", "stable", "")
    assert shell.shell_tag(v) == "shell-4.7.2-stable"
    assert shell.shell_url(v).endswith("/releases/download/shell-4.7.2-stable/macless-shell-4.7.2-stable.zip")


def test_gdextension_frameworks(godot_project):
    ext_dir = godot_project / "addons" / "thing"
    fw = ext_dir / "bin" / "libthing.xcframework" / "ios-arm64" / "libthing.framework"
    fw.mkdir(parents=True)
    sim = ext_dir / "bin" / "libthing.xcframework" / "ios-arm64_x86_64-simulator" / "libthing.framework"
    sim.mkdir(parents=True)
    (ext_dir / "thing.gdextension").write_text(
        '[configuration]\nentry_symbol="x"\n\n[libraries]\n'
        'windows.x86_64="res://addons/thing/bin/thing.dll"\n'
        'ios.debug="res://addons/thing/bin/libthing.xcframework"\n'
        'ios.release="bin/libthing.xcframework"\n', encoding="utf-8")
    assert shell.gdextension_frameworks(project.load(godot_project)) == [fw]
