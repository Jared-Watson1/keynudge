"""The writer has one promise: after any failure the original files are back."""

import errno
import os
import resource
import signal
import stat
import subprocess
import sys
import textwrap
import time

import pytest

from keynudge.core import writer as writer_module
from keynudge.core.writer import Answer, Edit, Refused, Writer

OLD = b"original = true\n"
NEW = b"original = false\n"


@pytest.fixture
def home(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/app.conf").write_bytes(OLD)
    return tmp_path


def make(home, **options):
    return Writer(home / "state", owned=[home / "config"], **options)


def tree(folder):
    """Every file and folder with its content and mode, to compare before and after."""
    return {
        str(p.relative_to(folder)): (
            os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None,
            stat.S_IMODE(p.lstat().st_mode),
        )
        for p in sorted(folder.rglob("*"))
    }


def edits(home):
    """One changed file, one new file in a new folder."""
    return [
        Edit(home / "config/new/deep/module.lua", None, b"-- new\n"),
        Edit(home / "config/app.conf", OLD, NEW),
    ]


def live():
    return Answer("live")


# --- a change that works


def test_a_confirmed_change_is_written(home):
    answer = make(home).apply(edits(home), confirm=live)
    assert answer.status == "live"
    assert (home / "config/app.conf").read_bytes() == NEW
    assert (home / "config/new/deep/module.lua").read_bytes() == b"-- new\n"


def test_nothing_is_left_next_to_the_files(home):
    make(home).apply(edits(home), confirm=live)
    assert set(tree(home / "config")) == {"app.conf", "new", "new/deep", "new/deep/module.lua"}


def test_permissions_are_kept(home):
    (home / "config/app.conf").chmod(0o600)
    make(home).apply(edits(home), confirm=live)
    assert stat.S_IMODE((home / "config/app.conf").stat().st_mode) == 0o600


def test_an_edit_can_remove_a_file_and_its_empty_folder(home):
    make(home).apply(edits(home), confirm=live)
    make(home).apply(
        [Edit(home / "config/new/deep/module.lua", b"-- new\n", None)],
        confirm=live,
        prune=[home / "config/new"],
    )
    assert set(tree(home / "config")) == {"app.conf"}


def test_a_folder_with_other_files_is_kept(home):
    make(home).apply(edits(home), confirm=live)
    (home / "config/new/mine.txt").write_text("mine")
    make(home).apply(
        [Edit(home / "config/new/deep/module.lua", b"-- new\n", None)],
        confirm=live,
        prune=[home / "config/new"],
    )
    assert (home / "config/new/mine.txt").read_text() == "mine"


def test_a_change_that_cannot_be_confirmed_stays(home):
    answer = make(home).apply(edits(home), confirm=lambda: Answer("tested", "after a restart"))
    assert answer.status == "tested"
    assert (home / "config/app.conf").read_bytes() == NEW


def test_the_old_version_is_kept_in_a_snapshot(home):
    make(home).apply(edits(home), confirm=live)
    kept = [p.read_bytes() for p in (home / "state/snapshots").rglob("*") if p.is_file()]
    assert OLD in kept


def test_only_the_last_snapshots_are_kept(home):
    old, new = OLD, NEW
    for _ in range(writer_module.SNAPSHOTS + 3):
        make(home).apply([Edit(home / "config/app.conf", old, new)], confirm=live)
        old, new = new, old
    assert len(list((home / "state/snapshots").iterdir())) == writer_module.SNAPSHOTS


# --- failures: every one ends with the original files


def test_checker_rejects(home):
    before = tree(home / "config")
    answer = make(home).apply(
        edits(home), test=lambda: Answer("failed", "line 3"), confirm=pytest.fail
    )
    assert (answer.status, answer.message) == ("rejected", "line 3")
    assert tree(home / "config") == before


def test_checker_crashes(home):
    before = tree(home / "config")
    answer = make(home).apply(edits(home), test=lambda: 1 / 0, confirm=pytest.fail)
    assert answer.status == "rejected"
    assert tree(home / "config") == before


def test_checker_hangs(home):
    before = tree(home / "config")
    answer = make(home, patience=0.2).apply(
        edits(home), test=lambda: time.sleep(30), confirm=pytest.fail
    )
    assert answer.status == "rejected"
    assert tree(home / "config") == before


@pytest.mark.parametrize("failure", [lambda: Answer("failed", "2 errors"), lambda: 1 / 0])
def test_reload_fails(home, failure):
    before = tree(home / "config")
    seen = []
    answer = make(home).apply(
        edits(home), confirm=failure, restored=lambda: seen.append(tree(home / "config"))
    )
    assert answer.status == "failed"
    assert tree(home / "config") == before
    assert seen == [before], "the app is reloaded once the old files are back"


def test_reload_hangs(home):
    before = tree(home / "config")
    started = time.monotonic()
    answer = make(home, patience=0.2).apply(edits(home), confirm=lambda: time.sleep(30))
    assert answer.status == "failed"
    assert time.monotonic() - started < 5
    assert tree(home / "config") == before


def test_a_failing_reload_after_restoring_does_not_hide_the_result(home):
    before = tree(home / "config")
    answer = make(home).apply(
        edits(home), confirm=lambda: Answer("failed", "x"), restored=lambda: 1 / 0
    )
    assert answer.status == "failed"
    assert tree(home / "config") == before


def test_interrupted_with_ctrl_c(home):
    before = tree(home / "config")

    def interrupt(step):
        if step.startswith("replaced"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        make(home, on_step=interrupt).apply(edits(home), confirm=live)
    assert tree(home / "config") == before
    assert not make(home).recover(), "nothing is left to repair"


CHILD = textwrap.dedent("""
    import os, signal, sys
    from pathlib import Path
    from keynudge.core.writer import Answer, Edit, Writer
    home, stop = Path(sys.argv[1]), int(sys.argv[2])
    count = 0
    def step(name):
        global count
        count += 1
        if count == stop:
            print(name, flush=True)
            os.kill(os.getpid(), signal.SIGKILL)
    Writer(home / "state", owned=[home / "config"], on_step=step).apply(
        [Edit(home / "config/new/deep/module.lua", None, b"-- new\\n"),
         Edit(home / "config/app.conf", b"original = true\\n", b"original = false\\n"),
         Edit(home / "config/gone.conf", b"gone\\n", None)],
        confirm=lambda: Answer("live"))
""")


def test_killed_at_every_step(home, tmp_path_factory):
    names = []
    for stop in range(1, 100):
        place = tmp_path_factory.mktemp("killed")
        (place / "config").mkdir()
        (place / "config/app.conf").write_bytes(OLD)
        (place / "config/gone.conf").write_bytes(b"gone\n")
        before = tree(place / "config")
        child = subprocess.run(
            [sys.executable, "-c", CHILD, place, str(stop)], capture_output=True, text=True
        )
        if child.returncode == 0:
            break
        assert child.returncode == -signal.SIGKILL, child.stderr
        names.append(child.stdout.strip())
        Writer(place / "state", owned=[place / "config"]).recover()
        if names[-1] == "finished":
            assert set(tree(place / "config")) == {
                "app.conf",
                "new",
                "new/deep",
                "new/deep/module.lua",
            }
            assert (place / "config/app.conf").read_bytes() == NEW
        else:
            assert tree(place / "config") == before, names[-1]
    else:
        pytest.fail("the change never finished")
    assert {"noted", "finished"} <= set(names)
    assert sum(name.startswith("replaced") for name in names) == 3


def test_no_app_ever_sees_half_a_file(home):
    """At every step the file is either the old one or the new one."""
    seen = set()
    make(home, on_step=lambda _: seen.add((home / "config/app.conf").read_bytes())).apply(
        edits(home), confirm=live
    )
    assert seen == {OLD, NEW}


def test_disk_full(home, monkeypatch):
    """The disk fills up at each write in turn."""
    before = tree(home / "config")
    real, failures = os.write, 0
    for allowed in range(50):
        count = 0

        def write(fd, data, allowed=allowed):
            nonlocal count
            count += 1
            if count > allowed:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(fd, data)

        monkeypatch.setattr(writer_module.os, "write", write)
        try:
            answer = make(home).apply(edits(home), confirm=live)
        except Refused as refused:
            failures += 1
            assert "No space left" in str(refused)
            assert tree(home / "config") == before
        else:
            assert answer.status == "live"
            break
        finally:
            monkeypatch.undo()
    assert failures >= 3


def test_restoring_works_on_a_full_disk(home, monkeypatch):
    before = tree(home / "config")

    def confirm():
        def full(*_):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(writer_module.os, "write", full)
        return Answer("failed", "reload failed")

    assert make(home).apply(edits(home), confirm=confirm).status == "failed"
    monkeypatch.undo()
    assert tree(home / "config") == before


def test_real_write_limit(home):
    """The same with a limit the system enforces, which cuts a write short."""

    def limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (100_000, 100_000))

    before = tree(home / "config")
    script = (
        "import sys; from pathlib import Path\n"
        "from keynudge.core.writer import *\n"
        "home = Path(sys.argv[1])\n"
        "try: Writer(home / 'state', owned=[home / 'config']).apply("
        "[Edit(home / 'config/app.conf', b'original = true\\n', b'x' * 300_000)],"
        " confirm=lambda: Answer('live'))\n"
        "except Refused as refused: print('refused'); sys.exit(0)\n"
        "sys.exit(1)\n"
    )
    child = subprocess.run(
        [sys.executable, "-c", script, home], preexec_fn=limit, capture_output=True, text=True
    )
    assert child.stdout.strip() == "refused", child.stderr
    assert tree(home / "config") == before


# --- files that must not be touched


def test_changed_since_it_was_read(home):
    (home / "config/app.conf").write_bytes(b"by hand\n")
    before = tree(home / "config")
    with pytest.raises(Refused, match="changed"):
        make(home).apply(edits(home), confirm=pytest.fail)
    assert tree(home / "config") == before


def test_changed_while_it_was_tested(home):
    def test():
        (home / "config/app.conf").write_bytes(b"by hand\n")
        return Answer("live")

    with pytest.raises(Refused, match="changed"):
        make(home).apply(edits(home), test=test, confirm=pytest.fail)
    assert (home / "config/app.conf").read_bytes() == b"by hand\n"
    assert not (home / "config/new").exists()


def test_owned_file_edited_by_hand(home):
    make(home).apply(edits(home), confirm=live)
    (home / "config/app.conf").write_bytes(b"by hand\n")
    edit = Edit(home / "config/app.conf", b"by hand\n", b"again\n")
    with pytest.raises(Refused, match="edited"):
        make(home).apply([edit], confirm=pytest.fail)
    assert (home / "config/app.conf").read_bytes() == b"by hand\n"


def test_full_reset_keeps_a_copy_of_the_hand_edit(home):
    make(home).apply(edits(home), confirm=live)
    (home / "config/app.conf").write_bytes(b"by hand\n")
    edit = Edit(home / "config/app.conf", b"by hand\n", None)
    make(home).apply([edit], confirm=live, reset=True)
    assert not (home / "config/app.conf").exists()
    kept = [p.read_bytes() for p in (home / "state/snapshots").rglob("*") if p.is_file()]
    assert b"by hand\n" in kept


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write everything")
def test_read_only_file(home):
    (home / "config/app.conf").chmod(0o444)
    before = tree(home / "config")
    with pytest.raises(Refused, match="read-only"):
        make(home).apply(edits(home), confirm=pytest.fail)
    assert tree(home / "config") == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write everything")
def test_read_only_folder(home):
    (home / "config").chmod(0o555)
    try:
        before = tree(home / "config")
        with pytest.raises(Refused, match="read-only"):
            make(home).apply(edits(home), confirm=pytest.fail)
        assert tree(home / "config") == before
    finally:
        (home / "config").chmod(0o755)


def linked(home):
    """app.conf is a link into a dotfiles folder, the way stow and chezmoi set it up."""
    (home / "dotfiles").mkdir()
    (home / "config/app.conf").rename(home / "dotfiles/app.conf")
    (home / "config/app.conf").symlink_to("../dotfiles/app.conf")


def test_linked_dotfiles_stay_linked(home):
    linked(home)
    make(home).apply(edits(home), confirm=live)
    assert (home / "config/app.conf").is_symlink()
    assert (home / "dotfiles/app.conf").read_bytes() == NEW


def test_linked_dotfiles_are_restored(home):
    linked(home)
    before = tree(home / "config"), tree(home / "dotfiles")
    make(home).apply(edits(home), confirm=lambda: Answer("failed"))
    assert (tree(home / "config"), tree(home / "dotfiles")) == before


def test_file_that_is_not_ours(home):
    (home / "other.conf").write_bytes(OLD)
    with pytest.raises(Refused, match="not a file Keynudge may change"):
        make(home).apply([Edit(home / "other.conf", OLD, NEW)], confirm=pytest.fail)
    with pytest.raises(Refused, match="not a file Keynudge may change"):
        make(home).apply([Edit(home / "config/../other.conf", OLD, NEW)], confirm=pytest.fail)
    assert (home / "other.conf").read_bytes() == OLD


def test_user_file_only_takes_the_agreed_change(home):
    (home / "user.conf").write_bytes(OLD)
    users = {home / "user.conf": lambda old, new: new == old + b"line\n"}
    with pytest.raises(Refused, match="not a file Keynudge may change"):
        make(home, users=users).apply([Edit(home / "user.conf", OLD, NEW)], confirm=pytest.fail)
    make(home, users=users).apply([Edit(home / "user.conf", OLD, OLD + b"line\n")], confirm=live)
    assert (home / "user.conf").read_bytes() == OLD + b"line\n"


def test_user_file_may_be_edited_by_hand_between_changes(home):
    (home / "user.conf").write_bytes(OLD)
    users = {home / "user.conf": lambda old, new: True}
    make(home, users=users).apply([Edit(home / "user.conf", OLD, NEW)], confirm=live)
    (home / "user.conf").write_bytes(b"mine\n")
    make(home, users=users).apply([Edit(home / "user.conf", b"mine\n", OLD)], confirm=live)
    assert (home / "user.conf").read_bytes() == OLD


# --- one at a time, and repairs


def test_one_writer_at_a_time(home):
    def confirm():
        with pytest.raises(Refused, match="another change"):
            make(home, lock_wait=0.1).apply(
                [Edit(home / "config/app.conf", NEW, OLD)], confirm=pytest.fail
            )
        return Answer("live")

    assert make(home).apply(edits(home), confirm=confirm).status == "live"


def test_recover_does_not_disturb_a_running_change(home):
    def confirm():
        assert make(home, lock_wait=0.1).recover() == []
        assert (home / "config/app.conf").read_bytes() == NEW
        return Answer("live")

    assert make(home).apply(edits(home), confirm=confirm).status == "live"


def interrupted(home, step):
    subprocess.run([sys.executable, "-c", CHILD, home, str(step)], capture_output=True)
    note = home / "state/pending.json"
    return note


def stop_after_first_replace(home):
    (home / "config/gone.conf").write_bytes(b"gone\n")
    for step in range(1, 50):
        interrupted(home, step)
        if (home / "config/new/deep/module.lua").exists():
            return
        make(home).recover()
    pytest.fail("never got that far")


def test_the_next_change_repairs_an_unfinished_one(home):
    stop_after_first_replace(home)
    make(home).apply([Edit(home / "config/app.conf", OLD, NEW)], confirm=live)
    assert (home / "config/app.conf").read_bytes() == NEW
    assert not (home / "config/new").exists()


def test_repair_leaves_what_the_user_changed_since(home):
    stop_after_first_replace(home)
    (home / "config/new/deep/module.lua").write_bytes(b"by hand\n")
    left = make(home).recover()
    assert (home / "config/new/deep/module.lua").read_bytes() == b"by hand\n"
    assert any("module.lua" in message for message in left)
    assert make(home).recover() == []


@pytest.mark.parametrize("junk", [b"", b"{", b"[]", b'{"files": 3}', b"\xff\xfe"])
def test_a_damaged_note_stops_changes_but_does_not_crash(home, junk):
    (home / "state").mkdir()
    (home / "state/pending.json").write_bytes(junk)
    before = tree(home / "config")
    assert make(home).recover()
    assert tree(home / "config") == before
    assert not (home / "state/pending.json").exists()
    assert list((home / "state").glob("damaged-*"))


def test_the_note_names_the_session(home):
    notes = []
    make(
        home,
        session="abc_123",
        on_step=lambda s: s == "noted" and notes.append((home / "state/pending.json").read_text()),
    ).apply(edits(home), confirm=live)
    assert "abc_123" in notes[0]


def test_state_is_private(home):
    make(home).apply(edits(home), confirm=live)
    assert stat.S_IMODE((home / "state").stat().st_mode) == 0o700


def test_nothing_to_do(home):
    answer = make(home).apply([Edit(home / "config/app.conf", OLD, OLD)], confirm=pytest.fail)
    assert answer.status == "live"
    assert not (home / "state/snapshots").exists()


def test_missing_edit_target_folder_is_removed_again(home):
    before = tree(home / "config")
    make(home).apply(edits(home), confirm=lambda: Answer("failed"))
    assert tree(home / "config") == before


# --- found in review


def unfinished(home):
    """A change that was killed after the first files were replaced."""
    (home / "config/gone.conf").write_bytes(b"gone\n")
    for step in range(1, 50):
        interrupted(home, step)
        if (home / "config/app.conf").read_bytes() == NEW:
            return
        make(home).recover()


def test_a_lost_copy_is_taken_from_the_snapshot(home):
    unfinished(home)
    (home / "config/.app.conf.keynudge-old").unlink()
    assert make(home).recover()
    assert (home / "config/app.conf").read_bytes() == OLD
    assert not (home / "state/pending.json").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write everything")
def test_recover_that_cannot_write_says_so(home):
    unfinished(home)
    (home / "config").chmod(0o555)
    try:
        assert "could not" in make(home).recover()[0]
    finally:
        (home / "config").chmod(0o755)
    make(home).recover()
    assert (home / "config/app.conf").read_bytes() == OLD


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write everything")
def test_a_failed_restore_is_not_called_unchanged(home):
    def confirm():
        (home / "config").chmod(0o555)
        return Answer("failed", "no")

    try:
        with pytest.raises(writer_module.Unfinished, match="snapshots"):
            make(home).apply([Edit(home / "config/app.conf", OLD, NEW)], confirm=confirm)
    finally:
        (home / "config").chmod(0o755)
    make(home).recover()
    assert (home / "config/app.conf").read_bytes() == OLD


@pytest.mark.parametrize("confirm", [lambda: Answer("failed", "why"), lambda: time.sleep(30)])
def test_a_change_that_must_stay_is_kept_without_confirmation(home, confirm):
    answer = make(home, patience=0.2).apply(edits(home), confirm=confirm, keep=True)
    assert answer.status == "tested" and answer.message
    assert (home / "config/app.conf").read_bytes() == NEW


def test_private_files_stay_private_while_they_are_written(home, monkeypatch):
    (home / "config/app.conf").chmod(0o600)
    real, modes = os.write, []

    def write(fd, data):
        modes.append(stat.S_IMODE(os.fstat(fd).st_mode))
        return real(fd, data)

    monkeypatch.setattr(writer_module.os, "write", write)
    make(home).apply([Edit(home / "config/app.conf", OLD, NEW)], confirm=live)
    assert set(modes) == {0o600}


def test_strange_names_between_the_snapshots(home):
    (home / "state/snapshots/notes").mkdir(parents=True)
    assert make(home).apply(edits(home), confirm=live).status == "live"
    assert (home / "state/snapshots/notes").exists()


def test_ctrl_c_also_reloads_the_app(home):
    seen = []

    def interrupt(step):
        if step == "answered":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        make(home, on_step=interrupt).apply(
            edits(home), confirm=live, restored=lambda: seen.append(1)
        )
    assert seen


def test_a_created_file_is_remembered_after_a_failed_removal(home):
    path = home / "config/fresh.conf"
    make(home).apply([Edit(path, None, NEW)], confirm=live)
    make(home).apply([Edit(path, NEW, None)], confirm=lambda: Answer("failed"))
    assert make(home).created(path)
