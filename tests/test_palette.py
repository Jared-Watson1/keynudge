"""What the screen gets from `keynudge palette --json`, and running an action."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import COMMANDS, FakeRun

from keynudge import cli, palette
from keynudge.adapters.hyprland import Hyprland
from keynudge.adapters.tmux import Tmux
from keynudge.core import config
from keynudge.core.keys import US, parse, parse_tmux
from keynudge.core.search import search

RECORDS = "\n".join(
    "\t".join(record)
    for record in [
        ("SUPER + K       → Keybindings", "lua", 'hl.dsp.global("omarchy:menu")'),
        ("SUPER + W / SUPER + Q  → Close window", "lua", "hl.dsp.window.close()"),
        ("SUPER + 3  → Switch to workspace 3", "exec", "echo a\tb"),
        ("SUPER + C  → Universal copy", "", ""),
        ("XF86AUDIORAISEVOLUME → Volume up", "exec", "volume up"),
        ("nonsense", "exec", "rm"),
    ]
)


@pytest.fixture
def reports(make):
    adapters = [make(a) for a in COMMANDS]
    for adapter in adapters:
        adapter.detect = lambda: True
    return cli.read_apps(adapters)


def build(reports, **options):
    return palette.build(reports, US, **({"config": config.Config(), "records": ""} | options))


def row(data, app, action):
    return next(h for h in data["hotkeys"] if (h["app"], h["action"]) == (app, action))


def test_a_row_has_what_the_screen_shows(reports):
    shown = row(build(reports), "hyprland", "Close window")
    assert shown["where"] == "Desktop"
    assert shown["caps"] == [["Super", "W"]]
    assert shown["overlap"] == []


def test_a_sequence_is_shown_as_steps(reports):
    data = build(reports)
    shown = next(h for h in data["hotkeys"] if h["app"] == "tmux" and len(h["caps"]) == 2)
    assert shown["caps"][0] == ["Ctrl", "Space"]
    assert shown["where"] == "tmux", "the prefix is already in the keys"


def test_other_modes_are_named(reports):
    assert any("(" in h["where"] for h in build(reports)["hotkeys"])


def test_a_plus_is_one_keycap():
    assert palette.caps(parse("SUPER + KP_ADD")) == [["Super", "Kp add"]]
    assert palette.caps(parse_tmux("C-+", US))[0][0] == "Ctrl"
    assert all(cap for step in palette.caps(parse_tmux("+", US)) for cap in step)


def test_overlaps_are_told_on_every_hotkey_involved(reports):
    data = build(reports)
    told = [h for h in data["hotkeys"] if h["overlap"]]
    assert {h["app"] for h in told} == {"hyprland", "ghostty", "tmux"}
    assert any("Desktop" in line for h in told for line in h["overlap"])


def test_an_ignored_app_is_shown_but_not_checked(reports):
    data = build(reports, config=config.Config(ignore=("tmux",)))
    of_tmux = [h for h in data["hotkeys"] if h["app"] == "tmux"]
    assert of_tmux and not any(h["overlap"] for h in of_tmux)


def test_unreadable_apps_are_a_message(make):
    broken = Tmux(run=FakeRun({}))
    broken.detect = lambda: True
    data = build(cli.read_apps([broken]))
    assert data["hotkeys"] == []
    assert any("tmux" in message for message in data["messages"])


# --- what can be run


def test_only_hotkeys_with_a_known_action_can_run(reports):
    data = build(reports, records=RECORDS)
    assert row(data, "hyprland", "Close window")["run"]
    assert not any(h["run"] for h in data["hotkeys"] if h["app"] != "hyprland")
    assert not any(h["run"] for h in build(reports)["hotkeys"])


def test_the_keys_decide_which_action_runs(reports):
    hotkeys = [h for r in reports for h in r.reading.hotkeys]
    found = palette.runnable(hotkeys, RECORDS, US)
    assert found["hyprland:close-window:super+w"] == ("lua", "hl.dsp.window.close()")
    assert ("exec", "echo a\tb") in found.values(), "an argument may hold a tab"


def test_keys_with_two_actions_cannot_run(make):
    hotkeys = make(Hyprland).read().hotkeys
    twice = [h for h in hotkeys if str(h.keys) == "ALT+TAB"]
    assert len(twice) > 1
    assert palette.runnable(hotkeys, "ALT + TAB → Focus on next window\texec\tx", US) == {}


def test_two_records_for_the_same_keys_cannot_run(make):
    hotkeys = make(Hyprland).read().hotkeys
    records = "SUPER + W → Close window\texec\ta\nSUPER + W → Close window\texec\tb"
    assert palette.runnable(hotkeys, records, US) == {}


def test_a_record_with_another_name_never_runs(make):
    """Omarchy can list other keys than the ones that are pressed."""
    hotkeys = make(Hyprland).read().hotkeys
    assert palette.runnable(hotkeys, "SUPER + W → Delete everything\texec\tx", US) == {}


def test_a_hotkey_without_a_description_never_runs(make):
    bind = {"key": "x", "keycode": 0, "catch_all": False, "modmask": 64, "submap": ""}
    bind |= {"description": "", "dispatcher": "function: 0x1", "arg": "1"}
    bind |= {"release": False, "non_consuming": False}
    answer = {("hyprctl", "binds", "-j"): json.dumps([bind])}
    hotkeys = make(Hyprland, answer).read().hotkeys
    record = f"SUPER + X → {hotkeys[0].action}\texec\tx"
    assert palette.runnable(hotkeys, record, US) == {}


# --- the look


@pytest.mark.parametrize("which", ["opaque", "transparent", "glassy"])
def test_follow_takes_the_window_setting(which):
    answers = {("omarchy-hyprland-window-transparency",): f"{which}\n"}
    assert palette.background("follow", FakeRun(answers)) == which


@pytest.mark.parametrize("answers", [{}, {("omarchy-hyprland-window-transparency",): "what\n"}])
def test_follow_falls_back_to_opaque(answers):
    assert palette.background("follow", FakeRun(answers)) == "opaque"


def test_a_chosen_background_is_not_looked_up():
    assert palette.background("glassy", FakeRun({})) == "glassy"


# --- the screen searches the same way as the command


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_screen_finds_the_same_hotkeys(reports):
    hotkeys = [h for r in reports for h in r.reading.hotkeys]
    words = [
        "", "close", "WINDOW close", "super+w", "Super + W", "super w", "alt+return", "win+q",
        "tmux prefix", "3", "w", "super+shift+3", "super+#", "ctrl+space", "wheel up", "nothing",
        "+", "super+", "a+b+c", "%", "ctrl+%", "ctrl++", "volume", "page up", "desktop", "é", "  ",
        "ctrl + alt + up", "control+alt+up", "ghostty split", "toString", "constructor",
        "super+__proto__",
    ]  # fmt: skip
    script = Path(__file__).parents[1] / "ui/omarchy/Search.js"
    code = (
        "const fs = require('fs');"
        f"const text = fs.readFileSync({json.dumps(str(script))}, 'utf8')"
        ".replace('.pragma library', '');"
        "const find = new Function(text + '; return find')();"
        "const input = JSON.parse(fs.readFileSync(0, 'utf8'));"
        "console.log(JSON.stringify(input.words.map(w =>"
        " find(input.data.hotkeys, w, input.data.spelling).map(h => h.id))))"
    )
    done = subprocess.run(
        ["node", "-e", code],
        input=json.dumps({"words": words, "data": build(reports)}),
        capture_output=True,
        text=True,
        check=True,
    )
    for word, found in zip(words, json.loads(done.stdout), strict=True):
        assert found == [h.id for h in search(hotkeys, word)], word
