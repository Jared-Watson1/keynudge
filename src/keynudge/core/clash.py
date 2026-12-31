"""Which hotkeys get in each other's way.

A key press travels one path, for example desktop, terminal, tmux, and the first app that
knows it takes it. Two hotkeys clash when they have the same keys and share a path.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Literal

from keynudge.core.keys import MODIFIERS, Combo, Keys
from keynudge.core.model import Hotkey

_TYPING = {"SPACE", "ENTER", "TAB", "BACKSPACE", "ESC", "UP", "DOWN", "LEFT", "RIGHT"}
_TERMINAL_CONTROL = {"C", "D", "Z"}


@dataclass
class Verdict:
    """Whether a hotkey can move to new keys. Only "free" and "swap" can be saved."""

    status: Literal["free", "swap", "blocked"]
    reason: str = ""
    used_by: list[Hotkey] = field(default_factory=list)
    suggestions: list[Keys] = field(default_factory=list)


@dataclass
class Overlap:
    """Hotkeys that already share keys.

    "hidden": `first` gets the keys, so `others` may never see them.
    "together": one app has several actions in `first` on the same keys.
    """

    kind: Literal["hidden", "together"]
    keys: Keys
    mode: str
    first: list[Hotkey]
    others: list[Hotkey] = field(default_factory=list)


def _in_front(a: Hotkey, b: Hotkey) -> bool:
    """Whether a key press reaches a's app before it reaches b's."""
    return len(a.path) < len(b.path) and b.path[: len(a.path)] == a.path


def _clash(a: Hotkey, b: Hotkey) -> bool:
    if a.keys != b.keys or a.mode != b.mode:
        return False
    if a.app == b.app:
        return True
    return not a.mode and (_in_front(a, b) or _in_front(b, a))


def _forbidden(keys: Keys, mode: str) -> str:
    """Why nobody should use these keys, or an empty string."""
    last = keys.steps[-1]
    if {"CTRL", "ALT"} <= last.mods and re.fullmatch(r"F([1-9]|1[0-2])", last.key):
        return "reserved for switching to a text console"
    if mode:
        return ""
    if last.mods == {"CTRL"} and last.key in _TERMINAL_CONTROL:
        return "reserved by terminals"
    typed = len(last.key) == 1 or last.key in _TYPING or last.key.startswith(("KP_", "DEAD_"))
    if typed and last.mods <= {"SHIFT"}:
        return "needed for typing"
    return ""


def judge(hotkey: Hotkey, new: Keys, everything: Iterable[Hotkey]) -> Verdict:
    """Decide whether `hotkey` can move to the keys `new`."""
    others = [h for h in everything if h.id != hotkey.id]
    verdict = _judge(hotkey, new, others)
    if verdict.status != "free":
        verdict.suggestions = _suggest(hotkey, new, others)
    return verdict


def _judge(hotkey: Hotkey, new: Keys, others: list[Hotkey]) -> Verdict:
    if new == hotkey.keys:
        return Verdict("free")
    if hotkey.leader:
        return Verdict("blocked", "other hotkeys start with these keys")
    if new.steps[:-1] != hotkey.keys.steps[:-1]:
        return Verdict("blocked", "only the last key of a sequence can change")
    if reason := _forbidden(new, hotkey.mode):
        return Verdict("blocked", reason)
    moved = replace(hotkey, keys=new)
    used_by = [h for h in others if _clash(moved, h)]
    if not used_by:
        return Verdict("free")
    if len(used_by) == 1 and used_by[0].app == hotkey.app:
        swapped = replace(used_by[0], keys=hotkey.keys)
        fits = not swapped.leader and not _forbidden(swapped.keys, swapped.mode)
        if fits and not any(_clash(swapped, h) for h in others if h.id != swapped.id):
            return Verdict("swap", "used in the same app", used_by)
    return Verdict("blocked", "already used", used_by)


def _suggest(hotkey: Hotkey, new: Keys, others: list[Hotkey], limit: int = 2) -> list[Keys]:
    """Free keys close to `new`: the same key with as few modifiers changed as possible."""
    wanted = new.steps[-1]
    choices = [
        frozenset(mods)
        for size in range(1, len(MODIFIERS) + 1)
        for mods in combinations(MODIFIERS, size)
        if mods != ("SHIFT",)
    ]
    choices.sort(key=lambda mods: (len(mods ^ wanted.mods), len(mods)))
    found = []
    for mods in choices:
        keys = Keys((*hotkey.keys.steps[:-1], Combo(wanted.key, mods)))
        if keys != hotkey.keys and _judge(hotkey, keys, others).status == "free":
            found.append(keys)
            if len(found) == limit:
                break
    return found


def overlaps(hotkeys: Iterable[Hotkey]) -> list[Overlap]:
    """Every set of hotkeys that already share keys and a path."""
    groups: dict[tuple, list[Hotkey]] = defaultdict(list)
    for hotkey in hotkeys:
        # Modes clash only within their own app.
        scope = (hotkey.app, hotkey.mode) if hotkey.mode else ("", "")
        groups[(hotkey.keys, *scope)].append(hotkey)

    found = []
    for (keys, _, mode), group in groups.items():
        by_app: dict[str, list[Hotkey]] = defaultdict(list)
        for hotkey in group:
            by_app[hotkey.app].append(hotkey)
        for same_app in by_app.values():
            if any(_in_front(h, same_app[0]) and not h.passes_on for h in group):
                continue  # already listed as hidden
            takes = not all(h.passes_on for h in same_app)
            hidden = [h for h in group if takes and _in_front(same_app[0], h)]
            if hidden:
                found.append(Overlap("hidden", keys, mode, same_app, hidden))
            elif len([h for h in same_app if not h.on_release]) > 1:
                found.append(Overlap("together", keys, mode, same_app))
    return found
