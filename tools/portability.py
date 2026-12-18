"""Finds what makes a UE4SS Lua mod written on Windows fail on a Linux dedicated server.

The Lua is the same on both (UE4SS embeds Lua 5.4 on Windows and on the Linux build of
ocristopfer/RE-UE4SS); what changes is the machine around it:

- the file system is case-sensitive: `Scripts/` is not `scripts/`, `require("Utils")` does not
  load `utils.lua`, and the Linux loader only discovers a mod whose folder is lowercase `scripts`;
- `\\` is not a path separator, there are no drive letters, %APPDATA% or cmd.exe;
- the working directory of the server process is not the ue4ss folder;
- a dedicated server has no keyboard, no screen and no local player.

  python tools/portability.py games/dragonwilds/AdditionalStorageSlotsLua
  python tools/portability.py path/to/SomeWindowsMod

A finding can be silenced for one line with a comment on that line or on the line above:
`-- portability: ignore P008` (several ids separated by commas).
Exit code 1 when there is an error. Stdlib only.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ERROR, WARNING = "error", "warning"


@dataclass
class Finding:
    rule: str
    severity: str
    path: Path
    line: int
    message: str

    def format(self, base: Path | None = None) -> str:
        shown = self.path
        if base:
            try:
                shown = self.path.relative_to(base)
            except ValueError:
                pass
        where = f"{shown.as_posix()}:{self.line}" if self.line else shown.as_posix()
        return f"{where}: {self.severity} {self.rule}: {self.message}"


# --- a small Lua tokenizer: strings and code, with the comments kept apart -------------------

@dataclass
class Token:
    kind: str  # "name", "string", "comment", "op"
    value: str
    line: int


_LONG_OPEN = re.compile(r"\[(=*)\[")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMERIC_ESCAPE = re.compile(r"\\(\d{1,3}|x[0-9A-Fa-f]{2}|u\{[0-9A-Fa-f]+\}|z\s*)")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "a": "\a", "b": "\b",
            "f": "\f", "v": "\v", "\n": "\n"}


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    i, line, n = 0, 1, len(source)
    while i < n:
        c = source[i]
        if c == "\n":
            line += 1
            i += 1
        elif c.isspace():
            i += 1
        elif source.startswith("--", i):
            long = _LONG_OPEN.match(source, i + 2)
            if long:
                close = "]" + long.group(1) + "]"
                end = source.find(close, long.end())
                end = n if end < 0 else end + len(close)
            else:
                end = source.find("\n", i)
                end = n if end < 0 else end
            text = source[i:end]
            tokens.append(Token("comment", text, line))
            line += text.count("\n")
            i = end
        elif c in "\"'":
            j, value = i + 1, []
            while j < n and source[j] != c and source[j] != "\n":
                if source[j] == "\\" and j + 1 < n:
                    # \ddd, \xXX, \u{XXX} and \z stand for other characters: never a path separator.
                    numeric = _NUMERIC_ESCAPE.match(source, j)
                    if numeric:
                        value.append("�")
                        j = numeric.end()
                    else:
                        value.append(_ESCAPES.get(source[j + 1], "\\" + source[j + 1]))
                        j += 2
                else:
                    value.append(source[j])
                    j += 1
            tokens.append(Token("string", "".join(value), line))
            i = j + 1
        elif c == "[" and _LONG_OPEN.match(source, i):
            long = _LONG_OPEN.match(source, i)
            close = "]" + long.group(1) + "]"
            end = source.find(close, long.end())
            end = n if end < 0 else end
            text = source[long.end():end]
            tokens.append(Token("string", text.lstrip("\n"), line))
            line += source[i:end + len(close)].count("\n")
            i = end + len(close)
        else:
            name = _NAME.match(source, i)
            if name:
                tokens.append(Token("name", name.group(0), line))
                i = name.end()
            else:
                tokens.append(Token("op", c, line))
                i += 1
    return tokens


# --- rules -----------------------------------------------------------------------------------

RULES = {
    "P001": (ERROR, "folder `{name}`: the Linux loader only discovers a mod whose script folder is lowercase "
                    "`scripts` (Windows accepts both): rename it to `scripts`"),
    "P002": (ERROR, "`{call}(\"{module}\")` loads `{actual}` only on Windows (case-insensitive): "
                    "on Linux the name in the call and the file name (`{wanted}`) must match exactly"),
    "P003": (ERROR, "\"{value}\" names `{actual}` with a different case: on Linux the case must match"),
    "P004": (WARNING, "backslash in a path (\"{value}\"): `\\` is not a separator on Linux; use `/` "
                      "(it works on Windows too)"),
    "P005": (ERROR, "Windows-only path or variable (\"{value}\"): there is no drive letter or %APPDATA% "
                    "on a Linux server; build paths from the mod's own folder"),
    "P006": (WARNING, "`{call}` runs a shell command: cmd.exe commands (dir, del, copy, start) do not exist "
                      "on Linux, and a server should not spawn processes"),
    "P007": (ERROR, "`{call}` loads native code: a Windows .dll cannot load on Linux; the effect has to be "
                    "rewritten in Lua"),
    "P008": (WARNING, "`{call}`: a dedicated server has no keyboard (and the Linux build may have input "
                      "disabled); also trigger the action from the game (a hook, a timer, a config value)"),
    "P009": (WARNING, "`{call}`: a dedicated server has no screen or local player; UI code only runs on "
                      "clients"),
    "P010": (WARNING, "\"{value}\" compares a path against a fixed case of the scripts folder: Windows "
                      "UE4SS reports `Scripts`, Linux reports the folder as it is on disk; match without "
                      "case (e.g. `[Ss]cripts`) or go up from the script's own path"),
    "P011": (WARNING, "`{call}(\"{value}\")` opens a path relative to the working directory, which is "
                      "the ue4ss folder on Windows but usually not on a Linux server; build it from the "
                      "script's own path (see templates/lua-mod)"),
    "P012": (WARNING, "{what}: harmless for Lua, but text parsers in the mod (and diffs) see it; save as "
                      "UTF-8 without BOM and LF line endings"),
}

_KEYBIND_CALLS = {"RegisterKeyBind", "IsKeyBindRegistered", "RegisterKeyBindAsync", "IsKeyBindPressed"}
_UI_CALLS = {"CreateWidget", "AddToViewport", "GetHUD", "GetLocalPlayer", "GetFirstLocalPlayerController"}
_SHELL_CALLS = {("os", "execute"), ("io", "popen")}
_NATIVE_CALLS = {("package", "loadlib")}
_OPEN_CALLS = {("io", "open"), ("io", "lines"), ("", "dofile"), ("", "loadfile")}
_IGNORE = re.compile(r"portability:\s*ignore\s+([A-Z0-9,\s]+)")
_WIN_PATH = re.compile(r"(^|[^A-Za-z])[A-Za-z]:[\\/]|%(APPDATA|LOCALAPPDATA|USERPROFILE|PROGRAMFILES|TEMP)%|"
                       r"\\\\\?\\", re.IGNORECASE)
_WIN_ENV = {"APPDATA", "LOCALAPPDATA", "USERPROFILE", "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMROOT",
            "WINDIR", "HOMEDRIVE", "HOMEPATH"}
_SCRIPTS_CASE = re.compile(r"[/\\](scripts|Scripts|SCRIPTS)[/\\]")
_TEXT_EXT = {".lua", ".txt", ".ini", ".json", ".cfg", ".md"}
_FILE_REF = re.compile(r"[\w.\\/-]+\.(lua|txt|ini|json|cfg|csv|dat)$", re.IGNORECASE)


class Checker:
    def __init__(self, mod_dir: Path):
        self.mod_dir = mod_dir
        self.findings: list[Finding] = []
        self.files = [p for p in sorted(mod_dir.rglob("*")) if p.is_file()]
        # lowercase relative path -> actual relative path, to tell a case mismatch from a missing file
        self.by_lower = {p.relative_to(mod_dir).as_posix().lower(): p.relative_to(mod_dir).as_posix()
                         for p in self.files}
        self.names_lower: dict[str, set[str]] = {}
        for p in self.files:
            self.names_lower.setdefault(p.name.lower(), set()).add(p.name)

    def add(self, rule: str, path: Path, line: int, ignored: dict[int, set[str]], **fmt) -> None:
        if rule in ignored.get(line, set()) or rule in ignored.get(line - 1, set()):
            return
        severity, template = RULES[rule]
        self.findings.append(Finding(rule, severity, path, line, template.format(**fmt)))

    def run(self) -> list[Finding]:
        self.check_layout()
        for path in self.files:
            if path.suffix.lower() in _TEXT_EXT:
                self.check_text(path)
            if path.suffix.lower() == ".lua":
                self.check_lua(path)
        return self.findings

    def check_layout(self) -> None:
        for child in sorted(self.mod_dir.iterdir()):
            if child.is_dir() and child.name.lower() == "scripts" and child.name != "scripts":
                self.add("P001", child, 0, {}, name=child.name)
            if child.is_dir() and child.name.lower() == "dlls":
                self.findings.append(Finding("P007", ERROR, child, 0,
                                             "`dlls/` folder: a C++ mod cannot run on Linux; rewrite its effect in Lua"))

    def check_text(self, path: Path) -> None:
        data = path.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            self.add("P012", path, 1, {}, what="UTF-8 BOM")
        if b"\r\n" in data:
            self.add("P012", path, 1, {}, what="CRLF line endings")

    def resolve_module(self, module: str) -> tuple[str | None, str | None]:
        """(actual file, wanted file) when `require(module)` only resolves case-insensitively."""
        # The scripts folder's own case is P001's business: compare only what follows it.
        stem = module.replace(".", "/")
        for candidate in (f"{stem}.lua", f"{stem}/init.lua"):
            for base in ("scripts/", ""):
                actual = self.by_lower.get((base + candidate).lower())
                if actual is not None:
                    tail = actual[len(base):]
                    return (None, None) if tail == candidate else (actual, base + candidate)
        return None, None

    def check_lua(self, path: Path) -> None:
        source = path.read_text(encoding="utf-8", errors="replace")
        tokens = tokenize(source)
        ignored: dict[int, set[str]] = {}
        for tok in tokens:
            if tok.kind == "comment":
                found = _IGNORE.search(tok.value)
                if found:
                    ids = {part.strip() for part in found.group(1).split(",") if part.strip()}
                    ignored.setdefault(tok.line + tok.value.count("\n"), set()).update(ids)
        code = [t for t in tokens if t.kind != "comment"]

        for k, tok in enumerate(code):
            prev = code[k - 1] if k else None
            prev2 = code[k - 2] if k > 1 else None
            nxt = code[k + 1] if k + 1 < len(code) else None
            if tok.kind == "name":
                qualified = (prev2.value if prev and prev.value in ".:" and prev2 and prev2.kind == "name" else "",
                             tok.value)
                called = nxt is not None and (nxt.value in "(\"'{" or nxt.kind == "string")
                if not called:
                    continue
                call = ".".join(p for p in qualified if p)
                if qualified in _SHELL_CALLS:
                    self.add("P006", path, tok.line, ignored, call=call)
                elif qualified in _NATIVE_CALLS:
                    self.add("P007", path, tok.line, ignored, call=call)
                elif tok.value in _KEYBIND_CALLS:
                    self.add("P008", path, tok.line, ignored, call=call)
                elif tok.value in _UI_CALLS:
                    self.add("P009", path, tok.line, ignored, call=call)
                elif qualified == ("os", "getenv"):
                    arg = self.first_string_arg(code, k)
                    if arg and arg.value.upper() in _WIN_ENV:
                        self.add("P005", path, tok.line, ignored, value=arg.value)
                arg = self.first_string_arg(code, k)
                if arg is None:
                    continue
                if tok.value == "require" and not qualified[0]:
                    actual, wanted = self.resolve_module(arg.value)
                    if actual:
                        self.add("P002", path, tok.line, ignored, call="require", module=arg.value,
                                 actual=actual, wanted=wanted)
                    if arg.value.lower().endswith(".dll") or arg.value.lower().endswith(".so"):
                        self.add("P007", path, tok.line, ignored, call=f'require("{arg.value}")')
                elif qualified in _OPEN_CALLS and self.is_relative(arg.value):
                    self.add("P011", path, tok.line, ignored, call=call, value=arg.value)
            elif tok.kind == "string":
                self.check_string(path, tok, ignored)

    @staticmethod
    def first_string_arg(code: list[Token], k: int) -> Token | None:
        nxt = code[k + 1] if k + 1 < len(code) else None
        if nxt is None:
            return None
        if nxt.kind == "string":
            return nxt
        if nxt.value == "(" and k + 2 < len(code) and code[k + 2].kind == "string":
            after = code[k + 3] if k + 3 < len(code) else None
            # A literal alone (`io.open("x")`, `io.open("x", "r")`), not the start of `"a" .. b`.
            if after is None or after.value in "),":
                return code[k + 2]
        return None

    @staticmethod
    def is_relative(value: str) -> bool:
        return bool(value) and not value.startswith(("/", "\\")) and not re.match(r"^[A-Za-z]:", value) \
            and _FILE_REF.search(value) is not None

    def check_string(self, path: Path, tok: Token, ignored: dict[int, set[str]]) -> None:
        # Lua patterns escape with %, not \\: a backslash between name characters is a Windows path.
        value = tok.value
        if _WIN_PATH.search(value):
            self.add("P005", path, tok.line, ignored, value=value)
        elif re.search(r"[\w.]\\[\w.]", value):
            self.add("P004", path, tok.line, ignored, value=value)
        if _SCRIPTS_CASE.search(value):
            self.add("P010", path, tok.line, ignored, value=value)
        if _FILE_REF.search(value) and not re.match(r"^[A-Za-z]:", value):
            ref = value.replace("\\", "/").lstrip("./")
            name = ref.rsplit("/", 1)[-1]
            names = self.names_lower.get(name.lower(), set())
            if names and name not in names:
                self.add("P003", path, tok.line, ignored, value=value, actual=sorted(names)[0])


def check(mod_dir: Path) -> list[Finding]:
    return Checker(mod_dir).run()


def annotate(finding: Finding, base: Path) -> str:
    """A GitHub Actions annotation, so the finding shows on the line in the pull request."""
    rel = finding.path.relative_to(base).as_posix() if finding.path.is_relative_to(base) else finding.path
    level = "error" if finding.severity == ERROR else "warning"
    line = f",line={finding.line}" if finding.line else ""
    return f"::{level} file={rel}{line},title={finding.rule}::{finding.message}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mods", nargs="+", type=Path, help="mod folders (the one that goes into Mods/)")
    args = parser.parse_args()
    errors = 0
    for mod in args.mods:
        for finding in check(mod.resolve()):
            print(finding.format(Path.cwd()))
            errors += finding.severity == ERROR
    return 1 if errors else 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main())
