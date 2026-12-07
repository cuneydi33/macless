import pytest

from macless import project
from macless.console import MaclessError


def test_load_reads_project_and_preset(godot_project):
    p = project.load(godot_project)
    assert p.name == "Moon Wake: Ünïcode"
    assert p.executable == "MoonWakeUnicode"
    assert p.bundle_id == "com.example.moonwake"
    assert p.preset == "iOS"
    assert p.orientation == "portrait"
    assert p.orientations == project.PORTRAIT
    assert p.background == (0.1, 0.2, 0.3)  # boot splash colour (the preset's custom colour is off)
    assert p.icon == godot_project / "icon.png"
    assert p.version == "0.3"
    assert p.etc2_astc is False


def test_finds_project_from_a_subfolder(godot_project):
    sub = godot_project / "scenes" / "deep"
    sub.mkdir(parents=True)
    assert project.find_project(sub) == godot_project


def test_no_project(tmp_path):
    with pytest.raises(MaclessError):
        project.find_project(tmp_path)


def test_toml_overrides(godot_project):
    (godot_project / "macless.toml").write_text(
        'name = "Moonwake"\nbundle_id = "com.example.other"\norientation = "all"\nbackground = "#ff8000"\n'
        'icon = "art/i.svg"\nversion = "2.0"\n', encoding="utf-8")
    p = project.load(godot_project)
    assert (p.name, p.executable, p.bundle_id, p.orientation, p.version) == (
        "Moonwake", "Moonwake", "com.example.other", "all", "2.0")
    assert p.background == pytest.approx((1.0, 128 / 255, 0.0))
    assert p.icon == godot_project / "art" / "i.svg"


def test_preset_custom_bg_wins_over_boot_splash(godot_project):
    path = godot_project / "export_presets.cfg"
    path.write_text(path.read_text().replace("use_custom_bg_color=false", "use_custom_bg_color=true"))
    assert project.load(godot_project).background == (0.5, 0.5, 0.5)


def test_missing_preset_is_an_error_unless_allowed(godot_project):
    (godot_project / "export_presets.cfg").unlink()
    with pytest.raises(MaclessError, match="no iOS export preset"):
        project.load(godot_project)
    assert project.load(godot_project, require_preset=False).preset == ""


def test_bad_bundle_id(godot_project):
    path = godot_project / "export_presets.cfg"
    path.write_text(path.read_text().replace("com.example.moonwake", "nodots"))
    with pytest.raises(MaclessError, match="bundle ID"):
        project.load(godot_project)


@pytest.mark.parametrize("value, rgb", [
    ("#000000", (0, 0, 0)),
    ("ffffff", (1, 1, 1)),
    ("0.5, 0.25, 0", (0.5, 0.25, 0)),
    ((0.1, 0.2, 0.3, 1.0), (0.1, 0.2, 0.3)),
])
def test_parse_color(value, rgb):
    assert project.parse_color(value) == pytest.approx(rgb)


def test_slug():
    assert project.slug("Çılgın Şehir 2!") == "CilginSehir2"
    assert project.slug("???") == "Game"


@pytest.mark.parametrize("b, valid", [("com.a.b", True), ("com.a-b.c9", True), ("nodots", False), ("a..b", False),
                                      ("com.a b", False), ("", False)])
def test_valid_bundle_id(b, valid):
    assert project.valid_bundle_id(b) is valid


def test_csharp_projects_are_refused(godot_project):
    (godot_project / "Game.csproj").write_text("<Project/>")
    with pytest.raises(MaclessError, match="C#"):
        project.load(godot_project)
