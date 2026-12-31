-- Keynudge for Hyprland. Written by `keynudge setup`, removed by `keynudge remove`.
--
-- It is loaded before Omarchy's defaults and waits for one hotkey, "Keybindings" on
-- Super + K, to be registered. It gives that hotkey another action: open the palette.
-- All other hotkeys pass through as they are. If you give Super + K another action in
-- your own config, that is what counts.

local M = { taken = false, unfinished = false }

-- A change that was cut off, by a crash for example, is noted on disk. Until Keynudge
-- has undone it, everything stays with Omarchy's own hotkeys. A note from this session
-- belongs to a change that is running right now.
local function unfinished_change()
  local state = os.getenv("XDG_STATE_HOME") or (os.getenv("HOME") .. "/.local/state")
  local file = io.open(state .. "/keynudge/pending.json", "r")
  if not file then
    return false
  end
  local note = file:read("a") or ""
  file:close()
  local session = os.getenv("HYPRLAND_INSTANCE_SIGNATURE") or ""
  return session == "" or not note:find('"session": "' .. session .. '"', 1, true)
end

if unfinished_change() then
  M.unfinished = true
  return M
end

local function opener(original)
  local press = 0 -- counts, so that a timer only speaks for its own key press
  local answered = 0
  local shown = false
  -- Kept in M, as Hyprland stops calling a function that Lua has thrown away.
  M.opened = hl.on("layer.opened", function(layer)
    if layer.namespace == "keynudge" then
      answered, shown = press, true
    end
  end)
  M.closed = hl.on("layer.closed", function(layer)
    if layer.namespace == "keynudge" then
      answered, shown = press, false
    end
  end)
  return function()
    local closing = shown
    -- Not hl.dsp.global: Hyprland calls this function again on release after that one.
    hl.dispatch(hl.dsp.event("keynudge-palette"))
    if closing then
      return
    end
    -- If the palette does not appear, Super + K still does what it did before.
    press = press + 1
    local this = press
    hl.timer(function()
      if this == press and answered < this then
        if type(original) == "function" then
          original()
        else
          hl.dispatch(original)
        end
      end
    end, { timeout = 1000, type = "oneshot" })
  end
end

local bind = hl.bind
hl.bind = function(keys, action, options, ...)
  local wanted = not M.taken
    and type(keys) == "string"
    and keys:upper():gsub("%s", "") == "SUPER+K"
    and type(options) == "table"
    and options.description == "Keybindings"
  if wanted then
    M.taken = true
    action = opener(action)
    -- Omarchy's own list of hotkeys looks up here what a function does.
    if type(o) == "table" and type(o.bind_expressions) == "table" then
      o.bind_expressions[action] = 'hl.dsp.global("keynudge:palette")'
    end
  end
  return bind(keys, action, options, ...)
end

hl.layer_rule({ match = { namespace = "^keynudge$" }, no_anim = true })

return M
