"""The only code that changes files. After any failure the old files are back.

The order of a change:

1. lock, so there is one writer at a time, and repair what an earlier one left unfinished
2. check that every file is ours, writable and as it was when it was read
3. dry run, without touching the real files
4. snapshot, then a note on disk of what is about to change
5. put the new files and a copy of the old ones next to the real ones
6. replace each file by renaming, so no app ever sees half a file
7. ask the app whether it took the change, and put everything back if it did not

Putting files back is only renaming, so it also works on a full disk. The change is
final at the moment the note is renamed.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import stat
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

PATIENCE = 5.0
SNAPSHOTS = 20


class Refused(Exception):
    """The change was not made. The files are as they were."""


class Unfinished(Exception):
    """The change failed, and the old files could not all be put back yet."""


@dataclass(frozen=True)
class Answer:
    """Result of a change: live, tested (saved, but not confirmed), failed or rejected."""

    status: str
    message: str = ""


@dataclass(frozen=True)
class Edit:
    """The content a file has now and should get. None means there is no file."""

    path: Path
    old: bytes | None
    new: bytes | None


@dataclass(frozen=True)
class _File:
    """One file of a change, with links followed, as it is kept in the note."""

    path: Path
    target: Path
    old: str
    new: str

    @property
    def fresh(self) -> Path:
        return self.target.with_name(f".{self.target.name}.keynudge-new")

    @property
    def copy(self) -> Path:
        return self.target.with_name(f".{self.target.name}.keynudge-old")


@dataclass(frozen=True)
class _Note:
    files: list[_File]
    folders: list[Path]
    prune: list[Path]
    snapshot: Path
    session: str

    def dump(self) -> bytes:
        return json.dumps(
            {
                "session": self.session,
                "snapshot": str(self.snapshot),
                "folders": [str(f) for f in self.folders],
                "prune": [str(f) for f in self.prune],
                "files": [
                    {"path": str(f.path), "target": str(f.target), "old": f.old, "new": f.new}
                    for f in self.files
                ],
            },
            indent=2,
        ).encode()

    @classmethod
    def load(cls, data: bytes) -> _Note:
        note = json.loads(data)
        return cls(
            files=[
                _File(Path(f["path"]), Path(f["target"]), str(f["old"]), str(f["new"]))
                for f in note["files"]
            ],
            folders=[Path(f) for f in note["folders"]],
            prune=[Path(f) for f in note["prune"]],
            snapshot=Path(note["snapshot"]),
            session=str(note["session"]),
        )


def _digest(content: bytes | None) -> str:
    return "" if content is None else hashlib.sha256(content).hexdigest()


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _sync_folder(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path: Path, content: bytes, mode: int | None = None) -> None:
    path.unlink(missing_ok=True)
    first = 0o666 if mode is None else 0o600  # never more open than it will be
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, first)
    try:
        left = memoryview(content)
        while left:
            left = left[os.write(fd, left) :]
        if mode is not None:
            os.fchmod(fd, mode)
        os.fsync(fd)
    finally:
        os.close(fd)


def _replace(path: Path, content: bytes) -> None:
    """For Keynudge's own notes, which must never be half written either."""
    fresh = path.with_name(path.name + ".new")
    try:
        _write(fresh, content, 0o600)
        fresh.rename(path)
    except OSError:
        fresh.unlink(missing_ok=True)
        raise
    _sync_folder(path.parent)


def _ask(question: Callable[[], Answer], patience: float) -> Answer:
    """The app's answer. A crash or no answer in time counts as failed."""
    answers: list[Answer] = []

    def run() -> None:
        try:
            answers.append(question())
        except BaseException as error:  # whatever happens here, the files must go back
            answers.append(Answer("failed", f"{type(error).__name__}: {error}"))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(patience)
    return answers[0] if answers else Answer("failed", f"no answer in {patience:g} seconds")


class Writer:
    """Changes files below `owned`, and `users` files if their check agrees to the change."""

    def __init__(
        self,
        state: Path,
        *,
        owned: Iterable[Path],
        users: Mapping[Path, Callable[[bytes | None, bytes | None], bool]] | None = None,
        session: str = "",
        patience: float = PATIENCE,
        lock_wait: float = 2.0,
        on_step: Callable[[str], object] = lambda name: None,
    ) -> None:
        self.state = Path(state)
        self.owned = [Path(os.path.abspath(folder)) for folder in owned]
        self.users = {Path(os.path.abspath(p)): check for p, check in (users or {}).items()}
        self.session = session
        self.patience = patience
        self.lock_wait = lock_wait
        self.on_step = on_step

    @property
    def _pending(self) -> Path:
        return self.state / "pending.json"

    @property
    def _done(self) -> Path:
        return self.state / "done.json"

    @property
    def _written(self) -> Path:
        return self.state / "written.json"

    def apply(
        self,
        edits: Sequence[Edit],
        *,
        confirm: Callable[[], Answer],
        test: Callable[[], Answer] | None = None,
        restored: Callable[[], object] | None = None,
        prune: Iterable[Path] = (),
        reset: bool = False,
        keep: bool = False,
    ) -> Answer:
        """Make all edits or none.

        `prune` are folders to remove if they end up empty. `reset` also changes files that
        were edited by hand, after keeping a copy. `keep` is for a change that takes
        Keynudge away: it stays, whatever the app says about it.
        """
        try:
            with self._lock():
                self._repair()
                self._check(edits, reset)
                edits = [edit for edit in edits if edit.old != edit.new]
                if not edits:
                    return Answer("live", "nothing to change")
                if test:
                    answer = _ask(test, self.patience)
                    if answer.status == "failed":
                        return Answer("rejected", answer.message)
                    self._check(edits, reset)
                return self._change(edits, confirm, restored, [Path(p) for p in prune], keep)
        except OSError as error:
            raise Refused(f"could not write: {error}") from error

    def is_unfinished(self) -> bool:
        return self._pending.exists() or self._done.exists()

    def recover(self) -> list[str]:
        """Undo a change that was cut off. Leaves a change that is still running alone."""
        if not self.is_unfinished():
            return []
        try:
            with self._lock():
                return self._repair()
        except Refused:
            return []
        except OSError as error:
            return [f"A change that was cut off could not be undone yet: {error}"]

    def known(self) -> list[Path]:
        """The files of our own that Keynudge wrote and that are still there."""
        paths = [Path(path) for path in self._load_written()]
        return [p for p in paths if p not in self.users and self._allowed(p) and p.is_file()]

    def created(self, path: Path) -> bool:
        """Whether there was no such file before the last change to it."""
        return self._load_written().get(str(path), ["?"])[0] == ""

    def _remembered(self, file: _File, known: list[str]) -> list[str]:
        # That there was no file at first still counts after a failed try to remove it.
        first = [""] if known[:1] == [""] and file.old in known else []
        return first + [file.old, file.new]

    # --- the steps

    @contextlib.contextmanager
    def _lock(self) -> Iterator[None]:
        self.state.mkdir(parents=True, exist_ok=True)
        self.state.chmod(0o700)
        fd = os.open(self.state / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            end = time.monotonic() + self.lock_wait
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > end:
                        raise Refused("another change is still running") from None
                    time.sleep(0.02)
            yield
        finally:
            os.close(fd)

    def _allowed(self, path: Path) -> bool:
        return path in self.users or any(folder in path.parents for folder in self.owned)

    def _check(self, edits: Sequence[Edit], reset: bool) -> None:
        written = self._load_written()
        targets = set()
        for edit in edits:
            path = Path(os.path.abspath(edit.path))
            agreed = self.users.get(path)
            if not self._allowed(path) or (agreed and not agreed(edit.old, edit.new)):
                raise Refused(f"{edit.path} is not a file Keynudge may change this way")
            target = path.resolve()
            if target in targets:
                raise Refused(f"{edit.path} is in this change twice")
            targets.add(target)
            if _read(target) != edit.old:
                raise Refused(f"{edit.path} changed since it was read")
            known = written.get(str(path))
            if not agreed and not reset and known and _digest(edit.old) not in known:
                raise Refused(f"{edit.path} was edited by hand")
            folder = target.parent
            while not folder.exists():
                folder = folder.parent
            if not os.access(folder, os.W_OK | os.X_OK) or (
                edit.old is not None and not os.access(target, os.W_OK)
            ):
                raise Refused(f"{edit.path} is read-only")

    def _change(
        self,
        edits: Sequence[Edit],
        confirm: Callable[[], Answer],
        restored: Callable[[], object] | None,
        prune: list[Path],
        keep: bool,
    ) -> Answer:
        files = []
        for edit in edits:
            path = Path(os.path.abspath(edit.path))
            files.append(_File(path, path.resolve(), _digest(edit.old), _digest(edit.new)))
        snapshot = self.state / "snapshots" / str(time.time_ns())
        note = _Note(files, self._missing_folders(files), prune, snapshot, self.session)
        try:
            self._take_snapshot(note, edits)
            self._remember(files)
            self._replace_note(note)
        except BaseException:
            self._pending.unlink(missing_ok=True)
            shutil.rmtree(snapshot, ignore_errors=True)
            raise
        try:
            self.on_step("noted")
            self._prepare(note, edits)
            self.on_step("prepared")
            for file in files:
                if _digest(_read(file.target)) != file.old:
                    raise Refused(f"{file.path} changed since it was read")
                if file.new:
                    file.fresh.rename(file.target)
                else:
                    file.target.unlink()
                _sync_folder(file.target.parent)
                self.on_step(f"replaced {file.path.name}")
            answer = _ask(confirm, self.patience)
            if keep and answer.status not in ("live", "tested"):
                answer = Answer("tested", answer.message)
            self.on_step("answered")
            if answer.status in ("live", "tested"):
                self._pending.rename(self._done)
        except BaseException:
            self._go_back(note, restored)
            raise
        if answer.status not in ("live", "tested"):
            left = self._go_back(note, restored)
            return Answer("failed", "\n".join([answer.message, *left]))
        # The change is final now, so nothing below may report it as failed.
        with contextlib.suppress(OSError):
            _sync_folder(self.state)
            self.on_step("finished")
            self._clean(note)
            self._drop_old_snapshots()
        return answer

    def _replace_note(self, note: _Note) -> None:
        _replace(self._pending, note.dump())

    @staticmethod
    def _missing_folders(files: Iterable[_File]) -> list[Path]:
        missing: list[Path] = []
        for file in files:
            new = []
            for folder in file.target.parents:
                if folder.exists():
                    break
                new.append(folder)
            missing += [folder for folder in reversed(new) if folder not in missing]
        return missing

    @staticmethod
    def _take_snapshot(note: _Note, edits: Sequence[Edit]) -> None:
        note.snapshot.mkdir(parents=True, mode=0o700)
        index = {}
        for number, (edit, file) in enumerate(zip(edits, note.files, strict=True)):
            index[str(number)] = {"path": str(file.path), "existed": edit.old is not None}
            if edit.old is not None:
                _write(note.snapshot / str(number), edit.old, 0o600)
        _write(note.snapshot / "index.json", json.dumps(index, indent=2).encode(), 0o600)
        _sync_folder(note.snapshot)

    @staticmethod
    def _prepare(note: _Note, edits: Sequence[Edit]) -> None:
        for folder in note.folders:
            folder.mkdir()
        for edit, file in zip(edits, note.files, strict=True):
            mode = None
            if edit.old is not None:
                mode = stat.S_IMODE(file.target.stat().st_mode)
                _write(file.copy, edit.old, mode)
            if edit.new is not None:
                _write(file.fresh, edit.new, mode)
            _sync_folder(file.target.parent)

    def _go_back(self, note: _Note, restored: Callable[[], object] | None) -> list[str]:
        """Put the old files back and let the app read them."""
        try:
            left = self._restore(note)
        except OSError as error:
            raise Unfinished(
                f"The change failed, and the old files could not all be put back: {error}\n"
                f"Keynudge tries again the next time it starts. Copies are in {note.snapshot}"
            ) from error
        if restored:
            _ask(lambda: restored() or Answer("live"), self.patience)
        return left

    def _restore(self, note: _Note) -> list[str]:
        """Put the old files back. Returns what had to be left alone."""
        left = []
        for file in reversed(note.files):
            now = _digest(_read(file.target))
            if now == file.old:
                continue
            if now != file.new:
                left.append(f"{file.path} was changed by something else and is left as it is")
            elif not file.old:
                file.target.unlink()
            else:
                if _digest(_read(file.copy)) != file.old:  # somebody cleaned up
                    kept = note.snapshot / str(note.files.index(file))
                    mode = stat.S_IMODE(file.target.stat().st_mode) if file.new else None
                    _write(file.copy, kept.read_bytes(), mode)
                file.copy.rename(file.target)
            if file.target.parent.exists():
                _sync_folder(file.target.parent)
        self._clean(note)
        for folder in reversed(note.folders):
            with contextlib.suppress(OSError):  # not empty, or never made
                folder.rmdir()
        self._pending.unlink(missing_ok=True)
        return left

    def _clean(self, note: _Note) -> None:
        for file in note.files:
            file.fresh.unlink(missing_ok=True)
            file.copy.unlink(missing_ok=True)
        if self._done.exists():
            for top in note.prune:
                for folder, _, _ in os.walk(top, topdown=False):
                    with contextlib.suppress(OSError):  # not empty
                        os.rmdir(folder)
            self._done.unlink(missing_ok=True)

    def _repair(self) -> list[str]:
        messages = []
        for path in (self._done, self._pending):
            data = _read(path)
            if data is None:
                continue
            try:
                note = _Note.load(data)
                if not all(self._allowed(file.path) for file in note.files):
                    raise ValueError("a file that is not ours")
            except (ValueError, TypeError, KeyError, AttributeError):
                kept = self.state / f"damaged-{time.time_ns()}.json"
                path.rename(kept)
                messages.append(f"The note about an earlier change is damaged. It is now {kept}")
                continue
            if path == self._done:
                self._clean(note)
            else:
                messages.append("A change that was cut off has been undone.")
                messages += self._restore(note)
        return messages

    # --- what Keynudge wrote, to notice files edited by hand

    def _load_written(self) -> dict[str, list[str]]:
        try:
            written = json.loads(_read(self._written) or b"{}")
            return {str(path): list(known) for path, known in written.items()}
        except (ValueError, TypeError, AttributeError):
            return {}

    def _remember(self, files: Iterable[_File]) -> None:
        # Both versions, as this is written before it is known which one stays.
        written = self._load_written()
        for file in files:
            known = written.get(str(file.path), [])
            written[str(file.path)] = self._remembered(file, known)
        _replace(self._written, json.dumps(written, indent=2).encode())

    def _drop_old_snapshots(self) -> None:
        found = [p for p in (self.state / "snapshots").iterdir() if p.name.isdecimal()]
        kept = sorted(found, key=lambda p: int(p.name))
        for old in kept[:-SNAPSHOTS]:
            shutil.rmtree(old, ignore_errors=True)
