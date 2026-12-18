# ue4ss-mods

Unreal game mods written in **Lua for UE4SS**, for **several games**, running the same way on
**Windows** (official [RE-UE4SS](https://github.com/UE4SS-RE/RE-UE4SS)) and on **Linux**
dedicated servers (the `linux` branch of the fork
[ocristopfer/RE-UE4SS](https://github.com/ocristopfer/RE-UE4SS/tree/linux)).

**Site: <https://ocristopfer.github.io/ue4ss-mods/>** - every mod, its downloads and docs.

A Linux server cannot load Windows-only mods: a UE4SS C++ mod is a `.dll`, and a Lua mod written
on Windows often trips on the case-sensitive file system, `\` paths or the missing keyboard. This
repository is where such mods are brought over:

- a **Lua mod made for Windows** is migrated with one command, which fixes the mechanical parts
  and lists what is left - [docs/migrating.md](docs/migrating.md);
- a **C++ mod** cannot be converted: we find out what it does in the game and write the same
  effect in Lua, with our own code.

## Mods

The list, with downloads, is on the [site](https://ocristopfer.github.io/ue4ss-mods/) (and in
[`mods.json`](https://ocristopfer.github.io/ue4ss-mods/mods.json) for tools).

| game | mod | what it does |
|---|---|---|
| RuneScape: Dragonwilds | [AdditionalStorageSlotsLua](games/dragonwilds/AdditionalStorageSlotsLua) | more slots in chests, racks and the player inventory |

## Installing

UE4SS first, then the mod's `-linux.zip` or `-windows.zip` extracted into the folder that
contains `Binaries/`: [docs/install.md](docs/install.md).

## Layout

```
games/<game>/game.json              the game: name, engine, where UE4SS keeps mods, Linux notes
games/<game>/<Mod>/                 exactly the folder that goes into .../ue4ss/Mods/
  scripts/main.lua                    the mod; `local VERSION = "x.y.z"` is its version
  Config/                             what the server owner tunes
  enabled.txt                         turns the mod on without touching mods.txt
  mod.json                            manifest: title, summary, platforms tested, credits (not packaged)
  README.md, CHANGELOG.md
games/<game>/.testbed/              checkers used in tests (not packaged)
templates/                          what tools/new_mod.py copies for a new mod or game
tools/                              check, package, migrate, release, site (Python, stdlib)
site/                               layout and assets of the GitHub Pages site
docs/                               install and migration guides (also pages of the site)
```

## Tools

```bash
python tools/new_mod.py <game> <Mod> --summary "..."     # new mod (and game) from the template
python tools/migrate.py <folder|zip> <game> --license MIT --author "..."   # bring a Windows Lua mod
python tools/portability.py <mod folder>                  # what breaks on Linux, file:line
python tools/check.py                                     # every manifest, version and portability rule
python tools/package.py [<game>/<Mod>]                    # the zips, in dist/
python tools/build_site.py                                # the site, in _site/ (pip install markdown)
```

## Releases

Automatic. Each mod is versioned on its own: bump `VERSION` in `scripts/main.lua`, add the
`## x.y.z` section to its `CHANGELOG.md`, and merge to `main`. The **Release** workflow then
creates the tag `<game>/<Mod>/v<version>` and a GitHub release with the three zips, a
`SHA256SUMS` file and the changelog as notes, and rebuilds the site. A version already released
is skipped; a version lower than the last release fails the check. Pull requests run
`tools/check.py`, package every mod and build the site.

More: [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE), unless a mod's `mod.json` says otherwise (a migrated mod keeps its author's
license). The games, and the mods that inspired the rewrites, belong to their authors.
