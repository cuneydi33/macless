import pytest

from macless import cli


def test_split_game_args():
    assert cli._split_game_args(["run", "-v", "--", "--level", "3"]) == (["run", "-v"], ["--level", "3"])
    assert cli._split_game_args(["run"]) == (["run"], [])


def test_every_command_has_a_handler():
    parser = cli.build_parser()
    sub = next(a for a in parser._actions if a.dest == "command")
    assert set(sub.choices) == set(cli.COMMANDS)


def test_help_and_version(capsys):
    assert cli.main([]) == 0
    assert "macless run" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["--version"])


def test_errors_become_exit_code_1(tmp_path, capsys):
    assert cli.main(["pack", "--project", str(tmp_path)]) == 1
    assert "No Godot project" in capsys.readouterr().err
