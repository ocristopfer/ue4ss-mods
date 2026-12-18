# Migrating a mod to Linux

UE4SS runs the same Lua 5.4 on Windows and on the Linux build of
[ocristopfer/RE-UE4SS](https://github.com/ocristopfer/RE-UE4SS/tree/linux), with the same Lua API.
What changes is the machine around the script - and a mod tested only on Windows usually
depends on it without knowing:

| on Windows | on a Linux server | so |
|---|---|---|
| `Scripts/` and `scripts/` are the same folder | the loader only discovers a mod with lowercase `scripts/` | rename the folder to `scripts` |
| `require("Utils")` loads `utils.lua` | it does not: names are case-sensitive | the name in the code = the file name |
| `\` separates folders | `\` is an ordinary character | use `/` (Windows accepts it too) |
| `C:\`, `%APPDATA%`, `os.getenv("USERPROFILE")` | none of them exist | paths from the mod's own folder |
| `os.execute("del ...")`, `io.popen("dir")` | no cmd.exe | Lua `os.remove`, `io.open`; avoid shell |
| the working directory is the ue4ss folder | it is wherever the server was started | build paths from the script's path |
| a player with a keyboard and a screen | no input, no UI, no local player | trigger from the game (hooks, timers, config) |
| UE4SS reports the script as `...\Scripts\main.lua` | it reports the folder as it is on disk | never match a fixed case of `scripts` |

## The short way

```bash
# check only, nothing written (folder or zip of the mod):
python tools/portability.py path/to/SomeMod

# bring it into the repository, fixing what is mechanical:
python tools/migrate.py path/to/SomeMod.zip <game> \
    --license MIT --author "Original Author" --url https://www.nexusmods.com/... \
    --summary "What it does" [--game-title "Game Name"] [--dry-run]
```

`migrate.py` finds the mod in the folder or zip (`--name` when there are several), copies it to
`games/<game>/<Mod>/` and:

- renames `Scripts/` to `scripts/` and `Main.lua` to `main.lua`;
- removes the UTF-8 BOM and CRLF from the text files;
- creates `enabled.txt` (the mod turns on without editing `mods.txt`);
- adds `local VERSION = "1.0.0"` to `main.lua` when there is none;
- creates `mod.json`, `README.md` and `CHANGELOG.md` when missing;
- runs the portability checker and lists what is left, as `file:line: rule: message`.

Then fix what is listed, test on the Linux server, set `platforms.linux` to `tested` in
`mod.json`, and open a pull request: CI runs the same checks.

**Only bring a mod you wrote or whose license allows redistribution.** `--license` is what goes
into `mod.json`; without it the manifest says `UNKNOWN` and `tools/check.py` refuses it. With no
such license, rewrite the effect instead: `python tools/new_mod.py <game> <Mod> --origin rewrite`,
and credit the idea in `mod.json`.

A **C++ mod** (`dlls/` folder) is refused: a Windows `.dll` cannot load on Linux, and there is
nothing to convert. Find out what it does in the game - which class, which property, who has
authority - and write the same effect in Lua (see "Writing it so it runs on both" below).

## The rules

`tools/portability.py` reports these; errors make `tools/check.py` (and CI) fail.

| rule | level | what |
|---|---|---|
| P001 | error | the scripts folder is not lowercase `scripts` |
| P002 | error | `require("X")` resolves only case-insensitively |
| P003 | error | a string names a file of the mod with the wrong case |
| P004 | warning | `\` used as a path separator |
| P005 | error | drive letter, `%APPDATA%`-style variable or `os.getenv` of a Windows-only variable |
| P006 | warning | `os.execute` / `io.popen` |
| P007 | error | native code: `package.loadlib`, `require` of a `.dll`, a `dlls/` folder |
| P008 | warning | key binds (`RegisterKeyBind` ...): no keyboard on a server |
| P009 | warning | UI calls (`CreateWidget`, `AddToViewport` ...): no screen on a server |
| P010 | warning | a path compared against a fixed case of `scripts` |
| P011 | warning | `io.open`/`dofile` of a path relative to the working directory |
| P012 | warning | UTF-8 BOM or CRLF in a text file |

A finding that is wrong for one line is silenced with a comment on that line or the one above:

```lua
-- portability: ignore P008 (also triggered by the hourly timer below)
RegisterKeyBind(Key.F5, save_now)
```

## Writing it so it runs on both

[`templates/lua-mod/scripts/main.lua`](../templates/lua-mod/scripts/main.lua) has these patterns
ready; `tools/new_mod.py` starts from it.

**The mod's own folder**, whatever the platform and the case:

```lua
local MOD_DIR = (function()
  local source = debug.getinfo(1, "S").source:gsub("^@", ""):gsub("\\", "/")
  return source:match("^(.*)/[^/]+/[^/]+$") or ("Mods/" .. MOD)
end)()
local file = io.open(MOD_DIR .. "/Config/Config.txt", "r")
```

**Settings: a schema in the code, a Lua file for the owner.** The template declares every
setting in `SCHEMA` (type, default, min/max, an optional `check`), so the mod runs with no config
file at all; the owner's `Config/config.lua` is loaded with `loadfile(path, "t", {})`:

- real types and comments, no parser to write - and no BOM/CRLF trouble (Lua skips the BOM);
- an **empty sandbox**: no `io`, `os` or `require`, and `"t"` refuses precompiled bytecode, so a
  config sets values and cannot run code on the server;
- a syntax error, a wrong type, a value out of range or an unknown key (a typo) is logged and that
  setting falls back to its default - the mod keeps running;
- the zip ships `config.example.lua`; `config.lua` is never packaged, so an update keeps it.

`tests/test_template.py` runs the template in a real Lua 5.4 against good and broken configs.

When the mod replaces another one whose players already have a config (the original's
`Config.txt`), keep that format instead, as AdditionalStorageSlotsLua does - compatibility wins -
and parse it defensively: strip the BOM and `\r`
(`line:gsub("^\239\187\191", ""):gsub("\r$", "")`), bound every value, ignore what does not parse.

**UE4SS may start before or after the world.** On Windows, and on Linux with `LD_PRELOAD`, it
starts before the map; a build that starts late finds the save already loaded. Scan what exists
(`ForEachUObject`, `FindAllOf`) AND listen for what is born (`NotifyOnNewObject`).

**Touch game objects on the game thread** (`ExecuteInGameThread`): `ExecuteWithDelay` and the
`NotifyOnNewObject` of a background load run outside it. On Linux a `RegisterHook` callback can
run on a worker thread too.

**The server has authority.** Many properties only matter, or can only be changed, where the game
runs with authority: on a dedicated server, the server. Values the clients only receive over the
network (replicated arrays) may need the mod on the players too, with the same config - write
down which in the mod's README.

**Native functions not reachable from Lua.** A C++ mod can call any function; Lua reaches
`UFUNCTION`s and reflected properties. When the effect needs a native-only function, look for the
property it changes, or for a `UFUNCTION` that calls it.

## Testing on a Linux server

- Install the Linux UE4SS and the mod's `-linux.zip` as in the [install guide](install.md).
- Read `UE4SS.log`: the mod's version line on startup, then whatever it logs.
- A checker in `games/<game>/.testbed/` (a small Lua mod that logs what the mod changed) makes the
  result measurable; it is not packaged.
- Record what was measured (values before/after, with a real save) in the mod's README and
  CHANGELOG: it is what the next port needs.
