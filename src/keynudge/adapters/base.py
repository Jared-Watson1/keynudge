"""The interface every app adapter implements."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from keynudge.core.keys import US, Keymap, Keys
from keynudge.core.model import Hotkey, Reading

Run = Callable[..., str]


class ReadError(Exception):
    """An app's hotkeys could not be read at all."""

    output = ""  # everything the command printed


def run_command(*command: str) -> str:
    """Run a command and return what it printed."""
    try:
        done = subprocess.run(
            command, capture_output=True, stdin=subprocess.DEVNULL, timeout=5, check=False
        )
    except subprocess.TimeoutExpired:
        raise ReadError(f"{command[0]} did not answer within 5 seconds") from None
    except OSError as error:
        raise ReadError(f"{command[0]} could not be started: {error.strerror}") from None
    output = done.stdout.decode(errors="replace")
    if done.returncode != 0:
        lines = (done.stderr.decode(errors="replace") or output).strip().splitlines()
        error = ReadError(f"{command[0]} failed: {lines[0] if lines else 'no message'}")
        error.output = output
        raise error
    return output


def start_command(*command: str) -> None:
    """Start a program that stays open, such as an editor, without waiting for it."""
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        raise ReadError(f"{command[0]} could not be started: {error.strerror}") from None


class Adapter:
    """Reads the hotkeys of one app. Adapters never write files."""

    name: ClassVar[str]
    label: ClassVar[str]
    path: ClassVar[tuple[str, ...]]
    program: ClassVar[str]
    files: ClassVar[tuple[str, ...]] = ()  # its config, below the home folder

    def __init__(self, run: Run = run_command, keymap: Keymap = US) -> None:
        self.run = run
        self.keymap = keymap

    def detect(self) -> bool:
        return shutil.which(self.program) is not None

    def has_config(self) -> bool:
        return any(path.exists() for path in self.config_files())

    def config_files(self) -> list[Path]:
        home, moved = Path.home(), os.environ.get("XDG_CONFIG_HOME")
        paths = [home / file for file in self.files]
        if moved:
            inside = [file for file in self.files if file.startswith(".config/")]
            paths += [Path(moved) / file.removeprefix(".config/") for file in inside]
        return list(dict.fromkeys(paths))

    def read(self) -> Reading:
        """Every hotkey the app reports. Raises ReadError if the app does not answer."""
        raise NotImplementedError

    def add(
        self,
        reading: Reading,
        keys: Keys,
        action: str,
        mode: str = "",
        *,
        on_release: bool = False,
        passes_on: bool = False,
        leader: bool = False,
    ) -> None:
        slug = re.sub(r"[^a-z0-9]+", "-", action.lower()).strip("-") or "unnamed"
        parts = [self.name, mode.lower(), slug, str(keys).lower().replace(" ", ",")]
        base = unique = ":".join(part for part in parts if part)
        taken = {hotkey.id for hotkey in reading.hotkeys}
        count = 1
        while unique in taken:
            count += 1
            unique = f"{base}#{count}"
        reading.hotkeys.append(
            Hotkey(unique, action, self.name, keys, self.path, mode, on_release, passes_on, leader)
        )
