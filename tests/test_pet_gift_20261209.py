"""Regression checks for pet center responsiveness and the per-gift quantity rule.

Run: python -m pytest tests/test_pet_gift_20261209.py -q
These tests do not use a live Discord server or mutate the database.
"""
from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]


def source(relative):
    p = ROOT / relative
    ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
    return p.read_text(encoding='utf-8')


def test_pet_center_acknowledges_before_remote_access():
    src = source('modules/pet_center.py')
    pet_command = src.split('async def pet_center(self, i: discord.Interaction):', 1)[1].split('@tasks.loop(hours=1)', 1)[0]
    assert pet_command.index('await i.response.defer(') < pet_command.index('asyncio.to_thread(mine')
    assert '寵物中心首次介面載入失敗' in pet_command


def test_pet_worker_runs_remote_queries_off_event_loop():
    src = source('modules/pet_center.py')
    worker = src.split('async def worker(self):', 1)[1].split('@worker.before_loop', 1)[0]
    assert 'await asyncio.to_thread(load_guild_ids)' in worker
    assert 'await asyncio.to_thread(load_pet_ids)' in worker


def test_pet_character_selection_acknowledges_before_menu_creation():
    src = source('modules/pet_center.py')
    section = src.split('class CharacterSelect(discord.ui.View):', 1)[1].split('class OwnerPetOverviewView', 1)[0]
    assert section.index('await x.response.defer()') < section.index('asyncio.to_thread(PetHomeView')


def test_gift_limit_is_1_to_30_across_entrypoints():
    shop = source('modules/shop.py')
    multi = source('modules/zzzzz_multiuse_bridge.py')
    view = source('modules/character_view.py')
    assert 'if not 1 <= quantity <= 30:' in shop
    assert 'if not 1 <= quantity <= 30:' in multi
    assert 'self.kind == "gift" and quantity > 30' in shop
    assert 'qty > (100 if self.kind == "batch" else 30)' in view
    assert '贈送數量（1～30）' in shop and '贈送數量（1～30）' in view


def test_purchase_limit_not_changed_by_gift_limit():
    shop = source('modules/shop.py')
    assert '每次購買數量必須介於1至10000' in shop
