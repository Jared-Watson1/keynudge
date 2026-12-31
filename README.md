# Keynudge

**Early development, not ready to use.** So far it can only look things up, from the terminal.

Keynudge is a small Linux app that helps you find, change and learn keyboard shortcuts.

- **Find:** one search over the hotkeys of your desktop, terminal, tmux and apps.
- **Change:** press the new keys and save. A known clash cannot be saved, and a failed change is rolled back.
- **Learn:** do something with the mouse, and a small nudge shows the keys for it.

The first version targets [Omarchy](https://omarchy.org) and Hyprland, with a command line that works elsewhere.

Keynudge makes no network requests and never stores what you type.

## Try it

This needs [uv](https://docs.astral.sh/uv/). It only reads, and changes nothing.

```
git clone https://github.com/Jared-Watson1/keynudge && cd keynudge
uv run keynudge find close window     # search by action
uv run keynudge find super+w          # or by keys
uv run keynudge check                 # hotkeys that get in each other's way
uv run keynudge doctor                # what was found, what could not be read
```

It reads Hyprland, Ghostty and tmux. Add `--json` for output that scripts can use. If tmux is not running, asking for its hotkeys starts it for a moment with your config.

To work on it: `uv run pytest`, `uv run ruff check` and `uv run ruff format`.

The full design is in [docs/design.md](docs/design.md).

## License

[MIT](LICENSE)
