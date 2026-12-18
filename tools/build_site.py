"""Builds the GitHub Pages site in _site/ from the games, the mods and the docs.

  python tools/build_site.py [--releases releases.jsonl] [--out _site]

Pages: the mod list (index), one page per mod (README, config, changelog, downloads), the
install guide (docs/install.md), the migration guide (docs/migrating.md) and CONTRIBUTING.md;
plus mods.json, a machine-readable index of every mod and its downloads.

--releases is the output of `gh api --paginate repos/<repo>/releases --jq '.[]'` (one release
per line): with it, the download links are the real assets and each mod page lists its older
versions; without it (a local preview) the links are built from the tag names.

Needs the `markdown` package (tools/requirements-site.txt); the rest is stdlib.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path
from string import Template
from urllib.parse import quote

import markdown

from repo import PAGES_URL, REPO_URL, ROOT, Game, Mod, games, mods_of, semver_key

SITE = ROOT / "site"
# Repository files that are a page of the site: links between them stay on the site.
DOC_PAGES = {
    "docs/install.md": "install/",
    "docs/migrating.md": "migrating/",
    "CONTRIBUTING.md": "contributing/",
    "README.md": "",
}
STATUS_LABEL = {"tested": "tested", "untested": "not tested yet", "broken": "broken"}
SIDE_LABEL = {"server": "server", "client": "client", "both": "server + clients"}
e = html.escape


def commit() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "main"


def depth_of(rel: str) -> int:
    """How many folders below the site root the page `rel` (served as rel/index.html) is."""
    return rel.count("/") + 1 if rel else 0


def credit(entry: dict) -> str:
    who = e(entry.get("who", ""))
    if entry.get("url"):
        who = f'<a href="{e(entry["url"])}">{who}</a>'
    return who + (": " + e(entry["what"]) if entry.get("what") else "")


class Site:
    def __init__(self, out: Path, releases: list[dict]):
        self.out = out
        self.sha = commit()
        self.layout = Template((SITE / "layout.html").read_text(encoding="utf-8"))
        self.releases = {r["tag_name"]: r for r in releases if not r.get("draft")}
        self.md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"],
                                    extension_configs={"toc": {"permalink": False}})

    # --- helpers ---------------------------------------------------------------------------

    def page(self, rel: str, title: str, description: str, content: str) -> None:
        root = "../" * depth_of(rel)
        text = self.layout.substitute(title=e(title), description=e(description), root=root, content=content,
                                      repo=REPO_URL, commit=self.sha, commit_short=self.sha[:7])
        target = self.out / rel / "index.html" if rel else self.out / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")

    def render(self, text: str, source: str, page_rel: str, drop_h1: bool = True) -> str:
        """Markdown of repository file `source` as HTML for the page at `page_rel`."""
        self.md.reset()
        body = self.md.convert(text)
        if drop_h1:
            body = re.sub(r"^\s*<h1[^>]*>.*?</h1>\s*", "", body, count=1, flags=re.S)
        depth = depth_of(page_rel)
        base = posixpath.dirname(source)

        def fix(match: re.Match) -> str:
            attr, url = match.group(1), html.unescape(match.group(2))
            if re.match(r"^[a-z][a-z0-9+.-]*:|^#|^//", url, re.I):
                return match.group(0)
            path, _, anchor = url.partition("#")
            target = posixpath.normpath(posixpath.join(base, path)) if path else source
            if target in DOC_PAGES:
                new = "../" * depth + DOC_PAGES[target]
            else:
                kind = "tree" if not posixpath.splitext(target)[1] else "blob"
                new = f"{REPO_URL}/{kind}/main/{quote(target)}"
            new = new + ("#" + anchor if anchor else "")
            return f'{attr}="{e(new or "./")}"'

        return re.sub(r'(href|src)="([^"]*)"', fix, body)

    def assets_of(self, mod: Mod, tag: str | None = None) -> dict[str, dict]:
        """flavour -> {name, url, size}; real assets when the release is known."""
        tag = tag or mod.tag
        names = mod.asset_names() if tag == mod.tag else None
        release = self.releases.get(tag)
        found = {}
        if release:
            for asset in release.get("assets", []):
                name = asset["name"]
                flavour = "linux" if name.endswith("-linux.zip") else "windows" if name.endswith("-windows.zip") \
                    else "mods" if name.endswith(".zip") else None
                if flavour:
                    found[flavour] = {"name": name, "url": asset["browser_download_url"], "size": asset["size"]}
        elif names:
            for flavour, name in names.items():
                found[flavour] = {"name": name, "url": f"{REPO_URL}/releases/download/{tag}/{name}", "size": None}
        return found

    def history(self, mod: Mod) -> list[dict]:
        """Released versions of the mod, newest first."""
        out = []
        for tag, release in self.releases.items():
            if tag.startswith(mod.tag_prefix):
                version = tag[len(mod.tag_prefix):]
                if re.fullmatch(r"\d+\.\d+\.\d+", version):
                    out.append({"version": version, "tag": tag, "url": release["html_url"],
                                "date": (release.get("published_at") or "")[:10]})
        return sorted(out, key=lambda r: semver_key(r["version"]), reverse=True)

    # --- pages -----------------------------------------------------------------------------

    @staticmethod
    def badges(mod: Mod) -> str:
        platforms = mod.data.get("platforms", {})
        parts = [f'<span class="badge version">v{e(mod.version or "?")}</span>']
        for platform, label in (("linux", "Linux"), ("windows", "Windows")):
            status = platforms.get(platform, "untested")
            parts.append(f'<span class="badge {e(status)}" title="{e(label)}: {e(STATUS_LABEL.get(status, status))}">'
                         f'{label}: {e(STATUS_LABEL.get(status, status))}</span>')
        side = mod.data.get("side", "server")
        parts.append(f'<span class="badge">{e(SIDE_LABEL.get(side, side))}</span>')
        return '<div class="badges">' + "".join(parts) + "</div>"

    def card(self, mod: Mod) -> str:
        data = mod.data
        text = " ".join([data.get("title", mod.name), mod.name, data.get("summary", ""), mod.game.title,
                         mod.game.slug, *data.get("tags", [])]).lower()
        platforms = data.get("platforms", {})
        assets = self.assets_of(mod)
        link = f"mods/{mod.game.slug}/{mod.name}/"
        buttons = [f'<a class="btn" href="{link}">Details</a>']
        if "linux" in assets:
            buttons.insert(0, f'<a class="btn primary" href="{e(assets["linux"]["url"])}">Linux zip</a>')
        if "windows" in assets:
            buttons.insert(1, f'<a class="btn" href="{e(assets["windows"]["url"])}">Windows zip</a>')
        return (f'<article class="card" data-text="{e(text)}" data-linux="{e(platforms.get("linux", ""))}" '
                f'data-windows="{e(platforms.get("windows", ""))}">'
                f'<h4><a href="{link}">{e(data.get("title", mod.name))}</a></h4>'
                f'{self.badges(mod)}<p>{e(data.get("summary", ""))}</p>'
                f'<div class="actions">{"".join(buttons)}</div></article>')

    def index(self, catalog: list[tuple[Game, list[Mod]]]) -> None:
        count = sum(len(mods) for _, mods in catalog)
        sections = []
        for game, mods in catalog:
            if not mods:
                continue
            engine = game.data.get("engine", "")
            linux = "Linux dedicated server" if game.data.get("linux", {}).get("server") else ""
            meta = " · ".join(x for x in (engine, linux) if x)
            sections.append(f'<section class="game" id="{e(game.slug)}"><div class="game-head">'
                            f'<h3>{e(game.title)}</h3><span>{e(meta)}</span></div>'
                            f'<div class="cards">{"".join(self.card(m) for m in mods)}</div></section>')
        content = f"""
<section class="hero">
  <h1>UE4SS Lua mods for Windows and Linux servers</h1>
  <p>Unreal game mods written in Lua for UE4SS. The same files run on Windows and on Linux dedicated
  servers, where Windows-only <code>.dll</code> mods cannot load. {count} mod(s) for {len([c for c in catalog if c[1]])} game(s).</p>
  <ol class="steps">
    <li><strong>Install UE4SS</strong><span>The <a href="https://github.com/UE4SS-RE/RE-UE4SS/releases">official
      release</a> on Windows, a <code>linux-*</code> release of
      <a href="https://github.com/ocristopfer/RE-UE4SS/releases">ocristopfer/RE-UE4SS</a> on a Linux server.</span></li>
    <li><strong>Download the zip</strong><span>The <code>-linux</code> or <code>-windows</code> zip of the mod,
      from its page or its GitHub release.</span></li>
    <li><strong>Extract it into the game</strong><span>Into the folder that contains <code>Binaries/</code>: the mod
      lands in <code>ue4ss/Mods/</code>, already enabled. <a href="install/">Details</a>.</span></li>
  </ol>
  <p class="note">Have a Lua mod that only runs on Windows? <a href="migrating/">Migrate it</a>: one command fixes the
  mechanical parts and lists what is left.</p>
</section>
<div class="toolbar" id="mods">
  <h2>Mods</h2>
  <input id="search" type="search" placeholder="Search mods, games, tags" aria-label="Search mods">
  <select id="platform" aria-label="Platform">
    <option value="">Any platform</option>
    <option value="linux">Tested on Linux</option>
    <option value="windows">Tested on Windows</option>
  </select>
</div>
{"".join(sections) or '<p class="empty">No mods yet.</p>'}
<p class="empty" id="empty" hidden>No mod matches.</p>
"""
        self.page("", "ue4ss-mods · Lua mods for Windows and Linux servers",
                  "UE4SS Lua mods that run on Windows and on Linux dedicated servers.", content)

    def mod_page(self, mod: Mod) -> None:
        data, game = mod.data, mod.game
        rel = f"mods/{game.slug}/{mod.name}"
        assets = self.assets_of(mod)
        labels = {"linux": "Linux server", "windows": "Windows", "mods": "Plain (into Mods/)"}
        downloads = "".join(
            f'<a class="btn{" primary" if flavour == "linux" else ""}" href="{e(a["url"])}">{labels[flavour]}'
            f'<small>{e(f"{a["size"] / 1024:.0f} KB" if a["size"] else ".zip")}</small></a>'
            for flavour in ("linux", "windows", "mods") if (a := assets.get(flavour)))
        released = mod.tag in self.releases
        if not released and self.releases:
            downloads = '<p class="empty">This version is not released yet.</p>'
        root = game.data.get("install_root", "the folder that contains Binaries/")
        linux_zip = assets.get("linux", {}).get("name", f"{mod.base}-linux.zip")
        install = (f"<p>Extract into {e(root)}:</p><pre><code>unzip -o {e(linux_zip)} -d &lt;folder with Binaries/&gt;"
                   f"</code></pre><p>Mods land in <code>{e(game.mods_dir('linux'))}/</code> (Linux) or "
                   f"<code>{e(game.mods_dir('windows'))}/</code> (Windows), enabled by <code>enabled.txt</code>. "
                   f'UE4SS must be installed first: <a href="../../../install/">install guide</a>.</p>')
        linux_notes = game.data.get("linux", {}).get("notes")
        if linux_notes:
            install += f'<p class="note"><strong>Linux:</strong> {e(linux_notes)}</p>'

        credits = "".join(f"<li>{credit(c)}</li>" for c in data.get("credits", []))
        origin = {"original": "original mod", "rewrite": "own code, same effect as another mod",
                  "port": "existing Lua mod, migrated"}.get(data.get("origin", ""), "")
        history = self.history(mod)
        older = "".join(f'<li><a href="{e(h["url"])}">v{e(h["version"])}</a> <small>{e(h["date"])}</small></li>'
                        for h in history[:8])

        readme = mod.path / "README.md"
        body = self.render(readme.read_text(encoding="utf-8"), f"{mod.rel}/README.md", rel) if readme.exists() else ""
        config_files = sorted(p for p in (mod.path / "Config").glob("*") if p.is_file()) if (mod.path / "Config").is_dir() else []
        config = "".join(f"<h2>{e(p.name)}</h2><pre><code>{e(p.read_text(encoding='utf-8'))}</code></pre>"
                         for p in config_files)
        changelog = mod.path / "CHANGELOG.md"
        changes = ""
        if changelog.exists():
            text = re.sub(r"^# .*\n", "", changelog.read_text(encoding="utf-8"), count=1)
            changes = "<h2>Changelog</h2>" + self.render(text.replace("\n## ", "\n### "), f"{mod.rel}/CHANGELOG.md",
                                                          rel, drop_h1=False)
        content = f"""
<section class="mod-head">
  <div class="crumbs"><a href="../../../">Mods</a> / <a href="../../../#{e(game.slug)}">{e(game.title)}</a></div>
  <h1>{e(data.get("title", mod.name))}</h1>
  <p class="lede">{e(data.get("summary", ""))}</p>
  {self.badges(mod)}
</section>
<div class="layout">
  <div class="prose">{body}{config}{changes}</div>
  <aside class="side">
    <div class="panel"><h2>Download v{e(mod.version or "?")}</h2>{downloads}</div>
    <div class="panel"><h2>Install</h2>{install}</div>
    <div class="panel"><h2>About</h2><dl>
      <dt>Game</dt><dd>{e(game.title)}</dd>
      <dt>Folder</dt><dd><code>{e(mod.name)}</code></dd>
      <dt>Origin</dt><dd>{e(origin)}</dd>
      <dt>License</dt><dd>{e(str(data.get("license", "")))}</dd>
      <dt>Source</dt><dd><a href="{REPO_URL}/tree/main/{quote(mod.rel)}">GitHub</a></dd>
    </dl>{f"<h2 style='margin-top:14px'>Credits</h2><ul>{credits}</ul>" if credits else ""}</div>
    {f'<div class="panel"><h2>Releases</h2><ul>{older}</ul></div>' if older else ""}
  </aside>
</div>
"""
        self.page(rel, f"{data.get('title', mod.name)} · {game.title} · ue4ss-mods", data.get("summary", ""), content)

    def doc_page(self, source: str) -> None:
        path = ROOT / source
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, re.M)
        rel = DOC_PAGES[source].rstrip("/")
        body = self.render(text, source, rel, drop_h1=False)
        self.page(rel, f"{title.group(1) if title else rel} · ue4ss-mods", "", f'<div class="prose" style="padding-top:28px">{body}</div>')

    def catalog_json(self, catalog: list[tuple[Game, list[Mod]]]) -> None:
        index = {"generated_from": self.sha, "site": PAGES_URL, "games": []}
        for game, mods in catalog:
            index["games"].append({
                "slug": game.slug, "name": game.title, "engine": game.data.get("engine"),
                "mods_dir": {p: game.mods_dir(p) for p in ("windows", "linux")},
                "mods": [{
                    "name": m.name, "title": m.data.get("title", m.name), "summary": m.data.get("summary"),
                    "version": m.version, "tag": m.tag, "side": m.data.get("side"),
                    "platforms": m.data.get("platforms"), "origin": m.data.get("origin"),
                    "license": m.data.get("license"), "credits": m.data.get("credits", []),
                    "tags": m.data.get("tags", []), "page": f"{PAGES_URL}/mods/{game.slug}/{m.name}/",
                    "downloads": {k: v["url"] for k, v in self.assets_of(m).items()},
                    "released": m.tag in self.releases,
                } for m in mods],
            })
        (self.out / "mods.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n",
                                            encoding="utf-8", newline="\n")

    def build(self) -> None:
        if self.out.exists():
            shutil.rmtree(self.out)
        shutil.copytree(SITE / "assets", self.out / "assets")
        (self.out / ".nojekyll").write_text("", encoding="utf-8")
        catalog = [(game, mods_of(game)) for game in games()]
        self.index(catalog)
        for _, mods in catalog:
            for mod in mods:
                self.mod_page(mod)
        for source in DOC_PAGES:
            if DOC_PAGES[source] and (ROOT / source).exists():
                self.doc_page(source)
        self.catalog_json(catalog)


def load_releases(path: Path | None) -> list[dict]:
    if not path:
        return []
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--releases", type=Path, help="releases, one JSON object per line (gh api --jq '.[]')")
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    args = parser.parse_args()
    Site(args.out.resolve(), load_releases(args.releases)).build()
    print(f"site built in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
