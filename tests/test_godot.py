import pytest

from macless.console import MaclessError
from macless.godot import (
    add_ios_preset,
    gd_string,
    parse_cfg,
    parse_value,
    parse_version,
    read_presets,
    set_cfg_value,
)


def test_parse_cfg_sections_and_multiline_values():
    text = 'top=1\n\n[a]\n\nx="hi"\ny={\n"k": [1,\n2]\n}\nz="has [bracket"\n[b]\nw=Color(1, 0, 0, 1)\n'
    cfg = parse_cfg(text)
    assert cfg[""]["top"] == "1"
    assert cfg["a"]["x"] == '"hi"'
    assert cfg["a"]["y"].startswith("{") and cfg["a"]["y"].endswith("}")
    assert cfg["a"]["z"] == '"has [bracket"'
    assert cfg["b"]["w"] == "Color(1, 0, 0, 1)"


@pytest.mark.parametrize("raw, value", [
    ('"text"', "text"),
    ('"say \\"hi\\"\\n"', 'say "hi"\n'),
    ("true", True),
    ("false", False),
    ("3", 3),
    ("0.5", 0.5),
    ("Color(0.1, 0.2, 0.3, 1)", (0.1, 0.2, 0.3, 1.0)),
    ("PackedStringArray()", "PackedStringArray()"),
    (None, None),
])
def test_parse_value(raw, value):
    assert parse_value(raw) == value


def test_gd_string_escapes():
    assert gd_string('C:\\a "b"') == '"C:\\\\a \\"b\\""'


def test_set_cfg_value_replaces_inserts_and_adds_sections():
    text = "[application]\n\nconfig/name=\"A\"\n\n[rendering]\n\nx=1\n"
    t = set_cfg_value(text, "application", "config/name", '"B"')
    assert 'config/name="B"' in t and 'config/name="A"' not in t
    t = set_cfg_value(t, "rendering", "textures/vram_compression/import_etc2_astc", "true")
    assert parse_cfg(t)["rendering"]["textures/vram_compression/import_etc2_astc"] == "true"
    t = set_cfg_value(t, "display", "window/size/viewport_width", "1280")
    assert parse_cfg(t)["display"]["window/size/viewport_width"] == "1280"
    assert parse_cfg(t)["application"]["config/name"] == '"B"'


@pytest.mark.parametrize("text, number, status, tag", [
    ("4.7.2.stable.official.c1d2e3f4a", "4.7.2", "stable", "4.7.2-stable"),
    ("4.6.beta1.official.abc", "4.6", "beta1", "4.6-beta1"),
    ("some warning\n4.5.1.rc2.mono.official.x", "4.5.1", "rc2", "4.5.1-rc2"),
])
def test_parse_version(text, number, status, tag):
    v = parse_version(text)
    assert (v.number, v.status, v.tag) == (number, status, tag)


def test_parse_version_rejects_garbage():
    with pytest.raises(MaclessError):
        parse_version("hello")


def test_read_and_add_presets(godot_project):
    presets = read_presets(godot_project)
    assert [p.platform for p in presets] == ["Windows Desktop", "iOS"]
    assert presets[1].option("application/bundle_identifier") == "com.example.moonwake"
    add_ios_preset(godot_project, "iOS 2", "com.example.two", "TEAM123", (0.1, 0.2, 0.3))
    presets = read_presets(godot_project)
    assert presets[-1].index == 2 and presets[-1].name == "iOS 2" and presets[-1].platform == "iOS"
    assert presets[-1].option("application/bundle_identifier") == "com.example.two"
    assert presets[-1].option("storyboard/custom_bg_color") == (0.1, 0.2, 0.3, 1.0)


def test_add_preset_to_project_without_presets(tmp_path):
    add_ios_preset(tmp_path, "iOS", "com.example.x", "", (0, 0, 0))
    assert read_presets(tmp_path)[0].index == 0
