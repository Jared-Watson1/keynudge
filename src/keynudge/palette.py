"""Everything the palette shows, worked out here so that the screen only has to draw it."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from contextlib import suppress

from keynudge.adapters.base import ReadError, Run
from keynudge.adapters.hyprland import NO_DESCRIPTION
from keynudge.core.clash import Overlap, overlaps
from keynudge.core.config import Config
from keynudge.core.keys import BadKeys, Keymap, Keys, parse, spelling
from keynudge.core.model import Hotkey
from keynudge.core.search import words_of

TITLES = {"hyprland": "Desktop", "ghostty": "Ghostty", "tmux": "tmux"}

Records = dict[str, tuple[str, str]]


def build(reports: Sequence, keymap: Keymap, *, config: Config, records: str) -> dict:
    hotkeys = [hotkey for report in reports for hotkey in report.reading.hotkeys]
    checked = [hotkey for hotkey in hotkeys if hotkey.app not in config.ignore]
    told: dict[str, list[str]] = {}
    for overlap in overlaps(checked):
        for hotkey in (*overlap.first, *overlap.others):
            told.setdefault(hotkey.id, []).append(explain(overlap))
    can_run = runnable(hotkeys, records, keymap)
    messages = []
    for report in reports:
        title = TITLES[report.adapter.name]
        if report.status == "unreadable":
            messages.append(f"{title} could not be read: {report.error}")
        elif report.reading.problems:
            messages.append(f"{title}: {len(report.reading.problems)} hotkeys not understood")
    rows = []
    for hotkey in hotkeys:
        text, names = words_of(hotkey)
        rows.append(
            {
                "id": hotkey.id,
                "action": hotkey.action,
                "app": hotkey.app,
                "where": where(hotkey),
                "caps": caps(hotkey.keys),
                "steps": [str(step) for step in hotkey.keys.steps],
                "text": text,
                "names": names,
                "overlap": told.get(hotkey.id, []),
                "run": hotkey.id in can_run,
            }
        )
    apps = [
        {"app": report.adapter.name, "title": TITLES[report.adapter.name]}
        for report in reports
        if report.status == "read"
    ]
    return {"hotkeys": rows, "apps": apps, "spelling": spelling(keymap), "messages": messages}


def caps(keys: Keys) -> list[list[str]]:
    return [step.caps() for step in keys.steps]


def where(hotkey: Hotkey) -> str:
    title = TITLES[hotkey.app]
    # In a sequence the mode is the first step, which is shown anyway.
    return f"{title} ({hotkey.mode})" if hotkey.mode and len(hotkey.keys.steps) == 1 else title


def explain(overlap: Overlap) -> str:
    def actions(hotkeys: Sequence[Hotkey]) -> str:
        return " and ".join(f"“{h.action}”" for h in hotkeys)

    first = where(overlap.first[0])
    if overlap.kind == "together":
        return f"{first} runs {actions(overlap.first)} at once"
    others = " and ".join(f"{where(h)} “{h.action}”" for h in overlap.others)
    return f"{first} {actions(overlap.first)} may hide {others}"


def runnable(hotkeys: Sequence[Hotkey], records: str, keymap: Keymap) -> Records:
    """The desktop hotkeys whose action Omarchy's own list knows how to run.

    Its records are matched by keys and by description, as it can list other keys than
    the ones that are pressed. When two hotkeys or two records have the same keys, it is
    not certain which one would run, so neither can. The descriptions are translated in
    other languages than English, and those have no match.
    """
    known: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for record in records.splitlines():
        shown, _, rest = record.partition("\t")
        dispatcher, _, argument = rest.partition("\t")
        chords, _, description = shown.partition("→")
        for chord in chords.split(" / "):
            held, plus, key = chord.strip().rpartition(" + ")
            with suppress(BadKeys):
                keys = parse(f"{'+'.join(held.split())}{'+' if plus else ''}{key}", keymap)
                known.setdefault((str(keys), description.strip()), set()).add(
                    (dispatcher, argument)
                )
    desktop = [h for h in hotkeys if h.app == "hyprland"]
    count = Counter(str(h.keys) for h in desktop)
    found = {}
    for hotkey in desktop:
        actions = known.get((str(hotkey.keys), hotkey.action), set())
        described = not hotkey.action.startswith(NO_DESCRIPTION)
        if described and len(actions) == 1 and count[str(hotkey.keys)] == 1 and not hotkey.mode:
            [action] = actions
            if all(action):
                found[hotkey.id] = action
    return found


def background(choice: str, run: Run) -> str:
    """The background to draw. `follow` takes what Omarchy uses for windows."""
    if choice != "follow":
        return choice
    try:
        answer = run("omarchy-hyprland-window-transparency").strip()
    except ReadError:
        return "opaque"
    return answer if answer in ("opaque", "transparent", "glassy") else "opaque"


def has_blur(run: Run) -> bool:
    """Without blur, a glassy background is too thin to read text on."""
    try:
        return json.loads(run("hyprctl", "getoption", "decoration:blur:enabled", "-j"))["bool"]
    except (ReadError, ValueError, LookupError, TypeError):
        return False
