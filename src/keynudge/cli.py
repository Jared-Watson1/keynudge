"""The `keynudge` command. Without arguments it opens the palette."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from keynudge import palette
from keynudge.adapters import ALL
from keynudge.adapters.base import Adapter, ReadError, Run, run_command, start_command
from keynudge.adapters.hyprland import active_keymap
from keynudge.core import config
from keynudge.core.clash import Overlap, overlaps
from keynudge.core.model import Hotkey, Reading
from keynudge.core.search import search
from keynudge.core.writer import Answer, Edit, Refused, Unfinished
from keynudge.setup import ENTRY, LINE, PLUGIN, Setup

JSON_VERSION = 1
OK, ERROR, WRONG_USE, RESTORED = 0, 1, 2, 4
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
    run: Run = run_command,
) -> int:
    parser = _parser()
    arguments = parser.parse_args(argv)
    asks = arguments.run in (_setup, _remove) and not (arguments.yes or arguments.dry_run)
    if asks and arguments.json:
        parser.error("--json needs --yes or --dry-run")
    arguments.ask = run
    arguments.setup = Setup(
        Path.home(),
        run,
        session=os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""),
        command=_own_command(),
    )
    if arguments.reads and adapters is None:
        keymap, layout = active_keymap(run)
        adapters = [adapter(keymap=keymap) for adapter in ALL]
    app = getattr(arguments, "app", None)
    reports = read_apps([a for a in adapters or [] if arguments.reads and app in (None, a.name)])
    try:
        hyprland_read = any(r.adapter.name == "hyprland" and r.status == "read" for r in reports)
        shows_keys = arguments.run in (_find, _check) and not arguments.json
        if layout is None and hyprland_read and shows_keys:
            print(_NO_LAYOUT, file=sys.stderr)
        arguments.layout = layout
        code = arguments.run(arguments, reports)
        sys.stdout.flush()
    except BrokenPipeError:  # the reader, such as `head`, has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return OK
    except (Refused, Unfinished) as error:
        status = "refused" if isinstance(error, Refused) else "unfinished"
        if arguments.json:
            _print_json({"status": status, "message": str(error)})
        else:
            start = "Nothing was changed. " if status == "refused" else ""
            print(f"{start}{error}", file=sys.stderr)
        return ERROR
    except KeyboardInterrupt:
        print("Stopped. A change that was running has been undone.", file=sys.stderr)
        return ERROR
    return code


def _own_command() -> list[str]:
    """How the screen can start this program, which may not be on its PATH."""
    found = shutil.which("keynudge")
    return [os.path.abspath(found)] if found else [sys.executable, "-m", "keynudge.cli"]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keynudge",
        description="Find, change and learn keyboard shortcuts. Without a command it opens "
        "the palette.",
    )
    parser.set_defaults(run=_open, reads=False, json=False)
    commands = parser.add_subparsers(metavar="command")

    def command(name: str, run, text: str, *, reads: bool = False) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("--json", action="store_true", help="print JSON")
        sub.set_defaults(run=run, reads=reads)
        return sub

    find = command("find", _find, "Search hotkeys by action, keys or app.", reads=True)
    find.add_argument("words", nargs="*", help="for example: close window, or super+w")
    find.add_argument("--app", choices=[a.name for a in ALL], help="look in one app only")
    command("check", _check, "List hotkeys that share the same keys.", reads=True)
    command("doctor", _doctor, "Show which apps were found and what could not be read.", reads=True)
    run = command("run", _run, "Do what a hotkey does, by its id.", reads=True)
    run.add_argument("id", help="as shown by `keynudge find --json`")
    background = command("background", _background, "Choose the background of the palette.")
    background.add_argument("name", choices=config.BACKGROUNDS)
    background.add_argument("--dry-run", action="store_true", help="change nothing")
    command("config", _config, "Open the settings file.")
    for name, action, text in (
        ("setup", _setup, "Put the palette on Super + K."),
        ("remove", _remove, "Take Keynudge out of the desktop again."),
    ):
        sub = command(name, action, text)
        how = sub.add_mutually_exclusive_group()
        how.add_argument("--dry-run", action="store_true", help="only show what would change")
        how.add_argument("--yes", action="store_true", help="do not ask")
    command("repair", _repair, "Undo a change that was cut off. The palette does this by itself.")
    command("palette", _palette, "Everything the palette shows, as JSON.", reads=True)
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
    settings, _ = _settings(arguments)
    found = overlaps([h for h in _hotkeys(reports) if h.app not in settings.ignore])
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
        palette_state = arguments.setup.health()
        _print_json({"layout": arguments.layout, "apps": apps, "palette": palette_state})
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
    print(f"{'Palette':<10}{arguments.setup.health()}")
    for message in _settings(arguments)[1]:
        print(f"{'Settings':<10}{message}")
    print("\nKeynudge can only check hotkeys it can read. Other apps may use the same keys.")
    return OK


def _settings(arguments: argparse.Namespace) -> tuple[config.Config, list[str]]:
    return config.load(arguments.setup.settings, [adapter.name for adapter in ALL])


def _open(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    try:
        arguments.ask("omarchy-shell", "shell", "toggle", PLUGIN, "{}")
    except ReadError as error:
        print(f"The palette could not be opened: {error}", file=sys.stderr)
        print(
            "To set it up, use `keynudge setup`. For commands, see `keynudge -h`.", file=sys.stderr
        )
        return ERROR
    return OK


def _records(arguments: argparse.Namespace) -> str:
    try:
        return arguments.ask("omarchy-menu-keybindings", "--records")
    except ReadError:
        return ""


def _palette(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    messages = []
    if arguments.setup.writer().is_unfinished():
        # On its own, as putting shell.json back makes Omarchy stop the screen and this too.
        with suppress(ReadError):
            start_command(*_own_command(), "repair")
        messages.append("A change that was cut off is being undone.")
    settings, problems = _settings(arguments)
    keymap = reports[0].adapter.keymap
    data = palette.build(reports, keymap, config=settings, records=_records(arguments))
    data["messages"] = [*messages, *problems, *data["messages"]]
    data["look"] = {
        "background": palette.background(settings.background, arguments.ask),
        "choice": settings.background,
        "blur": palette.has_blur(arguments.ask),
        "corners": settings.corners,
        "font": settings.font,
    }
    files = [path for report in reports for path in report.adapter.config_files()]
    data["watch"] = [str(path) for path in (arguments.setup.settings, *files)]
    _print_json(data)
    return OK


def _repair(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    messages = arguments.setup.repair() or ["Nothing to repair."]
    return _report(arguments, Answer("possible", "\n".join(messages)))


def _run(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    keymap = reports[0].adapter.keymap
    known = palette.runnable(_hotkeys(reports), _records(arguments), keymap)
    if arguments.id not in known:
        print("Keynudge cannot run this hotkey. Press its keys instead.", file=sys.stderr)
        return ERROR
    try:
        arguments.ask("omarchy-menu-keybindings", "--dispatch", *known[arguments.id])
    except ReadError as error:
        print(f"It could not be run: {error}", file=sys.stderr)
        return ERROR
    return OK


def _background(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    if arguments.dry_run:
        shown = f"The background would be {arguments.name}. Nothing was changed."
        return _report(arguments, Answer("possible", shown))
    return _report(arguments, arguments.setup.set_background(arguments.name))


def _config(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    path = arguments.setup.settings
    if not path.exists():
        arguments.setup.set_config(config.TEMPLATE)
    print(path)
    with suppress(ReadError):  # the path is printed, which is enough to go on
        start_command("omarchy-launch-editor", str(path))
    return OK


def _setup(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    arguments.setup.repair()
    edits = arguments.setup.installation()
    if not edits:
        return _report(arguments, Answer("live", "Keynudge is already set up."))
    shown = f"""\
Setup adds one line to {arguments.setup.hypr}, before Omarchy's defaults:

    {LINE}

It adds one entry to "plugins" in {arguments.setup.shell}:

    {ENTRY}

All files:
{_file_list(edits)}

Super + K then opens Keynudge. To undo all of this, use `keynudge remove`. It also works
in a text console (Ctrl + Alt + F3), should the desktop not start.
"""
    return _change(arguments, edits, shown, arguments.setup.dry_run, arguments.setup.install)


def _remove(arguments: argparse.Namespace, reports: list[AppReport]) -> int:
    arguments.setup.repair()
    edits = arguments.setup.removal()
    if not edits:
        return _report(arguments, Answer("live", "Keynudge is not set up, so nothing to remove."))
    shown = f"This takes out everything setup added:\n{_file_list(edits)}\n"
    code = _change(arguments, edits, shown, None, arguments.setup.uninstall)
    quiet = arguments.json or arguments.dry_run
    if code == OK and not quiet and arguments.setup.settings.exists():
        print(f"Your settings are kept in {arguments.setup.settings}")
    return code


def _stop(*_) -> None:
    raise KeyboardInterrupt


def _change(arguments, edits: list[Edit], shown: str, test, apply) -> int:
    """Show, ask unless told not to, and do it."""
    # Closing the terminal halfway puts the files back, as Ctrl + C does.
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, _stop)
    if not arguments.json:
        print(shown)
    if arguments.dry_run:
        answer = test() if test else Answer("live")
        if answer.status == "failed":
            return _report(arguments, Answer("rejected", answer.message), edits)
        message = "\n".join(filter(None, ["Nothing was changed.", answer.message]))
        return _report(arguments, Answer("possible", message), edits)
    if not arguments.yes:
        if not sys.stdin.isatty():
            print("Nothing was changed. Use --yes to go on without a question.", file=sys.stderr)
            return ERROR
        if input("Go on? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was changed.")
            return ERROR
    return _report(arguments, apply(), edits)


def _kind(edit: Edit) -> str:
    return "create" if edit.old is None else "remove" if edit.new is None else "edit"


def _file_list(edits: list[Edit]) -> str:
    return "\n".join(f"  {_kind(edit):<8}{edit.path}" for edit in edits)


def _report(arguments, answer: Answer, edits: Sequence[Edit] = ()) -> int:
    if arguments.json:
        files = [{"path": str(edit.path), "change": _kind(edit)} for edit in edits]
        _print_json({"status": answer.status, "message": answer.message, "files": files})
    else:
        words = {
            "live": "Done.",
            "tested": "Done and tested, but not confirmed.",
            "failed": "It did not work, so everything is as it was before.",
            "rejected": "Nothing was changed, as the test failed.",
        }
        print("\n".join(filter(None, [words.get(answer.status), answer.message])))
    return RESTORED if answer.status in ("failed", "rejected") else OK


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
