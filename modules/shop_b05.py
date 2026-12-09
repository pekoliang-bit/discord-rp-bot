"""Discord RP｜B05 演藝用品店 V2｜核准 50 件商品，自動上架。

重新啟動不重設限定庫存；舊版商品停售但保留原有背包和交易紀錄。
沒有額外 /b05 上架指令。
"""
from __future__ import annotations

import asyncio
import logging

from discord.ext import commands

from core.database import transaction, get_connection
from modules import shop
from modules.zzzz_item_durability import init_durability_tables

LOG = logging.getLogger(__name__)
VERSION = "B05-V2-20261209"
CATEGORY = "B05 演藝用品店"
TABLE = "rp_b05_v2_skus"
# (SKU, 商品名稱, 售價, 加成屬性, 每次加成, 每件使用次數, 是否限定)
ITEMS = [('ST-001', '基礎台詞標註筆組', 1200, '演繹', 2, 2, False), ('ST-002', '舞台節奏練習卡', 1600, '舞蹈', 2, 2, False), ('ST-003', '聲樂暖嗓訓練組', 2000, '歌唱', 2, 3, False), ('ST-004', '演員情緒觀察筆記', 2500, '演繹', 3, 3, False), ('ST-005', '主持開場練習卡', 3000, '主持', 3, 3, False), ('ST-006', '舞台定點標記套組', 3600, None, 0, 0, False), ('ST-007', '角色傳記解析教材', 4300, '演繹', 3, 4, False), ('ST-008', '基礎音準訓練器', 5100, '歌唱', 3, 4, False), ('ST-009', '舞步記憶練習組', 6000, '舞蹈', 3, 4, False), ('ST-010', '綜藝即興反應卡', 7000, '綜藝', 3, 4, False), ('ST-011', '經典舞台面具收藏組', 8200, None, 0, 0, False), ('ST-012', '鏡頭表演解析教材', 9500, '演繹', 4, 4, False), ('ST-013', '節奏感強化訓練組', 11000, '舞蹈', 4, 5, False), ('ST-014', '流行演唱技巧套組', 12800, '歌唱', 4, 5, False), ('ST-015', '訪談應對模擬教材', 15000, '主持', 4, 5, False), ('ST-016', '即興喜劇挑戰題庫', 17500, '綜藝', 5, 5, False), ('ST-017', '舞台劇復古道具箱', 20000, None, 0, 0, False), ('ST-018', '專業角色塑造課程', 23000, '演繹', 5, 5, False), ('ST-019', '聲樂共鳴進階教材', 26500, '歌唱', 5, 6, False), ('ST-020', '舞台編舞解析套組', 30000, '舞蹈', 5, 6, False), ('ST-021', '節目控場模擬課程', 34000, '主持', 5, 6, False), ('ST-022', '綜藝互動企劃訓練盒', 38500, '綜藝', 6, 6, False), ('ST-023', '劇院古典手持道具組', 43000, None, 0, 0, False), ('ST-024', '電影鏡頭情緒訓練課', 48000, '演繹', 6, 6, False), ('ST-025', '專業試唱訓練套組', 54000, '歌唱', 6, 6, False), ('ST-026', '舞蹈動作校準系統', 61000, '舞蹈', 6, 7, False), ('ST-027', '大型節目主持訓練組', 69000, '主持', 6, 7, False), ('ST-028', '綜藝臨場反應模擬器', 78000, '綜藝', 7, 7, False), ('ST-029', '百老匯風格舞台收藏箱', 88000, None, 0, 0, False), ('ST-030', '高階戲劇角色研究課', 99000, '演繹', 7, 7, False), ('ST-031', '錄音室級聲樂培訓套組', 112000, '歌唱', 7, 8, False), ('ST-032', '專業群舞編排訓練課', 126000, '舞蹈', 7, 8, False), ('ST-033', '大型典禮主持研習組', 141000, '主持', 8, 8, False), ('ST-034', '綜藝節目企劃研究箱', 157000, '綜藝', 8, 8, False), ('ST-035', '經典戲服典藏收藏盒', 174000, None, 0, 0, False), ('ST-036', '鏡頭演技高階研究組', 192000, '演繹', 8, 8, False), ('ST-037', '國際聲樂演出培訓課', 211000, '歌唱', 8, 9, False), ('ST-038', '國際舞台編舞研習組', 231000, '舞蹈', 8, 9, False), ('ST-039', '國際典禮主持研究課', 252000, '主持', 9, 9, False), ('ST-040', '王牌綜藝反應訓練系統', 274000, '綜藝', 9, 9, False), ('ST-041', '電影級角色詮釋課程', 297000, '演繹', 9, 9, False), ('ST-042', '星級歌手舞台訓練組', 321000, '歌唱', 9, 10, False), ('ST-043', '頂級舞台藝術研習組', 346000, '舞蹈', 9, 10, False), ('ST-044', '傳奇主持人養成課程', 372000, '主持', 10, 10, False), ('ST-045', '金牌綜藝創作研究箱', 399000, '綜藝', 10, 10, False), ('ST-046', '奧斯卡風格演技研習組', 427000, '演繹', 10, 10, False), ('ST-047', '傳奇劇院黃金面具', 450000, None, 0, 0, True), ('ST-048', '皇家舞台水晶道具組', 470000, None, 0, 0, True), ('ST-049', '百年歌劇院紀念典藏箱', 485000, None, 0, 0, True), ('ST-050', '傳奇演藝殿堂皇家收藏盒', 500000, None, 0, 0, True)]
LIMITED = frozenset(x[0] for x in ITEMS if x[6])


def validate():
    if len(ITEMS) != 50 or len({x[0] for x in ITEMS}) != 50:
        raise ValueError("B05 必須有 50 件不同商品")
    if [x[2] for x in ITEMS] != sorted(x[2] for x in ITEMS):
        raise ValueError("B05 商品售價必須由低到高")
    if len(LIMITED) != 4:
        raise ValueError("B05 必須有四件限定商品")
    if ITEMS[0][2] != 1200 or ITEMS[-1][2] != 500000:
        raise ValueError("B05 價格不符合核准版本")
    for sku, name, price, stat, bonus, uses, limited in ITEMS:
        if not name or len(name) > 100 or price <= 0:
            raise ValueError(f"{sku} 基本資料無效")
        if not ((stat is None and bonus == 0 and uses == 0) or
                (stat in {'演繹','舞蹈','歌唱','主持','綜藝','才智','個人才藝','公關'}
                 and 2 <= bonus <= 10 and 2 <= uses <= 10)):
            raise ValueError(f"{sku} 使用加成無效")


def init_db():
    shop.init_shop_db()
    init_durability_tables()
    with transaction() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS rp_b05_v2_skus (
          guild_id TEXT NOT NULL, sku TEXT NOT NULL, product_id INTEGER NOT NULL,
          PRIMARY KEY(guild_id,sku), UNIQUE(guild_id,product_id))""")
        conn.execute("DROP TRIGGER IF EXISTS rp_b05_price_floor")


def seed_guild(guild_id):
    validate()
    gid = str(guild_id)
    init_db()
    with transaction() as conn:
        # 只停售舊 B05 商品，絕不刪除玩家已購入的物品及使用紀錄。
        conn.execute("""UPDATE shop_products SET active=0,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND active=1 AND
              (category LIKE ? OR description LIKE ?)
              AND description NOT LIKE ?""",
            (gid, 'B05%', 'B05%', VERSION + '%'))
        for sku, name, price, stat, bonus, uses, limited in ITEMS:
            old = conn.execute("""SELECT p.id,p.description FROM rp_b05_v2_skus m
                JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
                WHERE m.guild_id=? AND m.sku=?""", (gid,sku)).fetchone()
            if old and str(old['description'] or '').startswith(VERSION):
                continue  # 保留庫存；重啟不重複上架。
            if old:
                conn.execute('UPDATE shop_products SET active=0 WHERE guild_id=? AND id=?',
                             (gid,old['id']))
                conn.execute('DELETE FROM rp_b05_v2_skus WHERE guild_id=? AND sku=?', (gid,sku))
            effect = (f'每次使用永久增加 {stat} +{bonus}；可使用 {uses} 次；耗盡即消失。'
                      if bonus else '永久收藏／送禮，沒有數值加成。')
            description = f'{VERSION}｜{sku}｜{effect}'
            cursor = conn.execute("""INSERT INTO shop_products (
                guild_id,name,category,description,price,stock,scope,effect_kind,
                effect_stat,effect_value,effect_context,active,created_at,updated_at)
                VALUES (?,?,?,?,?,?,'public',?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                (gid,name,CATEGORY,description,price,0 if limited else None,
                 'instant' if bonus else 'none',stat,bonus,None))
            pid = int(cursor.lastrowid)
            conn.execute('INSERT INTO rp_b05_v2_skus(guild_id,sku,product_id) VALUES (?,?,?)',
                         (gid,sku,pid))
            if uses:
                conn.execute("""INSERT INTO item_use_settings
                    (guild_id,product_id,category_code,max_uses) VALUES (?,?,?,?)""",
                    (gid,pid,'B05',uses))


def get_catalog(guild_id, page=0):
    with get_connection() as conn:
        rows = conn.execute("""SELECT m.sku,p.name,p.price,p.effect_stat,p.effect_value,
            p.stock,u.max_uses FROM rp_b05_v2_skus m
            JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            LEFT JOIN item_use_settings u ON u.guild_id=p.guild_id AND u.product_id=p.id
            WHERE m.guild_id=? AND p.active=1 AND p.description LIKE ?
            ORDER BY p.price ASC,m.sku ASC""",(str(guild_id),VERSION+'%')).fetchall()
    last = max(0,(len(rows)-1)//10)
    page = min(max(0,int(page)),last)
    lines = ['🎭 B05 演藝用品店｜' + f'{len(rows)} 件｜第 {page+1}/{last+1} 頁']
    for row in rows[page*10:page*10+10]:
        effect = (f"{row['effect_stat']} +{row['effect_value']}／次，"
                  f"{row['max_uses']} 次" if row['max_uses'] else '純收藏／送禮')
        stock = '無限庫存' if row['stock'] is None else f"限定庫存 {row['stock']}"
        lines.append(f"{row['sku']}｜{row['name']}｜{row['price']:,} 金幣｜{effect}｜{stock}")
    return '\n'.join(lines),page,last


def set_limited_stock(guild_id, sku, amount):
    sku = str(sku).upper().strip()
    if sku not in LIMITED or type(amount) is not int or amount < 0:
        raise ValueError('只能設定四件限定商品，數量須為非負整數')
    gid = str(guild_id)
    with transaction() as conn:
        updated = conn.execute("""UPDATE shop_products SET stock=?,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND id=(SELECT product_id FROM rp_b05_v2_skus
                WHERE guild_id=? AND sku=?)""",(amount,gid,gid,sku))
        if updated.rowcount != 1:
            raise ValueError('尚未上架該商品')


class B05PerformingArtsCatalogCog(commands.Cog):
    """商品開機自動同步，不額外註冊 slash command。"""
    def __init__(self,bot):
        self.bot=bot

    async def cog_load(self):
        await asyncio.to_thread(init_db)

    async def _publish_for_guild(self,guild):
        try:
            await asyncio.to_thread(seed_guild,guild.id)
            LOG.info('B05 已自動上架：guild=%s，共 50 件', guild.id)
        except Exception:
            LOG.exception('B05 自動上架失敗：guild=%s',guild.id)

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            await self._publish_for_guild(guild)

    @commands.Cog.listener()
    async def on_guild_join(self,guild):
        await self._publish_for_guild(guild)


async def setup(bot):
    await bot.add_cog(B05PerformingArtsCatalogCog(bot))
