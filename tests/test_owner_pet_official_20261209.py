"""本次改動的離線靜態驗收：不連接 Discord 或 Turso，不改動遊戲資料。"""
from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8")

def test_changed_modules_parse():
    for path in (
        "core/permissions.py", "modules/character_sheet_registration.py",
        "modules/npc_history_v23.py", "modules/legacy_sheet_mapping.py",
        "modules/character_view.py", "modules/pet_center.py",
    ):
        ast.parse(source(path), filename=path)

def test_official_both_entries_share_validation():
    assert "validate_official_registration_sheet(sheet_text)" in source("modules/character_sheet_registration.py")
    assert "validate_official_registration_sheet(sheet_text)" in source("modules/npc_history_v23.py")
    assert "sheet_text_override=mapped_text" in source("modules/npc_history_v23.py")

def test_legacy_unknown_is_not_silently_registered():
    assert "角色單無法辨識為已登記舊版範本或新版格式" in source("modules/legacy_sheet_mapping.py")

def test_owner_view_only_and_pet_ack():
    permissions=source("core/permissions.py")
    viewer=source("modules/character_view.py")
    pets=source("modules/pet_center.py")
    assert "is_guild_owner: bool = False" in permissions
    assert "class OwnerInventoryReadOnlyView" in viewer
    assert "class OwnerPetOverviewView" in pets
    assert "await i.response.defer(ephemeral=True, thinking=True)" in pets
    assert "await interaction.response.defer(ephemeral=True, thinking=True)" in viewer
    assert "professional.COURSES.items()" in pets
    assert "medical.PRICES.get(code)" in pets
