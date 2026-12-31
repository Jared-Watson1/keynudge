"""`config.toml`: every line is optional, and a bad line costs only that line."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Collection
from dataclasses import dataclass, replace
from pathlib import Path

BACKGROUNDS = ("follow", "opaque", "transparent", "glassy")
MOST_CORNERS = 40

TEMPLATE = """\
# Keynudge. Every line is optional, and changes apply when you save.

[look]
background = "follow"   # follow, opaque, transparent, glassy
corners = 16
font = "Inter"

[apps]
ignore = []             # for example ["tmux"]
"""


@dataclass(frozen=True)
class Config:
    background: str = "follow"
    corners: int = 16
    font: str = "Inter"
    ignore: tuple[str, ...] = ()


def load(path: Path, apps: Collection[str] = ()) -> tuple[Config, list[str]]:
    """The settings, and a message for everything that was not used."""
    try:
        text = path.read_bytes().decode()
    except FileNotFoundError:
        return Config(), []
    except (OSError, UnicodeDecodeError) as error:
        return Config(), [f"{path.name} cannot be read: {error}"]
    messages: list[str] = []
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        data = _line_by_line(text, messages)
    config = Config()
    for section, settings in data.items():
        if section not in ("look", "apps") or not isinstance(settings, dict):
            messages.append(f"{_place(text, section)}: [{section}] is not a section")
            continue
        for name, value in settings.items():
            problem = _problem(section, name, value, apps)
            if problem:
                messages.append(f"{_place(text, name)}: {problem}")
            else:
                value = tuple(value) if name == "ignore" else value
                config = replace(config, **{name: value})
    return config, messages


def _problem(section: str, name: str, value: object, apps: Collection[str]) -> str | None:
    match section, name:
        case "look", "background":
            fine = value in BACKGROUNDS
            wanted = "one of " + ", ".join(BACKGROUNDS)
        case "look", "corners":
            fine = type(value) is int and 0 <= value <= MOST_CORNERS
            wanted = f"a whole number from 0 to {MOST_CORNERS}"
        case "look", "font":
            fine = isinstance(value, str) and bool(value.strip())
            wanted = "the name of a font"
        case "apps", "ignore":
            fine = isinstance(value, list) and all(app in apps for app in value)
            wanted = "a list with any of " + ", ".join(apps)
        case _:
            return f"{name} is not a setting"
    return None if fine else f"{name} has to be {wanted}"


def _line_by_line(text: str, messages: list[str]) -> dict:
    """Read what can be read when the file as a whole does not parse."""
    data: dict = {}
    section = None
    for number, line in enumerate(text.splitlines(), 1):
        try:
            found = tomllib.loads(line)
        except tomllib.TOMLDecodeError:
            messages.append(f"config.toml, line {number} cannot be read: {line.strip()[:60]}")
            continue
        if line.lstrip().startswith("["):
            [section] = found
            if not isinstance(data.setdefault(section, {}), dict):
                messages.append(f"config.toml, line {number}: {section} is there twice")
                data[section] = {}
            continue
        settings = data if section is None else data[section]
        for name in found.keys() & settings.keys():
            messages.append(f"config.toml, line {number}: {name} is there twice")
        settings.update(found)
    return data


def _place(text: str, name: str) -> str:
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(rf"\s*\[?\s*[\"']?{re.escape(name)}\b", line):
            return f"config.toml, line {number}"
    return "config.toml"


def with_background(text: str, background: str) -> str | None:
    """The same file with another background, or None if that cannot be done safely."""
    changed = _set_background(text, f'background = "{background}"')
    try:
        wanted, found = tomllib.loads(text), tomllib.loads(changed)
    except tomllib.TOMLDecodeError:
        if _is_valid(text):
            return None
        wanted, found = _line_by_line(text, []), _line_by_line(changed, [])
    if not isinstance(wanted.setdefault("look", {}), dict):
        return None
    wanted["look"]["background"] = background
    return changed if found == wanted else None


def _is_valid(text: str) -> bool:
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    return True


def _set_background(text: str, setting: str) -> str:
    ending = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    header = next((i for i, line in enumerate(lines) if re.match(r"\s*\[\s*look\s*\]", line)), None)
    if header is None:
        gap = "" if not text else ending if text.endswith("\n") else ending * 2
        return f"{text}{gap}[look]{ending}{setting}{ending}"
    for index in range(header + 1, len(lines)):
        if re.match(r"\s*\[", lines[index]):
            break
        if re.match(r"\s*background\s*=", lines[index]):
            value = r"\s*background\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^#\s]*)"
            lines[index] = re.sub(value, setting, lines[index], count=1)
            return "".join(lines)
    if not lines[header].endswith("\n"):
        lines[header] += ending
    lines.insert(header + 1, setting + ending)
    return "".join(lines)
