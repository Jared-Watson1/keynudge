import json

from conftest import FakeRun, sample

from keynudge.adapters.ghostty import Ghostty
from keynudge.adapters.hyprland import Hyprland, active_keymap
from keynudge.adapters.tmux import Tmux


def by_keys(reading, keys, mode=""):
    return [h for h in reading.hotkeys if str(h.keys) == keys and h.mode == mode]


def test_hyprland_key_code_and_description(make):
    [hotkey] = by_keys(make(Hyprland).read(), "SUPER+3")
    assert hotkey.action == "Switch to workspace 3"
    assert hotkey.id == "hyprland:switch-to-workspace-3:super+3"


def test_hyprland_keeps_both_actions_on_the_same_keys(make):
    actions = {h.action for h in by_keys(make(Hyprland).read(), "ALT+TAB")}
    assert actions == {"Focus on next window", "Reveal active window on top"}


def test_hyprland_press_and_release_are_told_apart(make):
    found = by_keys(make(Hyprland).read(), "F9")
    assert {h.action: h.on_release for h in found} == {
        "Start dictation": False,
        "Stop dictation": True,
    }


def test_hyprland_submap_is_a_mode(make):
    [hotkey] = by_keys(make(Hyprland).read(), "LEFT", mode="resize")
    assert hotkey.action == "Shrink"


def test_hyprland_without_description_says_so(make):
    [hotkey] = by_keys(make(Hyprland).read(), "SWITCH:ON:LID SWITCH")
    assert hotkey.action == "No description (exec_cmd)"


def test_layout_comes_from_the_main_keyboard():
    xkb = "xkb_keycodes { <AE01> = 10; };\nxkb_symbols { key <AE01> { [ ampersand, 1 ] }; };"
    run = FakeRun(
        {
            ("hyprctl", "devices", "-j"): sample("hyprland/devices.json"),
            ("xkbcli", "compile-keymap", "--layout", "fr", "--variant", "azerty"): xkb,
        }
    )
    keymap, layout = active_keymap(run)
    assert layout == "fr (azerty)"
    assert keymap.codes[10] == "&"


def test_layout_falls_back_to_us():
    keymap, layout = active_keymap(FakeRun({}))
    assert layout is None
    assert keymap.codes[12] == "3"


def test_tmux_prefix_comes_before_the_key(make):
    [hotkey] = by_keys(make(Tmux).read(), "CTRL+SPACE C", mode="prefix")
    assert hotkey.action == "Create window"


def test_tmux_note_or_else_command(make):
    reading = make(Tmux).read()
    assert by_keys(reading, "ALT+ENTER")[0].action == "Split pane vertically"
    assert by_keys(reading, "CTRL+ALT+UP")[0].action == "select-pane -U"


def test_tmux_other_tables_are_modes(make):
    assert by_keys(make(Tmux).read(), "CTRL+V", mode="copy-mode-vi")


def test_tmux_prefix_keys_are_hotkeys_too(make):
    reading = make(Tmux).read()
    assert by_keys(reading, "CTRL+SPACE")[0].action == "Prefix"
    assert by_keys(reading, "CTRL+B")[0].action == "Second prefix"


def test_tmux_without_second_prefix(make):
    reading = make(
        Tmux, {("tmux", "start-server", ";", "show-options", "-gv", "prefix2"): "None\n"}
    ).read()
    assert not by_keys(reading, "CTRL+B")
    assert reading.problems == []


def test_older_tmux_without_format_option_reads_the_same_keys(make):
    new = make(Tmux)
    old = make(Tmux)
    answers = dict(old.run.answers)
    answers.pop(next(iter(answers)))
    answers[("tmux", "list-keys")] = sample("tmux/list-keys.txt")
    old.run = FakeRun(answers)
    keys = lambda reading: sorted((h.mode, str(h.keys)) for h in reading.hotkeys)  # noqa: E731
    assert keys(old.read()) == keys(new.read())
    assert old.read().problems == []


def test_ghostty_action_is_readable(make):
    reading = make(Ghostty).read()
    assert by_keys(reading, "CTRL+ALT+UP")[0].action == "Goto split: up"
    assert by_keys(reading, "CTRL+=")[0].action == "Increase font size: 1"


def test_ghostty_flags_sequences_and_tables(make):
    reading = make(Ghostty).read()
    assert by_keys(reading, "CTRL+A N", mode="CTRL+A")[0].action == "New window"
    assert by_keys(reading, "CTRL+A")[0].action == "Starts a key sequence"
    assert by_keys(reading, "UP", mode="resize")[0].action == "Resize split: up,10"
    assert by_keys(reading, "CTRL+SHIFT+K")[0].action == "Copy to clipboard"
    assert by_keys(reading, "CTRL+`")[0].action == "Toggle quick terminal"


def test_ghostty_same_action_under_two_names_is_one_hotkey(make):
    assert len(by_keys(make(Ghostty).read(), "ALT+1")) == 1


def test_ghostty_sending_the_same_keys_passes_them_on(make):
    lines = [
        "keybind = alt+shift+enter=csi:13;4u",  # Alt + Shift + Enter itself
        "keybind = ctrl+shift+a=csi:97;6u",
        "keybind = alt+enter=csi:13;5u",  # turns Alt into Ctrl
        "keybind = ctrl+shift+f=start_search",
    ]
    output = {("ghostty", "+list-keybinds", "--plain"): "\n".join(lines)}
    hotkeys = make(Ghostty, output).read().hotkeys
    assert [h.passes_on for h in hotkeys] == [True, True, False, False]
    assert hotkeys[0].action == "Send csi:13;4u"


def test_hyprland_hotkey_that_does_not_take_the_keys(make):
    binds = json.loads(sample("hyprland/binds.json"))[:2]
    binds[0]["non_consuming"] = True
    reading = make(Hyprland, {("hyprctl", "binds", "-j"): json.dumps(binds)}).read()
    assert [h.passes_on for h in reading.hotkeys] == [True, False]


def ghostty_reading(make, *lines):
    output = "\n".join(f"keybind = {line}" for line in lines)
    return make(Ghostty, {("ghostty", "+list-keybinds", "--plain"): output}).read()


def test_ghostty_long_sequence_uses_every_key_on_the_way(make):
    reading = ghostty_reading(make, "ctrl+a>ctrl+b>c=new_tab", "ctrl+a>n=new_window")
    found = [(str(h.keys), h.mode, h.leader) for h in reading.hotkeys]
    assert found == [
        ("CTRL+A", "", True),
        ("CTRL+A CTRL+B", "CTRL+A", True),
        ("CTRL+A CTRL+B C", "CTRL+A CTRL+B", False),
        ("CTRL+A N", "CTRL+A", False),
    ]


def test_ghostty_sequence_in_a_table_stays_in_its_table(make):
    reading = ghostty_reading(make, "resize/ctrl+a>n=new_tab", "ctrl+a>n=new_window")
    modes = {h.action: h.mode for h in reading.hotkeys if not h.leader}
    assert modes == {"New tab": "resize CTRL+A", "New window": "CTRL+A"}


def test_ghostty_unconsumed_passes_the_keys_on(make):
    [hotkey] = ghostty_reading(make, "unconsumed:ctrl+shift+k=copy_to_clipboard").hotkeys
    assert hotkey.passes_on


def test_tmux_prefix_starts_sequences(make):
    assert by_keys(make(Tmux).read(), "CTRL+SPACE")[0].leader


def test_hyprland_older_config_shows_what_runs(make):
    bind = json.loads(sample("hyprland/binds.json"))[0]
    bind |= {"description": "", "dispatcher": "exec", "arg": "ghostty --wait"}
    plain = bind | {"dispatcher": "killactive", "arg": ""}
    output = {("hyprctl", "binds", "-j"): json.dumps([bind, plain])}
    actions = [h.action for h in make(Hyprland, output).read().hotkeys]
    assert actions == ["exec ghostty --wait", "killactive"]


def test_ghostty_without_a_config_does_not_make_one(home):
    """Asked for its hotkeys, Ghostty writes a config file if there is none."""
    (home / ".config/ghostty/config").unlink()
    command = ("ghostty", "+list-keybinds", "--plain", "--default")
    reading = Ghostty(run=FakeRun({command: "keybind = alt+f4=close_window\n"})).read()
    assert [h.action for h in reading.hotkeys] == ["Close window"]
