"""Putting Keynudge into Omarchy, and taking it out again.

Two files of the user change: one marked line in `hyprland.lua` and one entry in Omarchy's
`shell.json`, which has to list a plugin before it is loaded. Everything else is in two
folders of our own.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from json.decoder import scanstring
from pathlib import Path

from keynudge.adapters.base import ReadError, Run
from keynudge.core import config
from keynudge.core.writer import PATIENCE, Answer, Edit, Refused, Writer

PLUGIN = "keynudge.palette"
LINE = (
    'keynudge_loaded, keynudge = pcall(dofile, os.getenv("HOME") .. '
    '"/.config/keynudge/hyprland.lua") -- added by Keynudge'
)
ENTRY = json.dumps({"id": PLUGIN})
# The space before the colon tells a list we made from one that was there.
_OWN_LIST = f'"plugins" : [{ENTRY}]'
DEFAULT_SHELL = Path("/usr/share/omarchy/config/omarchy/shell.json")

_DEFAULTS = re.compile(r"^[ \t]*require\s*\(?\s*[\"']default\.hypr\.omarchy[\"']", re.MULTILINE)

# Writes down every hotkey while Hyprland checks a copy of the config. It stays on one
# line, so that line numbers in messages are those of the real file.
_RECORDER = (
    "local kn_out = io.open({path}, 'w'); kn_out:setvbuf('no'); "
    "for _, name in ipairs({{'bind', 'unbind'}}) do local real = hl[name]; "
    "hl[name] = function(keys, action, options, ...) "
    "local flags = {{}}; if type(options) == 'table' then for k, v in pairs(options) do "
    "flags[#flags + 1] = tostring(k) .. '=' .. (type(v) == 'table' and '' or tostring(v)) end end; "
    "table.sort(flags); "
    "kn_out:write(name, '\\t', tostring(keys), '\\t', table.concat(flags, ' '), '\\n'); "
    "return real(keys, action, options, ...) end end; "
)


# --- the two texts


def with_line(text: str) -> str | None:
    """The config with our line before Omarchy's defaults. None if there is no such place."""
    if LINE in text.splitlines():
        return text
    place = _DEFAULTS.search(text)
    if not place:
        return None
    ending = "\r\n" if "\r\n" in text else "\n"
    return text[: place.start()] + LINE + ending + text[place.start() :]


def without_line(text: str) -> str:
    return "".join(line for line in text.splitlines(keepends=True) if line.strip() != LINE)


def _plugins(text: str) -> tuple[int, int] | None:
    """Where the value of the outermost "plugins" starts and ends."""
    decoder = json.JSONDecoder()
    space = re.compile(r"[\s,:]*")
    at = text.index("{") + 1
    while text[at := space.match(text, at).end()] == '"':
        name, at = scanstring(text, at + 1)
        start = space.match(text, at).end()
        _, at = decoder.raw_decode(text, start)
        if name == "plugins":
            return start, at
    return None


def _items(text: str, start: int) -> list[tuple[int, int, object]]:
    """Every item of the list that starts here, with its place."""
    decoder = json.JSONDecoder()
    space = re.compile(r"[\s,]*")
    found = []
    at = start + 1
    while text[at := space.match(text, at).end()] != "]":
        item, end = decoder.raw_decode(text, at)
        found.append((at, end, item))
        at = end
    return found


def _is_ours(item: object) -> bool:
    return isinstance(item, dict) and item.get("id") == PLUGIN


def with_entry(text: str) -> str | None:
    """Omarchy's shell.json with our plugin listed. None if the file makes no sense."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("plugins", []), list):
        return None
    if any(_is_ours(item) for item in data.get("plugins", [])):
        return text
    place = _plugins(text)
    if place is None:
        start = text.index("{") + 1
        return f"{text[:start]}{_OWN_LIST}{',' if data else ''}{text[start:]}"
    start, _ = place
    items = _items(text, start)
    if not items:
        return text[: start + 1] + ENTRY + text[start + 1 :]
    end = items[-1][1]
    gap = text[start + 1 : items[0][0]] or " "
    return f"{text[:end]},{gap}{ENTRY}{text[end:]}"


def without_entry(text: str) -> str:
    """The same file without our entry, exactly as it was if nobody else rewrote it."""
    try:
        data = json.loads(text)
        ours = isinstance(data, dict) and any(_is_ours(item) for item in data.get("plugins", []))
    except (ValueError, TypeError):
        return text
    if not ours:
        return text
    for tail in (",", ""):
        own_list = _OWN_LIST + tail
        start = text.index("{") + 1
        if text.startswith(own_list, start):
            return text[:start] + text[start + len(own_list) :]
    start, end = _plugins(text)
    items = _items(text, start)
    index = next(i for i, item in enumerate(items) if _is_ours(item[2]))
    first, last, _ = items[index]
    if index > 0:
        first = items[index - 1][1]
    elif len(items) > 1:
        last = items[1][0]
    elif first > start + 1:  # we put it right after the bracket, so this was rewritten
        first, last = start + 1, end - 1
    return text[:first] + text[last:]


# --- the files


def screen_files() -> dict[str, bytes]:
    """The files of the screen, by name, and the module for Hyprland as `hyprland.lua`."""
    here = Path(__file__).parent
    ui = here / "ui" if (here / "ui").is_dir() else here.parents[1] / "ui"
    found = {"hyprland.lua": (ui / "hyprland.lua").read_bytes()}
    for path in sorted((ui / "omarchy").rglob("*")):
        if path.is_file():
            found[str(path.relative_to(ui))] = path.read_bytes()
    return found


class Setup:
    def __init__(
        self,
        home: Path,
        run: Run,
        *,
        session: str,
        command: Sequence[str],
        default_shell: Path = DEFAULT_SHELL,
        patience: float = PATIENCE,
    ) -> None:
        self.home = home
        self.run = run
        self.session = session
        self.command = list(command)
        self.default_shell = default_shell
        self.patience = patience
        self.folder = home / ".config/keynudge"
        self.plugin = home / ".config/omarchy/plugins" / PLUGIN
        self.module = self.folder / "hyprland.lua"
        self.settings = self.folder / "config.toml"
        self.hypr = home / ".config/hypr/hyprland.lua"
        self.shell = home / ".config/omarchy/shell.json"
        # The same in every session, so that a text console finds what the desktop wrote.
        self.state = home / ".local/state/keynudge"

    def writer(self) -> Writer:
        return Writer(
            self.state,
            owned=[self.folder, self.plugin],
            users={
                self.hypr: self._line_only,
                self.shell: self._entry_only,
                self.settings: self._settings_only,
            },
            session=self.session,
            patience=self.patience,
        )

    # --- what may change in the user's files

    @staticmethod
    def _line_only(old: bytes | None, new: bytes | None) -> bool:
        return None not in (old, new) and _text(new) in (
            with_line(_text(old)),
            without_line(_text(old)),
        )

    def _entry_only(self, old: bytes | None, new: bytes | None) -> bool:
        made = _bytes(with_entry(_text(_read(self.default_shell) or b"")))
        if old is None or new is None:
            return (old or new) == made
        return _text(new) in (with_entry(_text(old)), without_entry(_text(old)))

    @staticmethod
    def _settings_only(old: bytes | None, new: bytes | None) -> bool:
        if new is None:
            return old == config.TEMPLATE.encode()
        before = config.TEMPLATE if old is None else _text(old)
        texts = [config.with_background(before, name) for name in config.BACKGROUNDS]
        return _text(new) in [config.TEMPLATE] * (old is None) + texts

    # --- setup

    def installation(self) -> list[Edit]:
        """Everything setup would change, in the order it is written."""
        files = dict(screen_files())
        script = f".pragma library\nvar command = {json.dumps(self.command)}\n"
        files["omarchy/Command.js"] = script.encode()
        edits = [Edit(self.module, _read(self.module), files.pop("hyprland.lua"))]
        for name, content in files.items():
            path = self.plugin / Path(name).relative_to("omarchy")
            edits.append(Edit(path, _read(path), content))
        now = {edit.path for edit in edits}
        for path in self.writer().known():
            if path not in now:  # left over from an earlier version
                edits.append(Edit(path, _read(path), None))

        shell = _read(self.shell)
        listed = with_entry(_text(shell if shell is not None else _read(self.default_shell) or b""))
        if listed is None:
            raise Refused(f"{self.shell} cannot be read, so the plugin cannot be listed there")
        edits.append(Edit(self.shell, shell, _bytes(listed)))

        hypr = _read(self.hypr)
        if hypr is None:
            raise Refused(f"{self.hypr} was not found. The palette needs Omarchy with Hyprland")
        lined = with_line(_text(hypr))
        if lined is None:
            raise Refused(
                f"{self.hypr} does not load Omarchy's defaults, so there is no safe place for "
                f"this line. Add it yourself before your hotkeys:\n\n{LINE}"
            )
        if lined != _text(hypr) and not os.access(self.hypr, os.W_OK):
            raise Refused(
                f"{self.hypr} is read-only or managed by another program. Add this line "
                f'there yourself, before require("default.hypr.omarchy"):\n\n{LINE}'
            )
        edits.append(Edit(self.hypr, hypr, _bytes(lined)))
        return [edit for edit in edits if edit.old != edit.new]

    def install(self) -> Answer:
        self.repair()
        edits = self.installation()
        before = self._look()
        return self.writer().apply(
            edits,
            test=self.dry_run,
            confirm=lambda: self._confirm_install(before),
            restored=lambda: self._reload(),
            prune=[self.plugin],
        )

    def dry_run(self) -> Answer:
        """Let Hyprland check a copy of the config, and compare the hotkeys with and without us."""
        text = _text(_read(self.hypr) or b"")
        lined = with_line(text)
        if lined is None:
            return Answer("failed", "no place for the line")
        with tempfile.TemporaryDirectory(prefix="keynudge-") as folder:
            module = Path(folder) / "module.lua"
            module.write_bytes(screen_files()["hyprland.lua"])
            # Without the safety net, so that an error in the module is seen here.
            direct = f"keynudge = dofile({json.dumps(str(module))})"
            tail = "\nif keynudge.taken then kn_out:write('taken\\n') end\n"
            try:
                plain = self._record(Path(folder) / "plain.lua", without_line(text))
                ours = self._record(Path(folder) / "ours.lua", lined.replace(LINE, direct) + tail)
            except (ReadError, OSError) as error:
                # Its log comes first, and what is wrong after this heading.
                _, _, found = getattr(error, "output", "").partition("Config parsing result:")
                reason = " ".join(found.split()) or str(error)
                return Answer("failed", f"Hyprland does not accept the config: {reason}")
        taken = "taken" in ours
        ours = [line for line in ours if line != "taken"]
        if ours != plain:
            changed = sorted(set(ours) ^ set(plain))
            return Answer("failed", f"hotkeys would change: {'; '.join(changed[:3])}")
        return Answer("live", "" if taken else _NOT_TAKEN)

    def _record(self, path: Path, text: str) -> list[str]:
        record = path.with_suffix(".txt")
        path.write_bytes(_bytes(_RECORDER.format(path=json.dumps(str(record))) + text))
        self.run("Hyprland", "--verify-config", "-c", str(path))
        return _text(record.read_bytes()).splitlines()

    # --- remove

    def removal(self) -> list[Edit]:
        """Everything remove would change. The settings stay if they were edited."""
        edits = []
        for path, change in ((self.hypr, without_line), (self.shell, without_entry)):
            old = _read(path)
            if old is not None:
                edits.append(Edit(path, old, _bytes(change(_text(old)))))
        shell = _read(self.shell)
        if shell and self.writer().created(self.shell) and self._entry_only(None, shell):
            edits[-1] = Edit(self.shell, shell, None)  # there was none before setup
        # By name as well, in case the list of what was written is lost.
        named = [
            self.plugin / Path(name).relative_to("omarchy")
            for name in screen_files()
            if name != "hyprland.lua"
        ]
        for path in dict.fromkeys([*self.writer().known(), self.module, *named]):
            edits.append(Edit(path, _read(path), None))
        if _read(self.settings) == config.TEMPLATE.encode():
            edits.append(Edit(self.settings, _read(self.settings), None))
        return [edit for edit in edits if edit.old != edit.new]

    def uninstall(self) -> Answer:
        self.repair()
        before = self._look()
        return self.writer().apply(
            self.removal(),
            confirm=lambda: self._confirm_removal(before),
            restored=lambda: self._reload(),
            prune=[self.plugin, self.folder],
            reset=True,
            keep=True,  # removing always works, whatever state the desktop is in
        )

    # --- the settings file

    def set_config(self, text: str) -> Answer:
        edit = Edit(self.settings, _read(self.settings), _bytes(text))
        return self.writer().apply([edit], confirm=lambda: Answer("live"))

    def set_background(self, name: str) -> Answer:
        old = _read(self.settings)
        before = config.TEMPLATE if old is None else _text(old)
        try:
            before.encode()
            text = config.with_background(before, name)
        except UnicodeEncodeError:
            text = None
        if text is None:
            raise Refused(f"{self.settings} is written in a way that has to be changed by hand")
        return self.set_config(text)

    def repair(self) -> list[str]:
        """Undo a change that was cut off, and let the desktop read the old files."""
        messages = self.writer().recover()
        if messages:
            with suppress(ReadError):
                self._reload()
        return messages

    # --- asking the desktop

    def _hyprctl(self, *arguments: str) -> str:
        return self.run("hyprctl", *arguments).strip()

    def _look(self) -> dict | None:
        """What must be the same afterwards. None if no desktop is running."""
        if not self.session:
            return None
        try:
            return {
                "hotkeys": self._hotkeys(),
                "errors": set(self._hyprctl("configerrors").splitlines()),
                "shell": "omarchy:" in self._hyprctl("globalshortcuts"),
            }
        except (ReadError, ValueError):
            return None

    def _hotkeys(self) -> list[str]:
        """Every hotkey with its flags. What it runs has no stable name."""
        binds = json.loads(self._hyprctl("binds", "-j"))
        return sorted(
            json.dumps({k: v for k, v in bind.items() if k not in ("dispatcher", "arg")})
            for bind in binds
        )

    def _reload(self) -> None:
        if self.session:
            self._hyprctl("reload")

    def _confirm(self, before: dict | None, ready: Callable[[], str]) -> Answer:
        """Reload, then wait until `ready` returns no complaint."""
        if before is None:
            return Answer("tested", "It takes effect the next time the desktop starts.")
        self._reload()
        end = time.monotonic() + self.patience * 0.9
        while True:
            try:
                new = set(self._hyprctl("configerrors").splitlines()) - before["errors"] - {"ok"}
                complaint = "; ".join(sorted(new)) or ready()
                if not complaint and self._hotkeys() != before["hotkeys"]:
                    complaint = "the list of hotkeys is not the same as before"
            except (ReadError, ValueError) as error:
                complaint = str(error)
            if not complaint:
                return Answer("live")
            if time.monotonic() > end:
                return Answer("failed", complaint)
            time.sleep(0.1)

    def module_state(self) -> tuple[str, str]:
        """Whether the module was loaded, then whether it has Super + K, or its error."""
        answer = self._hyprctl(
            "repl",
            "return tostring(keynudge_loaded) .. ' ' .. (type(keynudge) == 'table' "
            "and tostring(keynudge.taken) or tostring(keynudge))",
        )
        loaded, _, rest = answer.partition(" ")
        return loaded, rest

    def is_set_up(self) -> bool:
        return LINE in _text(_read(self.hypr) or b"")

    def health(self) -> str:
        """One line for `keynudge doctor`."""
        if not self.is_set_up():
            return "not set up, see `keynudge setup`"
        try:
            loaded, rest = self.module_state()
        except ReadError as error:
            return f"set up, but Hyprland does not answer: {error}"
        if loaded != "true":
            return f"set up, but the module for Hyprland failed: {rest}"
        return "works" if rest == "true" else "loaded, but Super + K is not its hotkey"

    def _confirm_install(self, before: dict | None) -> Answer:
        notes: list[str] = []

        def ready() -> str:
            loaded, taken = self.module_state()
            if loaded != "true":
                return "the module for Hyprland was not loaded"
            notes[:] = [] if taken == "true" else [_NOT_TAKEN]
            if not before["shell"]:
                notes.append("Omarchy's shell is not running, so the palette was not tried.")
            elif "keynudge:palette" not in self._hyprctl("globalshortcuts"):
                return "Omarchy's shell did not load the palette"
            return ""

        answer = self._confirm(before, ready)
        if answer.status == "live" and before and not before["shell"]:
            return Answer("tested", "\n".join(notes))
        return Answer("live", "\n".join(notes)) if answer.status == "live" else answer

    def _confirm_removal(self, before: dict | None) -> Answer:
        def ready() -> str:
            return "" if self.module_state()[0] == "nil" else "the module is still loaded"

        return self._confirm(before, ready)


_NOT_TAKEN = (
    "Super + K does not open Omarchy's list of hotkeys in your config, so it was left as it is. "
    'To open the palette, bind keys of your choice to hl.dsp.global("keynudge:palette").'
)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _text(content: bytes) -> str:
    return content.decode(errors="surrogateescape")


def _bytes(text: str | None) -> bytes | None:
    return None if text is None else text.encode(errors="surrogateescape")
