"""Rules every adapter must follow. A new adapter is added in conftest.COMMANDS."""

import pytest
from conftest import COMMANDS, FakeRun, answers_for

from keynudge.adapters import ALL
from keynudge.adapters.base import ReadError
from keynudge.core.keys import Keys

every_adapter = pytest.mark.parametrize("adapter", COMMANDS, ids=lambda a: a.name)


def test_every_shipped_adapter_is_tested_here():
    assert set(ALL) == set(COMMANDS)


@every_adapter
def test_reads_its_sample_completely(make, adapter):
    reading = make(adapter).read()
    assert reading.hotkeys
    assert reading.problems == []


@every_adapter
def test_hotkeys_are_filled_in(make, adapter):
    for hotkey in make(adapter).read().hotkeys:
        assert hotkey.app == adapter.name
        assert hotkey.path == adapter.path
        assert isinstance(hotkey.keys, Keys)
        assert hotkey.action.strip()
        assert hotkey.editable is False


@every_adapter
def test_ids_are_unique_and_stable(make, adapter):
    first = [h.id for h in make(adapter).read().hotkeys]
    assert len(first) == len(set(first))
    assert first == [h.id for h in make(adapter).read().hotkeys]


@every_adapter
def test_failing_command_is_a_read_error(adapter):
    with pytest.raises(ReadError):
        adapter(run=FakeRun({})).read()


@every_adapter
@pytest.mark.parametrize("junk", ["", "\0\0\n==\n{{{", "<html>\n</html>\n", "[1, null, {}]"])
def test_broken_output_never_crashes(adapter, junk):
    answers = dict.fromkeys(answers_for(adapter), junk)
    try:
        reading = adapter(run=FakeRun(answers)).read()
    except ReadError:
        return
    assert reading.hotkeys == []


@every_adapter
def test_one_bad_line_does_not_hide_the_rest(make, adapter):
    whole = make(adapter).read()
    command, text = next(iter(answers_for(adapter).items()))
    if text.startswith("["):
        damaged = text.replace("[", '[{"key": 5},', 1)
    else:
        damaged = "%% broken %%\n" + text
    reading = make(adapter, {command: damaged}).read()
    assert reading.hotkeys == whole.hotkeys
    assert len(reading.problems) == 1
