import struct

from conftest import make_nib

from macless.nib import find_color, recolor, recolor_launch_screen


def test_find_color():
    assert find_color(make_nib((0.071, 0.244, 0.309))) == (0.071, 0.244, 0.309)
    assert find_color(b"no colour here 1.2.3") is None


def test_recolor_replaces_text_and_floats():
    data = make_nib((0.071, 0.244, 0.309))
    out = recolor(data, (0.1, 0.2, 0.3))
    assert b"0.100 0.200 0.300" in out and b"0.071" not in out
    for old, new in zip((0.071, 0.244, 0.309), (0.1, 0.2, 0.3), strict=True):
        assert struct.pack("<f", old) not in out
        assert struct.pack("<f", new) in out
    assert len(out) == len(data)


def test_recolor_handles_double_copies():
    data = make_nib((0.5, 0.25, 0.125)) + struct.pack("<d", 0.25)
    out = recolor(data, (0.0, 1.0, 0.0))
    assert struct.pack("<d", 1.0) in out and struct.pack("<d", 0.25) not in out


def test_recolor_without_colour_is_a_no_op():
    assert recolor(b"plain", (1, 1, 1)) == b"plain"


def test_recolor_clamps_and_rounds():
    out = recolor(make_nib(), (1.2, -0.5, 0.33333))
    assert b"1.000 0.000 0.333" in out


def test_recolor_keeps_the_text_length():
    data = b"x 0.12300000339746 0.456 0.78899997472763 y"
    out = recolor(data, (0.5, 0.25, 1.0))
    assert out == b"x 0.50000000000000 0.250 1.00000000000000 y"


def test_recolor_launch_screen(fake_shell):
    assert recolor_launch_screen(fake_shell, "Launch Screen", (0.2, 0.4, 0.6)) == 1
    assert recolor_launch_screen(fake_shell, "Launch Screen", (0.2, 0.4, 0.6)) == 0  # already that colour
    assert recolor_launch_screen(fake_shell, "Missing", (0, 0, 0)) == 0
