"""Ghostty, asked through `ghostty +list-keybinds`."""

from __future__ import annotations

import re

from keynudge.adapters.base import Adapter
from keynudge.core.keys import BadKeys, Keys, parse_ghostty
from keynudge.core.model import Reading

# The key can itself be "=", so the action is the first part that looks like one.
_LINE = re.compile(r"keybind = (?P<trigger>.+?)=(?P<action>[a-z_]+(?::.*)?)$")
_FLAGS = re.compile(r"^(?:(?:global|all|unconsumed|performable):)+")
_TABLE = re.compile(r"^(?P<table>[^+/>]+)/(?P<trigger>.+)$")


class Ghostty(Adapter):
    name = "ghostty"
    label = "Ghostty"
    path = ("desktop", "terminal")
    program = "ghostty"

    def read(self) -> Reading:
        reading = Reading()
        seen = set()
        for line in self.run("ghostty", "+list-keybinds", "--plain").splitlines():
            # A chain adds more actions to the hotkey above it.
            if not line.strip() or line.startswith("keybind = chain="):
                continue
            match = _LINE.match(line)
            trigger = _FLAGS.sub("", match["trigger"]) if match else ""
            table = _TABLE.match(trigger)
            mode = table["table"] if table else ""
            try:
                keys = parse_ghostty(table["trigger"] if table else trigger, self.keymap)
            except BadKeys:
                reading.problems.append(f"hotkey not understood: {line[:120]}")
                continue
            action = self._readable(match["action"])
            leader = Keys(keys.steps[:-1])
            if leader.steps:
                if (mode, leader) not in seen:
                    self.add(reading, leader, "Starts a key sequence", mode)
                    seen.add((mode, leader))
                mode = str(leader)
            # Ghostty lists Alt + 1 twice: once by symbol and once by position.
            if (mode, keys, action) not in seen:
                self.add(reading, keys, action, mode)
                seen.add((mode, keys, action))
        return reading

    @staticmethod
    def _readable(action: str) -> str:
        name, _, argument = action.partition(":")
        name = name.replace("_", " ").capitalize()
        return f"{name}: {argument}" if argument else name
