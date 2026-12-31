import json

import pytest
from conftest import COMMANDS, FakeRun

from keynudge import cli
from keynudge.adapters.ghostty import Ghostty
from keynudge.adapters.hyprland import Hyprland
from keynudge.adapters.tmux import Tmux


@pytest.fixture
def run(make, capsys):
    def go(*argv, adapters=None, layout="us"):
        if adapters is None:
            adapters = [make(a) for a in COMMANDS]
        for adapter in adapters:
            adapter.detect = getattr(adapter, "fake_detect", lambda: True)
        code = cli.main(list(argv), adapters=adapters, layout=layout)
        printed = capsys.readouterr()
        return code, printed.out, printed.err

    return go


def broken():
    return Tmux(run=FakeRun({}))


def missing():
    adapter = Tmux(run=FakeRun({}))
    adapter.fake_detect = lambda: False
    return adapter


def test_find_lists_everything(run):
    code, out, err = run("find")
    assert code == 0 and err == ""
    assert "Super + W" in out and "Close window" in out
    assert "Ctrl + Space, C" in out and "tmux (prefix)" in out


def actions(out):
    return [h["action"] for h in json.loads(out)["hotkeys"]]


def test_find_by_action_ignores_case_and_order(run):
    _, out, _ = run("find", "WINDOW", "close", "--app", "hyprland", "--json")
    assert set(actions(out)) == {"Close window"}


@pytest.mark.parametrize("keys", [["super+w"], ["Super", "+", "W"], ["super", "w"]])
def test_find_by_keys(run, keys):
    _, out, _ = run("find", *keys, "--json", "--app", "hyprland")
    assert "Close window" in actions(out)
    assert "Switch to workspace 3" not in actions(out)


def test_find_by_keys_in_another_spelling(run):
    _, out, _ = run("find", "alt+return", "--json")
    assert actions(out) == ["Split pane vertically"]


def test_find_by_app_name_or_mode(run):
    _, out, _ = run("find", "tmux", "prefix", "--json")
    assert {h["app"] for h in json.loads(out)["hotkeys"]} == {"tmux"}


def test_find_nothing(run):
    code, out, _ = run("find", "no such thing")
    assert code == 0
    assert out.strip() == "No hotkey found."


def test_json_has_a_version_and_every_field(run):
    _, out, _ = run("find", "super+w", "--json")
    data = json.loads(out)
    assert data["version"] == 1
    assert data["unreadable"] == []
    assert data["hotkeys"] == [
        {
            "id": "hyprland:close-window:super+w",
            "action": "Close window",
            "app": "hyprland",
            "keys": "SUPER+W",
            "label": "Super + W",
            "mode": "",
            "on_release": False,
            "passes_on": False,
            "leader": False,
            "source": None,
            "editable": False,
        }
    ]


def test_check_names_who_comes_first(run):
    code, out, _ = run("check")
    assert code == 0
    assert "Ctrl + Alt + ↑" in out
    assert 'Ghostty "Goto split: up" may hide tmux "select-pane -U"' in out
    assert 'Hyprland "Resize split up" may hide Ghostty "Resize split: up,10"' in out
    assert 'Hyprland runs "Focus on next window" and "Reveal active window on top"' in out


def test_check_json(run):
    _, out, _ = run("check", "--json")
    data = json.loads(out)
    assert data["version"] == 1
    kinds = {(o["keys"], o["kind"]) for o in data["overlaps"]}
    assert ("CTRL+ALT+UP", "hidden") in kinds
    assert ("ALT+TAB", "together") in kinds


def test_check_never_promises_more_than_it_knows(run, make):
    _, out, _ = run("check", adapters=[make(Ghostty)])
    assert "No known clash" in out


def test_one_unreadable_app_does_not_hide_the_others(run, make):
    code, out, err = run("find", adapters=[make(Hyprland), broken()])
    assert code == 0
    assert "Close window" in out
    assert "tmux" in err


def test_check_warns_about_what_it_could_not_read(run, make):
    code, _, err = run("check", adapters=[make(Ghostty), broken()])
    assert code == 0
    assert "tmux could not be read" in err


def test_unreadable_app_is_in_the_json(run, make):
    _, out, _ = run("find", "--json", adapters=[make(Hyprland), broken()])
    assert json.loads(out)["unreadable"][0]["app"] == "tmux"


def test_nothing_readable_is_an_error(run):
    code, _, err = run("find", adapters=[broken()])
    assert code == 1
    assert "tmux" in err


def test_asking_for_an_unreadable_app_is_an_error(run, make):
    code, _, _ = run("find", "--app", "tmux", adapters=[make(Hyprland), broken()])
    assert code == 1


def test_doctor_reports_each_app(run, make):
    code, out, _ = run("doctor", adapters=[make(Hyprland), broken()])
    assert code == 0
    assert "24 hotkeys" in out
    assert "could not be read" in out
    assert "only check hotkeys it can read" in out


def test_doctor_reports_missing_apps_and_unread_lines(run, make):
    ghostty = make(Ghostty, {("ghostty", "+list-keybinds", "--plain"): "gibberish\n"})
    _, out, _ = run("doctor", adapters=[ghostty, missing()])
    assert "not installed" in out
    assert "gibberish" in out


def test_doctor_json(run, make):
    _, out, _ = run("doctor", "--json", adapters=[make(Hyprland), broken(), missing()])
    data = json.loads(out)
    assert [a["status"] for a in data["apps"]] == ["read", "unreadable", "missing"]
    assert data["apps"][0]["hotkeys"] == 24


@pytest.mark.parametrize("argv", [[], ["nonsense"], ["find", "--app", "nope"], ["set"]])
def test_wrong_use_exits_with_2(run, argv):
    with pytest.raises(SystemExit) as stopped:
        run(*argv)
    assert stopped.value.code == 2


def test_crash_in_one_adapter_is_contained(run, make):
    ghostty = make(Ghostty)
    ghostty.read = lambda: 1 / 0
    code, out, err = run("find", adapters=[make(Hyprland), ghostty])
    assert code == 0
    assert "Close window" in out and "Ghostty could not be read" in err


def test_one_letter_means_a_key_or_a_whole_word(run):
    _, out, _ = run("find", "3", "--json", "--app", "hyprland")
    assert set(actions(out)) == {"Switch to workspace 3", "Move window to workspace 3"}


def test_find_by_the_key_names_people_see(run):
    _, out, _ = run("find", "wheel", "up", "--json", "--app", "tmux")
    assert actions(out) == ["previous-window"]


def test_doctor_names_the_layout(run):
    _, out, _ = run("doctor", layout="fr (azerty)")
    assert "fr (azerty)" in out


def test_unknown_layout_is_never_silent(run):
    _, out, _ = run("doctor", layout=None)
    assert "layout could not be read" in out
    _, _, err = run("find", layout=None)
    assert "layout could not be read" in err
    _, out, _ = run("doctor", "--json", layout=None)
    assert json.loads(out)["layout"] is None


def test_unknown_layout_without_hyprland_is_left_to_doctor(run, make):
    _, _, err = run("find", adapters=[make(Ghostty)], layout=None)
    assert err == ""
