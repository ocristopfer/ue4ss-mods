--[[
{{MOD}} - {{SUMMARY}} ({{GAME_TITLE}}).

Runs on the Windows UE4SS and on the Linux build of ocristopfer/RE-UE4SS (dedicated servers).
Write down here WHAT was measured in the game (class names, properties, who has authority) and
WHY the mod does what it does: the next person porting it needs that, not the code.

The patterns below are the ones that keep a mod working on both platforms - keep them:
- paths built from this script's own folder (the working directory differs per platform);
- `/` as separator and file names with the exact case they have on disk;
- game objects touched on the game thread (ExecuteInGameThread);
- what already exists scanned once, and what is born later caught with NotifyOnNewObject (UE4SS
  may start before or after the world is loaded).
]]

local MOD = "{{MOD}}"
-- Version (semver), in a single place: logged on startup, read by tools/package.py for the zip
-- name and by the release workflow for the tag. Behavior changed: bump it and add a CHANGELOG entry.
local VERSION = "{{VERSION}}"

local function log(msg) print(("[%s] %s\n"):format(MOD, msg)) end

-- The mod folder: two levels above this script, whatever the case Windows reports for the
-- scripts folder (`...\Scripts\main.lua` there, the folder as it is on disk on Linux).
local MOD_DIR = (function()
  local source = debug.getinfo(1, "S").source:gsub("^@", ""):gsub("\\", "/")
  return source:match("^(.*)/[^/]+/[^/]+$") or ("Mods/" .. MOD)
end)()

--------------------------------------------------------------------------------------------------
-- Config
--
-- Every setting is declared HERE, with its type, default and bounds: the mod works with no config
-- file at all, and a bad value falls back to the default with a line in the log instead of
-- breaking the mod. The server owner's file is Config/config.lua; the zip only ships
-- Config/config.example.lua, so updating the mod never overwrites someone's settings.
--
-- config.lua is Lua, so it has real types (numbers, booleans, strings, lists, tables) and
-- comments, and needs no parser; it runs in an EMPTY sandbox (no io, os, require...): a config
-- can set values, never run code against the machine. Both forms work:
--   Multiplier = 2.0                 -- plain assignments
--   return { Multiplier = 2.0 }      -- or a returned table
--------------------------------------------------------------------------------------------------
local SCHEMA = {
  Enabled    = { type = "boolean", default = true,
                 doc = "turn the mod off without removing it" },
  Multiplier = { type = "number", default = 2.0, min = 0.1, max = 100,
                 doc = "example of a bounded number" },
  Classes    = { type = "table", default = {},
                 doc = "example of a map: class name -> value" },
}

local function copy(value)
  if type(value) ~= "table" then return value end
  local out = {}
  for k, v in pairs(value) do out[k] = copy(v) end
  return out
end

local function validate(key, value, spec)
  if type(value) ~= spec.type then
    return nil, ("%s must be a %s, got %s"):format(key, spec.type, type(value))
  end
  if spec.type == "number" and ((spec.min and value < spec.min) or (spec.max and value > spec.max)) then
    return nil, ("%s = %s outside %s..%s"):format(key, tostring(value), tostring(spec.min), tostring(spec.max))
  end
  if spec.check then
    local ok, why = spec.check(value)
    if not ok then return nil, ("%s: %s"):format(key, why or "invalid") end
  end
  return value
end

local function load_config()
  local config = {}
  for key, spec in pairs(SCHEMA) do config[key] = copy(spec.default) end

  local path = MOD_DIR .. "/Config/config.lua"
  local probe = io.open(path, "r")
  if not probe then
    log("no Config/config.lua: defaults (copy config.example.lua to config.lua to change them)")
    return config
  end
  probe:close()

  -- "t": text only, no precompiled bytecode. The env is the sandbox: assignments land in it.
  local env = {}
  local chunk, err = loadfile(path, "t", env)
  if not chunk then
    log("config.lua not loaded, using defaults: " .. tostring(err))
    return config
  end
  local ok, result = pcall(chunk)
  if not ok then
    log("config.lua failed, using defaults: " .. tostring(result))
    return config
  end
  local values = type(result) == "table" and result or env

  local applied = {}
  for key, value in pairs(values) do
    local spec = SCHEMA[key]
    if not spec then
      log(("config.lua: unknown setting %q ignored (typo?)"):format(tostring(key)))
    else
      local good, why = validate(key, value, spec)
      if good == nil then
        log(("config.lua: %s - keeping the default %s"):format(why, tostring(spec.default)))
      else
        config[key] = good
        local shown = type(good) == "table" and "{...}" or tostring(good)
        applied[#applied + 1] = key .. "=" .. shown
      end
    end
  end
  table.sort(applied)
  log("config: " .. path .. (#applied > 0 and (" - " .. table.concat(applied, ", ")) or ""))
  return config
end

local CONFIG = load_config()
log(("v%s%s"):format(VERSION, CONFIG.Enabled and "" or " - disabled in config.lua"))
if not CONFIG.Enabled then return end

--------------------------------------------------------------------------------------------------
-- The mod
--------------------------------------------------------------------------------------------------

-- The class whose objects the mod changes, e.g. "/Script/MyGame.MyComponent".
local TARGET_CLASS = "/Script/GameModule.SomeClass"

local function apply(obj)
  if not obj or not obj:IsValid() then return end
  -- obj:SetPropertyValue("SomeProperty", CONFIG.Multiplier)
end

-- What already exists (UE4SS started after the world was loaded)...
ExecuteInGameThread(function()
  local class = StaticFindObject(TARGET_CLASS)
  if not class or not class:IsValid() then
    log("class " .. TARGET_CLASS .. " not found: did the game change?")
    return
  end
  ForEachUObject(function(obj)
    local ok, is_target = pcall(function() return obj:IsA(class) end)
    if ok and is_target then apply(obj) end
  end)
end)

-- ...and what is born afterwards. A fresh object has no properties loaded yet: wait a little,
-- then go back to the game thread.
NotifyOnNewObject(TARGET_CLASS, function(obj)
  ExecuteWithDelay(250, function()
    ExecuteInGameThread(function() apply(obj) end)
  end)
end)
