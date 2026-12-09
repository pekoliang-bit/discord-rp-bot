"""B01 V2 服飾精品｜50 件價格排序、穿戴加成、限定庫存、舊品保留。

部署：放進 modules/zz_fashion_b01.py。
依賴既有 modules.shop、core.database，不建立新的頂層斜線指令。
登入後按 SKU 為每個伺服器建立 50 件新版商品；舊版停售但保留已購紀錄。
"""
from __future__ import annotations

import logging
import asyncio
import sqlite3
from discord import app_commands
from core.permissions import Actor, require_admin

import discord
from discord.ext import commands

from core.database import get_connection, transaction

LOG = logging.getLogger(__name__)
CATEGORY = "服飾精品店 B01"
BRANDS = {
    "自由前線": "平價大眾｜簡約百搭、風格多變",
    "浮島漫行": "平價日系｜慵懶日常、靜奢大地色",
    "墨骨": "平價至高價｜新中式新浪潮、東方極簡雅痞",
    "CHRONOS LAB 時序研究所": "中價機能時裝｜賽博龐克、近未來機能都市",
    "虛像折射 ANOMALIE": "中高價｜先鋒解構、中性暗黑前衛",
    "劇院午夜 THÉÂTRE DE MINUIT": "高價｜新古典浪漫、巴洛克哥特復古",
}

# (商品代碼, 品牌, 名稱, 性別展示標籤, 金幣售價, 穿戴容貌, 是否限定)
ITEMS = [
    ('FS-001', '自由前線', '純棉基本款 T 恤', '中性', 800, 0, False),
    ('FS-002', '自由前線', '簡約帆布帽', '中性', 1100, 0, False),
    ('FS-003', '自由前線', '日常休閒短褲', '中性', 1400, 0, False),
    ('FS-004', '自由前線', '經典襯衫', '男', 1700, 2, False),
    ('FS-005', '浮島漫行', '棉麻圍巾', '中性', 2000, 0, False),
    ('FS-006', '自由前線', '直筒牛仔褲', '中性', 2300, 2, False),
    ('FS-007', '浮島漫行', '奶油色針織衫', '女', 2600, 3, False),
    ('FS-008', '自由前線', '帆布運動鞋', '中性', 2900, 0, False),
    ('FS-009', '自由前線', '撞色休閒衛衣', '中性', 3200, 3, False),
    ('FS-010', '墨骨', '墨線立領上衣', '中性', 3500, 3, False),
    ('FS-011', '浮島漫行', '碎花半身裙', '女', 3800, 0, False),
    ('FS-012', '浮島漫行', '復古格紋襯衫', '中性', 4200, 4, False),
    ('FS-013', '自由前線', '城市通勤外套', '男', 4600, 4, False),
    ('FS-014', '浮島漫行', '亞麻長洋裝', '女', 5000, 4, False),
    ('FS-015', '墨骨', '竹影改良襯衫', '中性', 5800, 5, False),
    ('FS-016', '浮島漫行', '四季旅行背包', '中性', 6500, 0, False),
    ('FS-017', 'CHRONOS LAB 時序研究所', '機能工裝褲', '中性', 7200, 0, False),
    ('FS-018', '自由前線', '經典小西裝', '男', 8000, 5, False),
    ('FS-019', '浮島漫行', '櫻色針織套裝', '女', 9000, 5, False),
    ('FS-020', '墨骨', '山嵐水墨長裙', '女', 10000, 6, False),
    ('FS-021', 'CHRONOS LAB 時序研究所', '防風機能外套', '中性', 11000, 5, False),
    ('FS-022', '浮島漫行', '羊毛長版大衣', '中性', 12000, 6, False),
    ('FS-023', '墨骨', '青瓷新中式套裝', '女', 13500, 7, False),
    ('FS-024', 'CHRONOS LAB 時序研究所', '霓虹城市長靴', '中性', 15000, 0, False),
    ('FS-025', '墨骨', '竹月刺繡外套', '中性', 16500, 7, False),
    ('FS-026', '虛像折射 ANOMALIE', '錯位剪裁襯衫', '中性', 18000, 7, False),
    ('FS-027', '墨骨', '雲紋刺繡披風', '中性', 20000, 0, False),
    ('FS-028', '虛像折射 ANOMALIE', '不對稱設計長褲', '中性', 23000, 8, False),
    ('FS-029', 'CHRONOS LAB 時序研究所', '模組化科技套裝', '中性', 27000, 8, False),
    ('FS-030', '劇院午夜 THÉÂTRE DE MINUIT', '古典絲絨披肩', '中性', 31000, 0, False),
    ('FS-031', '虛像折射 ANOMALIE', '解構式長風衣', '中性', 36000, 9, False),
    ('FS-032', '墨骨', '山河刺繡長袍', '中性', 42000, 10, False),
    ('FS-033', '劇院午夜 THÉÂTRE DE MINUIT', '午夜玫瑰禮服', '女', 49000, 10, False),
    ('FS-034', 'CHRONOS LAB 時序研究所', '未來都市限定機能服', '中性', 57000, 0, True),
    ('FS-035', '虛像折射 ANOMALIE', '鏡界錯位訂製服', '中性', 65000, 11, False),
    ('FS-036', '劇院午夜 THÉÂTRE DE MINUIT', '黑天鵝宮廷套裝', '男', 75000, 12, False),
    ('FS-037', '墨骨', '星河流光刺繡禮服', '女', 85000, 11, False),
    ('FS-038', '墨骨', '千里江山訂製華服', '中性', 100000, 0, False),
    ('FS-039', '虛像折射 ANOMALIE', '虛無系列高級時裝', '中性', 120000, 12, False),
    ('FS-040', '劇院午夜 THÉÂTRE DE MINUIT', '月蝕詠嘆調禮服', '女', 145000, 13, False),
    ('FS-041', '墨骨', '御藏級蘇繡華服', '中性', 170000, 0, False),
    ('FS-042', 'CHRONOS LAB 時序研究所', '量子光影訂製套裝', '中性', 195000, 13, False),
    ('FS-043', '虛像折射 ANOMALIE', '破曉系列高級訂製服', '中性', 225000, 14, False),
    ('FS-044', '劇院午夜 THÉÂTRE DE MINUIT', '血色歌劇皇家禮服', '女', 260000, 15, False),
    ('FS-045', '墨骨', '萬里山河典藏華服', '中性', 300000, 0, True),
    ('FS-046', '虛像折射 ANOMALIE', '極夜之蝶訂製禮服', '女', 340000, 15, False),
    ('FS-047', '劇院午夜 THÉÂTRE DE MINUIT', '銀月王冠典藏禮服', '女', 380000, 15, False),
    ('FS-048', '墨骨', '九霄雲錦皇家華服', '中性', 420000, 15, False),
    ('FS-049', '虛像折射 ANOMALIE', '終焉之花典藏時裝', '中性', 460000, 0, True),
    ('FS-050', '劇院午夜 THÉÂTRE DE MINUIT', '永夜謝幕皇家典藏禮服', '男', 500000, 0, True),
]

# V2 catalog: all legacy products are *retired*, never repurposed in players' bags.
CATALOG_VERSION = "B01-V2-20261209"
LIMITED_CODES = frozenset(code for code, _, _, _, _, _, limited in ITEMS if limited)


def validate():
    if len(ITEMS) != 50 or len({x[0] for x in ITEMS}) != 50:
        raise ValueError("B01 商品必須恰好 50 件且代碼唯一")
    prices = [x[4] for x in ITEMS]
    if prices != sorted(prices) or prices[0] != 800 or prices[-1] != 500000:
        raise ValueError("B01 價格順序或範圍不符核准設定")
    if len(LIMITED_CODES) != 4:
        raise ValueError("B01 限定商品必須恰好 4 件")
    for code, brand, name, gender, price, points, limited in ITEMS:
        if brand not in BRANDS or gender not in ("男", "女", "中性"):
            raise ValueError(f"B01 分類錯誤：{code}")
        if price < 800 or not (0 <= points <= 15):
            raise ValueError(f"B01 數值錯誤：{code}")


def ensure_schema():
    with transaction() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS rp_fashion_b01_codes (
            guild_id TEXT NOT NULL, code TEXT NOT NULL,
            product_id INTEGER NOT NULL, brand TEXT NOT NULL,
            gender TEXT NOT NULL CHECK(gender IN ('男','女','中性')),
            PRIMARY KEY(guild_id,code), UNIQUE(guild_id,product_id)
        )""")
        # The old 300-gold/point floor and immutable effect were B01-only policies.
        # The approved catalog contains zero-bonus collectibles, so retire them.
        conn.execute("DROP TRIGGER IF EXISTS rp_b01_price_floor")
        conn.execute("DROP TRIGGER IF EXISTS rp_b01_fixed_effect")


def seed_guild(guild_id):
    """Idempotently publish V2 while preserving IDs of old purchased gear.

    Existing legacy products remain as inactive records, retaining inventory,
    equipment and historical transaction references. No old SKU is renamed.
    """
    guild_id = str(guild_id)
    with transaction() as conn:
        conn.execute("INSERT OR IGNORE INTO guilds(guild_id) VALUES (?)", (guild_id,))
        for code, brand, name, gender, price, points, limited in ITEMS:
            mapped = conn.execute("""SELECT p.id,p.description,p.name,p.price,p.active,
                       p.effect_kind,p.effect_value
                FROM rp_fashion_b01_codes m JOIN shop_products p
                  ON m.guild_id=p.guild_id AND m.product_id=p.id
                WHERE m.guild_id=? AND m.code=?""", (guild_id, code)).fetchone()
            if mapped and CATALOG_VERSION in str(mapped['description'] or ''):
                # Do not refill a sold-out limited product on restart.
                continue
            if mapped:
                conn.execute("""UPDATE shop_products SET active=0,updated_at=CURRENT_TIMESTAMP
                    WHERE guild_id=? AND id=?""", (guild_id, mapped['id']))
                conn.execute("DELETE FROM rp_fashion_b01_codes WHERE guild_id=? AND code=?",
                             (guild_id, code))
            desc = (f"{CATALOG_VERSION}｜{code}｜品牌：{brand}｜款式標籤：{gender}（不限性別穿戴）。"
                    f"{BRANDS[brand]}。永久持有，{'限定庫存' if limited else '一般商品無限庫存'}；"
                    + (f"穿戴期間容貌 +{points}，卸下取消。" if points else "純收藏／穿搭，不增加角色屬性。"))
            short_brand = {
                "CHRONOS LAB 時序研究所":"CHRONOS LAB",
                "虛像折射 ANOMALIE":"ANOMALIE",
                "劇院午夜 THÉÂTRE DE MINUIT":"劇院午夜",
            }.get(brand, brand)
            display_name = f"{short_brand}・{name}"
            cur = conn.execute("""INSERT INTO shop_products
                (guild_id,name,category,description,price,stock,scope,
                 effect_kind,effect_stat,effect_value,effect_context,created_at,updated_at)
                VALUES (?,?,?,?,?,?,'public','context','容貌',?,'穿戴期間',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                (guild_id, display_name, CATEGORY, desc, price, 0 if limited else None, points))
            conn.execute("""INSERT INTO rp_fashion_b01_codes
                (guild_id,code,product_id,brand,gender) VALUES (?,?,?,?,?)""",
                (guild_id, code, cur.lastrowid, brand, gender))


def set_limited_stock(guild_id, code, stock):
    if code not in LIMITED_CODES:
        raise ValueError("只能設定 FS-034／045／049／050 四件限定商品的庫存。")
    if not isinstance(stock, int) or stock < 0:
        raise ValueError("庫存必須是非負整數。")
    with transaction() as conn:
        cur = conn.execute("""UPDATE shop_products SET stock=?,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND id=(SELECT product_id FROM rp_fashion_b01_codes
            WHERE guild_id=? AND code=?)""", (stock, str(guild_id), str(guild_id), code))
        if cur.rowcount != 1:
            raise ValueError("尚未找到這件 B01 商品，請確認已完成 B01 初始化。")


def get_fashion_page(guild_id, brand="全部", gender="全部", page=0):
    params = [str(guild_id), CATALOG_VERSION + "%"]
    filters = "m.guild_id=? AND p.description LIKE ? AND p.active=1"
    if brand != "全部":
        filters += " AND m.brand=?"
        params.append(brand)
    if gender != "全部":
        filters += " AND m.gender=?"
        params.append(gender)
    with get_connection() as conn:
        total = conn.execute(f"""SELECT COUNT(*) AS total FROM rp_fashion_b01_codes m
            JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            WHERE {filters}""", params).fetchone()["total"]
        max_page = max(0, (total-1)//8)
        page = min(max(0, page), max_page)
        rows = conn.execute(f"""SELECT m.code,m.brand,m.gender,p.id,p.name,p.price,
                p.effect_value,p.stock FROM rp_fashion_b01_codes m
            JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            WHERE {filters} ORDER BY p.price ASC,m.code ASC LIMIT 8 OFFSET ?""",
            [*params, page*8]).fetchall()
    lines = [f"👗 **{CATEGORY}**",f"品牌：{brand}｜服飾標籤：{gender}（不限制穿戴）",
             f"商品：{total} 件｜第 {page+1}/{max_page+1} 頁", ""]
    for r in rows:
        effect = f"容貌 +{r['effect_value']}（穿戴中）" if r['effect_value'] else "純收藏／穿搭"
        stock = "無限庫存" if r['stock'] is None else f"限定庫存：{r['stock']}"
        lines.append(f"**{r['code']}｜{r['name']}**")
        lines.append(f"{r['brand']}｜{r['gender']}｜💰 {r['price']:,}｜{effect}｜{stock}")
        lines.append(f"商品編號 **#{r['id']}**")
    return "\n".join(lines),page,max_page


def equipped_appearance_bonus(guild_id, character_id):
    """Diagnostic only. The gear system already applies this bonus to attributes."""
    with get_connection() as conn:
        row=conn.execute("""SELECT COALESCE(SUM(p.effect_value),0) AS points
            FROM shop_context_equipment e
            JOIN shop_products p ON p.guild_id=e.guild_id AND p.id=e.product_id
            JOIN shop_inventory i ON i.guild_id=e.guild_id AND i.product_id=e.product_id
                AND i.character_id=e.character_id
            WHERE e.guild_id=? AND e.character_id=? AND i.quantity>0
            AND p.effect_kind='context' AND p.effect_stat='容貌'
            AND p.category=?""", (str(guild_id), int(character_id), CATEGORY)).fetchone()
    return int(row['points'] or 0)

class BrandSelect(discord.ui.Select):
    def __init__(self):
        options=[discord.SelectOption(label="全部品牌",value="全部")]
        options += [discord.SelectOption(label=b[:100],value=b) for b in BRANDS]
        super().__init__(placeholder="依品牌篩選",options=options,row=0)

    async def callback(self,interaction):
        v=self.view
        v.brand=self.values[0]
        v.page=0
        await v.refresh(interaction)


class GenderSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="依服飾適用性篩選",options=[
            discord.SelectOption(label="全部適用",value="全部"),
            discord.SelectOption(label="男裝",value="男"),
            discord.SelectOption(label="女裝",value="女"),
            discord.SelectOption(label="中性",value="中性"),
        ],row=1)

    async def callback(self,interaction):
        v=self.view
        v.gender=self.values[0]
        v.page=0
        await v.refresh(interaction)


class FashionView(discord.ui.View):
    def __init__(self,interaction,character_id,brand="全部",gender="全部",page=0):
        super().__init__(timeout=900)
        self.owner_id=interaction.user.id
        self.guild_id=interaction.guild_id
        self.character_id=character_id
        self.brand=brand
        self.gender=gender
        self.page=max(0,page)
        self.add_item(BrandSelect())
        self.add_item(GenderSelect())
        self.previous.disabled=self.page<=0
        self.next.disabled=False

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.owner_id or interaction.guild_id!=self.guild_id:
            await interaction.response.send_message("請使用自己的商店面板。",ephemeral=True)
            return False
        return True

    async def refresh(self,interaction):
        await interaction.response.defer(ephemeral=True)
        content,page,last=await asyncio.to_thread(
            get_fashion_page, self.guild_id,self.brand,self.gender,self.page)
        view=FashionView(interaction,self.character_id,self.brand,self.gender,page)
        view.previous.disabled=page<=0
        view.next.disabled=page>=last
        await interaction.edit_original_response(content=content,view=view)

    @discord.ui.button(label="⬅️ 上一頁",style=discord.ButtonStyle.secondary,row=2)
    async def previous(self,interaction,button):
        self.page-=1
        await self.refresh(interaction)

    @discord.ui.button(label="➡️ 下一頁",style=discord.ButtonStyle.secondary,row=2)
    async def next(self,interaction,button):
        self.page+=1
        await self.refresh(interaction)

    @discord.ui.button(label="🛒 購買這件衣服",style=discord.ButtonStyle.success,row=2)
    async def buy(self,interaction,button):
        from modules.shop import ShopActionModal
        menu=type("ShopMenuContext",(),{
            "owner_id":self.owner_id,
            "character_id":self.character_id,
            "black":False,
            "category":CATEGORY,
        })()
        await interaction.response.send_modal(ShopActionModal(menu,"buy"))


def patch_shop():
    from modules import shop
    if getattr(shop.ShopMenu,"_b01_installed",False):
        return
    old_init=shop.ShopMenu.__init__

    def new_init(self,owner_id,character_id,black,category):
        old_init(self,owner_id,character_id,black,category)
        if not black:
            button=discord.ui.Button(label="👗 服飾精品 B01",style=discord.ButtonStyle.primary,row=2)

            async def open_fashion(interaction):
                try:
                    from core.permissions import Actor
                    from modules.shop import require_character
                    await interaction.response.defer(ephemeral=True)
                    def load_catalog():
                        with get_connection() as conn:
                            require_character(conn,Actor.from_interaction(interaction),character_id)
                        return get_fashion_page(interaction.guild_id)
                    content,_,last=await asyncio.to_thread(load_catalog)
                    view=FashionView(interaction,character_id)
                    view.next.disabled=last==0
                    await interaction.followup.send(content,view=view,ephemeral=True)
                except Exception as exc:
                    LOG.exception("服飾介面錯誤")
                    if interaction.response.is_done():
                        await interaction.followup.send(f"⚠️ {exc}",ephemeral=True)
                    else:
                        await interaction.response.send_message(f"⚠️ {exc}",ephemeral=True)

            button.callback=open_fashion
            self.add_item(button)

    shop.ShopMenu.__init__=new_init
    shop.ShopMenu._b01_installed=True


class FashionB01(commands.Cog):
    def __init__(self,bot):
        self.bot=bot
        self.initialized=False

    @app_commands.command(name="b01限定庫存", description="群主管理 B01 四件限定服飾的現有庫存")
    @app_commands.describe(商品代碼="例如 FS-034",庫存="設定目前剩餘可售件數，0 表示售罄")
    async def limited_stock(self, interaction:discord.Interaction, 商品代碼:str, 庫存:int):
        try:
            require_admin(Actor.from_interaction(interaction))
        except Exception:
            await interaction.response.send_message("⛔ 需要商城管理權限。",ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(set_limited_stock, interaction.guild_id, 商品代碼.strip().upper(),庫存)
            await interaction.followup.send(f"✅ {商品代碼.upper()} 限定庫存已設為 {庫存} 件。",ephemeral=True)
        except Exception as exc:
            LOG.exception("B01 設定限定庫存失敗")
            await interaction.followup.send(f"⚠️ {exc}",ephemeral=True)

    @commands.Cog.listener()
    async def on_ready(self):
        if self.initialized:
            return
        try:
            validate()
            await asyncio.to_thread(ensure_schema)
            for guild in self.bot.guilds:
                await asyncio.to_thread(seed_guild, guild.id)
            patch_shop()
            self.initialized=True
            LOG.info("B01 服飾精品店已載入，共 50 件預設商品。")
        except Exception:
            LOG.exception("B01 服飾精品店初始化失敗")

    @commands.Cog.listener()
    async def on_guild_join(self,guild):
        if self.initialized:
            try:
                await asyncio.to_thread(seed_guild,guild.id)
            except Exception:
                LOG.exception("無法建立 B01 服飾商品：%s",guild.id)


async def setup(bot:commands.Bot):
    await bot.add_cog(FashionB01(bot))
