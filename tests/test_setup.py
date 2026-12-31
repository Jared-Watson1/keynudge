"""`keynudge setup` and `keynudge remove`, in a temporary home with a pretend desktop."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from keynudge import setup
from keynudge.adapters.base import ReadError
from keynudge.core import config
from keynudge.core.writer import Refused

HYPR = """-- mine
dofile("bootstrap.lua")

-- Load Omarchy defaults.
require("default.hypr.omarchy")
require("hypr.bindings")
"""
SHELL = '{\n  "version": 1,\n  "bar": {"plugins": [1]},\n  "plugins": []\n}\n'


class Desktop:
    """Answers the commands setup uses, going by the files that are really there."""

    def __init__(self, home):
        self.home = home
        self.running = True
        self.shell = True
        self.taken = True
        self.errors = ""
        self.lost_hotkey = False
        self.rejects = False
        self.reloads = 0

    @property
    def loaded(self):
        text = (self.home / ".config/hypr/hyprland.lua").read_text(errors="replace")
        return setup.LINE in text and (self.home / ".config/keynudge/hyprland.lua").exists()

    def __call__(self, *command):
        name, *rest = command
        if name == "Hyprland":
            if self.rejects:
                error = ReadError("Hyprland failed: some log line")
                error.output = "some log line\n==== Config parsing result:\n\nline 4: boom\n"
                raise error
            return self.check(rest[-1])
        if name != "hyprctl" or not self.running:
            raise ReadError(f"{name}: no answer")
        match rest:
            case ["reload"]:
                self.reloads += 1
                return "ok"
            case ["configerrors"]:
                return self.errors if self.loaded else ""
            case ["binds", "-j"]:
                binds = [{"key": "K", "dispatcher": "a", "arg": "1"}, {"key": "W"}]
                return json.dumps(binds[: 1 if self.lost_hotkey and self.loaded else 2])
            case ["repl", _]:
                return f"true {str(self.taken).lower()}" if self.loaded else "nil nil"
            case ["globalshortcuts"]:
                listed = self.home / ".config/omarchy/shell.json"
                entry = listed.exists() and "keynudge" in listed.read_text()
                return ("omarchy:menu\n" if self.shell else "") + (
                    "keynudge:palette -> x\n" if entry and self.shell else ""
                )
        raise AssertionError(command)

    def check(self, path):
        """What the copy of the config records when Hyprland checks it."""
        text = Path(path).read_text(errors="replace")
        record = path.replace(".lua", ".txt")
        with open(record, "w") as file:
            file.write("SUPER + K\tKeybindings\n")
            if "keynudge = dofile" in text:
                file.write("taken\n" if self.taken else "")
        return "config ok"


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".config/hypr").mkdir(parents=True)
    (tmp_path / ".config/omarchy").mkdir()
    (tmp_path / ".config/hypr/hyprland.lua").write_text(HYPR)
    (tmp_path / ".config/omarchy/shell.json").write_text(SHELL)
    (tmp_path / "default.json").write_text(SHELL)
    return tmp_path


@pytest.fixture
def desktop(home):
    return Desktop(home)


def make(home, desktop, **options):
    options = {"session": "abc", "command": ["/usr/bin/keynudge"], "patience": 0.5} | options
    return setup.Setup(home, desktop, default_shell=home / "default.json", **options)


def files(home):
    return {
        str(p.relative_to(home)): p.read_bytes()
        for p in (home / ".config").rglob("*")
        if p.is_file()
    }


# --- the texts


def test_the_line_goes_before_omarchys_defaults():
    lines = setup.with_line(HYPR).splitlines()
    assert lines[lines.index(setup.LINE) + 1] == 'require("default.hypr.omarchy")'
    assert setup.without_line(setup.with_line(HYPR)) == HYPR


def test_the_line_is_added_once():
    assert setup.with_line(setup.with_line(HYPR)) == setup.with_line(HYPR)


def test_line_endings_are_kept():
    text = HYPR.replace("\n", "\r\n")
    assert setup.LINE + "\r\n" in setup.with_line(text)
    assert setup.without_line(setup.with_line(text)) == text


@pytest.mark.parametrize("text", ["", "hl.bind()\n", '-- require("default.hypr.omarchy")\n'])
def test_no_place_for_the_line(text):
    assert setup.with_line(text) is None


SHELLS = [
    SHELL,
    '{"version":1,"plugins":[]}',
    '{"version": 1, "plugins": [ ]}',
    '{"plugins": [{"id": "a"}], "version": 1}',
    '{\n  "plugins": [\n    {\n      "id": "a"\n    },\n    {\n      "id": "b"\n    }\n  ]\n}\n',
    '{"bar": {"plugins": []}, "version": 1}',
    '{"text": "\\"plugins\\": []", "plugins": ["a"]}',
    "{}",
    '{"plugins": [], "version": 1}',
    '{"plugins":[],"version":1}',
    '{"plugins": []}',
]


@pytest.mark.parametrize("text", SHELLS)
def test_the_entry_can_be_added_and_taken_out_exactly(text):
    added = setup.with_entry(text)
    before, after = json.loads(text), json.loads(added)
    assert after.pop("plugins") == [*before.pop("plugins", []), {"id": setup.PLUGIN}]
    assert after == before
    assert setup.with_entry(added) == added
    assert setup.without_entry(added) == text


@pytest.mark.parametrize("text", SHELLS)
def test_the_entry_is_found_after_omarchy_rewrote_the_file(text):
    rewritten = json.dumps(json.loads(setup.with_entry(text)), indent=2) + "\n"
    wanted = {"plugins": []} | json.loads(text)
    assert json.loads(setup.without_entry(rewritten)) == wanted


def test_other_entries_of_a_rewritten_file_stay():
    text = json.dumps({"plugins": [{"id": setup.PLUGIN, "x": 1}, {"id": "b"}]}, indent=2)
    assert json.loads(setup.without_entry(text)) == {"plugins": [{"id": "b"}]}


@pytest.mark.parametrize("text", ["", "[]", "{", '{"plugins": 3}', "null"])
def test_a_shell_file_that_makes_no_sense(text):
    assert setup.with_entry(text) is None
    assert setup.without_entry(text) == text


# --- setup


def test_setup_and_remove_leave_everything_as_it_was(home, desktop):
    before = files(home)
    assert make(home, desktop).install().status == "live"
    after = files(home)
    assert setup.LINE in after[".config/hypr/hyprland.lua"].decode()
    assert ".config/keynudge/hyprland.lua" in after
    assert any(name.endswith("keynudge.palette/manifest.json") for name in after)
    assert make(home, desktop).uninstall().status == "live"
    assert files(home) == before
    assert not (home / ".config/keynudge").exists()
    assert not (home / ".config/omarchy/plugins/keynudge.palette").exists()


def test_the_screen_knows_how_to_call_keynudge(home, desktop):
    make(home, desktop, command=["/a b/key'nudge"]).install()
    script = (home / ".config/omarchy/plugins/keynudge.palette/Command.js").read_text()
    assert json.dumps(["/a b/key'nudge"]) in script


def test_setup_twice_changes_nothing(home, desktop):
    make(home, desktop).install()
    once = files(home)
    assert make(home, desktop).install().status == "live"
    assert files(home) == once


def test_files_of_an_earlier_version_are_removed(home, desktop, monkeypatch):
    now = setup.screen_files()
    monkeypatch.setattr(setup, "screen_files", lambda: now | {"omarchy/Old.qml": b"old"})
    make(home, desktop).install()
    old = home / ".config/omarchy/plugins/keynudge.palette/Old.qml"
    assert old.exists()
    monkeypatch.setattr(setup, "screen_files", lambda: now)
    make(home, desktop).install()
    assert not old.exists()


def test_only_two_files_of_the_user_change(home, desktop):
    make(home, desktop).install()
    changed = {str(e.path.relative_to(home)) for e in make(home, desktop).removal() if e.new}
    assert changed == {".config/hypr/hyprland.lua", ".config/omarchy/shell.json"}


@pytest.mark.parametrize(
    "fault",
    [
        {"rejects": True},
        {"errors": "error in line 3"},
        {"lost_hotkey": True},
    ],
)
def test_any_failure_leaves_everything_as_it_was(home, desktop, fault):
    before = files(home)
    vars(desktop).update(fault)
    answer = make(home, desktop).install()
    assert answer.status in ("failed", "rejected")
    assert answer.message
    assert files(home) == before


def test_a_rejection_says_what_hyprland_found(home, desktop):
    desktop.rejects = True
    message = make(home, desktop).install().message
    assert "line 4: boom" in message and "log line" not in message


def test_errors_that_were_there_before_do_not_count(home, desktop):
    real = desktop.__call__

    def run(*command):
        return "old error" if command == ("hyprctl", "configerrors") else real(*command)

    assert make(home, run).install().status == "live"


def test_a_screen_that_does_not_load_is_a_failure(home, desktop):
    before = files(home)
    real = desktop.__call__

    def run(*command):
        return "omarchy:menu\n" if command[-1] == "globalshortcuts" else real(*command)

    answer = make(home, run).install()
    assert answer.status == "failed"
    assert files(home) == before


def test_the_desktop_is_reloaded_after_a_failure(home, desktop):
    desktop.errors = "bad"
    make(home, desktop).install()
    assert desktop.reloads >= 2


def test_without_a_running_desktop_it_is_only_tested(home, desktop):
    desktop.running = False
    answer = make(home, desktop, session="").install()
    assert answer.status == "tested"


def test_remove_works_from_a_text_console(home, desktop):
    before = files(home)
    make(home, desktop).install()
    desktop.running = False
    assert make(home, desktop, session="").uninstall().status == "tested"
    assert files(home) == before


def test_remove_works_when_hyprland_rejects_everything(home, desktop):
    before = files(home)
    make(home, desktop).install()
    desktop.rejects = True
    make(home, desktop).uninstall()
    assert files(home) == before


def test_super_k_used_for_something_else_is_said(home, desktop):
    desktop.taken = False
    answer = make(home, desktop).install()
    assert answer.status == "live"
    assert "Super + K" in answer.message


def test_edits_made_in_between_are_kept(home, desktop):
    make(home, desktop).install()
    hypr = home / ".config/hypr/hyprland.lua"
    hypr.write_text(hypr.read_text() + "-- more\n")
    shell = home / ".config/omarchy/shell.json"
    data = json.loads(shell.read_text())
    data["dock"] = 1
    shell.write_text(json.dumps(data, indent=2))
    make(home, desktop).uninstall()
    assert hypr.read_text() == HYPR + "-- more\n"
    assert json.loads(shell.read_text()) == {**json.loads(SHELL), "dock": 1}


def test_a_hand_edited_module_is_removed_with_a_copy_kept(home, desktop):
    make(home, desktop).install()
    (home / ".config/keynudge/hyprland.lua").write_text("mine")
    make(home, desktop).uninstall()
    assert not (home / ".config/keynudge").exists()
    snapshots = home / ".local/state/keynudge/snapshots"
    assert "mine" in [p.read_text() for p in snapshots.rglob("*") if p.is_file()]


def test_files_of_others_in_our_folder_are_kept(home, desktop):
    make(home, desktop).install()
    other = home / ".config/omarchy/plugins/keynudge.palette/notes.txt"
    other.write_text("mine")
    make(home, desktop).uninstall()
    assert other.read_text() == "mine"


def test_settings_are_kept_unless_they_are_untouched(home, desktop):
    settings = home / ".config/keynudge/config.toml"
    make(home, desktop).install()
    make(home, desktop).set_config(config.TEMPLATE)
    make(home, desktop).uninstall()
    assert not settings.exists()
    make(home, desktop).install()
    settings.write_text("[look]\ncorners = 2\n")
    make(home, desktop).uninstall()
    assert settings.read_text() == "[look]\ncorners = 2\n"


def test_no_shell_file_yet(home, desktop):
    (home / ".config/omarchy/shell.json").unlink()
    before = files(home)
    make(home, desktop).install()
    made = json.loads((home / ".config/omarchy/shell.json").read_text())
    assert made["version"] == 1 and made["plugins"] == [{"id": setup.PLUGIN}]
    make(home, desktop).uninstall()
    assert files(home) == before


def test_not_an_omarchy_desktop(home, desktop):
    (home / ".config/hypr/hyprland.lua").unlink()
    (home / ".config/omarchy/shell.json").unlink()
    (home / "default.json").unlink()
    with pytest.raises(Refused, match=r"hyprland\.lua"):
        make(home, desktop).install()


def test_no_place_for_the_line_says_what_to_add(home, desktop):
    (home / ".config/hypr/hyprland.lua").write_text("-- all my own\n")
    with pytest.raises(Refused) as refused:
        make(home, desktop).install()
    assert setup.LINE in str(refused.value)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write everything")
def test_a_read_only_config_is_told_the_line_instead(home, desktop):
    path = home / ".config/hypr/hyprland.lua"
    path.chmod(0o444)
    before = files(home)
    with pytest.raises(Refused) as refused:
        make(home, desktop).install()
    assert setup.LINE in str(refused.value)
    assert files(home) == before


def test_remove_without_setup(home, desktop):
    before = files(home)
    assert make(home, desktop).removal() == []
    assert make(home, desktop).uninstall().status == "live"
    assert files(home) == before


# --- the settings file


def test_background_is_saved_and_the_file_made_if_needed(home, desktop):
    make(home, desktop).set_background("glassy")
    settings, _ = config.load(home / ".config/keynudge/config.toml")
    assert settings.background == "glassy"


# --- found in review


@pytest.mark.parametrize("fault", ["reload", "binds", "configerrors", "slow"])
def test_remove_never_puts_keynudge_back(home, desktop, fault):
    before = files(home)
    make(home, desktop).install()

    def run(*command):
        if fault == "slow" and command[1] == "reload":
            time.sleep(3)
        if fault == "binds" and command[1] == "binds":
            return "[{broken"
        if fault == command[1]:
            raise ReadError("no answer")
        return desktop(*command)

    assert make(home, run).uninstall().status in ("live", "tested")
    assert files(home) == before


def test_setup_with_an_unreadable_list_of_hotkeys(home, desktop):
    before = files(home)

    def run(*command):
        return "[{broken" if command[1] == "binds" else desktop(*command)

    assert make(home, run).install().status == "tested"
    make(home, run).uninstall()
    assert files(home) == before


def test_remove_after_the_state_was_lost(home, desktop):
    before = files(home)
    make(home, desktop).install()
    shutil.rmtree(home / ".local/state/keynudge")
    make(home, desktop).uninstall()
    assert files(home) == before


def test_the_state_folder_does_not_depend_on_the_session(home, desktop, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(home / "elsewhere"))
    assert make(home, desktop).state == home / ".local/state/keynudge"


def test_a_config_that_is_not_utf8(home, desktop):
    path = home / ".config/hypr/hyprland.lua"
    path.write_bytes(HYPR.encode() + b"-- caf\xe9\n")
    before = files(home)
    assert make(home, desktop).dry_run().status == "live"
    assert make(home, desktop).install().status == "live"
    make(home, desktop).uninstall()
    assert files(home) == before


def test_background_in_a_file_that_cannot_be_changed_safely(home, desktop):
    settings = home / ".config/keynudge/config.toml"
    settings.parent.mkdir(parents=True)
    for text in (b'look = "dark"\n', b"# caf\xe9\n"):
        settings.write_bytes(text)
        with pytest.raises(Refused, match="by hand"):
            make(home, desktop).set_background("glassy")
        assert settings.read_bytes() == text


@pytest.mark.skipif(not shutil.which("lua"), reason="needs lua")
def test_the_module_notices_when_super_k_is_given_away(home, tmp_path):
    module = Path(setup.__file__).parents[2] / "ui/hyprland.lua"
    stub = """
        local nothing = function() end
        hl = { bind = nothing, unbind = nothing, on = nothing, layer_rule = nothing }
        local k = dofile(arg[1])
        hl.bind("SUPER + K", nothing, { description = "Keybindings" })
        io.write(tostring(k.taken), " ")
        hl.unbind("SUPER + K")
        hl.bind("SUPER + K", nothing, { description = "Mine" })
        io.write(tostring(k.taken))
    """
    (tmp_path / "stub.lua").write_text(stub)
    done = subprocess.run(
        ["lua", tmp_path / "stub.lua", module], capture_output=True, text=True, check=True
    )
    assert done.stdout == "true false"
