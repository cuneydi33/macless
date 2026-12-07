import plistlib
import struct
from pathlib import Path

import pytest

PROJECT_GODOT = """; Engine configuration file.
config_version=5

[application]

config/name="Moon Wake: Ünïcode"
config/icon="res://icon.png"
config/features=PackedStringArray("4.7", "Mobile")
boot_splash/bg_color=Color(0.1, 0.2, 0.3, 1)

[display]

window/handheld/orientation=1

[rendering]

renderer/rendering_method="mobile"
"""

EXPORT_PRESETS = """[preset.0]

name="Windows"
platform="Windows Desktop"
export_path=""

[preset.0.options]

binary_format/embed_pck=false

[preset.1]

name="iOS"
platform="iOS"
export_path=""
include_filter="a/*, b/*"

[preset.1.options]

application/bundle_identifier="com.example.moonwake"
application/short_version="0.3"
storyboard/use_custom_bg_color=false
storyboard/custom_bg_color=Color(0.5, 0.5, 0.5, 1)
"""


@pytest.fixture(autouse=True)
def macless_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MACLESS_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def godot_project(tmp_path) -> Path:
    root = tmp_path / "game"
    root.mkdir()
    (root / "project.godot").write_text(PROJECT_GODOT, encoding="utf-8")
    (root / "export_presets.cfg").write_text(EXPORT_PRESETS, encoding="utf-8")
    return root


def make_nib(color=(0.071, 0.244, 0.309)) -> bytes:
    text = b"%.3f %.3f %.3f" % color
    floats = b"".join(struct.pack("<f", c) for c in color)
    return b"NIBArchive\x01\x00\x00\x00UIRed" + floats + b"UIColor" + text + b"\x00tail"


@pytest.fixture
def fake_shell(tmp_path) -> Path:
    """A minimal stand-in for a compiled Godot iOS app."""
    app = tmp_path / "shells" / "Shell.app"
    (app / "Launch Screen.storyboardc").mkdir(parents=True)
    (app / "_CodeSignature").mkdir()
    (app / "_CodeSignature" / "CodeResources").write_text("old")
    (app / "Shell").write_bytes(b"\xcf\xfa\xed\xfe binary")
    (app / "Shell.pck").write_bytes(b"old pack")
    (app / "Assets.car").write_bytes(b"car")
    (app / "embedded.mobileprovision").write_bytes(b"old profile")
    (app / "Launch Screen.storyboardc" / "view.nib").write_bytes(make_nib())
    info = {"CFBundleExecutable": "Shell", "CFBundleIdentifier": "org.godotengine.shell",
            "CFBundleName": "Shell", "UILaunchStoryboardName": "Launch Screen",
            "CFBundleIcons": {"CFBundlePrimaryIcon": {"CFBundleIconFiles": ["AppIcon60x60"],
                                                      "CFBundleIconName": "AppIcon"}},
            "UISupportedInterfaceOrientations": ["UIInterfaceOrientationLandscapeLeft"]}
    (app / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    return app
