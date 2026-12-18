"""Publishes a GitHub release for every mod whose current version has none yet.

The version is the one in scripts/main.lua; the tag is `<game>/<Mod>/v<version>`. So releasing
is: bump VERSION, write the CHANGELOG section, merge to main - the release workflow does the rest.
A version already released is skipped, so running it again changes nothing.

  python tools/release.py            plan: what would be released (no GitHub access needed
                                     beyond `gh release view`)
  python tools/release.py --publish  package and create the releases (needs `gh` and GH_TOKEN;
                                     GITHUB_SHA is the commit the new tags point at)

Each release: the three zips of tools/package.py, a SHA256SUMS file, and notes made of the
CHANGELOG section plus install instructions. Stdlib + the `gh` CLI.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from package import package
from repo import DIST, PAGES_URL, REPO_URL, Mod, all_mods


def gh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=check)


def released(mod: Mod) -> bool:
    result = gh("release", "view", mod.tag, "--json", "tagName", check=False)
    if result.returncode == 0:
        return True
    if "release not found" in (result.stderr + result.stdout).lower():
        return False
    raise SystemExit(f"gh release view {mod.tag} failed: {result.stderr.strip()}")


def notes(mod: Mod) -> str:
    game = mod.game
    assets = mod.asset_names()
    root = game.data.get("install_root", "the folder that contains Binaries/")
    linux_notes = game.data.get("linux", {}).get("notes", "")
    page = f"{PAGES_URL}/mods/{game.slug}/{mod.name}/"
    parts = [
        f"**{game.title}** · {mod.data.get('summary', '')}",
        "",
        mod.changelog_section() or "_No changelog entry._",
        "",
        "### Install",
        "",
        "| zip | how to install |",
        "|---|---|",
        f"| `{assets['linux']}` | Linux server: extract into {root} |",
        f"| `{assets['windows']}` | Windows: extract into {root} |",
        f"| `{assets['mods']}` | by hand, into the `Mods/` folder of UE4SS |",
        "",
        "```bash",
        f"unzip -o {assets['linux']} -d <the folder that contains Binaries/>",
        "```",
        "",
        "UE4SS must be installed first: the [official release](https://github.com/UE4SS-RE/RE-UE4SS/releases) "
        "on Windows, a `linux-*` release of [ocristopfer/RE-UE4SS](https://github.com/ocristopfer/RE-UE4SS/releases)"
        " on a Linux server.",
    ]
    if linux_notes:
        parts += ["", f"**Linux:** {linux_notes}"]
    parts += ["", f"Mod page: {page} · Source: {REPO_URL}/tree/{mod.tag}/{mod.rel}"]
    return "\n".join(parts) + "\n"


def checksums(files: list[Path], target: Path) -> Path:
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in files]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return target


def publish(mod: Mod) -> None:
    zips = package(mod)
    sums = checksums(zips, DIST / f"{mod.base}-SHA256SUMS.txt")
    notes_file = DIST / f"{mod.base}-notes.md"
    notes_file.write_text(notes(mod), encoding="utf-8", newline="\n")
    args = ["release", "create", mod.tag, *map(str, zips), str(sums),
            "--title", f"{mod.game.title} · {mod.data.get('title', mod.name)} {mod.version}",
            "--notes-file", str(notes_file), "--latest=false"]
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        args += ["--target", sha]
    result = gh(*args, check=False)
    if result.returncode != 0:
        raise SystemExit(f"gh release create {mod.tag} failed: {result.stderr.strip()}")
    print(f"released {mod.tag}: {result.stdout.strip()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--publish", action="store_true", help="create the missing releases")
    args = parser.parse_args()
    pending = [mod for mod in all_mods() if mod.version and not released(mod)]
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    for mod in pending:
        if args.publish:
            publish(mod)
        else:
            print(f"would release {mod.tag}")
    if not pending:
        print("every mod's current version is already released")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("### Releases\n\n" + ("".join(f"- `{m.tag}`\n" for m in pending) or "nothing new\n"))
    print(json.dumps([m.tag for m in pending]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
