from dataclasses import replace

import pytest

from keynudge.core.clash import judge, overlaps
from keynudge.core.keys import parse, parse_tmux
from keynudge.core.model import Hotkey

PATHS = {
    "hyprland": ("desktop",),
    "ghostty": ("desktop", "terminal"),
    "foot": ("desktop", "terminal"),
    "tmux": ("desktop", "terminal", "tmux"),
    "vscode": ("desktop", "vscode"),
}


def hotkey(app, keys, action="Something", mode="", on_release=False):
    keys = parse(keys) if isinstance(keys, str) else keys
    return Hotkey(f"{app}:{action}:{keys}", action, app, keys, PATHS[app], mode, on_release)


CLOSE = hotkey("hyprland", "SUPER+W", "Close window")
OPEN = hotkey("hyprland", "SUPER+O", "Open")
SPLIT = hotkey("tmux", "ALT+ENTER", "Split")
TAB = hotkey("ghostty", "ALT+1", "Tab 1")


# The rows of the design's clash table.


def test_free_keys_can_be_saved():
    verdict = judge(CLOSE, parse("SUPER+J"), [CLOSE, OPEN, SPLIT])
    assert verdict.status == "free"
    assert verdict.used_by == []


def test_keys_used_in_the_same_app_can_be_swapped():
    verdict = judge(CLOSE, parse("SUPER+O"), [CLOSE, OPEN])
    assert verdict.status == "swap"
    assert verdict.used_by == [OPEN]


def test_no_swap_when_the_other_hotkey_would_clash():
    # Swapping would give Open the keys Alt + 1, which Ghostty uses.
    overlapping = hotkey("hyprland", "ALT+1", "Old")
    verdict = judge(overlapping, parse("SUPER+O"), [overlapping, OPEN, TAB])
    assert verdict.status == "blocked"
    assert verdict.used_by == [OPEN]


def test_no_swap_when_the_keys_run_two_actions():
    other = hotkey("hyprland", "SUPER+O", "Also open")
    assert judge(CLOSE, parse("SUPER+O"), [CLOSE, OPEN, other]).status == "blocked"


def test_no_swap_onto_keys_another_app_uses_too():
    ghostty = hotkey("ghostty", "SUPER+O", "Search")
    verdict = judge(CLOSE, parse("SUPER+O"), [CLOSE, OPEN, ghostty])
    assert verdict.status == "blocked"
    assert verdict.used_by == [OPEN, ghostty]


@pytest.mark.parametrize("moving, taken", [(SPLIT, TAB), (TAB, SPLIT), (CLOSE, SPLIT)])
def test_keys_used_in_another_app_on_the_path_are_blocked(moving, taken):
    everything = [CLOSE, SPLIT, TAB]
    verdict = judge(moving, taken.keys, everything)
    assert verdict.status == "blocked"
    assert verdict.used_by == [taken]
    assert len(verdict.suggestions) == 2
    for keys in verdict.suggestions:
        assert judge(moving, keys, everything).status == "free"


@pytest.mark.parametrize(
    "keys",
    ["A", "SHIFT+A", "1", "SHIFT+1", ",", "SPACE", "ENTER", "SHIFT+ENTER", "TAB", "BACKSPACE"]
    + ["ESC", "UP", "SHIFT+LEFT", "KP_7"],
)
def test_typing_keys_are_blocked(keys):
    verdict = judge(CLOSE, parse(keys), [CLOSE])
    assert verdict.status == "blocked"
    assert "typing" in verdict.reason


@pytest.mark.parametrize("keys", ["F5", "PRINT", "XF86AudioMute", "SHIFT+F5", "ALT+A"])
def test_other_keys_work_alone(keys):
    assert judge(CLOSE, parse(keys), [CLOSE]).status == "free"


def test_typing_keys_are_fine_after_a_prefix_or_in_a_mode():
    prefixed = hotkey("tmux", parse_tmux("C-Space") + parse_tmux("c"), "New", "prefix")
    new = parse_tmux("C-Space") + parse_tmux("e")
    assert judge(prefixed, new, [prefixed]).status == "free"
    copy = hotkey("tmux", "V", "Select", "copy-mode-vi")
    assert judge(copy, parse("B"), [copy]).status == "free"


@pytest.mark.parametrize("keys", ["CTRL+ALT+F1", "CTRL+ALT+F12", "CTRL+C", "CTRL+D", "CTRL+Z"])
def test_reserved_keys_are_blocked(keys):
    verdict = judge(CLOSE, parse(keys), [CLOSE])
    assert verdict.status == "blocked"
    assert "reserved" in verdict.reason


def test_console_keys_are_reserved_with_more_modifiers_and_in_modes():
    copy = hotkey("tmux", "V", "Select", "copy-mode-vi")
    assert judge(copy, parse("CTRL+ALT+F3"), [copy]).status == "blocked"
    assert judge(CLOSE, parse("SUPER+CTRL+ALT+F9"), [CLOSE]).status == "blocked"


# Paths and modes.


def test_apps_on_unrelated_paths_share_keys():
    code = hotkey("vscode", "CTRL+SHIFT+P", "Commands")
    tmux = hotkey("tmux", "CTRL+SHIFT+P", "Something")
    assert judge(tmux, code.keys, [tmux, code]).status == "free"
    assert overlaps([code, tmux]) == []


def test_two_terminals_share_keys():
    assert overlaps([TAB, hotkey("foot", "ALT+1")]) == []


def test_a_mode_is_a_separate_set():
    copy = hotkey("tmux", "ALT+ENTER", "Copy", "copy-mode")
    assert overlaps([SPLIT, copy, hotkey("hyprland", "ALT+ENTER", "x", "resize")]) == []


def test_keeping_the_same_keys_is_free():
    assert judge(CLOSE, CLOSE.keys, [CLOSE, OPEN]).status == "free"


# Existing overlaps.


def test_first_app_on_the_path_wins():
    [found] = overlaps([hotkey("tmux", "ALT+1", "Window 1"), TAB])
    assert found.kind == "hidden"
    assert found.first == [TAB]
    assert [h.app for h in found.others] == ["tmux"]


def test_the_desktop_hides_every_app_behind_it():
    desktop = hotkey("hyprland", "ALT+1", "Desktop")
    tmux = hotkey("tmux", "ALT+1", "Window 1")
    foot = hotkey("foot", "ALT+1", "Foot")
    [found] = overlaps([tmux, foot, TAB, desktop])
    assert found.first == [desktop]
    assert {h.app for h in found.others} == {"tmux", "foot", "ghostty"}


def test_each_terminal_hides_tmux():
    tmux = hotkey("tmux", "ALT+1", "Window 1")
    found = overlaps([TAB, hotkey("foot", "ALT+1", "Foot"), tmux])
    assert [o.first[0].app for o in found] == ["ghostty", "foot"]


def test_two_actions_in_one_app():
    next_, raise_ = hotkey("hyprland", "ALT+TAB", "Next"), hotkey("hyprland", "ALT+TAB", "Raise")
    [found] = overlaps([next_, raise_])
    assert found.kind == "together"
    assert found.first == [next_, raise_]


def test_press_and_release_belong_together():
    start = hotkey("hyprland", "F9", "Start")
    stop = hotkey("hyprland", "F9", "Stop", on_release=True)
    assert overlaps([start, stop]) == []


def test_two_actions_that_also_hide_another_app_are_listed_once():
    next_, raise_ = hotkey("hyprland", "ALT+1", "Next"), hotkey("hyprland", "ALT+1", "Raise")
    kinds = [o.kind for o in overlaps([next_, raise_, TAB])]
    assert kinds == ["hidden"]


def test_a_hotkey_that_passes_the_keys_on_hides_nothing():
    forwards = replace(hotkey("ghostty", "ALT+ENTER", "Send"), passes_on=True)
    assert overlaps([forwards, SPLIT]) == []


def test_the_desktop_still_hides_tmux_when_the_terminal_passes_keys_on():
    forwards = replace(hotkey("ghostty", "ALT+ENTER", "Send"), passes_on=True)
    desktop = hotkey("hyprland", "ALT+ENTER", "Desktop")
    [found] = overlaps([forwards, SPLIT, desktop])
    assert found.first == [desktop]
    assert found.others == [forwards, SPLIT]


def test_keys_that_are_passed_on_still_count_as_used():
    forwards = replace(hotkey("ghostty", "ALT+ENTER", "Send"), passes_on=True)
    assert judge(CLOSE, parse("ALT+ENTER"), [CLOSE, forwards]).status == "blocked"


def sequence(app, *keys, action="Something"):
    steps = [parse(k) for k in keys]
    whole = steps[0]
    for step in steps[1:]:
        whole += step
    return hotkey(app, whole, action, mode=" ".join(map(str, steps[:-1])))


@pytest.mark.parametrize("first", ["CTRL+TAB", "A", "CTRL+C", "CTRL+J"])
def test_a_sequence_keeps_its_first_key(first):
    new_window = sequence("ghostty", "CTRL+A", "N")
    verdict = judge(new_window, parse(first) + parse("N"), [new_window])
    assert verdict.status == "blocked"
    assert "sequence" in verdict.reason
    assert all(keys.steps[0] == parse("CTRL+A").steps[0] for keys in verdict.suggestions)


def test_a_sequence_cannot_become_a_single_press_or_the_reverse():
    new_window = sequence("ghostty", "CTRL+A", "N")
    assert judge(new_window, parse("CTRL+J"), [new_window]).status == "blocked"
    assert judge(CLOSE, parse("CTRL+A") + parse("N"), [CLOSE]).status == "blocked"


def test_no_swap_that_puts_the_other_hotkey_on_a_typing_key():
    select = hotkey("ghostty", "SHIFT+LEFT", "Adjust selection")
    next_tab = hotkey("ghostty", "CTRL+TAB", "Next tab")
    verdict = judge(select, next_tab.keys, [select, next_tab])
    assert verdict.status == "blocked"
    assert verdict.used_by == [next_tab]


def test_a_key_that_starts_sequences_is_not_swapped_or_moved():
    leader = replace(hotkey("ghostty", "CTRL+A", "Starts a key sequence"), leader=True)
    window = hotkey("ghostty", "CTRL+SHIFT+N", "New window")
    assert judge(window, leader.keys, [window, leader]).status == "blocked"
    assert judge(leader, parse("CTRL+J"), [window, leader]).status == "blocked"


def test_two_actions_without_a_description_are_listed():
    a, b = hotkey("hyprland", "SUPER+T", "No description"), hotkey("hyprland", "SUPER+T", "x")
    b = replace(b, action="No description")
    assert [o.kind for o in overlaps([a, b])] == ["together"]


def test_dead_keys_are_needed_for_typing():
    assert judge(CLOSE, parse("dead_acute"), [CLOSE]).status == "blocked"
