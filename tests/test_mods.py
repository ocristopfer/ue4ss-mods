"""Every .lua of every mod (and of the template) compiles in Lua 5.4, the version UE4SS embeds.
Only compiled, not run: running needs the game.

  python -m unittest discover tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from lupa import lua54

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from repo import GAMES  # noqa: E402


class LuaSyntax(unittest.TestCase):
    def test_every_lua_compiles(self) -> None:
        lua = lua54.LuaRuntime()
        compile_ = lua.eval("function(src, name) local f, err = load(src, '@' .. name, 't') return err end")
        files = sorted([*GAMES.rglob("*.lua"), *(ROOT / "templates").rglob("*.lua")])
        self.assertTrue(files)
        for path in files:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                source = path.read_bytes().removeprefix(b"\xef\xbb\xbf").decode("utf-8")
                self.assertIsNone(compile_(source, path.relative_to(ROOT).as_posix()))


if __name__ == "__main__":
    unittest.main()
