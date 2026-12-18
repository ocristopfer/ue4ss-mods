"""Runs the template mod (templates/lua-mod/scripts/main.lua) in a real Lua 5.4, with UE4SS's
functions stubbed, against good and bad config.lua files: the config loader must never break the
mod, and a config must not be able to run code.

  pip install -r tests/requirements.txt
  python -m unittest discover tests
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from lupa import lua54

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "lua-mod"

STUBS = """
LOG, NOTIFIED, GAME_THREAD = {}, 0, 0
print = function(msg) LOG[#LOG + 1] = msg end
ExecuteInGameThread = function(fn) GAME_THREAD = GAME_THREAD + 1 end
ExecuteWithDelay = function(ms, fn) end
NotifyOnNewObject = function(class, fn) NOTIFIED = NOTIFIED + 1 end
StaticFindObject = function() return nil end
ForEachUObject = function() end
"""


class TemplateConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue4ss-template-"))
        self.mod = self.tmp / "TestMod"
        shutil.copytree(TEMPLATE, self.mod)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_mod(self, config: str | bytes | None) -> tuple[str, int]:
        if config is not None:
            data = config.encode("utf-8") if isinstance(config, str) else config
            (self.mod / "Config" / "config.lua").write_bytes(data)
        lua = lua54.LuaRuntime()
        lua.execute(STUBS)
        lua.globals().MAIN = str(self.mod / "scripts" / "main.lua")
        lua.execute("dofile(MAIN)")
        g = lua.globals()
        return "".join(g.LOG[i] for i in range(1, len(g.LOG) + 1)), g.NOTIFIED

    def test_no_config_uses_defaults(self) -> None:
        log, notified = self.run_mod(None)
        self.assertIn("no Config/config.lua: defaults", log)
        self.assertEqual(notified, 1)

    def test_example_is_a_valid_config(self) -> None:
        example = (TEMPLATE / "Config" / "config.example.lua").read_text(encoding="utf-8")
        log, notified = self.run_mod(example)
        self.assertNotIn("unknown setting", log)
        self.assertNotIn("keeping the default", log)
        self.assertNotIn("not loaded", log)
        self.assertEqual(notified, 1)

    def test_assignments(self) -> None:
        log, _ = self.run_mod("Multiplier = 3.5\nClasses = { BP_A_C = 10 }\n")
        self.assertIn("Classes={...}, Multiplier=3.5", log)

    def test_returned_table(self) -> None:
        log, _ = self.run_mod("return { Multiplier = 4 }")
        self.assertIn("Multiplier=4", log)

    def test_wrong_type_keeps_default(self) -> None:
        log, notified = self.run_mod('Multiplier = "lots"')
        self.assertIn("Multiplier must be a number, got string - keeping the default 2.0", log)
        self.assertEqual(notified, 1)

    def test_out_of_range_keeps_default(self) -> None:
        log, _ = self.run_mod("Multiplier = 1000")
        self.assertIn("Multiplier = 1000 outside 0.1..100", log)

    def test_unknown_key_is_reported(self) -> None:
        log, _ = self.run_mod("Multipler = 3")
        self.assertIn('unknown setting "Multipler" ignored', log)

    def test_syntax_error_uses_defaults(self) -> None:
        log, notified = self.run_mod("Multiplier = = 3")
        self.assertIn("config.lua not loaded, using defaults", log)
        self.assertEqual(notified, 1)

    def test_sandbox_has_no_os_or_io(self) -> None:
        for code in ('os.execute("echo pwned")', 'io.open("x", "w")', 'require("os")', "print(1)"):
            log, notified = self.run_mod(code)
            self.assertIn("config.lua failed, using defaults", log, code)
            self.assertEqual(notified, 1, code)

    def test_bytecode_is_refused(self) -> None:
        log, _ = self.run_mod(b"\x1bLua\x54\x00garbage")
        self.assertIn("config.lua not loaded", log)

    def test_bom_and_crlf_from_windows_editors(self) -> None:
        log, _ = self.run_mod(b"\xef\xbb\xbfMultiplier = 5\r\nEnabled = true\r\n")
        self.assertIn("Enabled=true, Multiplier=5", log)

    def test_disabled_stops_the_mod(self) -> None:
        log, notified = self.run_mod("Enabled = false")
        self.assertIn("disabled in config.lua", log)
        self.assertEqual(notified, 0)


if __name__ == "__main__":
    unittest.main()
