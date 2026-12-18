"""Builds the release zips of the mods in dist/.

For each games/<game>/<Mod>, three zips with the same files:

  <game>-<Mod>-<version>.zip          <Mod>/...                                   goes into Mods/
  <game>-<Mod>-<version>-windows.zip  Binaries/Win64/ue4ss/Mods/<Mod>/...         drop-in
  <game>-<Mod>-<version>-linux.zip    Binaries/Linux/ue4ss/Mods/<Mod>/...         drop-in

The drop-in zips mirror the game's folder (the prefix comes from game.json "mods_dir", default
above): extract them into the folder that contains `Binaries/` and the mod lands in place,
replacing an older version. Nothing outside the mod's own folder is written (no mods.txt:
`enabled.txt` turns the mod on). mod.json and dot-folders (`.testbed`) are left out.

The zips are deterministic (fixed order and date): packaging the same commit twice gives the
same bytes, so a release can be checked against the source.

  python tools/package.py                         every mod
  python tools/package.py dragonwilds/AdditionalStorageSlotsLua
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from repo import DIST, ROOT, Mod, all_mods

FIXED_DATE = (2000, 1, 1, 0, 0, 0)


def package(mod: Mod) -> list[Path]:
    if not mod.version:
        raise SystemExit(f"{mod.rel}: no `local VERSION = \"x.y.z\"` in scripts/main.lua")
    DIST.mkdir(exist_ok=True)
    prefixes = {
        "mods": "",
        "windows": mod.game.mods_dir("windows") + "/",
        "linux": mod.game.mods_dir("linux") + "/",
    }
    files = mod.files()
    targets = []
    for flavour, name in mod.asset_names().items():
        target = DIST / name
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in files:
                arcname = f"{prefixes[flavour]}{mod.name}/{path.relative_to(mod.path).as_posix()}"
                info = zipfile.ZipInfo(arcname, FIXED_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, path.read_bytes())
        targets.append(target)
    return targets


def select(wanted: list[str]) -> list[Mod]:
    mods = all_mods()
    if not wanted:
        return mods
    by_id = {f"{mod.game.slug}/{mod.name}": mod for mod in mods}
    missing = [w for w in wanted if w.strip("/") not in by_id]
    if missing:
        raise SystemExit(f"unknown mod(s): {', '.join(missing)} (known: {', '.join(by_id)})")
    return [by_id[w.strip("/")] for w in wanted]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mods", nargs="*", help="<game>/<Mod> to package (default: all)")
    args = parser.parse_args()
    found = select(args.mods)
    for mod in found:
        for target in package(mod):
            print(target.relative_to(ROOT).as_posix())
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
