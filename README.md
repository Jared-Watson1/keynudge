# Keynudge

**Early development.** So far it can only look things up: in the terminal, and on Omarchy in a palette.

Keynudge is a small Linux app that helps you find, change and learn keyboard shortcuts.

- **Find:** one search over the hotkeys of your desktop, terminal, tmux and apps.
- **Change:** press the new keys and save. A known clash cannot be saved, and a failed change is rolled back.
- **Learn:** do something with the mouse, and a small nudge shows the keys for it.

The first version targets [Omarchy](https://omarchy.org) and Hyprland, with a command line that works elsewhere.

Keynudge makes no network requests and never stores what you type.

## Try it

This needs [uv](https://docs.astral.sh/uv/). These commands only read, and change nothing.

```
git clone https://github.com/Jared-Watson1/keynudge && cd keynudge
uv run keynudge find close window     # search by action
uv run keynudge find super+w          # or by keys
uv run keynudge check                 # hotkeys that get in each other's way
uv run keynudge doctor                # what was found, what could not be read
```

It reads Hyprland, Ghostty and tmux. Add `--json` for output that scripts can use. If tmux is not running, asking for its hotkeys starts it for a moment with your config.

### The palette on Omarchy

```
uv tool install .            # so that the desktop can start it
keynudge setup --dry-run     # shows every change, and makes none
keynudge setup               # shows them again, asks, then puts the palette on Super + K
keynudge remove              # takes everything out again, exactly
```

Setup adds one line to `~/.config/hypr/hyprland.lua` and one entry to `~/.config/omarchy/shell.json`. If anything goes wrong, your files are put back. `keynudge remove` also works in a text console.

In the palette, type to search, Tab filters by app, Ctrl + Enter runs a desktop hotkey, Ctrl + K shows more. Settings are in `~/.config/keynudge/config.toml`.

To work on it: `uv run pytest`, `uv run ruff check` and `uv run ruff format`.

The full design is in [docs/design.md](docs/design.md).

## License

[MIT](LICENSE)
