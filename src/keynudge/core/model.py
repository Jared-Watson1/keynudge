"""What Keynudge knows about a hotkey."""

from __future__ import annotations

from dataclasses import dataclass, field

from keynudge.core.keys import Keys


@dataclass(frozen=True)
class Source:
    file: str
    line: int | None = None


@dataclass(frozen=True)
class Hotkey:
    id: str  # app, action and original keys, so it survives a change of keys
    action: str
    app: str
    keys: Keys
    path: tuple[str, ...]  # who sees the key press, first to last, ending with this app
    mode: str = ""  # keys in a mode or after a prefix are a separate set
    on_release: bool = False
    passes_on: bool = False  # the apps behind it still get the keys
    leader: bool = False  # only starts a sequence, as a tmux prefix does
    source: Source | None = None
    editable: bool = False


@dataclass
class Reading:
    """The hotkeys an adapter found, and what it could not make sense of."""

    hotkeys: list[Hotkey] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
