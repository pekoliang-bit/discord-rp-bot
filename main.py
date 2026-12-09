"""Discord RP 主程式｜正式指令管理版。

功能：
- 初始化 SQLite 資料庫
- 自動載入 modules 中全部功能模組
- 維持商城模組的特殊載入順序
- 自動停用六條重複的角色舊指令
- 停用已有正式替代入口的銀行舊指令
- 保留尚未整合的特殊功能指令
- 同步 Discord 全域指令
- 支援 TEST_GUILD_ID 測試伺服器同步
- 管理員系統狀態
- 完整錯誤紀錄

Railway 環境變數：
DISCORD_TOKEN
DATABASE_PATH=/app/data/bot.sqlite3
TEST_GUILD_ID（選填）

注意：
指令清理只影響斜線指令註冊，
不刪除角色、草稿、銀行紀錄或資料庫。
"""

from __future__ import annotations

import asyncio
import ast
import logging
import os
import time
from collections import Counter
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from core.config import (
    get_token,
    get_test_guild_id,
)
from core.database import init_db
from core.render_health import start_health_server, stop_health_server, set_discord_ready
from core.prelaunch_gate import (
    is_open, may_use_system, allow_component, LOCKED_TEXT,
    is_management_actor, is_beta_player,
)


async def _may_use_system_without_blocking(interaction):
    """Check fast in-memory roles first; only query Turso in a thread if needed.

    This runs BEFORE the slash-command callback. A synchronous is_open() here
    blocked the Discord event loop and caused 'application did not respond'.
    """
    if is_management_actor(interaction) or is_beta_player(interaction):
        return True
    guild_id = getattr(interaction, 'guild_id', None)
    if guild_id is None:
        return False
    return await asyncio.wait_for(asyncio.to_thread(is_open, guild_id), timeout=2.0)


class LaunchAwareTree(app_commands.CommandTree):
    """Global slash command entry gate, including previously synced commands."""
    async def interaction_check(self, interaction):
        if getattr(interaction.command, 'name', None) in ('登記', '官方'):
            return True
        try:
            if await _may_use_system_without_blocking(interaction):
                return True
        except Exception:
            LOG.exception('斜線指令開群權限檢查失敗／逾時: guild=%s', interaction.guild_id)
            if not interaction.response.is_done():
                await interaction.response.send_message(
                    '⚠️ 開群權限檢查暫時無法完成，請稍後再試。', ephemeral=True)
            return False
        if not interaction.response.is_done():
            await interaction.response.send_message(LOCKED_TEXT, ephemeral=True)
        return False


def install_component_prelaunch_gate():
    """Block stale Discord View buttons and Modal submissions while closed."""
    if getattr(discord.ui.View, '_flowcity_launch_gate', False):
        return
    original_view = discord.ui.View._scheduled_task
    original_modal = discord.ui.Modal._scheduled_task

    async def guarded_view(self, item, interaction):
        try:
            permitted = await _may_use_system_without_blocking(interaction)
        except Exception:
            LOG.exception('按鈕開群權限檢查失敗／逾時: guild=%s', interaction.guild_id)
            if not interaction.response.is_done():
                await interaction.response.send_message('⚠️ 權限查詢暫時失敗，請稍後再試。', ephemeral=True)
            return
        if not permitted:
            if not interaction.response.is_done():
                await interaction.response.send_message(LOCKED_TEXT, ephemeral=True)
            return
        return await original_view(self,item,interaction)

    async def guarded_modal(self, interaction, *args, **kwargs):
        """Forward Modal._scheduled_task arguments across discord.py versions.

        Modern discord.py passes (interaction, components, namespace).
        The old two-argument wrapper raised TypeError before on_submit ran.
        """
        try:
            permitted = await _may_use_system_without_blocking(interaction)
        except Exception:
            LOG.exception('表單開群權限檢查失敗／逾時: guild=%s', interaction.guild_id)
            if not interaction.response.is_done():
                await interaction.response.send_message('⚠️ 權限查詢暫時失敗，請稍後再試。', ephemeral=True)
            return
        if not permitted:
            if not interaction.response.is_done():
                await interaction.response.send_message(LOCKED_TEXT, ephemeral=True)
            return
        return await original_modal(self, interaction, *args, **kwargs)

    discord.ui.View._scheduled_task = guarded_view
    discord.ui.Modal._scheduled_task = guarded_modal
    discord.ui.View._flowcity_launch_gate = True


install_component_prelaunch_gate()


def install_scheduler_prelaunch_gate():
    """Fail-closed for periodic jobs while any connected guild has not opened.

    Important: mixed opened/closed guild fleets will pause shared jobs for ALL
    guilds rather than risk processing a closed guild via global settle_all().
    """
    from discord.ext import tasks
    import functools
    if getattr(tasks,'_flowcity_scheduler_gate',False):return
    original=tasks.loop

    def guarded_loop(*args,**kwargs):
        decorate=original(*args,**kwargs)
        def outer(callback):
            @functools.wraps(callback)
            async def guarded(self,*cb_args,**cb_kwargs):
                client=getattr(self,'bot',None)
                if client is None or not getattr(client,'guilds',None):return
                statuses = await asyncio.gather(*(asyncio.to_thread(is_open, g.id) for g in client.guilds))
                if not all(statuses): return
                return await callback(self,*cb_args,**cb_kwargs)
            return decorate(guarded)
        return outer
    tasks.loop=guarded_loop
    tasks._flowcity_scheduler_gate=True


install_scheduler_prelaunch_gate()


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s "
        "[%(levelname)s] "
        "%(name)s: %(message)s"
    ),
)

LOG = logging.getLogger("discord_rp_bot")

BASE_DIR = Path(__file__).resolve().parent
MODULES_DIR = BASE_DIR / "modules"


def get_legacy_sync_guild_ids():
    """取得明確授權清理的伺服器 ID，不自動碰觸其他伺服器。"""
    raw = os.getenv("LEGACY_SYNC_GUILD_IDS", "").strip()
    if not raw:
        return []
    ids = []
    for item in raw.replace("，", ",").split(","):
        item = item.strip()
        if not item:
            continue
        if not item.isdecimal() or int(item) <= 0:
            raise ValueError("LEGACY_SYNC_GUILD_IDS 必須是以逗號分隔的 Discord 伺服器數字 ID。")
        if int(item) not in ids:
            ids.append(int(item))
    return ids


# ==================================================
# 正式指令
# ==================================================

from core.official_commands import OFFICIAL_COMMANDS


# /稱號 已整合至 /查看 → 背包 → 稱號，並非獨立斜線指令。
# /新手指引、/新人禮包管理 與其他零散頂層入口同樣不再註冊。
# 僅在所有 Extension 載入後做最後清理，避免刪除仍依賴的群組。


def remove_non_official_top_level_commands(tree):
    """移除不在正式名單中的 *頂層 chat-input* 指令。保留後端及群組內函式。"""
    removed = []
    for command in tuple(tree.get_commands(type=discord.AppCommandType.chat_input)):
        if command.name in OFFICIAL_COMMANDS:
            continue
        deleted = tree.remove_command(command.name, type=discord.AppCommandType.chat_input)
        if deleted is not None:
            removed.append(command.name)
    return sorted(removed)



# ==================================================
# 舊指令盤點
# ==================================================

LEGACY_COMMANDS = {
    "建立角色",
    "角色",
    "角色填寫",
    "感情設定",
    "角色檔案",
    "角色送審",
    "角色審核",
    "初始配點",
    "屬性清單",
    "設定官方屬性",
    "屬性",
    "店鋪申請",
    "提款",
    "存錢",
    "轉帳",
    "定存",
    "定存解約",
    "貸款申請",
    "貸款還款",
    "貸款紀錄",
    "貸款審核",
    "貸款待審",
    "信用卡申請",
    "信用卡待審",
    "信用卡審核",
    "信用卡繳款",
    "信用卡",
    "黑卡申請",
    "黑卡待審",
    "黑卡審核",
    "黑卡",
    "銀行利率",
    "存款",
    "角色轉帳",
}


# ==================================================
# 第一批：角色舊指令
# ==================================================

CHARACTER_LEGACY_MAP = {
    "建立角色": "創角",
    "角色填寫": "創角",
    "角色送審": "創角",
    "感情設定": "創角",
    "角色檔案": "查看",
    "角色審核": "審核",
}


# ==================================================
# 第二批：銀行舊指令
# ==================================================

BANK_LEGACY_MAP = {
    "存款": "銀行",
    "提款": "銀行",
    "存錢": "銀行",
    "角色轉帳": "銀行",
    "轉帳": "銀行",
    "定存": "銀行",
    "定存解約": "銀行",

    "貸款申請": "銀行",
    "貸款還款": "銀行",
    "貸款紀錄": "銀行",
    "貸款審核": "審核",
    "貸款待審": "審核",

    "信用卡申請": "銀行",
    "信用卡繳款": "銀行",
    "信用卡": "銀行",
    "信用卡審核": "審核",
    "信用卡待審": "審核",

    "黑卡申請": "銀行",
    "黑卡": "銀行",
    "黑卡審核": "審核",
    "黑卡待審": "審核",
}


# ==================================================
# 模組載入順序
# ==================================================

PRIORITY_MODULES = (
    "modules.shop",
    "modules.player_shops",
    "modules.storefront",
    "modules.shop_integration",
)

# 群主審核政策必須最後載入
FINAL_MODULES = (
    "modules.zz_owner_review_policy",
)

# 舉報服務檔不屬於 Discord Extension；只能透過整合入口載入。
REPORT_EXTENSION = "modules.report_commands"
REPORT_HELPER_PREFIX = "report_"

# 娛樂城只有 commands 是 Discord Extension，其餘為一般服務模組。
CASINO_EXTENSION = "modules.casino_commands"
CASINO_HELPER_PREFIX = "casino_"


def discover_extensions() -> list[str]:
    """只載入具有頂層 setup() 的 Discord 擴充模組。"""
    if not MODULES_DIR.is_dir():
        raise RuntimeError("找不到 modules 資料夾。")

    found: list[str] = []
    for path in sorted(MODULES_DIR.glob("*.py")):
        if path.name.startswith("_") or path.stem in {
            "test_character", "test_content_manager"
        }:
            continue
        # 直播 UI 依賴 core/live_stream.py；缺檔時先跳過，
        # 避免單一未完成的直播功能阻止整個機器人啟動。
        # 補回直播核心後，下次啟動會自動重新載入此 UI。
        if path.stem == "live_stream_ui" and not (
            BASE_DIR / "core" / "live_stream.py"
        ).is_file():
            LOG.warning(
                "暫時停用直播介面：缺少 core/live_stream.py；"
                "其他系統繼續啟動。"
            )
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        except (OSError, UnicodeError, SyntaxError) as exc:
            raise RuntimeError(f"檢查模組失敗：{path.name}：{exc}") from exc
        if not any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "setup"
            for node in tree.body
        ):
            LOG.info("略過非 Discord 擴充模組：%s", path.name)
            continue
        found.append(f"modules.{path.stem}")

    special = set(PRIORITY_MODULES) | set(FINAL_MODULES) | {
        REPORT_EXTENSION, CASINO_EXTENSION
    }
    normal = [name for name in found if name not in special]
    priority = [name for name in PRIORITY_MODULES if name in found]
    final = [name for name in FINAL_MODULES if name in found]
    trailing = [
        name for name in (REPORT_EXTENSION, CASINO_EXTENSION)
        if name in found
    ]
    ordered = normal + priority + final + trailing
    if len(ordered) != len(set(ordered)):
        raise RuntimeError("模組載入清單存在重複項目。")
    LOG.info("找到 %d 個 Discord 擴充模組。", len(ordered))
    return ordered


# ==================================================
# 指令盤點
# ==================================================

def collect_top_level_commands(tree):
    return list(
        tree.get_commands()
    )


def audit_commands(tree):
    """盤點目前註冊的頂層指令。"""

    names = [
        command.name
        for command in collect_top_level_commands(
            tree
        )
    ]

    counts = Counter(names)
    actual = set(names)

    return {
        "total": len(names),

        "duplicates": sorted(
            name
            for name, count in counts.items()
            if count > 1
        ),

        "official": sorted(
            actual.intersection(
                OFFICIAL_COMMANDS
            )
        ),

        "missing": sorted(
            set(OFFICIAL_COMMANDS)
            - actual
        ),

        "legacy": sorted(
            actual.intersection(
                LEGACY_COMMANDS
            )
        ),
    }


def log_report(report):
    LOG.info(
        "已註冊頂層指令數：%d",
        report["total"],
    )

    LOG.info(
        "正式指令：%s",
        "、".join(
            report["official"]
        ) or "無",
    )

    LOG.info(
        "尚未註冊的正式指令：%s",
        "、".join(
            report["missing"]
        ) or "無",
    )

    LOG.info(
        "仍顯示的舊指令：%s",
        "、".join(
            report["legacy"]
        ) or "無",
    )

    if report["duplicates"]:
        LOG.error(
            "頂層指令重複：%s",
            "、".join(
                report["duplicates"]
            ),
        )


# ==================================================
# 清理角色舊指令
# ==================================================

def remove_character_legacy(tree):
    """移除已有正式替代入口的角色指令。"""

    names = {
        command.name
        for command in tree.get_commands()
    }

    removed = []

    for old_name, replacement in (
        CHARACTER_LEGACY_MAP.items()
    ):
        if replacement not in names:
            continue

        command = tree.get_command(old_name)

        if command is None:
            continue

        if not isinstance(
            command,
            (app_commands.Command, app_commands.Group),
        ):
            continue

        result = tree.remove_command(
            old_name,
            type=discord.AppCommandType.chat_input,
        )

        if result is not None:
            removed.append(old_name)


    return removed


# ==================================================
# 清理銀行舊指令
# ==================================================

def remove_optional_legacy(tree):
    """清理已整合的銀行舊入口。

    僅取消斜線指令註冊。
    不刪除原本的金融函式或資料庫。
    """

    names = {
        command.name
        for command in tree.get_commands()
    }

    removed = []

    for name, replacement in BANK_LEGACY_MAP.items():

        if replacement not in names:
            continue

        command = tree.get_command(name)

        if not isinstance(
            command,
            app_commands.Command,
        ):
            continue

        old = tree.remove_command(
            name,
            type=discord.AppCommandType.chat_input,
        )

        if old is not None:
            removed.append(name)


    return removed


def remove_requested_legacy(tree, *, allow_groups=False):
    """一般指令可逐步清理；群組必須等相依模組全部載入後清理。"""
    from modules.zzz_legacy_cleanup import destination_of, PROTECTED

    names = {
        command.name
        for command in tree.get_commands()
    }
    removed = []
    for name in tuple(names):
        if name in PROTECTED:
            continue
        destination = destination_of(name)
        if not destination:
            continue
        command = tree.get_command(name)
        if isinstance(command, app_commands.Group) and not allow_groups:
            continue
        if destination == "申請" and destination not in names:
            destination = "玩家申請"
        if destination not in names:
            continue
        if tree.remove_command(
            name,
            type=discord.AppCommandType.chat_input,
        ) is not None:
            removed.append(name)
    return removed


# ==================================================
# 隱藏已整合到主面板的多餘入口（保留底層功能）
# ==================================================

UNWANTED_TOP_LEVEL_COMMANDS = frozenset({
    "惡意帖子設定",
    "活動報名",
    "活動進程",
    "活動任務列表",
    "活動任務提交",
    "活動完成回報",
    "商品批次",  # 包含 /商品批次 匯入、/商品批次 說明
    "玩家npc修改",
})


def remove_unwanted_top_level_commands(tree):
    """只移除 Discord 指令樹的入口；不移除資料表、後端與既有紀錄。"""
    removed = []
    for name in sorted(UNWANTED_TOP_LEVEL_COMMANDS):
        if tree.get_command(name, type=discord.AppCommandType.chat_input) is None:
            continue
        if tree.remove_command(name, type=discord.AppCommandType.chat_input) is not None:
            removed.append(name)
    return removed


# ==================================================
# 機器人主體
# ==================================================

class RPBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        # 沒有在 Discord Developer Portal 核准時，不能直接請求特權 Intent，否則無法登入。
        # 未開啟時仍可用「@機器人 [#角色ID] 訊息」代理發言。
        intents.message_content = os.getenv('RP_PROXY_MESSAGE_CONTENT_ENABLED', '').strip().lower() in ('1','true','yes','on')

        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None,
            tree_cls=LaunchAwareTree,
        )

        self.loaded_modules = []
        self.hidden_legacy = []
        self.command_report = {}

    def dispatch(self, event, *args, **kwargs):
        """Never perform remote Turso I/O synchronously on Discord's event loop.

        Closed-guild event filtering is preserved, but its database lookup is
        performed asynchronously. Interactions/ready/connect events must be
        delivered immediately; their launch permissions are checked elsewhere.
        """
        passthrough = ('interaction', 'ready', 'connect', 'disconnect', 'resumed')
        if event in passthrough or not args:
            return super().dispatch(event, *args, **kwargs)

        origin = args[0]
        guild = getattr(origin, 'guild', None)
        guild_id = getattr(guild, 'id', None) or getattr(origin, 'guild_id', None)
        if guild_id is None:
            return super().dispatch(event, *args, **kwargs)

        # Keep the legacy-sheet correction exception even while the guild is closed.
        if event == 'message' and getattr(origin, 'reference', None) is not None:
            bot_user = self.user
            if bot_user is not None and bot_user.id in {
                m.id for m in getattr(origin, 'mentions', ())
            }:
                return super().dispatch(event, *args, **kwargs)

        async def check_then_dispatch():
            try:
                opened = await asyncio.wait_for(
                    asyncio.to_thread(is_open, guild_id), timeout=3.0
                )
            except Exception:
                LOG.exception('伺服器事件開群狀態查詢失敗：event=%s guild=%s',
                              event, guild_id)
                return  # Fail closed, as in the original gate.
            if opened:
                super(RPBot, self).dispatch(event, *args, **kwargs)

        # Scheduling (not awaiting) guarantees that a slow DB query cannot
        # starve slash-command acknowledgements or component callbacks.
        asyncio.create_task(check_then_dispatch())

    async def setup_hook(self):
        LOG.info(
            "開始初始化 Discord RP 資料庫"
        )

        await asyncio.to_thread(
            init_db
        )
        # 統一訊息可見性設定：僅公開安全白名單之首次一般回覆。
        from core.message_visibility_policy import init_tables as init_visibility_tables, install as install_visibility_policy
        await asyncio.to_thread(init_visibility_tables)
        install_visibility_policy()

        extensions = discover_extensions()

        for extension in extensions:
            LOG.info(
                "正在載入：%s",
                extension,
            )

            try:
                await self.load_extension(
                    extension
                )

            except Exception:
                LOG.exception(
                    "模組載入失敗：%s",
                    extension,
                )
                raise

            self.loaded_modules.append(
                extension
            )

            # 在每個模組載入後清理舊入口，避免先撞上100條上限。
            for name in (
                remove_character_legacy(self.tree)
                + remove_optional_legacy(self.tree)
                + remove_requested_legacy(self.tree)
                + remove_unwanted_top_level_commands(self.tree)
            ):
                if name not in self.hidden_legacy:
                    self.hidden_legacy.append(name)

        LOG.info(
            "成功載入 %d 個模組",
            len(self.loaded_modules),
        )

        # 所有功能模組載入後再清理舊指令。
        for name in (
            remove_character_legacy(self.tree)
            + remove_optional_legacy(self.tree)
            + remove_requested_legacy(self.tree, allow_groups=True)
            + remove_unwanted_top_level_commands(self.tree)
        ):
            if name not in self.hidden_legacy:
                self.hidden_legacy.append(name)

        # 最後一次白名單收斂：正式開群只公開核准的頂層入口。
        # 不能提前刪除，否則舊群組在載入後面的模組時可能仍被引用。
        for name in remove_non_official_top_level_commands(self.tree):
            if name not in self.hidden_legacy:
                self.hidden_legacy.append(name)
        LOG.info("已隱藏非正式頂層入口：%s", "、".join(self.hidden_legacy) or "無")

        self.command_report = audit_commands(
            self.tree
        )

        log_report(
            self.command_report
        )

        if self.command_report["duplicates"]:
            raise RuntimeError(
                "頂層斜線指令存在重複名稱。"
            )
        # 不可將缺失的正式 Slash 指令同步為「成功」。
        # 在 Discord 實際同步前阻擋錯誤，保留舊版遠端指令供管理者查核。
        if self.command_report["missing"]:
            raise RuntimeError(
                "正式斜線指令未載入，已取消同步："
                + "、".join(self.command_report["missing"])
            )

        # 全域指令同步
        synced_global = await self.tree.sync()

        LOG.info(
            "已完成全域同步：%d 條頂層指令",
            len(synced_global),
        )

        # 測試伺服器及明確指定的伺服器同步。
        # Discord 的全域指令同步不會移除先前留下的 guild-scoped 指令。
        test_guild_id = get_test_guild_id()
        target_ids = get_legacy_sync_guild_ids()
        if test_guild_id is not None and test_guild_id not in target_ids:
            target_ids.append(test_guild_id)

        for guild_id in target_ids:
            guild = discord.Object(id=guild_id)
            # 注意：會以目前正式全域指令取代此伺服器舊的專用指令。
            # 清空本地 scope，避免累積以前的 guild-scoped 指令。
            self.tree.clear_commands(guild=guild)
            self.tree.copy_global_to(guild=guild)
            synced_guild = await self.tree.sync(guild=guild)
            LOG.info(
                "已清理並同步伺服器 %s：%d 條頂層指令",
                guild_id, len(synced_guild),
            )

        if not target_ids:
            LOG.info(
                "未設定 TEST_GUILD_ID / LEGACY_SYNC_GUILD_IDS；"
                "不覆寫其他伺服器專用指令。"
            )

        LOG.info(
            "Discord 指令同步完成"
        )

    async def on_ready(self):
        if self.user is None:
            return

        LOG.info(
            "機器人已登入：%s（%s）",
            self.user,
            self.user.id,
        )

        LOG.info(
            "目前連接 %d 個伺服器",
            len(self.guilds),
        )
        set_discord_ready(True)

    async def on_disconnect(self):
        set_discord_ready(False)


bot = RPBot()


# ==================================================
# 測試指令
# ==================================================

@bot.tree.command(
    name="測試",
    description="確認 Discord RP 機器人運作",
)
async def test_command(
    interaction: discord.Interaction,
):
    await interaction.response.send_message(
        "✅ Discord RP 機器人正常運作。",
        ephemeral=True,
    )


# ==================================================
# 系統狀態
# ==================================================

@bot.tree.command(
    name="系統狀態",
    description="查看機器人的模組及指令狀態",
)
@app_commands.guild_only()
async def system_status(
    interaction: discord.Interaction,
):
    is_manager = (
        interaction.guild is not None
        and (
            interaction.user.id
            == interaction.guild.owner_id
            or interaction.permissions.manage_guild
            or interaction.permissions.administrator
        )
    )

    embed = discord.Embed(
        title="🤖 Discord RP｜系統狀態",
        description="機器人目前已正常連線。",
        color=discord.Color.blue(),
    )

    embed.add_field(
        name="已載入模組",
        value=str(
            len(bot.loaded_modules)
        ),
        inline=True,
    )

    embed.add_field(
        name="頂層指令",
        value=str(
            bot.command_report.get(
                "total",
                0,
            )
        ),
        inline=True,
    )

    if is_manager:
        report = bot.command_report

        embed.add_field(
            name="已註冊正式入口",
            value=(
                "、".join(
                    report.get(
                        "official",
                        [],
                    )
                )[:1024]
                or "無"
            ),
            inline=False,
        )

        embed.add_field(
            name="尚未註冊正式入口",
            value=(
                "、".join(
                    report.get(
                        "missing",
                        [],
                    )
                )[:1024]
                or "無"
            ),
            inline=False,
        )

        embed.add_field(
            name="仍存在的舊指令",
            value=(
                "、".join(
                    report.get(
                        "legacy",
                        [],
                    )
                )[:1024]
                or "無"
            ),
            inline=False,
        )

        embed.add_field(
            name="本次停用的舊指令",
            value=(
                "、".join(
                    bot.hidden_legacy
                )[:1024]
                or "無"
            ),
            inline=False,
        )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True,
    )


# ==================================================
# 全域錯誤處理
# ==================================================

@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
):
    LOG.error(
        "斜線指令發生錯誤：%s",
        error,
        exc_info=(
            type(error),
            error,
            error.__traceback__,
        ),
    )

    message = (
        "⚠️ 操作未能完成，"
        "請檢查輸入內容。"
        "如果持續出錯，請通知管理員。"
    )

    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True,
            )

    except discord.HTTPException:
        LOG.exception(
            "無法傳送錯誤提示"
        )


# ==================================================
# 啟動
# ==================================================

def main():
    """Discord 暫時限制登入時低頻重試，避免部署平台快速重啟形成請求風暴。"""
    from core.turso_backend import require_production_gate
    require_production_gate()
    start_health_server()  # Bind PORT before Discord login and module initialization.
    cooldown = 15 * 60
    try:
        while True:
            try:
                bot.run(get_token(), log_handler=None)
                return
            except discord.HTTPException as exc:
                if exc.status != 429:
                    raise
                LOG.error(
                    "Discord 回傳 HTTP 429（可能伴隨 Cloudflare 1015）。"
                    " 暫停登入 %d 分鐘；請確認只有一個部署實例、不要重複部署。",
                    cooldown // 60,
                )
                time.sleep(cooldown)
                cooldown = min(cooldown * 2, 60 * 60)
                # 保留原本的 bot 實例及已註冊在 tree 上的指令。
                # 此處只針對登入階段遭 HTTP 429 拒絕的情況重試。
            except KeyboardInterrupt:
                LOG.info("收到停止訊號，結束機器人。")
                return

    finally:
        set_discord_ready(False)
        stop_health_server()


if __name__ == "__main__":
    main()
