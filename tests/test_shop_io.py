"""Regression tests for global Discord I/O blocking before shop interactions."""
from __future__ import annotations

import ast
import asyncio
import logging
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def _load_dispatch(open_check):
    tree = ast.parse((ROOT / 'main.py').read_text(encoding='utf-8-sig'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'RPBot')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'dispatch')

    class Base:
        def dispatch(self, event, *args, **kwargs):
            self.delivered.append(event)

    namespace = {
        'asyncio': asyncio,
        'LOG': logging.getLogger('test.launch'),
        'is_open': open_check,
    }
    globals_ = {**namespace, 'Base': Base}
    tree_for_test = ast.fix_missing_locations(ast.Module(body=[
        ast.ClassDef(name='RPBot', bases=[ast.Name(id='Base', ctx=ast.Load())],
                     keywords=[], body=[method], decorator_list=[])
    ], type_ignores=[]))
    exec(compile(tree_for_test, 'dispatch_under_test', 'exec'), globals_)
    cls = globals_['RPBot']
    inst = cls()
    inst.delivered = []
    inst.user = SimpleNamespace(id=99)
    return inst


def test_event_dispatch_does_not_wait_for_slow_turso():
    def slow_check(_):
        time.sleep(0.25)
        return True

    async def exercise():
        bot = _load_dispatch(slow_check)
        message = SimpleNamespace(guild_id=1, guild=None, reference=None)
        start = time.monotonic()
        bot.dispatch('message', message)
        elapsed = time.monotonic() - start
        assert elapsed < 0.1, f'Dispatch blocked Discord loop for {elapsed:.3f}s'
        assert bot.delivered == []
        await asyncio.sleep(0.35)
        assert bot.delivered == ['message']

    asyncio.run(exercise())


def test_closed_guild_events_filtered_and_slash_interactions_always_delivered():
    async def exercise():
        bot = _load_dispatch(lambda _: False)
        message = SimpleNamespace(guild_id=1, guild=None, reference=None)
        bot.dispatch('interaction', message)
        bot.dispatch('message', message)
        await asyncio.sleep(0.03)
        assert bot.delivered == ['interaction']

    asyncio.run(exercise())


def test_public_message_policy_does_not_read_db_for_nonwhitelisted_messages():
    src = (ROOT / 'core/message_visibility_policy.py').read_text(encoding='utf-8-sig')
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == 'guarded_send')
    assert any(isinstance(n, ast.Await) for n in ast.walk(fn))
    assert 'asyncio.to_thread(get_mode' in src
    assert 'asyncio.to_thread(record_public_audit)' in src
    assert "not _safe_initial_public(interaction, content, kwargs)" in src
