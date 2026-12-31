"""tmux, asked through `tmux list-keys`."""

from __future__ import annotations

import re

from keynudge.adapters.base import Adapter, ReadError
from keynudge.core.keys import BadKeys, Keys, parse_tmux
from keynudge.core.model import Reading

LIST_FORMAT = "\t".join(["#{key_table}", "#{key_string}", "#{key_note}", "#{key_command}"])


class Tmux(Adapter):
    name = "tmux"
    label = "tmux"
    path = ("desktop", "terminal", "tmux")
    program = "tmux"
    files = (".config/tmux/tmux.conf", ".tmux.conf")

    def read(self) -> Reading:
        reading = Reading()
        prefixes = [self._prefix(reading, option) for option in ("prefix", "prefix2")]
        prefix = prefixes[0] or prefixes[1]
        for keys, action in zip(prefixes, ("Prefix", "Second prefix"), strict=True):
            if keys:
                self.add(reading, keys, action, leader=True)

        for line in self._list():
            table, key, action = self._split(line)
            try:
                keys = parse_tmux(key, self.keymap)
            except BadKeys:
                reading.problems.append(f"hotkey not understood: {line[:120]}")
                continue
            if table == "root":
                self.add(reading, keys, action)
            elif table != "prefix":
                self.add(reading, keys, action, table)
            elif prefix:  # without a prefix key these cannot be reached
                self.add(reading, prefix + keys, action, table)
        return reading

    def _list(self) -> list[str]:
        try:
            output = self.run("tmux", "list-keys", "-F", LIST_FORMAT)
        except ReadError:  # older versions have no -F
            output = self.run("tmux", "list-keys")
        return [line for line in output.splitlines() if line.strip()]

    @staticmethod
    def _split(line: str) -> tuple[str, str, str]:
        """Table, key and action. The key is empty if the line makes no sense."""
        if line.count("\t") >= 3:
            table, key, note, command = line.split("\t", 3)
            return table, key, note or command
        old = re.match(r"bind-key\s+(?:-r\s+)?-T\s+(\S+)\s+(\S+)\s+(.+)", line)
        return (old[1], old[2], old[3]) if old else ("", "", "")

    def _prefix(self, reading: Reading, option: str) -> Keys | None:
        # Unlike list-keys, show-options does not start a server by itself.
        value = self.run("tmux", "start-server", ";", "show-options", "-gv", option).strip()
        if value in ("", "None"):
            return None
        try:
            return parse_tmux(value, self.keymap)
        except BadKeys:
            reading.problems.append(f"{option} not understood: {value[:120]}")
            return None
