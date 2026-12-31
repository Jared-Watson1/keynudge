# Keynudge design

Status: looking up works for Hyprland, Ghostty and tmux, in the terminal and in a palette on Omarchy. Changing keys and nudges are not built yet. See [Phase 0 results](#phase-0-results) for the riskiest parts, and [Phase 2 results](#phase-2-results) for the palette.

## Why

Working from the keyboard is faster, but hotkeys are spread over the desktop, the terminal, tmux and each app, so they are hard to find, hard to learn and easy to break when changed. Keynudge does three things and nothing else:

1. **Find.** Super + K opens one search over every hotkey.
2. **Change.** Press Enter, press the new keys, done. A clash cannot be saved.
3. **Learn.** Do something by mouse and a small nudge shows the keys.

It is open source, so it must not assume any one person's setup.

## Goals

- The palette is on screen within 100 ms, and every action in it works from the keyboard.
- A nudge appears within 300 ms, never takes focus and fades out as the habit forms.
- No change can leave a setup worse than before it.
- A new app can be added without touching the core.

## Not in the first version

- Nudges for clicks inside apps (a browser tab, a Slack channel). The desktop sees a click but not what it hit.
- Making new hotkeys for new commands. Keynudge moves existing ones.
- Sync, accounts, themes, a settings window, usage charts.

## What would make it a failure

It nags, it records typing, it breaks a config, or it grows into a launcher.

## Experience

**Palette.** One floating panel, taking Raycast as the reference: large search field, a row per hotkey with icon, action, app and keycaps, and a footer with the main action. With no search text, the three actions most often done by mouse come first under "Worth learning".

| Keys | Does |
|---|---|
| type | searches action, keys and app |
| Tab | filters by app, or shows overlaps |
| Enter | changes the keys |
| Ctrl + Enter | runs the action, for desktop hotkeys that Omarchy's own list can run |
| Ctrl + K | opens Actions: change, run, stop hints, reset to default (only once changed), background, edit config |
| Ctrl + Z | undoes the last change |
| Esc | goes back one step, then closes |

Enter changes keys instead of running the action. Running "Close all windows" by accident costs more than opening a popover by accident. This differs from the current Omarchy screen, where Enter runs it.

**Recorder.** A popover that shows the keys as they are pressed, then one line: free, or who uses them. Enter saves, Esc closes. If the keys are used, it offers up to two free ones close by. While it is open, desktop hotkeys are paused, so pressing Super + W records it instead of closing a window. Hyprland resumes them by itself if the recorder closes, crashes or freezes.

**Nudge.** One line at the bottom right: the action and its keycaps, for four seconds. Pressing Super + K while it shows opens the palette on that hotkey.

- The same hint shows at most once every 30 seconds.
- Five keyboard uses in a row mark an action as learned, and its hints stop. Three mouse uses in a row bring them back.
- Nudges are silent during fullscreen, screen sharing and do not disturb.

**Background.** Opaque, transparent or glassy, the same three choices Omarchy has for windows. The default follows the Omarchy window setting (read with `omarchy-hyprland-window-transparency`) and falls back to opaque elsewhere. If blur is off, glassy looks like transparent.

## Guardrails

No software can promise that nothing will ever go wrong. The design goal is that any failure leaves the last working setup in place.

### Before a change

1. **Clashes block saving.** There is no "save anyway" and no `--force`.

| The new keys are | Result |
|---|---|
| free as far as Keynudge can see | Save |
| used in the same app | Swap, or pick others. Both actions keep a hotkey. Swap is offered only if neither ends up clashing with another app |
| used in another app in the same key path | Blocked, with free keys suggested |
| a typing key alone or with Shift (letters, digits, punctuation, Space, Enter, Tab, Backspace, Esc, arrows) | Blocked, except after a tmux prefix or inside a mode. Media keys, Print Screen and F keys are fine |
| reserved (Ctrl + Alt + F1 to F12, Ctrl + C, Ctrl + D, Ctrl + Z) | Blocked |

2. **No operation removes a hotkey.** The only operations are set, swap, reset and undo. Keynudge's own hotkey can be moved with set but not swapped away, and the new keys must be pressed once within ten seconds or the old ones return.
3. **Wording stays honest.** Keynudge can only check hotkeys it can read, so it says "No known clash" and never "free everywhere". `keynudge doctor` lists the apps it could not read.
4. **Dry run.** The new config is tested on a copy with the app's own checker before the real file changes. Known checkers: `Hyprland --verify-config`, `ghostty +validate-config`, `tmux source-file -n`, `foot --check-config`. For Hyprland the dry run also loads the module without its safety net and compares the full hotkey list, because the checker alone misses a swallowed error. An app without a checker, or another way to load the config safely in isolation, is look-up only.

### Making a change

5. **Own files only.** Changes go to files Keynudge owns. The user's config gets one marked line that loads them, added during `keynudge setup` after showing the exact line and asking. On Omarchy, `shell.json` also gets one entry, because Omarchy loads no plugin without it. If the config is read only or managed by another tool, Keynudge prints the line for the user to add.
6. **Missing files are harmless.** The load line is optional by design: if Keynudge is deleted, the app starts normally with its original hotkeys.
7. **Only the core writes.** Adapters return the new text, and the core checks that the path is one it owns, takes a snapshot and replaces the file in one step. One writer runs at a time.
8. **Hand edits are respected.** If an owned file changed since Keynudge last wrote it, single changes stop and say so. A full reset still works, after keeping a copy of the edited file.

### After a change

9. **Confirm or restore.** The app is reloaded, checked for errors and asked about the new keys. There are three answers:
    - **Live:** done.
    - **Tested, not confirmed:** the app is closed, or cannot say what its open windows use (Ghostty). The change stays, because the dry run passed, and Keynudge says when it takes effect.
    - **Failed, or no answer in five seconds:** the previous file goes back and the app is reloaded.
10. **Unfinished changes are repaired.** A change is noted on disk before it starts. The Hyprland module looks for that note when the desktop starts. If it finds one, it leaves every hotkey at its original keys, so a half finished change can never affect login. Keynudge then restores the snapshot when its screen loads, which happens at every login.
11. **Always a way back.** Ctrl + Z in the palette, `keynudge undo`, and `keynudge reset`, which works from a plain text console with no desktop running. A full reset always works, since it only takes Keynudge's changes away. Undo and resetting one hotkey are checked for clashes like any change. If the old keys are now taken, Keynudge names the hotkey that has them.
12. **Updates are watched.** When an app or its defaults change, saved changes are checked again.
    - If the original hotkey is gone, the change is paused and listed by `keynudge doctor`.
    - If an update or the user's own config now uses the new keys, the change is paused and the original keys return, because Hyprland would otherwise run both actions. One notification says so.
    - Paused changes are kept, never deleted.

### Privacy

The mouse and keyboard check runs inside Hyprland. It remembers only that a key or the mouse was used in the last moment, and whether a click was on the bar. Hyprland hands it the key as well, which it ignores and never stores. It passes on only an action and whether it was done by mouse. Counts stay in `~/.local/state/keynudge/`. Keynudge makes no network requests.

## Clash rules

A key press travels one path, and the first match takes it: **desktop, then terminal, then tmux, then the program inside** (shell, Neovim, lazygit). Graphical apps come straight after the desktop.

- Two hotkeys clash when they have the same keys and share a path. The desktop is on every path. VS Code and tmux are not on the same one, so both can use Ctrl + Shift + P.
- Keys pressed after the tmux prefix are a separate set and clash only with each other. The same applies to modes (tmux copy mode, Neovim normal mode).
- All spellings are compared in one form: `M-Enter`, `ALT + RETURN` and `alt+enter` are equal. Key codes are resolved with the active keyboard layout.
- Common shell keys (Alt + B, Alt + F, Ctrl + R and so on) ship as a reference list and count as used.
- Some hotkeys pass the keys on: Hyprland can run an action without taking the keys, and Ghostty can send the same keys to the program inside. They hide nothing, but still count as used.
- In a sequence such as Ctrl + Space, C only the last key can change, and the key that starts it cannot be moved or swapped by itself.
- Existing overlaps are listed, never blocked. One app running two actions on the same keys is listed too. Typical examples: Ghostty and tmux on Ctrl + Alt + arrows and on Alt + number, the desktop and Ghostty on Super + Ctrl + Shift + arrows.

## Which apps

| Level | What it means | First version |
|---|---|---|
| **Editable** | An adapter reads, checks and changes it | Hyprland (Lua config), tmux, Ghostty |
| **Readable** | An adapter reads it | Neovim, lazygit, Herdr, foot, and Hyprland's older config format |
| **Detected** | A scan found likely hotkeys in a config file. Labelled "detected", with a button to open the file at that line | anything else in `~/.config` |
| **Reference** | A list that ships with Keynudge | VS Code, Chromium, Slack, shell |

Scanning `~/.config` alone is not enough. It also turns up caches and docs, and misses apps that keep their defaults out of their config: lazygit's file can be empty while the app itself lists about 190 lines of key settings. So adapters ask the app where possible, and detection is never used for editing. The scan skips caches, logs and anything that looks like credentials, and keeps only lines that contain key combinations.

**What can block a save:** Editable and Readable hotkeys, and the shell list. Detected hotkeys and the VS Code, Chromium and Slack lists may be wrong for a given person, so they only show a warning in the recorder. Adding an app to `ignore` takes it out of the checks.

## Command line

The palette uses these same commands, so everything it can do works from a terminal.

```
keynudge                        open the palette
keynudge find [words] [--app tmux]
keynudge set <id> <keys>        show the change, ask, then apply
keynudge swap <id> <id>
keynudge undo
keynudge reset [<id>]           back to original keys
keynudge check                  list overlaps
keynudge hints on|off|pause 1h
keynudge setup | remove         add or take out the load lines
keynudge doctor                 what was found, what could not be read
```

- `--json` works on every command, and `--dry-run` on every command that changes something.
- `--yes` skips the question, never the checks.
- Exit codes: 0 done, 1 error, 2 wrong use, 3 blocked by a clash, 4 failed and restored.

## Config file

`~/.config/keynudge/config.toml`. Every line is optional, and changes apply on save. A line that cannot be read is ignored with a message, so a typo never stops Keynudge from opening.

```toml
[look]
background = "follow"   # follow, opaque, transparent, glassy
corners = 16
font = "Inter"          # falls back to the system font

[hints]
enabled = true
position = "bottom-right"
seconds = 4
learned_after = 5

[apps]
editing = true          # false makes Keynudge look-up only
ignore = []
```

Changed hotkeys are not stored here. They live in the files Keynudge owns.

## Architecture

```
 palette and nudge (QML)     command line
            \                   /
             core: model, clash rules, safe writer
                       |
        adapters, one file per app      reference lists (TOML)
```

| Part | Job | Knows nothing about |
|---|---|---|
| `core/` | key format, clash rules, safe writer, undo | any specific app or screen |
| `adapters/` | one file per app | each other, the screen, writing files |
| `reference/`, `hints/` | plain TOML: shortcut lists, and which event matches which action | code |
| `cli` | commands and JSON | app details |
| `ui/omarchy/` | palette and nudge | config files. It only calls the CLI |
| `watch/` | tells mouse from keyboard, inside Hyprland and tmux | the rest |

The screen talks to the core only through `keynudge --json`. Someone can write a GTK or terminal front end without changing anything else.

The whole adapter interface:

```python
class Adapter:
    name = "tmux"
    path = ("desktop", "terminal", "tmux")   # where its keys sit
    def detect(self) -> Found | None: ...    # installed? which files?
    def read(self) -> Reading: ...           # hotkeys, and lines not understood
    # editable apps only
    def render(self, changes) -> dict[Path, str]: ...   # new text for owned files
    def test(self, folder) -> Result: ...               # dry run on a copy
    def reload(self) -> Result: ...
    def confirm(self, changes) -> Confirmed: ...        # live, tested only, or failed
```

A `Hotkey` has an `id`, `action`, `app`, `keys`, `mode`, `source` (file and line when known), `on_release`, `passes_on`, `leader` (it only starts a sequence, like a tmux prefix) and `editable`. The id comes from the app, the action name and the original keys, so it stays the same after a change.

**How each app is changed**

- **Hyprland:** a small Lua module, loaded before Omarchy's defaults, swaps the keys as each hotkey is registered. Omarchy's and the user's files stay as they are. This also works for hotkeys whose action is a Lua function and cannot be copied out as text. If the module fails, the load line catches it, records the error and the desktop starts as normal. Changes are read as plain data, never run as code.
- **tmux:** an owned file loaded last unbinds the old keys and binds the new ones to the same command.
- **Ghostty:** an owned file loaded last through an optional `config-file` line.

**Languages.** Python 3.11 or newer with its standard library only for the core and commands: nothing to compile, and easy to contribute to. QML for the screen, because Omarchy's shell is already running and opens a panel at once. Lua only where Hyprland needs it.

## Approaches considered

| Approach | For | Against |
|---|---|---|
| **Core and commands, with an Omarchy shell plugin as the first screen (recommended)** | Opens at once, matches the desktop, and the core works on other setups | The palette needs Omarchy at first |
| Standalone Qt app | Palette works on any desktop | Another program running all day, and the panel, theme and blur have to be rebuilt |
| Terminal app | Simple and portable | Cannot show nudges, slower to open |

Outside Omarchy, the first version gives the command line only.

## Open source

- MIT license, the same as Omarchy. Released on the AUR and as a Python package.
- Three ways to contribute, easiest first: a reference list (TOML), a hint rule (TOML), an adapter (one file and a saved sample of the app's output).
- Every adapter must pass the same shared test set: it reads its sample correctly, survives broken input, only touches its own files and restores after a failed reload.
- Tests run on every pull request, using temporary folders and never the contributor's real config.
- Version numbers follow SemVer. The JSON output and adapter interface carry their own version, so a front end or adapter can tell when it is out of date.

## Phase 0 results

Tested on 2026-12-30 with Hyprland 0.57.2, Omarchy 4.6.1 and Quickshell 0.3.2. Everything ran in a nested session, never on a live desktop. The nested session ran inside a sandbox with its own home, runtime folder and process list, and no network or D-Bus. It loaded a full Omarchy config (253 hotkeys) and the real Omarchy bar. Key presses and clicks came from virtual devices connected to the nested session.

| Question | Answer |
|---|---|
| 1. Tell mouse from keyboard, within 300 ms | **Works, with limits** |
| 2. Swap keys while the config loads | **Works, with limits** |
| 3. Pause hotkeys while recording, and always resume | **Works** |

### 1. Mouse or keyboard

Hyprland reports a key press before the workspace change it causes. The watcher keeps one word, "key" or "mouse", for 250 ms after the last press or click, plus whether the click was on the bar. A workspace change is a mouse action only if the click was on the bar.

| 20 workspace switches each | Reported as | Slowest report | Slowest nudge on screen |
|---|---|---|---|
| hotkey | keyboard, 20 of 20 | 0.4 ms | none shown |
| bar click | mouse on bar, 20 of 20 | 2.9 ms | 21 ms |
| bar click held for 600 ms | mouse on bar, 20 of 20 | 3.0 ms | 14 ms |
| typing, then a bar click | mouse on bar, 20 of 20 | 2.7 ms | 14 ms |
| click in a window, then a hotkey | keyboard, 20 of 20 | 0.5 ms | none shown |
| app opens a window by itself | neither, 20 of 20 | 26 ms | none shown |
| app opens one just after a click in a window | mouse, not on bar, 20 of 20 | 25 ms | none shown |
| app opens one just after typing | keyboard, 20 of 20 | 25 ms | none shown |

Bar click times count from letting go of the button. Click and drag still worked, a reload did not cause double reports, and the cost was about 0.02 ms of processor time per key press.

Limits:

- Super + mouse wheel is reported as neither (20 of 20), so it gets no nudge.
- Only workspace switches were tested. Launching an app can take longer than 250 ms, so phase 3 has to choose and measure a window for each kind of action.
- Physical mice, touchpads and touchpad swipes were not tested, and neither was a busy machine.

### 2. Swapping keys at load

A small Lua module replaces `hl.bind`, `hl.unbind` and `hl.define_submap` before Omarchy's defaults load. `hyprctl binds -j` was compared before and after each change.

| Case | Result |
|---|---|
| plain hotkey, Lua function hotkey, hotkey set with `o.rebind` | only that hotkey moved, the rest were identical |
| two hotkeys swapped with each other | both moved, the rest were identical |
| original hotkey removed with `hl.unbind` or replaced with `o.rebind` | the change does nothing, and the user's config wins |
| Omarchy's own list | correct each time, showing the new keys |
| pressing the keys | new keys worked, old keys did nothing |
| load time | about 2 ms more with 48 changes |

Each broken module below was tested with a full session start:

| Broken how | Hotkeys left |
|---|---|
| syntax error, module deleted, folder deleted, error halfway, unreadable changes | all 253 original |
| new keys that Hyprland does not know | 252. All 253 once the module falls back to the original keys, though Hyprland still shows an error |
| endless loop | 154 to 202. Hyprland's time limit for the whole config runs out, and a module cannot set its own limit |

What this requires:

- Changes are stored as plain data and read by a small loop with a fixed limit. They are never run as code.
- The module falls back to the original keys whenever the new ones fail.
- `Hyprland --verify-config` catches unknown keys and endless loops, but not an error that the load line swallows. The dry run therefore also loads the module without that protection and compares the full hotkey list before and after.
- The load line records its error, so that `keynudge doctor` can show it. Otherwise a broken module is silent.

Limits: hotkeys that act on both press and release (dictation) and hotkeys inside a mode were not tested. Both stay look-up only until they are.

### 3. Pausing hotkeys while recording

| 20 rounds each unless noted | Shortcut inhibitor (Wayland) | Hyprland mode with a heartbeat (chosen) |
|---|---|---|
| Super + W reaches the recorder, no window closes | 20 of 20 | 20 of 20 |
| hotkeys work after closing | 20 of 20 | 20 of 20 |
| hotkeys work after `kill -9` | 20 of 20, at the first check (under 0.2 s) | 20 of 20, at the first check (under 0.2 s) |
| recorder frozen (once) | **still paused after 12 s** | back after 3.2 s |
| config reload while recording (once) | stays paused | stays paused |
| left open for 12 s (once) | not tested | no hotkey got through |

The recorder window switches on an empty Hyprland mode when it opens. Hyprland ends the mode when the window goes away for any reason, or when the recorder has not checked in for 2.5 seconds. The recorder must not say it is ready until the mode is on. Media keys and the lid switch are paused too while recording.

### Fallbacks

None of the three planned fallbacks is needed. Three narrower ones apply: no nudge when the source is unclear, original keys when a swap fails, and look-up only for the hotkey types not tested yet.

## Phase 2 results

The palette (look-up only), the safe writer, `config.toml`, `setup` and `remove`. Tested on 2026-12-30 in the same nested session as phase 0, with virtual keys.

**How it gets into Omarchy.** Setup changes two of the user's files:

| File | Change |
|---|---|
| `~/.config/hypr/hyprland.lua` | one marked line, before Omarchy's defaults |
| `~/.config/omarchy/shell.json` | one entry, `{"id": "keynudge.palette"}`, in `plugins`. Omarchy loads no plugin without it, and JSON has no comments to mark it with |

Everything else is in two folders of its own, `~/.config/keynudge/` and `~/.config/omarchy/plugins/keynudge.palette/`.

| Question | Result |
|---|---|
| Taking over Super + K | The module catches the one hotkey "Keybindings" as it is registered and changes only its action. All 253 hotkeys are the same before and after, apart from that action, and Omarchy's own list prints the same |
| Time to open | On screen 90 ms after the key press (median of 25 tries, slowest 93). Measured by capturing the screen until the panel is in it, so this includes about 15 ms for the capture. The window itself is there after 26 ms |
| `setup`, use, `remove` | Every config file byte for byte as it was |
| `setup` killed halfway, then a new session | Hotkeys stay Omarchy's, and Keynudge puts the files back when its screen loads |
| `remove` without a desktop | Works, files byte for byte as they were |
| Terminal closed during `setup` | Files put back at once |
| Super + K has another action in the user's config | Left alone, and `setup` and `doctor` say so |
| Keynudge deleted without `remove` | Super + K opens Omarchy's own list after one second, from the next login |
| Error in the module | Setup refuses, and nothing is changed |
| Screen broken | Super + K opens Omarchy's own list after one second |

What was learned:

- A Lua function that calls `hl.dsp.global` is called a second time when the key is let go. The module sends an event with `hl.dsp.event` instead.
- Hyprland drops a listener made with `hl.on` if its return value is not kept.
- Putting `shell.json` back makes Omarchy unload the palette and stop everything it started. So the repair at login runs in a process of its own (`keynudge repair`).
- The state folder is always `~/.local/state/keynudge/`. A text console can lack the variables that move it, and would then not find what the desktop noted.
- Ghostty writes a config file when it is asked for its hotkeys and has none. Keynudge then asks for the defaults only.
- Omarchy's list knows what a desktop hotkey runs. Ctrl + Enter uses that, matched by keys and description, and only when exactly one hotkey has those keys. Elsewhere it is hidden. In the tested config this covers about nine in ten desktop hotkeys, and none in Ghostty or tmux.

Limits: over a white wallpaper, the grey text on a glassy background is faint. In other languages than English, Omarchy translates its list and Ctrl + Enter is not offered. A hand edit saved in the same instant as a file is replaced would be lost, though the version before it is in the snapshots. Several monitors, a real keyboard and right-to-left languages were not tested.
