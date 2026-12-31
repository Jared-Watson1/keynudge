"""Finding hotkeys by words or keys."""

from __future__ import annotations

import re
from collections.abc import Iterable
from contextlib import suppress

from keynudge.core.keys import US, BadKeys, Keymap, parse
from keynudge.core.model import Hotkey


def search(hotkeys: Iterable[Hotkey], words: str, keymap: Keymap = US) -> list[Hotkey]:
    """Hotkeys that match every word, in the order given."""
    terms = [_Term(term, keymap) for term in re.sub(r"\s*\+\s*(?=\S)", "+", words).split()]
    return [h for h in hotkeys if all(term.matches(h) for term in terms)]


class _Term:
    def __init__(self, text: str, keymap: Keymap) -> None:
        self.text = text.lower()
        self.keys = None
        if "+" in text[1:]:
            with suppress(BadKeys):
                self.keys = parse(text, keymap)

    def matches(self, hotkey: Hotkey) -> bool:
        if self.keys:
            return self.keys.steps[0] in hotkey.keys.steps
        names = {part.lower() for step in hotkey.keys.steps for part in (step.key, *step.mods)}
        text = f"{hotkey.action} {hotkey.app} {hotkey.mode} {hotkey.keys.pretty()}".lower()
        # One letter is in nearly every action, so it has to be a whole word.
        found = self.text in (text.split() if len(self.text) == 1 else text)
        return found or self.text in names
