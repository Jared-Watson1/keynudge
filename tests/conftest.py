from pathlib import Path

import pytest

from keynudge.adapters.base import ReadError
from keynudge.adapters.ghostty import Ghostty
from keynudge.adapters.hyprland import Hyprland
from keynudge.adapters.tmux import LIST_FORMAT, Tmux

SAMPLES = Path(__file__).parent / "samples"

# The commands each adapter runs, and the saved output that answers them.
COMMANDS = {
    Hyprland: {("hyprctl", "binds", "-j"): "hyprland/binds.json"},
    Tmux: {
        ("tmux", "list-keys", "-F", LIST_FORMAT): "tmux/list-keys.tsv",
        ("tmux", "start-server", ";", "show-options", "-gv", "prefix"): "tmux/prefix.txt",
        ("tmux", "start-server", ";", "show-options", "-gv", "prefix2"): "tmux/prefix2.txt",
    },
    Ghostty: {("ghostty", "+list-keybinds", "--plain"): "ghostty/list-keybinds.txt"},
}


def sample(name):
    return (SAMPLES / name).read_text()


class FakeRun:
    """Answers commands from a table. Anything else fails like a missing program."""

    def __init__(self, answers):
        self.answers = answers

    def __call__(self, *command):
        if command not in self.answers:
            raise ReadError(f"{command[0]}: no answer")
        return self.answers[command]


def answers_for(adapter):
    return {command: sample(name) for command, name in COMMANDS[adapter].items()}


@pytest.fixture(autouse=True)
def away_from_home(tmp_path_factory, monkeypatch):
    """No test may see the real home folder or the running desktop."""
    home = tmp_path_factory.mktemp("home")
    (home / ".config/ghostty").mkdir(parents=True)
    (home / ".config/ghostty/config").touch()
    monkeypatch.setenv("HOME", str(home))
    for name in ("XDG_STATE_HOME", "XDG_CONFIG_HOME", "HYPRLAND_INSTANCE_SIGNATURE"):
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture
def home(away_from_home):
    return away_from_home


@pytest.fixture
def make():
    """Build an adapter that reads its sample, with some answers replaced."""

    def build(adapter, replace=None):
        return adapter(run=FakeRun(answers_for(adapter) | (replace or {})))

    return build
