import json
import time

import pytest
from conftest import COMMANDS, FakeRun

from keynudge import cli
from keynudge.adapters.base import start_command
from keynudge.adapters.ghostty import Ghostty
from keynudge.adapters.hyprland import Hyprland
from keynudge.adapters.tmux import Tmux


@pytest.fixture
def run(make, capsys):
    def go(*argv, adapters=None, layout="us", run=None):
        if adapters is None:
            adapters = [make(a) for a in COMMANDS]
        for adapter in adapters:
            adapter.detect = getattr(adapter, "fake_detect", lambda: True)
        code = cli.main(list(argv), adapters=adapters, layout=layout, run=run or FakeRun({}))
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


@pytest.mark.parametrize(
    "argv",
    [
        ["nonsense"],
        ["background", "shiny"],
        ["setup", "--json"],
        ["find", "--app", "nope"],
        ["set"],
    ],
)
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


# --- the palette and what it calls


class Recorder(FakeRun):
    """Remembers the commands it was asked to run."""

    def __init__(self, answers):
        super().__init__(answers)
        self.asked = []

    def __call__(self, *command):
        self.asked.append(command)
        return super().__call__(*command)


OPEN = ("omarchy-shell", "shell", "toggle", "keynudge.palette", "{}")
RECORDS = ("omarchy-menu-keybindings", "--records")
CLOSE = ("omarchy-menu-keybindings", "--dispatch", "lua", "hl.dsp.window.close()")
SAMPLE = "SUPER + W → Close window\tlua\thl.dsp.window.close()\n"


def test_no_command_opens_the_palette(run):
    desktop = Recorder({OPEN: ""})
    assert run(run=desktop) == (0, "", "")
    assert desktop.asked == [OPEN]


def test_opening_without_omarchy_says_what_to_do(run):
    code, _, err = run()
    assert code == 1
    assert "keynudge setup" in err


def test_palette_json(run, home):
    (home / ".config/keynudge").mkdir(parents=True)
    (home / ".config/keynudge/config.toml").write_text("[look]\ncorners = 4\nfont = 3\n")
    blur = ("hyprctl", "getoption", "decoration:blur:enabled", "-j")
    answers = {
        RECORDS: SAMPLE,
        blur: '{"bool": true}',
        ("omarchy-hyprland-window-transparency",): "glassy\n",
    }
    code, out, _ = run("palette", "--json", run=FakeRun(answers))
    data = json.loads(out)
    assert code == 0
    assert data["version"] == 1
    assert data["look"] == {
        "background": "glassy",
        "choice": "follow",
        "blur": True,
        "corners": 4,
        "font": "Inter",
    }
    assert any("font" in message for message in data["messages"])
    assert str(home / ".config/keynudge/config.toml") in data["watch"]
    assert [h["action"] for h in data["hotkeys"] if h["run"]] == ["Close window"]


def test_palette_json_with_nothing_readable_still_has_a_look(run):
    code, out, _ = run("palette", "--json", adapters=[broken()])
    data = json.loads(out)
    assert code == 0
    assert data["look"]["background"] == "opaque" and data["look"]["blur"] is False
    assert data["messages"]


def test_run_an_action(run):
    desktop = Recorder({RECORDS: SAMPLE, CLOSE: "ok"})
    code, _, _ = run("run", "hyprland:close-window:super+w", run=desktop)
    assert code == 0
    assert desktop.asked[-1] == CLOSE


@pytest.mark.parametrize("which", ["nope", "hyprland:switch-to-workspace-3:super+3"])
def test_run_only_what_is_known(run, which):
    desktop = Recorder({RECORDS: SAMPLE})
    code, _, err = run("run", which, run=desktop)
    assert code == 1 and err
    assert not any("--dispatch" in command for command in desktop.asked)


def test_ignored_apps_are_not_checked(run, home):
    (home / ".config/keynudge").mkdir(parents=True)
    (home / ".config/keynudge/config.toml").write_text('[apps]\nignore = ["hyprland"]\n')
    _, out, _ = run("check", "--json")
    apps = {h["app"] for o in json.loads(out)["overlaps"] for h in (*o["first"], *o["others"])}
    assert apps == {"ghostty", "tmux"}


def test_background_is_saved(run, home):
    code, _, _ = run("background", "glassy")
    assert code == 0
    assert 'background = "glassy"' in (home / ".config/keynudge/config.toml").read_text()


def test_config_makes_the_file_and_opens_it(run, home, monkeypatch):
    path = home / ".config/keynudge/config.toml"
    started = []
    monkeypatch.setattr(cli, "start_command", lambda *command: started.append(command))
    code, out, _ = run("config")
    assert code == 0
    assert started == [("omarchy-launch-editor", str(path))]
    assert path.exists()
    assert str(path) in out


# --- setup and remove


@pytest.fixture
def omarchy(home):
    (home / ".config/hypr").mkdir(parents=True)
    (home / ".config/hypr/hyprland.lua").write_text('require("default.hypr.omarchy")\n')
    (home / ".config/omarchy").mkdir()
    (home / ".config/omarchy/shell.json").write_text('{"version": 1, "plugins": []}\n')
    return home


def snapshot(home):
    return {p: p.read_bytes() for p in (home / ".config").rglob("*") if p.is_file()}


def test_setup_shows_the_line_and_asks(run, omarchy, monkeypatch):
    before = snapshot(omarchy)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    asked = []
    monkeypatch.setattr("builtins.input", lambda text: asked.append(text) or "n")
    code, out, _ = run("setup")
    assert code == 1 and asked
    assert "pcall(dofile" in out and "hyprland.lua" in out
    assert "shell.json" in out and "keynudge remove" in out
    assert snapshot(omarchy) == before


def test_setup_without_a_terminal_changes_nothing(run, omarchy):
    before = snapshot(omarchy)
    code, _, err = run("setup")
    assert code == 1 and "--yes" in err
    assert snapshot(omarchy) == before


def test_setup_dry_run(run, omarchy):
    before = snapshot(omarchy)
    code, out, _ = run("setup", "--dry-run", "--json")
    data = json.loads(out)
    assert code == 4, "Hyprland did not answer, so it cannot be right"
    assert data["status"] == "rejected"
    assert {f["change"] for f in data["files"]} == {"create", "edit"}
    assert snapshot(omarchy) == before


def test_setup_that_is_rejected_exits_with_4(run, omarchy):
    before = snapshot(omarchy)
    code, out, _ = run("setup", "--yes", "--json")
    assert code == 4
    assert json.loads(out)["status"] == "rejected"
    assert snapshot(omarchy) == before


def test_setup_elsewhere_is_an_error(run):
    code, _, err = run("setup", "--yes")
    assert code == 1
    assert "hyprland.lua" in err


def test_remove_when_there_is_nothing(run, omarchy):
    code, out, _ = run("remove", "--yes")
    assert code == 0
    assert "not set up" in out


def test_doctor_tells_when_the_module_failed(run, omarchy, monkeypatch):
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "abc")
    _, out, _ = run("doctor")
    assert "not set up" in out
    from keynudge.setup import LINE

    (omarchy / ".config/hypr/hyprland.lua").write_text(LINE + "\n")

    class Broken(FakeRun):
        def __call__(self, *command):
            return "false cannot open file" if "repl" in command else super().__call__(*command)

    _, out, _ = run("doctor", run=Broken({}))
    assert "cannot open file" in out


def test_an_editor_is_not_stopped_or_waited_for(tmp_path):
    started = time.monotonic()
    start_command("sh", "-c", f"sleep 0.3; touch {tmp_path}/still-running")
    assert time.monotonic() - started < 0.2
    time.sleep(0.6)
    assert (tmp_path / "still-running").exists()


@pytest.mark.parametrize("command", ["setup", "remove"])
def test_a_cut_off_change_is_undone_before_looking(run, omarchy, command):
    """Otherwise the answer is about files that are about to be put back."""
    asked = []
    original = cli.Setup.repair
    cli.Setup.repair = lambda self: asked.append("repair") or original(self)
    look = "installation" if command == "setup" else "removal"
    before = getattr(cli.Setup, look)
    setattr(cli.Setup, look, lambda self: asked.append("look") or before(self))
    try:
        run(command, "--yes")
    finally:
        cli.Setup.repair = original
        setattr(cli.Setup, look, before)
    assert asked[:2] == ["repair", "look"]


def test_background_dry_run(run, home):
    code, out, _ = run("background", "glassy", "--dry-run")
    assert code == 0 and "glassy" in out
    assert not (home / ".config/keynudge").exists()


def test_the_screen_starts_a_repair_that_outlives_it(run, home, monkeypatch):
    """Putting shell.json back unloads the screen, which stops everything it started."""
    started = []
    monkeypatch.setattr(cli, "start_command", lambda *command: started.append(command))
    run("palette", "--json")
    assert started == []
    state = home / ".local/state/keynudge"
    state.mkdir(parents=True)
    (state / "pending.json").write_text("{}")
    _, out, _ = run("palette", "--json")
    assert started[0][-1] == "repair"
    assert (state / "pending.json").exists()
    assert "being undone" in json.loads(out)["messages"][0]


def test_repair(run, home):
    code, out, _ = run("repair")
    assert code == 0 and "nothing to repair" in out.lower()
    state = home / ".local/state/keynudge"
    state.mkdir(parents=True, exist_ok=True)
    (state / "pending.json").write_text("{}")
    _, out, _ = run("repair")
    assert "damaged" in out
