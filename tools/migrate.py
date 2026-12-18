"""Brings an existing UE4SS Lua mod (made for Windows) into the repository, ready for Linux.

  python tools/migrate.py <mod folder or .zip> <game> [--name Folder] [--as NewName]
                          [--license SPDX] [--author "Who"] [--url URL] [--origin port|original]
                          [--game-title "Game Name"] [--dry-run]

What it does:
1. finds the mod in the source: a folder with `Scripts/main.lua` (any case); a zip is read in a
   temporary folder. A C++ mod (`dlls/`) is refused: there is nothing to migrate, its effect has
   to be rewritten in Lua (tools/new_mod.py --origin rewrite);
2. copies it to games/<game>/<Mod>/ and fixes what is mechanical and safe:
   - `Scripts/` -> `scripts/` (the Linux loader only discovers lowercase `scripts`; Windows takes
     both), `Main.lua` -> `main.lua`;
   - UTF-8 BOM and CRLF removed from the text files;
   - enabled.txt created (the mod turns on without editing mods.txt);
   - `local VERSION = "x.y.z"` added to main.lua when missing;
   - mod.json, README.md and CHANGELOG.md created when missing;
3. runs the portability checker (tools/portability.py) and lists what is left to fix by hand.

Only bring a mod you wrote or whose license allows redistribution: mod.json gets the license you
pass, and tools/check.py refuses `UNKNOWN`. A mod with no such license can still be studied with
`python tools/portability.py <folder>`, and its effect rewritten. Stdlib only.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import portability
from new_mod import TEMPLATES, ensure_game, fill, game_title, write_manifest
from repo import GAMES, MOD_NAME_RE, ROOT, VERSION_RE

TEXT_EXT = {".lua", ".txt", ".ini", ".json", ".cfg", ".md"}
JUNK = {"thumbs.db", "desktop.ini", ".ds_store"}


def safe_extract(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            name = member.filename.replace("\\", "/")
            dest = (target / name).resolve()
            if not dest.is_relative_to(target.resolve()):
                raise SystemExit(f"{archive.name}: entry `{member.filename}` points outside the archive")
            if name.endswith("/"):
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(member))


def mod_roots(source: Path) -> list[Path]:
    """Folders that are a Lua mod (scripts/main.lua in any case) or a C++ one (dlls/)."""
    roots = []
    for path in sorted(source.rglob("*")):
        if path.is_dir() and path.name.lower() in ("scripts", "dlls"):
            if path.name.lower() == "dlls" or any(f.name.lower() == "main.lua" for f in path.iterdir()):
                if path.parent not in roots:
                    roots.append(path.parent)
    return roots


def pick(source: Path, name: str | None) -> Path:
    roots = mod_roots(source)
    if name:
        roots = [r for r in roots if r.name == name]
    if not roots:
        raise SystemExit(f"no UE4SS mod (a folder with Scripts/main.lua) in {source}"
                         + (f" named `{name}`" if name else ""))
    if len(roots) > 1:
        listed = "\n  ".join(r.relative_to(source).as_posix() or "." for r in roots)
        raise SystemExit(f"several mods in {source}; choose one with --name:\n  {listed}")
    root = roots[0]
    has_lua = any(p.is_dir() and p.name.lower() == "scripts" for p in root.iterdir())
    if not has_lua:
        raise SystemExit(f"`{root.name}` is a C++ mod (dlls/): a Windows .dll cannot run on Linux. Find out "
                         "what it does in the game and write the effect in Lua: "
                         "python tools/new_mod.py <game> <Mod>Lua --origin rewrite --summary ...")
    return root


def normalize(mod_dir: Path, fixes: list[str]) -> None:
    for child in list(mod_dir.iterdir()):
        if child.is_dir() and child.name.lower() == "scripts" and child.name != "scripts":
            tmp = child.with_name(child.name + ".tmp-rename")
            child.rename(tmp)
            tmp.rename(mod_dir / "scripts")
            fixes.append(f"renamed `{child.name}/` to `scripts/`")
    scripts = mod_dir / "scripts"
    for child in list(scripts.iterdir()) if scripts.is_dir() else ():
        if child.is_file() and child.name.lower() == "main.lua" and child.name != "main.lua":
            tmp = child.with_name("main.lua.tmp-rename")
            child.rename(tmp)
            tmp.rename(scripts / "main.lua")
            fixes.append(f"renamed `scripts/{child.name}` to `scripts/main.lua`")
    for path in sorted(mod_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
            continue
        data = path.read_bytes()
        cleaned = data.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n")
        if cleaned != data:
            path.write_bytes(cleaned)
            fixes.append(f"BOM/CRLF removed from {path.relative_to(mod_dir).as_posix()}")


def add_version(main_lua: Path, version: str, fixes: list[str]) -> str:
    text = main_lua.read_text(encoding="utf-8", errors="replace")
    found = VERSION_RE.search(text)
    if found:
        return found.group(1)
    header = (f'local VERSION = "{version}" -- added by tools/migrate.py: bump it (and CHANGELOG.md) '
              "on every change\n")
    main_lua.write_text(header + text, encoding="utf-8", newline="\n")
    fixes.append(f"added `local VERSION = \"{version}\"` to scripts/main.lua")
    return version


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="the mod folder, a folder that contains it, or a .zip")
    parser.add_argument("game", help="game folder under games/, e.g. palworld")
    parser.add_argument("--name", help="which mod, when the source has several")
    parser.add_argument("--as", dest="new_name", help="folder name in the repository (default: the original)")
    parser.add_argument("--origin", choices=("port", "original"), default="port",
                        help="`original`: a mod you wrote yourself; `port` (default): someone else's")
    parser.add_argument("--license", default="UNKNOWN", help="SPDX id the original author released it under")
    parser.add_argument("--author", help="original author (credits)")
    parser.add_argument("--url", help="where the original is published (credits)")
    parser.add_argument("--summary", default="", help="one sentence: what the mod does")
    parser.add_argument("--version", default="1.0.0", help="version when main.lua has none")
    parser.add_argument("--game-title", help="the game's name, when the game is new")
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = parser.parse_args()

    source = args.source.resolve()
    if not source.exists():
        raise SystemExit(f"{source} does not exist")
    with tempfile.TemporaryDirectory(prefix="ue4ss-migrate-") as tmp:
        tmp_dir = Path(tmp)
        if source.is_file() and source.suffix.lower() == ".zip":
            extracted = tmp_dir / "src"
            safe_extract(source, extracted)
            source = extracted
        root = pick(source, args.name)
        name = args.new_name or root.name
        if not MOD_NAME_RE.match(name):
            raise SystemExit(f"mod name `{name}`: letters, digits, `_` and `-` only (use --as)")
        dest = GAMES / args.game / name
        if dest.exists():
            raise SystemExit(f"{dest.relative_to(ROOT).as_posix()} already exists: to update it, copy the new "
                             "files over it by hand and run tools/portability.py")

        staged = tmp_dir / "out" / name
        shutil.copytree(root, staged, ignore=lambda _d, names: [
            n for n in names if n.lower() in JUNK or n.startswith(".") or n.endswith((".bak", ".orig"))])
        fixes: list[str] = []
        normalize(staged, fixes)
        if not (staged / "enabled.txt").exists():
            (staged / "enabled.txt").write_text("", encoding="utf-8")
            fixes.append("created enabled.txt")
        version = add_version(staged / "scripts" / "main.lua", args.version, fixes)

        title = game_title(GAMES / args.game) if (GAMES / args.game / "game.json").exists() \
            else (args.game_title or args.game)
        summary = args.summary or f"{name}, migrated to run on Linux dedicated servers too."
        credits = [] if args.origin == "original" else [
            {"who": args.author or "TODO: original author", "what": "the original mod",
             **({"url": args.url} if args.url else {})}]
        values = {"MOD": name, "TITLE": name, "SUMMARY": summary, "SIDE": "server", "ORIGIN": args.origin,
                  "LICENSE": args.license, "VERSION": version, "GAME_TITLE": title,
                  "CHANGE": "Migrated for Linux: " + ("; ".join(fixes) if fixes else "no change needed") + "."}
        if not (staged / "mod.json").exists():
            write_manifest(staged, values, credits)
            fixes.append("created mod.json (check side, platforms, credits)")
        for doc in ("README.md", "CHANGELOG.md"):
            if not (staged / doc).exists():
                text = fill((TEMPLATES / "lua-mod" / doc).read_text(encoding="utf-8"), values)
                (staged / doc).write_text(text, encoding="utf-8", newline="\n")
                fixes.append(f"created {doc}")

        findings = portability.check(staged)
        print(f"{'would migrate' if args.dry_run else 'migrated'} {root.name} -> "
              f"{dest.relative_to(ROOT).as_posix()}/ (v{version})")
        for fix in fixes:
            print(f"  fixed: {fix}")
        for finding in findings:
            print("  " + finding.format(staged.parent))
        if args.license.upper() == "UNKNOWN" and args.origin == "port":
            print("  todo: set \"license\" in mod.json (only publish what the author allows), or rewrite it")
        if args.dry_run:
            return 1 if any(f.severity == portability.ERROR for f in findings) else 0
        ensure_game(args.game, args.game_title)
        shutil.copytree(staged, dest)
    print("  next: fix what is listed above, test on the Linux server, then `python tools/check.py`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
