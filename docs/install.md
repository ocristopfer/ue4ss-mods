# Installing a mod

Two steps: UE4SS in the game (once), then the mod's zip.

## 1. UE4SS

- **Windows (client or server):** install [RE-UE4SS](https://github.com/UE4SS-RE/RE-UE4SS/releases)
  in the game. Mods go in `<Game>/Binaries/Win64/ue4ss/Mods/`.
- **Linux (dedicated server):** install a `linux-*` release of
  [ocristopfer/RE-UE4SS](https://github.com/ocristopfer/RE-UE4SS/releases) as described in its
  [docs/linux.md](https://github.com/ocristopfer/RE-UE4SS/blob/linux/docs/linux.md):
  `libUE4SS.so`, `UE4SS-settings.ini` and `Mods/shared` in `<Game>/Binaries/Linux/ue4ss/`, and the
  server started with `LD_PRELOAD=<...>/ue4ss/libUE4SS.so`. Mods go in
  `<Game>/Binaries/Linux/ue4ss/Mods/`. Some games (a modified engine, e.g. Dragonwilds) also need
  files generated from the server's symbols: each game's notes on the site say so.

## 2. The mod

Each release has three zips with the same files:

| zip | contents | how to install |
|---|---|---|
| `<game>-<Mod>-<version>-linux.zip` | `Binaries/Linux/ue4ss/Mods/<Mod>/...` | extract into the game folder that contains `Binaries/` |
| `<game>-<Mod>-<version>-windows.zip` | `Binaries/Win64/ue4ss/Mods/<Mod>/...` | extract into the game folder that contains `Binaries/` |
| `<game>-<Mod>-<version>.zip` | `<Mod>/...` | extract into the `Mods/` folder by hand |

The `-linux`/`-windows` zips are **drop-in**: they mirror the game's folder, so extracting them
(overwriting) puts the mod in place and replaces an older version of it. They only write inside
the mod's own folder - `mods.txt` and other mods are left alone; the mod's `enabled.txt` turns it
on.

```bash
# Linux server: the folder that contains Binaries/ (e.g. <Server>/<Project>/)
unzip -o <game>-<Mod>-<version>-linux.zip -d <Server>/<Project>/
```

Each release also has a `SHA256SUMS` file:

```bash
sha256sum -c --ignore-missing <game>-<Mod>-<version>-SHA256SUMS.txt
```

**Settings.** Mods made from the current template read `Config/config.lua`, which the zip never
contains: copy `Config/config.example.lua` to `config.lua` and edit the copy - updating the mod
keeps it. A wrong value is reported in `UE4SS.log` and replaced by its default. Older mods that
keep the config format of the mod they replace (e.g. `Config/Config.txt` of
AdditionalStorageSlotsLua) ship that file, so updating overwrites it: keep a copy of yours.

**Server and players:** a mod that changes what the server owns (inventories, rules) must be on
the server; if it also changes what the player's game shows, the players need it too, with the
same config. Each mod's page says where it goes.

## Checking that it loaded

UE4SS writes `UE4SS.log` next to `libUE4SS.so` / `UE4SS.dll`. Each mod logs its version on
startup, e.g.:

```
[AdditionalStorageSlotsLua] v1.3.2 - 11 class(es) configured
```

Nothing from the mod in the log: check that the folder is `ue4ss/Mods/<Mod>/scripts/main.lua`
(lowercase `scripts` on Linux) and that `enabled.txt` is there.
