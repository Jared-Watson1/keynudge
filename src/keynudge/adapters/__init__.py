"""One adapter per app, in the order a key press reaches them."""

from keynudge.adapters.ghostty import Ghostty
from keynudge.adapters.hyprland import Hyprland
from keynudge.adapters.tmux import Tmux

ALL = (Hyprland, Ghostty, Tmux)
