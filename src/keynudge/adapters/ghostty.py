"""Ghostty, asked through `ghostty +list-keybinds`."""

from __future__ import annotations

import re

from keynudge.adapters.base import Adapter
from keynudge.core.keys import BadKeys, Combo, Keys, parse_ghostty
from keynudge.core.model import Reading

# The key can itself be "=", so the action is the first part that looks like one.
_LINE = re.compile(r"keybind = (?P<trigger>.+?)=(?P<action>[a-z_]+(?::.*)?)$")
_FLAGS = re.compile(r"^(?:(?:global|all|unconsumed|performable):)+")
_TABLE = re.compile(r"^(?P<table>[^+/>]+)/(?P<trigger>.+)$")

_CSI_KEY = re.compile(r"csi:(\d+);(\d+)u")
_CSI_NAMES = {9: "TAB", 13: "ENTER", 27: "ESC", 32: "SPACE", 127: "BACKSPACE"}


def _sends(action: str, keys: Keys) -> bool:
    """Whether the action only sends the same keys on to the program inside."""
    match = _CSI_KEY.fullmatch(action)
    if not match:
        return False
    code, bits = int(match[1]), int(match[2]) - 1
    held = [
        name for bit, name in ((1, "SHIFT"), (2, "ALT"), (4, "CTRL"), (8, "SUPER")) if bits & bit
    ]
    if code not in _CSI_NAMES and not 32 < code < 0x110000:
        return False
    return keys == Keys((Combo(_CSI_NAMES.get(code) or chr(code).upper(), frozenset(held)),))


class Ghostty(Adapter):
    name = "ghostty"
    label = "Ghostty"
    path = ("desktop", "terminal")
    program = "ghostty"
    files = (".config/ghostty/config", ".config/ghostty/config.ghostty")

    def read(self) -> Reading:
        reading = Reading()
        seen = set()
        command = ["ghostty", "+list-keybinds", "--plain"]
        if not self.has_config():  # Ghostty would write one
            command.append("--default")
        for line in self.run(*command).splitlines():
            # A chain adds more actions to the hotkey above it.
            if not line.strip() or line.startswith("keybind = chain="):
                continue
            match = _LINE.match(line)
            trigger = _FLAGS.sub("", match["trigger"]) if match else ""
            unconsumed = bool(match) and "unconsumed:" in match["trigger"]
            table = _TABLE.match(trigger)
            mode = table["table"] if table else ""
            try:
                keys = parse_ghostty(table["trigger"] if table else trigger, self.keymap)
            except BadKeys:
                reading.problems.append(f"hotkey not understood: {line[:120]}")
                continue
            action = self._readable(match["action"])
            for count in range(1, len(keys.steps)):
                leader = Keys(keys.steps[:count])
                if (mode, leader) not in seen:
                    self.add(reading, leader, "Starts a key sequence", mode, leader=True)
                    seen.add((mode, leader))
                mode = f"{table['table']} {leader}" if table else str(leader)
            # Ghostty lists Alt + 1 twice: once by symbol and once by position.
            if (mode, keys, action) not in seen:
                self.add(
                    reading,
                    keys,
                    action,
                    mode,
                    passes_on=unconsumed or _sends(match["action"], keys),
                )
                seen.add((mode, keys, action))
        return reading

    @staticmethod
    def _readable(action: str) -> str:
        if re.match(r"(csi|esc|text):", action):
            return f"Send {action}"
        name, _, argument = action.partition(":")
        name = name.replace("_", " ").capitalize()
        return f"{name}: {argument}" if argument else name
