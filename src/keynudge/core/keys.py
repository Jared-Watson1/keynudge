"""One form for every way of writing a hotkey.

`M-Enter`, `ALT + RETURN` and `alt+enter` all become `ALT+ENTER`. A symbol that needs
Shift is written as the key plus Shift, so `%` is `SHIFT+5` on a US keyboard. Key codes
and shifted symbols depend on the keyboard layout, which a `Keymap` describes.
"""

from __future__ import annotations

import ctypes
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache

MODIFIERS = ("SUPER", "CTRL", "ALT", "SHIFT")

_MODIFIER_NAMES = {
    "SUPER": "SUPER", "CMD": "SUPER", "COMMAND": "SUPER", "WIN": "SUPER", "MOD4": "SUPER",
    "CTRL": "CTRL", "CONTROL": "CTRL",
    "ALT": "ALT", "OPT": "ALT", "OPTION": "ALT", "MOD1": "ALT",
    "SHIFT": "SHIFT",
}  # fmt: skip

# Names of the printable keys, as the keyboard system calls them.
_SYMBOLS = {
    "EXCLAM": "!", "QUOTEDBL": '"', "NUMBERSIGN": "#", "DOLLAR": "$", "PERCENT": "%",
    "AMPERSAND": "&", "APOSTROPHE": "'", "QUOTERIGHT": "'", "PARENLEFT": "(", "PARENRIGHT": ")",
    "ASTERISK": "*", "PLUS": "+", "COMMA": ",", "MINUS": "-", "PERIOD": ".", "SLASH": "/",
    "COLON": ":", "SEMICOLON": ";", "LESS": "<", "EQUAL": "=", "GREATER": ">", "QUESTION": "?",
    "AT": "@", "BRACKETLEFT": "[", "BACKSLASH": "\\", "BRACKETRIGHT": "]", "ASCIICIRCUM": "^",
    "UNDERSCORE": "_", "GRAVE": "`", "QUOTELEFT": "`", "BRACELEFT": "{", "BAR": "|",
    "BRACERIGHT": "}", "ASCIITILDE": "~",
}  # fmt: skip
_ACCENTS = {
    "GRAVE": "GRAVE", "ACUTE": "ACUTE", "CIRCUMFLEX": "CIRCUMFLEX", "TILDE": "TILDE",
    "DIAERESIS": "DIAERESIS", "RING ABOVE": "RING", "CEDILLA": "CEDILLA",
}  # fmt: skip
for _code in range(0xC0, 0x100):
    _match = re.fullmatch(r"LATIN SMALL LETTER (\w) WITH (.+)", unicodedata.name(chr(_code)))
    if _match and _match[2] in _ACCENTS:
        _SYMBOLS[_match[1] + _ACCENTS[_match[2]]] = chr(_code).upper()

_ALIASES = {
    "RETURN": "ENTER", "ISO_ENTER": "ENTER", "ESCAPE": "ESC",
    "BSPACE": "BACKSPACE", "DC": "DELETE", "DEL": "DELETE", "IC": "INSERT",
    "NPAGE": "PAGEDOWN", "PGDN": "PAGEDOWN", "PAGE_DOWN": "PAGEDOWN", "NEXT": "PAGEDOWN",
    "PPAGE": "PAGEUP", "PGUP": "PAGEUP", "PAGE_UP": "PAGEUP", "PRIOR": "PAGEUP",
    "ARROW_UP": "UP", "ARROW_DOWN": "DOWN", "ARROW_LEFT": "LEFT", "ARROW_RIGHT": "RIGHT",
    "PRINT_SCREEN": "PRINT", "SYS_REQ": "PRINT",
    "KP_HOME": "KP_7", "KP_UP": "KP_8", "KP_PRIOR": "KP_9", "KP_PAGE_UP": "KP_9",
    "KP_LEFT": "KP_4", "KP_BEGIN": "KP_5", "KP_RIGHT": "KP_6",
    "KP_END": "KP_1", "KP_DOWN": "KP_2", "KP_NEXT": "KP_3", "KP_PAGE_DOWN": "KP_3",
    "KP_INSERT": "KP_0", "KP_DELETE": "KP_DECIMAL",
    " ": "SPACE",
}  # fmt: skip

_US_ROWS = {10: "1234567890-=", 24: "qwertyuiop[]", 38: "asdfghjkl;'`", 51: "\\zxcvbnm,./"}
_US_SHIFTED = dict(zip("1234567890-=[];'`\\,./", '!@#$%^&*()_+{}:"~|<>?', strict=True))
_US_NAMED = {
    9: "ESC", 22: "BACKSPACE", 23: "TAB", 36: "ENTER", 65: "SPACE",
    110: "HOME", 111: "UP", 112: "PAGEUP", 113: "LEFT", 114: "RIGHT", 115: "END",
    116: "DOWN", 117: "PAGEDOWN", 118: "INSERT", 119: "DELETE", 107: "PRINT",
    **{66 + n: f"F{n}" for n in range(1, 11)}, 95: "F11", 96: "F12",
}  # fmt: skip

_MAIN_KEYS = (*range(10, 22), *range(24, 36), *range(38, 50), *range(51, 62))
_KEY_NEXT_TO_SHIFT = (94,)

# Ghostty can name a key by its position. These are the names that differ from the symbol.
_POSITIONS = {
    "MINUS": 20, "EQUAL": 21, "BRACKET_LEFT": 34, "BRACKET_RIGHT": 35, "SEMICOLON": 47,
    "QUOTE": 48, "BACKQUOTE": 49, "BACKSLASH": 51, "COMMA": 59, "PERIOD": 60, "SLASH": 61,
    **{f"DIGIT_{n}": 10 + (n - 1) % 10 for n in range(10)},
    **{
        f"KEY_{letter.upper()}": start + offset
        for start, row in _US_ROWS.items()
        for offset, letter in enumerate(row)
        if letter.isalpha()
    },
}  # fmt: skip

_PRETTY = {
    "ENTER": "Enter", "ESC": "Esc", "LEFT": "←", "RIGHT": "→", "UP": "↑", "DOWN": "↓",
    "PAGEUP": "Page Up", "PAGEDOWN": "Page Down", "PRINT": "Print Screen",
    "ALT_R": "Right Alt", "ALT_L": "Left Alt", "SUPER_L": "Left Super", "SUPER_R": "Right Super",
    "CONTROL_L": "Left Ctrl", "CONTROL_R": "Right Ctrl",
    "MOUSE:272": "Left click", "MOUSE:273": "Right click", "MOUSE:274": "Middle click",
    "MOUSE_UP": "Wheel up", "MOUSE_DOWN": "Wheel down",
    "XF86AUDIORAISEVOLUME": "Volume Up", "XF86AUDIOLOWERVOLUME": "Volume Down",
    "XF86AUDIOMUTE": "Mute", "XF86AUDIOMICMUTE": "Mic Mute", "XF86AUDIOPLAY": "Play",
    "XF86AUDIOPAUSE": "Pause", "XF86AUDIONEXT": "Next Track", "XF86AUDIOPREV": "Previous Track",
    "XF86MONBRIGHTNESSUP": "Brightness Up", "XF86MONBRIGHTNESSDOWN": "Brightness Down",
    "XF86KBDBRIGHTNESSUP": "Keyboard Light Up", "XF86KBDBRIGHTNESSDOWN": "Keyboard Light Down",
    "XF86KBDLIGHTONOFF": "Keyboard Light", "XF86POWEROFF": "Power",
    "XF86TOUCHPADTOGGLE": "Touchpad Toggle", "XF86TOUCHPADON": "Touchpad On",
    "XF86TOUCHPADOFF": "Touchpad Off",
}  # fmt: skip


_TMUX_MOUSE = re.compile(
    r"(MOUSEDOWN|MOUSEUP|MOUSEDRAGEND|MOUSEDRAG|SECONDCLICK|DOUBLECLICK|TRIPLECLICK|WHEELUP|WHEELDOWN)"
    r"(\d*)([A-Z]\w*)"
)
_TMUX_ACTIONS = {
    "MOUSEDOWN": "click", "MOUSEUP": "release", "MOUSEDRAG": "drag", "MOUSEDRAGEND": "drag end",
    "SECONDCLICK": "second click", "DOUBLECLICK": "double click", "TRIPLECLICK": "triple click",
    "WHEELUP": "Wheel up", "WHEELDOWN": "Wheel down",
}  # fmt: skip


def _pretty_mouse(key: str) -> str | None:
    """`MOUSEDOWN1PANE` in words. tmux adds the place that was clicked."""
    match = _TMUX_MOUSE.fullmatch(key)
    if not match:
        return None
    button = {"": "", "1": "Left ", "2": "Middle ", "3": "Right "}.get(
        match[2], f"Button {match[2]} "
    )
    return f"{button}{_TMUX_ACTIONS[match[1]]} ({match[3].lower()})"


class BadKeys(ValueError):
    """The text does not name a hotkey."""


@dataclass(frozen=True)
class Combo:
    """One press: a key with the modifiers held."""

    key: str
    mods: frozenset[str] = frozenset()

    def __str__(self) -> str:
        return "+".join([m for m in MODIFIERS if m in self.mods] + [self.key])

    def caps(self) -> list[str]:
        """What is printed on each key to press."""
        key = _PRETTY.get(self.key) or _pretty_mouse(self.key)
        if key is None:
            key = self.key.removeprefix("XF86")
            if len(key) > 1 and not re.fullmatch(r"F\d+", key):
                key = key.replace("_", " ").capitalize()
        return [m.capitalize() for m in MODIFIERS if m in self.mods] + [key]

    def pretty(self) -> str:
        return " + ".join(self.caps())


@dataclass(frozen=True)
class Keys:
    """A hotkey: one combo, or several pressed one after another."""

    steps: tuple[Combo, ...]

    def __str__(self) -> str:
        return " ".join(map(str, self.steps))

    def __add__(self, other: Keys) -> Keys:
        return Keys(self.steps + other.steps)

    def pretty(self) -> str:
        return ", ".join(step.pretty() for step in self.steps)


@dataclass(frozen=True)
class Keymap:
    """What each key prints on the active layout."""

    codes: dict[int, str] = field(default_factory=dict)
    shifted: dict[str, str] = field(default_factory=dict)  # symbol -> key that prints it

    @classmethod
    def from_xkb(cls, text: str) -> Keymap:
        """Read the output of `xkbcli compile-keymap`."""
        keycodes, _, symbols = text.partition("xkb_symbols")
        by_name = {n: int(c) for n, c in re.findall(r"<(\w+)>\s*=\s*(\d+)\s*;", keycodes)}
        levels: dict[int, list[str]] = {}
        for match in re.finditer(r"key\s*<(\w+)>\s*\{(.*?)\}\s*;", symbols, re.DOTALL):
            found = re.search(r"(?:^|=)\s*\[([^\]]*)\]", match[2])
            if match[1] in by_name and found:
                names = [_name(part.strip()) for part in found[1].split(",")]
                if names[0] not in ("", "NOSYMBOL"):
                    levels[by_name[match[1]]] = names
        if not levels:
            raise BadKeys("no keys found in the keyboard layout")

        # Layouts also describe keys that few keyboards have, and those print symbols such as
        # "<" without Shift. So the main keys decide, then the key next to the left Shift.
        plain: set[str] = set()
        shifted: dict[str, str] = {}
        for block in (_MAIN_KEYS, _KEY_NEXT_TO_SHIFT):
            present = [levels[code] for code in block if code in levels]
            plain |= {names[0] for names in present} - shifted.keys()
            for names in present:
                if len(names) > 1 and _is_symbol(names[1]) and names[1] not in plain:
                    shifted.setdefault(names[1], names[0])
        return cls({code: names[0] for code, names in levels.items()}, shifted)


def _name(raw: str) -> str:
    """The canonical name of a key, before Shift is worked out."""
    if len(raw) == 1 and not raw.isspace():
        return _upper(raw)
    name = raw.upper()
    return _SYMBOLS.get(name) or _ALIASES.get(name) or _letter(raw) or name


def _upper(symbol: str) -> str:
    return symbol.upper() if len(symbol.upper()) == 1 else symbol  # "ß" has no single capital


@cache
def libxkbcommon() -> ctypes.CDLL | None:
    """The library that knows the name of every symbol. Hyprland needs it too."""
    try:
        library = ctypes.CDLL("libxkbcommon.so.0")
        library.xkb_keysym_from_name.argtypes = [ctypes.c_char_p, ctypes.c_int]
        library.xkb_keysym_from_name.restype = ctypes.c_uint32
        library.xkb_keysym_to_utf32.argtypes = [ctypes.c_uint32]
        library.xkb_keysym_to_utf32.restype = ctypes.c_uint32
    except (OSError, AttributeError):
        return None
    return library


@cache
def _letter(name: str) -> str | None:
    """The letter a name such as `oslash` or `Cyrillic_ef` stands for."""
    library = libxkbcommon()
    if library is None or name.upper().startswith(("KP_", "DEAD_")):
        return None
    ignore_case = 1
    keysym = library.xkb_keysym_from_name(name.encode(errors="ignore"), ignore_case)
    code = library.xkb_keysym_to_utf32(keysym)
    symbol = chr(code) if 0x20 < code < 0x110000 else ""
    return _upper(symbol) if symbol.isprintable() and symbol else None


def _is_symbol(name: str) -> bool:
    return len(name) == 1


def _us() -> Keymap:
    codes = {
        start + offset: symbol.upper()
        for start, row in _US_ROWS.items()
        for offset, symbol in enumerate(row)
    }
    return Keymap(codes | _US_NAMED, {upper: key for key, upper in _US_SHIFTED.items()})


US = _us()


def _combo(mods: set[str], raw: str, keymap: Keymap) -> Combo:
    code = re.fullmatch(r"code:(\d+)", raw, re.IGNORECASE)
    name = keymap.codes.get(int(code[1]), raw.upper()) if code else _name(raw)
    if name in keymap.shifted:
        name, mods = keymap.shifted[name], mods | {"SHIFT"}
    return Combo(name, frozenset(mods))


def spelling(keymap: Keymap) -> dict[str, dict[str, str]]:
    """The other names of keys, for a screen that has to understand typed keys itself."""
    return {
        "modifiers": _MODIFIER_NAMES,
        "keys": {**_ALIASES, **_SYMBOLS},
        "shifted": keymap.shifted,
    }


def _split_modifiers(text: str) -> tuple[set[str], str]:
    mods: set[str] = set()
    rest = text.strip()
    while match := re.match(r"(\w+)\s*\+\s*(.*)$", rest):
        if match[1].upper() not in _MODIFIER_NAMES:
            break
        mods.add(_MODIFIER_NAMES[match[1].upper()])
        rest = match[2]
    return mods, rest


def parse(text: str, keymap: Keymap = US) -> Keys:
    """Read `SUPER + SHIFT + K`, the way Hyprland and people write it."""
    mods, key = _split_modifiers(text)
    broken = "+" in key[1:] or (" " in key and not key.lower().startswith("switch:"))
    if not key or key.upper() in _MODIFIER_NAMES or broken:
        raise BadKeys(f"not a hotkey: {text!r}")
    return Keys((_combo(mods, key, keymap),))


def parse_tmux(text: str, keymap: Keymap = US) -> Keys:
    """Read `C-M-Up`. An uppercase letter means Shift."""
    key = text.strip()
    if len(key) > 2 and key[0] == key[-1] and key[0] in "\"'":
        key = key[1:-1]
    mods: set[str] = set()
    while match := re.match(r"([CMS])-(.+)$", key):
        mods.add({"C": "CTRL", "M": "ALT", "S": "SHIFT"}[match[1]])
        key = match[2]
    if len(key) == 2 and key[0] == "\\":
        key = key[1]
    elif len(key) == 2 and key[0] == "^":
        mods.add("CTRL")
        key = key[1].lower()
    if not key or re.search(r"\s", key):
        raise BadKeys(f"not a tmux key: {text!r}")
    if len(key) == 1 and key.isalpha() and key.isupper():
        mods.add("SHIFT")
    if key == "BTab":
        mods.add("SHIFT")
        key = "Tab"
    key = re.sub(r"^KP(.)$", r"KP_\1", key)
    return Keys((_combo(mods, key, keymap),))


def parse_ghostty(text: str, keymap: Keymap = US) -> Keys:
    """Read `ctrl+a>n`."""
    steps = []
    for part in re.split(r"(?<=[^+>])>(?=.)", text.strip()):
        mods, key = _split_modifiers(part)
        if not key or "+" in key[1:]:
            raise BadKeys(f"not a Ghostty key: {text!r}")
        name = re.sub(r"^NUMPAD_", "KP_", key.upper())
        if name in _POSITIONS:
            name = f"code:{_POSITIONS[name]}"
        steps.append(_combo(mods, name if len(key) > 1 else key, keymap))
    return Keys(tuple(steps))
