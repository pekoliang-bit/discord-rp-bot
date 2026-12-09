"""Regression: launch gate must not synchronously block Discord interactions."""
from __future__ import annotations
import ast
import asyncio
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parents[1]


def load_gate():
    tree = ast.parse((BASE / "main.py").read_text(encoding="utf-8"))
    fn = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "_may_use_system_without_blocking")
    module = ast.Module(body=[fn], type_ignores=[])
    ast.fix_missing_locations(module)
    values = {
        "asyncio": asyncio,
        "is_management_actor": lambda i: i.guild is not None and i.user.id == i.guild.owner_id,
        "is_beta_player": lambda i: False,
        "is_open": lambda gid: (time.sleep(0.15), True)[1],
    }
    exec(compile(module, "<launch-gate>", "exec"), values)
    return values[fn.name]


class LaunchGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_bypasses_slow_database(self):
        fn = load_gate()
        owner = SimpleNamespace(user=SimpleNamespace(id=5), guild=SimpleNamespace(owner_id=5), guild_id=1)
        start = time.perf_counter()
        self.assertTrue(await fn(owner))
        self.assertLess(time.perf_counter() - start, 0.12)

    async def test_nonowner_database_query_does_not_block_loop(self):
        fn = load_gate()
        user = SimpleNamespace(user=SimpleNamespace(id=6), guild=SimpleNamespace(owner_id=5), guild_id=1)
        ticks = []
        async def heartbeat():
            for _ in range(4):
                ticks.append(time.perf_counter())
                await asyncio.sleep(0.02)
        results = await asyncio.gather(fn(user), heartbeat())
        self.assertTrue(results[0]); self.assertEqual(len(ticks), 4)
        self.assertLess(ticks[-1] - ticks[0], 0.12)

    async def test_no_guild_denied(self):
        fn = load_gate()
        user = SimpleNamespace(user=SimpleNamespace(id=6), guild=None, guild_id=None)
        self.assertFalse(await fn(user))

if __name__ == "__main__":
    unittest.main()
