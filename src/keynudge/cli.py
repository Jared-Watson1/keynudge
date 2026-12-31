"""The `keynudge` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field

from keynudge.adapters import ALL
from keynudge.adapters.base import Adapter, ReadError, run_command
from keynudge.adapters.hyprland import active_keymap
from keynudge.core.clash import Overlap, overlaps
from keynudge.core.model import Hotkey, Reading
from keynudge.core.search import search

JSON_VERSION = 1
OK, ERROR = 0, 1
_NO_LAYOUT = "The keyboard layout could not be read, so some keys may be shown as on a US keyboard."


@dataclass
class AppReport:
    adapter: Adapter
    status: str  # read, unreadable or missing
    reading: Reading = field(default_factory=Reading)
    error: str = ""


def read_apps(adapters: Sequence[Adapter]) -> list[AppReport]:
    reports = []
    for adapter in adapters:
        if not adapter.detect():
            reports.append(AppReport(adapter, "missing"))
            continue
        try:
            reports.append(AppReport(adapter, "read", adapter.read()))
        except ReadError as error:
            reports.append(AppReport(adapter, "unreadable", error=str(error)))
        except Exception as error:  # a bug in one adapter must not hide the other apps
            message = f"unexpected {type(error).__name__}: {error}"
            reports.append(AppReport(adapter, "unreadable", error=message))
    return reports


def main(
    argv: Sequence[str] | None = None,
    adapters: Sequence[Adapter] | None = None,
    layout: str | None = None,
) -> int:
    arguments = _parser().parse_args(argv)
    if adapters is None:
        keymap, layout = active_keymap(run_command)
        adapters = [adapter(keymap=keymap) for adapter in ALL]
    app = getattr(arguments, "app", None)
    reports = read_apps([a for a in adapters if app in (None, a.name)])
    try:
        hyprland_read = any(r.adapter.name == "hyprland" and r.status == "read" for r in reports)
        if layout is None and hyprland_read and not arguments.json and arguments.run != _doctor:
            print(_NO_LAYOUT, file=sys.stderr)
        arguments.layout = layout
        code = arguments.run(arguments, reports)
        sys.stdout.flush()
    except BrokenPipeError:  # the reader, such as `head`, has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return OK
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keynudge", description="Find, change and learn keyboard shortcuts."
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, run, text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("--json", action="store_true", help="print JSON")
        sub.set_defaults(run=run)
        return sub

    find = command("find", _find, "Search hotkeys by action, keys or app.")
    find.add_argument("words", nargs="*", help="for example: close window, or super+w")
    find.add_argument("--app", choices=[a.name for a in ALL], help="look in one app only")
    command("check", _check, "List hotkeys that share the same keys.")
    command("doctor", _doctor, "Show which apps were found and what could not be read.")
    return parser


def _find(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    keymap = reports[0].adapter.keymap if reports else None
    everything = _hotkeys(reports)
    words = " ".join(arguments.words)
    found = search(everything, words, keymap) if keymap else []
    if arguments.json:
        _print_json({"hotkeys": [_hotkey_json(h) for h in found]}, reports)
    else:
        _warn(reports)
        rows = [(h.keys.pretty(), _shorten(h.action), _where(h, reports)) for h in found]
        if rows:
            _print_table(rows)
        elif _any_read(reports):
            print("No hotkey found.")
    return OK if _any_read(reports) else ERROR


def _check(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    found = overlaps(_hotkeys(reports))
    if arguments.json:
        _print_json({"overlaps": [_overlap_json(o) for o in found]}, reports)
    else:
        _warn(reports)
        if found:
            _print_table([(o.keys.pretty(), _explain(o, reports)) for o in found])
        elif _any_read(reports):
            print("No known clash between the hotkeys Keynudge can read.")
    return OK if _any_read(reports) else ERROR


def _doctor(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    if arguments.json:
        apps = [
            {
                "app": r.adapter.name,
                "status": r.status,
                "hotkeys": len(r.reading.hotkeys),
                "problems": r.reading.problems,
                "error": r.error or None,
            }
            for r in reports
        ]
        _print_json({"layout": arguments.layout, "apps": apps})
        return OK
    for report in reports:
        result = {
            "read": f"{len(report.reading.hotkeys)} hotkeys",
            "unreadable": f"could not be read: {report.error}",
            "missing": "not installed",
        }[report.status]
        print(f"{report.adapter.label:<10}{result}")
        for problem in report.reading.problems:
            print(f"{'':<10}{problem}")
    print(f"{'Layout':<10}{arguments.layout}" if arguments.layout else f"\n{_NO_LAYOUT}")
    print("\nKeynudge can only check hotkeys it can read. Other apps may use the same keys.")
    return OK


def _hotkeys(reports: list[AppReport]) -> list[Hotkey]:
    return [hotkey for report in reports for hotkey in report.reading.hotkeys]


def _any_read(reports: list[AppReport]) -> bool:
    return any(report.status == "read" for report in reports)


def _label(app: str, reports: list[AppReport]) -> str:
    return next(r.adapter.label for r in reports if r.adapter.name == app)


def _where(hotkey: Hotkey, reports: list[AppReport]) -> str:
    label = _label(hotkey.app, reports)
    return f"{label} ({hotkey.mode})" if hotkey.mode else label


def _explain(overlap: Overlap, reports: list[AppReport]) -> str:
    def actions(hotkeys: list[Hotkey]) -> str:
        return " and ".join(f'"{_shorten(h.action, 40)}"' for h in hotkeys)

    first = _where(overlap.first[0], reports)
    if overlap.kind == "together":
        return f"{first} runs {actions(overlap.first)}"
    others = " and ".join(
        f'{_label(h.app, reports)} "{_shorten(h.action, 40)}"' for h in overlap.others
    )
    return f"{first} {actions(overlap.first)} may hide {others}"


def _warn(reports: list[AppReport]) -> None:
    for report in reports:
        if report.status == "unreadable":
            print(f"{report.adapter.label} could not be read: {report.error}", file=sys.stderr)
        elif report.reading.problems:
            count = len(report.reading.problems)
            print(
                f"{report.adapter.label}: {count} not understood, see `keynudge doctor`",
                file=sys.stderr,
            )
    if not _any_read(reports) and all(r.status == "missing" for r in reports):
        print("None of the supported apps is installed.", file=sys.stderr)


def _shorten(text: str, width: int = 60) -> str:
    return text if len(text) <= width else text[: width - 1].rstrip() + "…"


def _print_table(rows: list[tuple[str, ...]]) -> None:
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    for row in rows:
        print("  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip())


def _hotkey_json(hotkey: Hotkey) -> dict:
    source = hotkey.source
    return {
        "id": hotkey.id,
        "action": hotkey.action,
        "app": hotkey.app,
        "keys": str(hotkey.keys),
        "label": hotkey.keys.pretty(),
        "mode": hotkey.mode,
        "on_release": hotkey.on_release,
        "passes_on": hotkey.passes_on,
        "leader": hotkey.leader,
        "source": {"file": source.file, "line": source.line} if source else None,
        "editable": hotkey.editable,
    }


def _overlap_json(overlap: Overlap) -> dict:
    return {
        "kind": overlap.kind,
        "keys": str(overlap.keys),
        "label": overlap.keys.pretty(),
        "mode": overlap.mode,
        "first": [_hotkey_json(h) for h in overlap.first],
        "others": [_hotkey_json(h) for h in overlap.others],
    }


def _print_json(content: dict, reports: list[AppReport] | None = None) -> None:
    data = {"version": JSON_VERSION, **content}
    if reports is not None:
        data["unreadable"] = [
            {"app": r.adapter.name, "error": r.error} for r in reports if r.status == "unreadable"
        ]
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
