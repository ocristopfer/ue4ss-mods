"""Creates a new Lua mod from templates/lua-mod, and the game folder when it is the game's first.

  python tools/new_mod.py <game> <Mod> --summary "What it does" [--game-title "Game Name"]
                          [--side server|client|both] [--origin original|rewrite] [--license MIT]

Writes games/<game>/<Mod>/ (scripts/main.lua, Config/, enabled.txt, mod.json, README.md,
CHANGELOG.md) and, if missing, games/<game>/game.json. Then: write the mod, fill in README and
mod.json, run `python tools/check.py`. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from repo import GAMES, MOD_NAME_RE, ORIGINS, ROOT, SIDES, SLUG_RE

TEMPLATES = ROOT / "templates"


def fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def ensure_game(slug: str, title: str | None) -> Path:
    """games/<slug>/game.json from the template when the game is new."""
    if not SLUG_RE.match(slug):
        raise SystemExit(f"game `{slug}`: use lowercase letters, digits and dashes (e.g. `palworld`)")
    game_dir = GAMES / slug
    game_json = game_dir / "game.json"
    if not game_json.exists():
        game_dir.mkdir(parents=True, exist_ok=True)
        name = title or slug.replace("-", " ").title()
        game_json.write_text(fill((TEMPLATES / "game.json").read_text(encoding="utf-8"),
                                  {"GAME_TITLE": json.dumps(name)[1:-1]}), encoding="utf-8", newline="\n")
        print(f"created {game_json.relative_to(ROOT).as_posix()} - check engine and Linux notes")
    return game_dir


def game_title(game_dir: Path) -> str:
    try:
        return json.loads((game_dir / "game.json").read_text(encoding="utf-8")).get("name", game_dir.name)
    except (OSError, ValueError):
        return game_dir.name


def write_manifest(mod_dir: Path, values: dict, credits: list[dict] | None = None) -> None:
    template = json.loads((TEMPLATES / "lua-mod" / "mod.json").read_text(encoding="utf-8"))
    manifest = {}
    for key, value in template.items():
        manifest[key] = json.loads(fill(json.dumps(value), {k: json.dumps(v)[1:-1] for k, v in values.items()}))
    manifest["credits"] = credits or []
    (mod_dir / "mod.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("game", help="game folder under games/, e.g. dragonwilds")
    parser.add_argument("mod", help="mod folder name, e.g. MoreStackSize (it is the folder in Mods/)")
    parser.add_argument("--summary", required=True, help="one sentence: what the mod does")
    parser.add_argument("--title", help="display name (default: the folder name)")
    parser.add_argument("--game-title", help="the game's name, when the game is new")
    parser.add_argument("--side", choices=SIDES, default="server")
    parser.add_argument("--origin", choices=[o for o in ORIGINS if o != "port"], default="original",
                        help="`rewrite`: same effect as someone else's mod, own code (fill credits). "
                             "To bring an existing Lua mod, use tools/migrate.py")
    parser.add_argument("--license", default="MIT")
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()

    if not MOD_NAME_RE.match(args.mod):
        raise SystemExit(f"mod `{args.mod}`: letters, digits, `_` and `-` only")
    game_dir = ensure_game(args.game, args.game_title)
    mod_dir = game_dir / args.mod
    if mod_dir.exists():
        raise SystemExit(f"{mod_dir.relative_to(ROOT).as_posix()} already exists")

    values = {
        "MOD": args.mod, "TITLE": args.title or args.mod, "SUMMARY": args.summary, "SIDE": args.side,
        "ORIGIN": args.origin, "LICENSE": args.license, "VERSION": args.version,
        "GAME_TITLE": game_title(game_dir), "CHANGE": "First version.",
    }
    shutil.copytree(TEMPLATES / "lua-mod", mod_dir, ignore=shutil.ignore_patterns("mod.json"))
    for path in mod_dir.rglob("*"):
        if path.is_file() and path.suffix in (".lua", ".md", ".txt"):
            path.write_text(fill(path.read_text(encoding="utf-8"), values), encoding="utf-8", newline="\n")
    write_manifest(mod_dir, values)
    print(f"created {mod_dir.relative_to(ROOT).as_posix()}/")
    if args.origin == "rewrite":
        print("  rewrite: add who made the original to \"credits\" in mod.json")
    print("  next: write scripts/main.lua, fill README.md, then `python tools/check.py`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
