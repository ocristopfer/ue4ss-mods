"""Checks every game and mod of the repository; CI runs it on each pull request.

- game.json: present, with a name; "mods_dir" (when given) has windows/linux.
- mod.json: present; name = folder; title, summary, side, platforms, origin and license valid;
  credits when the mod is a rewrite or a port of someone else's.
- the mod: lowercase `scripts/main.lua` with `local VERSION = "x.y.z"`, enabled.txt, README.md,
  and a `## x.y.z` section in CHANGELOG.md for that version.
- the version never goes back: it is not lower than the newest `<game>/<Mod>/v*` tag.
- the portability checker (tools/portability.py): errors fail, warnings are shown.

  python tools/check.py
Exit code 1 on any error. Stdlib only.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import portability
from repo import (MOD_NAME_RE, ORIGINS, ROOT, SEMVER_RE, SIDES, SLUG_RE, STATUSES, Game, Mod, games,
                  mods_of, semver_key)

IN_ACTIONS = os.environ.get("GITHUB_ACTIONS") == "true"


class Report:
    def __init__(self) -> None:
        self.errors = 0
        self.warnings = 0

    def error(self, path: Path, message: str) -> None:
        self.errors += 1
        rel = path.relative_to(ROOT).as_posix()
        print(f"::error file={rel}::{message}" if IN_ACTIONS else f"{rel}: error: {message}")

    def finding(self, finding: portability.Finding) -> None:
        if finding.severity == portability.ERROR:
            self.errors += 1
        else:
            self.warnings += 1
        print(portability.annotate(finding, ROOT) if IN_ACTIONS else finding.format(ROOT))


def released_versions(mod: Mod) -> list[str]:
    try:
        out = subprocess.run(["git", "tag", "--list", f"{mod.tag_prefix}*"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    versions = [line[len(mod.tag_prefix):] for line in out.split()]
    return sorted((v for v in versions if SEMVER_RE.match(v)), key=semver_key)


def check_game(game: Game, report: Report) -> None:
    if not SLUG_RE.match(game.slug):
        report.error(game.path, f"game folder `{game.slug}`: use lowercase letters, digits and dashes")
    if not (game.path / "game.json").exists():
        report.error(game.path, "no game.json (see templates/game.json)")
        return
    if not game.data.get("name"):
        report.error(game.path / "game.json", "\"name\" is missing")
    mods_dir = game.data.get("mods_dir")
    if mods_dir is not None and not (isinstance(mods_dir, dict) and set(mods_dir) <= {"windows", "linux"}):
        report.error(game.path / "game.json", "\"mods_dir\" must be {\"windows\": \"...\", \"linux\": \"...\"}")


def check_manifest(mod: Mod, report: Report) -> None:
    manifest = mod.path / "mod.json"
    data = mod.data
    if not manifest.exists():
        report.error(mod.path, "no mod.json (see templates/lua-mod/mod.json)")
        return
    if data.get("name") != mod.name:
        report.error(manifest, f"\"name\" must be the folder name, `{mod.name}`")
    for key in ("title", "summary"):
        if not data.get(key):
            report.error(manifest, f"\"{key}\" is missing")
    if data.get("side") not in SIDES:
        report.error(manifest, f"\"side\" must be one of {', '.join(SIDES)}")
    platforms = data.get("platforms", {})
    for platform in ("linux", "windows"):
        if platforms.get(platform) not in STATUSES:
            report.error(manifest, f"\"platforms\".\"{platform}\" must be one of {', '.join(STATUSES)}")
    if data.get("origin") not in ORIGINS:
        report.error(manifest, f"\"origin\" must be one of {', '.join(ORIGINS)}")
    license_id = str(data.get("license", ""))
    if not license_id or license_id.upper() == "UNKNOWN":
        report.error(manifest, "\"license\" is missing: for a port, confirm the original author allows "
                               "redistribution and name the license (SPDX id), or rewrite the mod")
    if data.get("origin") in ("rewrite", "port") and not data.get("credits"):
        report.error(manifest, "\"credits\" is required for a rewrite or a port: who made the original")


def check_mod(mod: Mod, report: Report) -> None:
    if not MOD_NAME_RE.match(mod.name):
        report.error(mod.path, f"mod folder `{mod.name}`: letters, digits, `_` and `-` only")
    check_manifest(mod, report)
    main_lua = mod.path / "scripts" / "main.lua"
    if not main_lua.exists():
        report.error(mod.path, "no scripts/main.lua (lowercase `scripts`)")
    elif not mod.version:
        report.error(main_lua, "no `local VERSION = \"x.y.z\"` line")
    for name in ("enabled.txt", "README.md", "CHANGELOG.md"):
        if not (mod.path / name).exists():
            report.error(mod.path, f"no {name}")
    if mod.version and (mod.path / "CHANGELOG.md").exists() and not mod.changelog_section():
        report.error(mod.path / "CHANGELOG.md", f"no `## {mod.version}` section (with what changed)")
    if mod.version:
        released = released_versions(mod)
        if released and semver_key(mod.version) < semver_key(released[-1]):
            report.error(main_lua, f"version {mod.version} is lower than the released {released[-1]}")
    for finding in portability.check(mod.path):
        report.finding(finding)


def main() -> int:
    report = Report()
    count = 0
    for game in games():
        check_game(game, report)
        for mod in mods_of(game):
            check_mod(mod, report)
            count += 1
    print(f"{count} mod(s): {report.errors} error(s), {report.warnings} warning(s)")
    return 1 if report.errors or not count else 0


if __name__ == "__main__":
    sys.exit(main())
