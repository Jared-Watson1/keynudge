import pytest

from keynudge.core.keys import BadKeys, Keymap, Keys, libxkbcommon, parse, parse_ghostty, parse_tmux

FRENCH = """
xkb_keycodes "evdev" {
	<AE01>               = 10;
	<AE02>               = 11;
	<AD01>               = 24;
	<FK01>               = 67;
};
xkb_symbols "pc" {
	key <AE01>               {	[       ampersand,               1 ] };
	key <AE02>               {	[          eacute,               2 ] };
	key <AD01>               {	[               a,               A ] };
	key <FK01>               {
		type= "CTRL+ALT",
		symbols[1]= [              F1,              F1 ]
	};
};
"""


@pytest.mark.parametrize(
    "text, expected",
    [
        ("SUPER + K", "SUPER+K"),
        ("super+shift+return", "SUPER+SHIFT+ENTER"),
        ("SHIFT + SUPER + Escape", "SUPER+SHIFT+ESC"),
        ("CONTROL + comma", "CTRL+,"),
        ("SUPER + code:12", "SUPER+3"),
        ("SUPER + SHIFT + code:20", "SUPER+SHIFT+-"),
        ("SUPER + mouse:272", "SUPER+MOUSE:272"),
        ("SUPER + mouse_down", "SUPER+MOUSE_DOWN"),
        ("XF86AudioMute", "XF86AUDIOMUTE"),
        ("SUPER + exclam", "SUPER+SHIFT+1"),
        ("SUPER + C", "SUPER+C"),
        ("ALT + Prior", "ALT+PAGEUP"),
        ("CTRL + KP_Home", "CTRL+KP_7"),
        ("CTRL + +", "CTRL+SHIFT+="),
        ("switch:on:Lid Switch", "SWITCH:ON:LID SWITCH"),
    ],
)
def test_hyprland_and_typed_spellings(text, expected):
    assert str(parse(text)) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("M-Enter", "ALT+ENTER"),
        ("M-S-Enter", "ALT+SHIFT+ENTER"),
        ("C-M-S-Up", "CTRL+ALT+SHIFT+UP"),
        ("C-Space", "CTRL+SPACE"),
        ("C", "SHIFT+C"),
        ("c", "C"),
        ("M-R", "ALT+SHIFT+R"),
        ("%", "SHIFT+5"),
        (r"\;", ";"),
        ('\\"', "SHIFT+'"),
        ('"M-{"', "ALT+SHIFT+["),
        ("BTab", "SHIFT+TAB"),
        ("DC", "DELETE"),
        ("NPage", "PAGEDOWN"),
        ("BSpace", "BACKSPACE"),
        ("-", "-"),
        ("C--", "CTRL+-"),
        ("C-[", "CTRL+["),
        ("KP7", "KP_7"),
        ("M-MouseDown3Pane", "ALT+MOUSEDOWN3PANE"),
        ("S", "SHIFT+S"),
        ("M", "SHIFT+M"),
        ("^b", "CTRL+B"),
    ],
)
def test_tmux_spellings(text, expected):
    assert str(parse_tmux(text)) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ctrl+shift+arrow_up", "CTRL+SHIFT+UP"),
        ("super+ctrl+shift+j", "SUPER+CTRL+SHIFT+J"),
        ("control+insert", "CTRL+INSERT"),
        ("opt+cmd+a", "SUPER+ALT+A"),
        ("ctrl+=", "CTRL+="),
        ("ctrl++", "CTRL+SHIFT+="),
        ("ctrl+-", "CTRL+-"),
        ("alt+digit_1", "ALT+1"),
        ("alt+1", "ALT+1"),
        ("ctrl+key_q", "CTRL+Q"),
        ("shift+page_up", "SHIFT+PAGEUP"),
        ("numpad_7", "KP_7"),
        ("ctrl+a>n", "CTRL+A N"),
        ("ctrl+a>ctrl+b>c", "CTRL+A CTRL+B C"),
        ("ctrl+>", "CTRL+SHIFT+."),
        ("escape", "ESC"),
    ],
)
def test_ghostty_spellings(text, expected):
    assert str(parse_ghostty(text)) == expected


def test_three_spellings_of_one_hotkey_are_equal():
    assert parse_tmux("M-Enter") == parse("ALT + RETURN") == parse_ghostty("alt+enter")


def test_key_codes_and_symbols_follow_the_layout():
    french = Keymap.from_xkb(FRENCH)
    assert str(parse("SUPER + code:10", french)) == "SUPER+&"
    assert str(parse("SUPER + ampersand", french)) == "SUPER+&"
    assert str(parse_tmux("M-1", french)) == "ALT+SHIFT+&"
    assert str(parse("code:11", french)) == str(parse_tmux("é", french)) == "É"
    assert str(parse_ghostty("ctrl+key_q", french)) == "CTRL+A"
    assert str(parse("code:67", french)) == "F1"


def test_unknown_key_code_stays_readable():
    assert str(parse("SUPER + code:240")) == "SUPER+CODE:240"


def test_keymap_text_without_keys_is_refused():
    with pytest.raises(BadKeys):
        Keymap.from_xkb("nonsense")


def test_sequence_puts_the_prefix_first():
    assert str(parse_tmux("C-Space") + parse_tmux("c")) == "CTRL+SPACE C"


@pytest.mark.parametrize("text", ["", "   ", "SUPER +", "SUPER", "NOPE + K"])
def test_incomplete_keys_are_refused(text):
    with pytest.raises(BadKeys):
        parse(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("SUPER + SHIFT + code:12", "Super + Shift + 3"),
        ("ALT + LEFT", "Alt + ←"),
        ("SUPER + mouse:272", "Super + Left click"),
        ("ALT + ALT_R", "Alt + Right Alt"),
        ("XF86AudioRaiseVolume", "Volume Up"),
        ("CTRL + PAGE_UP", "Ctrl + Page Up"),
        ("K", "K"),
    ],
)
def test_pretty_form_for_people(text, expected):
    assert parse(text).pretty() == expected


def test_pretty_sequence():
    assert (parse_tmux("C-Space") + parse_tmux("C")).pretty() == "Ctrl + Space, Shift + C"


def test_canonical_text_reads_back():
    for text in ["SUPER+SHIFT+3", "CTRL+SHIFT+=", "ALT+PAGEUP", "CTRL+,", "KP_7", "F12"]:
        assert str(parse(text)) == text


def test_keys_are_hashable():
    assert len({parse("alt+a"), parse("ALT + A")}) == 1
    assert isinstance(parse("a"), Keys)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("MouseDown1Pane", "Left click (pane)"),
        ("M-MouseDown3StatusLeft", "Alt + Right click (statusleft)"),
        ("WheelUpStatus", "Wheel up (status)"),
        ("MouseDrag1Border", "Left drag (border)"),
        ("DoubleClick1Pane", "Left double click (pane)"),
        ("MouseDragEnd1Pane", "Left drag end (pane)"),
    ],
)
def test_pretty_tmux_mouse(text, expected):
    assert parse_tmux(text).pretty() == expected


US_WITH_EXTRA_KEYS = """
xkb_keycodes "evdev" {
	<AE04> = 13;
	<AB08> = 59;
	<LSGT> = 94;
	<I187> = 187;
	<I190> = 190;
};
xkb_symbols "pc" {
	key <AE04> { [ 4, dollar ] };
	key <AB08> { [ comma, less ] };
	key <LSGT> { [ less, greater, bar, brokenbar ] };
	key <I187> { [ parenleft ] };
	key <I190> { [ dollar ] };
};
"""


def test_extra_keys_do_not_hide_the_need_for_shift():
    keymap = Keymap.from_xkb(US_WITH_EXTRA_KEYS)
    assert parse_tmux("M-<", keymap) == parse("ALT + SHIFT + comma", keymap)
    assert parse_tmux("M-$", keymap) == parse("ALT + SHIFT + 4", keymap)


def test_key_next_to_left_shift_counts_when_nothing_else_prints_its_symbols():
    german = Keymap.from_xkb(
        "xkb_keycodes { <AD01> = 24; <LSGT> = 94; };"
        "xkb_symbols { key <AD01> { [ q, Q ] }; key <LSGT> { [ less, greater ] }; };"
    )
    assert str(parse_tmux("M-<", german)) == str(parse("ALT + code:94", german)) == "ALT+<"
    assert str(parse_tmux("M->", german)) == "ALT+SHIFT+<"


@pytest.mark.skipif(not libxkbcommon(), reason="libxkbcommon is not installed")
@pytest.mark.parametrize(
    "name, symbol",
    [("oslash", "ø"), ("ssharp", "ß"), ("ecaron", "ě"), ("Cyrillic_ef", "ф"), ("ae", "æ")],
)
def test_letters_of_other_alphabets_have_one_form(name, symbol):
    assert (
        parse(f"SUPER + {name}") == parse(f"SUPER + {symbol}") == parse_ghostty(f"super+{symbol}")
    )


def test_names_of_special_keys_stay_names():
    assert [str(parse(k)) for k in ("space", "Tab", "KP_7", "Delete")] == [
        "SPACE",
        "TAB",
        "KP_7",
        "DELETE",
    ]


def test_tmux_quotes_a_quote_with_the_other_quote():
    assert str(parse_tmux("'M-\"'")) == "ALT+SHIFT+'"
