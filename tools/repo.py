"""What the other tools share: where games and mods live, their manifests and versions.

Layout:

  games/<game>/game.json                  the game (name, where UE4SS keeps its mods, notes)
  games/<game>/<Mod>/                     exactly the folder that goes into .../ue4ss/Mods/
  games/<game>/<Mod>/mod.json             the mod's manifest (not packaged)
  games/<game>/<Mod>/scripts/main.lua     `local VERSION = "x.y.z"`: the mod's version

A folder starting with a dot (`.testbed`) is never a game or a mod. Stdlib only.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAMES = ROOT / "games"
DIST = ROOT / "dist"
REPO_URL = "https://github.com/ocristopfer/ue4ss-mods"
PAGES_URL = "https://ocristopfer.github.io/ue4ss-mods"

VERSION_RE = re.compile(r'^local VERSION = "(\d+\.\d+\.\d+)"', re.MULTILINE)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MOD_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

# Where UE4SS looks for mods, relative to the game folder that holds Binaries/. The official
# Windows release (3.x) and the Linux build of ocristopfer/RE-UE4SS both use ue4ss/Mods; a game
# can override it in game.json ("mods_dir").
DEFAULT_MODS_DIR = {
    "windows": "Binaries/Win64/ue4ss/Mods",
    "linux": "Binaries/Linux/ue4ss/Mods",
}
SIDES = ("server", "client", "both")
STATUSES = ("tested", "untested", "broken")
ORIGINS = ("original", "rewrite", "port")
# Files of the mod folder that are not part of the installed mod: repository metadata, and the
# server owner's own settings (the zip ships Config/config.example.lua, so an update never
# overwrites a config.lua).
NOT_PACKAGED = {"mod.json", "Config/config.lua"}


@dataclass
class Game:
    slug: str
    path: Path
    data: dict = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.data.get("name", self.slug)

    def mods_dir(self, platform: str) -> str:
        return self.data.get("mods_dir", {}).get(platform, DEFAULT_MODS_DIR[platform]).strip("/")


@dataclass
class Mod:
    game: Game
    name: str
    path: Path
    data: dict = field(default_factory=dict)
    version: str | None = None

    @property
    def tag(self) -> str:
        return f"{self.game.slug}/{self.name}/v{self.version}"

    @property
    def tag_prefix(self) -> str:
        return f"{self.game.slug}/{self.name}/v"

    @property
    def base(self) -> str:
        return f"{self.game.slug}-{self.name}-{self.version}"

    @property
    def rel(self) -> str:
        return self.path.relative_to(ROOT).as_posix()

    def asset_names(self) -> dict[str, str]:
        """Zip of each flavour: "" goes into Mods/ by hand, the others are drop-in."""
        return {
            "mods": f"{self.base}.zip",
            "windows": f"{self.base}-windows.zip",
            "linux": f"{self.base}-linux.zip",
        }

    def files(self) -> list[Path]:
        return [
            path
            for path in sorted(self.path.rglob("*"))
            if path.is_file()
            and not any(part.startswith(".") for part in path.relative_to(self.path).parts)
            and path.relative_to(self.path).as_posix() not in NOT_PACKAGED
        ]

    def changelog_section(self, version: str | None = None) -> str:
        """The `## <version>` section of CHANGELOG.md, without its heading."""
        changelog = self.path / "CHANGELOG.md"
        if not changelog.exists():
            return ""
        wanted = version or self.version
        lines, inside = [], False
        for line in changelog.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                if inside:
                    break
                inside = line[3:].strip().split()[0].lstrip("v") == wanted
                continue
            if inside:
                lines.append(line)
        return "\n".join(lines).strip()


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def version_in(main_lua: Path) -> str | None:
    if not main_lua.exists():
        return None
    found = VERSION_RE.search(main_lua.read_text(encoding="utf-8", errors="replace"))
    return found.group(1) if found else None


def main_lua_of(mod_dir: Path) -> Path:
    """scripts/main.lua, or whatever case the folder has (the checker flags a wrong one)."""
    for child in mod_dir.iterdir() if mod_dir.is_dir() else ():
        if child.is_dir() and child.name.lower() == "scripts":
            return child / "main.lua"
    return mod_dir / "scripts" / "main.lua"


def games() -> list[Game]:
    if not GAMES.is_dir():
        return []
    return [
        Game(path.name, path, read_json(path / "game.json"))
        for path in sorted(GAMES.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    ]


def mods_of(game: Game) -> list[Mod]:
    found = []
    for path in sorted(game.path.iterdir()):
        if not path.is_dir() or path.name.startswith("."):
            continue
        found.append(Mod(game, path.name, path, read_json(path / "mod.json"), version_in(main_lua_of(path))))
    return found


def all_mods() -> list[Mod]:
    return [mod for game in games() for mod in mods_of(game)]


def semver_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))
