# Contributing

## A new mod

```bash
python tools/new_mod.py <game> <Mod> --summary "What it does" \
    [--game-title "Game Name"] [--side server|client|both] [--origin original|rewrite]
```

It creates `games/<game>/<Mod>/` from [templates/lua-mod](templates/lua-mod) and, for a new
game, `games/<game>/game.json`. Write the mod, fill in `README.md` and `mod.json`, then run
`python tools/check.py`.

To bring an existing Lua mod made for Windows: [docs/migrating.md](docs/migrating.md).

## A new game

`games/<game>/game.json` (created by `new_mod.py`; see [templates/game.json](templates/game.json)):

```json
{
  "name": "Game Name",
  "engine": "Unreal Engine 5.x",
  "install_root": "the folder that contains Binaries/",
  "linux": { "server": true, "notes": "what the Linux server needs besides libUE4SS.so" },
  "mods_dir": { "windows": "Binaries/Win64/ue4ss/Mods", "linux": "Binaries/Linux/ue4ss/Mods" }
}
```

`mods_dir` is optional (the default is shown); it is the prefix of the drop-in zips. The folder
name (`<game>`) is the slug in tags and zip names: lowercase letters, digits and dashes.

## mod.json

| key | what |
|---|---|
| `name` | the folder name |
| `title`, `summary` | shown on the site and in the release |
| `side` | `server`, `client` or `both`: where it must be installed |
| `platforms` | `linux` and `windows`: `tested`, `untested` or `broken` - only `tested` after running it there |
| `origin` | `original`, `rewrite` (own code, someone else's idea) or `port` (someone else's Lua mod, migrated) |
| `license` | SPDX id; for a port, the original author's |
| `credits` | `[{"who", "what", "url"}]`, required for a rewrite or a port |
| `tags` | free words for the site's search |

## Rules

- **Lua only.** That is what makes the same file run on both platforms. No `.dll` or `.so`
  here: a native mod would have to be built twice, against two different UE4SS builds.
- **Original code, or a port with permission.** For a rewrite, the original mod tells us WHAT to
  do (by measuring the game); the code is not a copy of it, and `credits` names the idea. Same
  config format as the original, when there is one, so the server and the players use the same
  values. A port keeps its author's license and credits.
- **Portable**: `tools/portability.py` without errors (see [docs/migrating.md](docs/migrating.md)).
- **Works with UE4SS starting before OR after the world**: scan what exists AND listen for what
  is born.
- **Touch game objects on the game thread** (`ExecuteInGameThread`).
- **Settings in `SCHEMA` + `Config/config.lua`** (the template's loader: sandboxed, validated,
  never overwritten by an update), unless the mod keeps the config format of the mod it replaces.
- **Version in `scripts/main.lua`** (`local VERSION = "x.y.z"`, semver), logged on startup.
  Behavior changed: bump it and add the `## x.y.z` section to the mod's `CHANGELOG.md`.
- Everything in English: comments (explaining WHY - what was measured in the game), log
  messages, docs, identifiers and file names.

## Releasing

Merge to `main` with a new `VERSION` and its CHANGELOG section. The Release workflow
(`.github/workflows/release.yml`) creates the tag `<game>/<Mod>/v<version>` and the GitHub release
(three zips, `SHA256SUMS`, the changelog as notes) for each mod whose version has no release yet,
then rebuilds the site. Nothing to tag by hand. To retry a failed run: Actions > Release > Run
workflow.

## Checks on a pull request

`.github/workflows/ci.yml` runs `tools/check.py` (manifests, versions, changelog, portability -
shown as annotations on the lines), the tests in `tests/` (the template and a syntax check of
every mod's Lua, in a real Lua 5.4), packages every mod and builds the site; the zips and the site
are attached to the run as artifacts.

## Previewing the site

```bash
pip install -r tools/requirements-site.txt
python tools/build_site.py
python -m http.server -d _site 8000     # http://localhost:8000
```
