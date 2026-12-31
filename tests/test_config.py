import tomllib

import pytest

from keynudge.core import config

APPS = ("hyprland", "ghostty", "tmux")


def load(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text)
    return config.load(path, APPS)


def test_no_file_means_defaults(tmp_path):
    settings, messages = config.load(tmp_path / "none.toml")
    assert settings == config.Config()
    assert (settings.background, settings.corners, settings.font) == ("follow", 16, "Inter")
    assert settings.ignore == ()
    assert messages == []


def test_every_setting(tmp_path):
    settings, messages = load(
        tmp_path,
        '[look]\nbackground = "glassy"\ncorners = 0\nfont = "Mono"\n[apps]\nignore = ["tmux"]\n',
    )
    assert settings == config.Config("glassy", 0, "Mono", ("tmux",))
    assert messages == []


def test_the_shipped_file_is_valid_and_means_the_defaults(tmp_path):
    settings, messages = load(tmp_path, config.TEMPLATE)
    assert settings == config.Config()
    assert messages == []


@pytest.mark.parametrize(
    "line",
    [
        'background = "shiny"',
        "background = 3",
        "background = glassy",
        "background",
        "corners = -1",
        "corners = 1000",
        "corners = true",
        'corners = "big"',
        'font = ""',
        "font = [1]",
        "unknown = 1",
    ],
)
def test_a_bad_line_costs_only_that_line(tmp_path, line):
    settings, messages = load(tmp_path, f'[look]\n{line}\n[apps]\nignore = ["tmux"]\n')
    assert settings == config.Config(ignore=("tmux",))
    assert len(messages) == 1
    assert "line 2" in messages[0]


def test_lines_around_a_typo_still_count(tmp_path):
    settings, _ = load(tmp_path, '[look]\ncorners = 8\nbackground = "op\nfont = "Mono"\n')
    assert (settings.corners, settings.font, settings.background) == (8, "Mono", "follow")


def test_a_list_over_several_lines(tmp_path):
    settings, messages = load(tmp_path, '[apps]\nignore = [\n  "tmux",\n  "ghostty",\n]\n')
    assert settings.ignore == ("tmux", "ghostty")
    assert messages == []


@pytest.mark.parametrize("ignore", ['["nope"]', '"tmux"', "[1]"])
def test_ignoring_something_unknown_is_said(tmp_path, ignore):
    settings, messages = load(tmp_path, f"[apps]\nignore = {ignore}\n")
    assert settings.ignore == ()
    assert len(messages) == 1


def test_a_twice_given_setting(tmp_path):
    settings, messages = load(tmp_path, "[look]\ncorners = 4\ncorners = 8\n")
    assert settings.corners in (4, 8)
    assert messages


@pytest.mark.parametrize("junk", [b"\xff\xfe\x00", b"[[[", b"\0" * 50, b"look = 3\n", b"[look\n"])
def test_junk_never_crashes(tmp_path, junk):
    path = tmp_path / "config.toml"
    path.write_bytes(junk)
    settings, messages = config.load(path)
    assert settings == config.Config()
    assert messages


def test_a_folder_in_its_place(tmp_path):
    settings, messages = config.load(tmp_path)
    assert settings == config.Config()
    assert messages


# --- changing one setting


def test_set_in_the_template():
    text = config.with_background(config.TEMPLATE, "glassy")
    changed = [
        (a, b)
        for a, b in zip(config.TEMPLATE.splitlines(), text.splitlines(), strict=True)
        if a != b
    ]
    assert len(changed) == 1
    assert changed[0][1].startswith('background = "glassy"')
    assert "#" in changed[0][1], "the comment stays"


@pytest.mark.parametrize(
    "before",
    [
        "",
        "[look]\n",
        "[look]\ncorners = 2",
        "[apps]\nignore = []\n",
        "[look]\nbackground = 3 # x\n",
    ],
)
def test_set_in_any_file(tmp_path, before):
    text = config.with_background(before, "opaque")
    settings, _ = load(tmp_path, text)
    assert settings.background == "opaque"
    for line in before.splitlines():
        assert line in text or line.startswith("background")


# --- found in review


def test_a_section_after_a_setting_with_its_name(tmp_path):
    settings, messages = load(tmp_path, 'look = "dark"\n[look]\ncorners = 3\n')
    assert settings.corners == 3
    assert messages


@pytest.mark.parametrize(
    "before",
    [
        "[ look ]\ncorners = 3\n",
        '["look"]\ncorners = 3\n',
        "look.corners = 3\n",
        "look = {corners = 3}\n",
        '[look]\n"background" = "opaque"\n',
        'look = "dark"\n',
        'text = """\n[look]\n"""\n',
    ],
)
def test_set_changes_nothing_else_or_gives_up(before):
    text = config.with_background(before, "glassy")
    if text is not None:
        wanted = tomllib.loads(before)
        wanted.setdefault("look", {})["background"] = "glassy"
        assert tomllib.loads(text) == wanted


def test_set_keeps_comments_and_line_endings():
    before = '[look]\r\nbackground = "opaque"  # don\'t touch\r\ncorners = 3\r\n'
    assert config.with_background(before, "glassy") == before.replace("opaque", "glassy")
