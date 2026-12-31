"""Hyprland, asked through `hyprctl`."""

from __future__ import annotations

import json
import re

from keynudge.adapters.base import Adapter, ReadError, Run
from keynudge.core.keys import US, BadKeys, Combo, Keymap, Keys, parse
from keynudge.core.model import Reading

NO_DESCRIPTION = "No description"
_MODIFIER_BITS = {64: "SUPER", 4: "CTRL", 8: "ALT", 1: "SHIFT"}


def active_keymap(run: Run) -> tuple[Keymap, str | None]:
    """The layout in use and its name, or the US layout and None if it cannot be read."""
    try:
        keyboards = json.loads(run("hyprctl", "devices", "-j"))["keyboards"]
        main = next((k for k in keyboards if k.get("main")), keyboards[0])
        index = main["active_layout_index"]
        layout = main["layout"].split(",")[index].strip()
        variants = main["variant"].split(",")
        variant = variants[index].strip() if index < len(variants) else ""
        command = ["xkbcli", "compile-keymap", "--layout", layout]
        if variant:
            command += ["--variant", variant]
        keymap = Keymap.from_xkb(run(*command))
    except (ReadError, BadKeys, ValueError, LookupError, TypeError, AttributeError):
        return US, None
    return keymap, f"{layout} ({variant})" if variant else layout


class Hyprland(Adapter):
    name = "hyprland"
    label = "Hyprland"
    path = ("desktop",)
    program = "hyprctl"

    def read(self) -> Reading:
        try:
            binds = json.loads(self.run("hyprctl", "binds", "-j"))
        except ValueError:
            raise ReadError("hyprctl did not return a list of hotkeys") from None
        if not isinstance(binds, list):
            raise ReadError("hyprctl did not return a list of hotkeys")
        reading = Reading()
        for bind in binds:
            try:
                keys = self._keys(bind)
                action = bind["description"] or self._unnamed(bind["dispatcher"], bind["arg"])
                mode, release = bind["submap"], bind["release"]
                passes_on = bind["non_consuming"]
            except (KeyError, TypeError, AttributeError, BadKeys):
                reading.problems.append(f"hotkey not understood: {json.dumps(bind)[:120]}")
                continue
            self.add(reading, keys, action, mode, on_release=release, passes_on=passes_on)
        return reading

    def _keys(self, bind: dict) -> Keys:
        if bind["catch_all"]:
            key = Combo("ANY KEY")
        else:
            [key] = parse(bind["key"] or f"code:{bind['keycode']}", self.keymap).steps
        held = {name for bit, name in _MODIFIER_BITS.items() if bind["modmask"] & bit}
        return Keys((Combo(key.key, key.mods | held),))

    @staticmethod
    def _unnamed(dispatcher: str, argument: str) -> str:
        """The older config format says what runs. The Lua format only gives the kind."""
        if not dispatcher.startswith(("HL.", "function", "__lua")):
            return f"{dispatcher} {argument}".strip()
        known = re.fullmatch(r"HL\.Dispatcher\((\w+)\)", dispatcher)
        return f"{NO_DESCRIPTION} ({known[1]})" if known else NO_DESCRIPTION
