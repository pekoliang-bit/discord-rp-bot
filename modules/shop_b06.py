"""Discord RP｜B06 書籍文具店 V2｜核准 50 件商品，自動上架。

重新啟動不重設限定庫存；舊版商品停售但保留原有背包和交易紀錄。
沒有額外 /b06 上架指令。
"""
from __future__ import annotations

import asyncio
import logging

from discord.ext import commands

from core.database import transaction, get_connection
from modules import shop
from modules.zzzz_item_durability import init_durability_tables

LOG = logging.getLogger(__name__)
VERSION = "B06-V2-20261209"
CATEGORY = "B06 書籍文具店"
TABLE = "rp_b06_v2_skus"
# (SKU, 商品名稱, 售價, 加成屬性, 每次加成, 每件使用次數, 是否限定)
ITEMS = [('BK-001', '基礎原子筆套組', 800, None, 0, 0, False), ('BK-002', '彩色便利貼禮盒', 1100, None, 0, 0, False), ('BK-003', '日常閱讀筆記本', 1500, '才智', 2, 2, False), ('BK-004', '靈感收集手帳', 2000, '個人才藝', 2, 2, False), ('BK-005', '精美書籤典藏組', 2600, None, 0, 0, False), ('BK-006', '基礎邏輯思考教材', 3300, '才智', 2, 3, False), ('BK-007', '演員角色心理學', 4100, '演繹', 3, 3, False), ('BK-008', '聲樂基礎與呼吸技巧', 5000, '歌唱', 3, 3, False), ('BK-009', '現代舞蹈入門教本', 6000, '舞蹈', 3, 4, False), ('BK-010', '公共溝通基礎教材', 7200, '公關', 3, 4, False), ('BK-011', '精裝經典小說收藏組', 8500, None, 0, 0, False), ('BK-012', '訪談與語言表達藝術', 10000, '主持', 4, 4, False), ('BK-013', '批判性思考研究手冊', 12000, '才智', 4, 4, False), ('BK-014', '專業繪畫速寫教材', 14500, '個人才藝', 4, 5, False), ('BK-015', '媒體關係管理實務', 17000, '公關', 4, 5, False), ('BK-016', '綜藝節目即興指南', 20000, '綜藝', 5, 5, False), ('BK-017', '經典戲劇精裝文集', 23500, None, 0, 0, False), ('BK-018', '鏡頭前的表演藝術', 27000, '演繹', 5, 5, False), ('BK-019', '世界文明與藝術史', 31000, '才智', 5, 6, False), ('BK-020', '新聞稿寫作技巧', 36000, '公關', 5, 6, False), ('BK-021', '高階創作繪圖教材', 41000, '個人才藝', 5, 6, False), ('BK-022', '舞台編舞構成學', 47000, '舞蹈', 6, 6, False), ('BK-023', '國際文學典藏套書', 53000, None, 0, 0, False), ('BK-024', '流行音樂演唱技巧', 60000, '歌唱', 6, 7, False), ('BK-025', '公關危機案例研究', 67000, '公關', 6, 7, False), ('BK-026', '大型節目主持實戰教材', 74000, '主持', 6, 7, False), ('BK-027', '高級創意寫作研究冊', 81000, '個人才藝', 7, 7, False), ('BK-028', '國際品牌傳播實務', 88000, '公關', 7, 7, False), ('BK-029', '珍藏級鋼筆禮盒', 95000, None, 0, 0, False), ('BK-030', '高階戲劇文本解析', 102000, '演繹', 7, 8, False), ('BK-031', '國際市場與商業談判', 110000, '才智', 7, 8, False), ('BK-032', '社群輿情分析手冊', 118000, '公關', 7, 8, False), ('BK-033', '綜藝製作與企劃管理', 126000, '綜藝', 8, 8, False), ('BK-034', '國際舞台藝術研究', 134000, '舞蹈', 8, 8, False), ('BK-035', '藝人形象與危機管理', 142000, '公關', 8, 9, False), ('BK-036', '皇家書房皮革文具箱', 150000, None, 0, 0, False), ('BK-037', '專業聲樂教學研究集', 158000, '歌唱', 8, 9, False), ('BK-038', '高階邏輯決策大全', 165000, '才智', 9, 9, False), ('BK-039', '國際公共關係戰略大全', 172000, '公關', 9, 9, False), ('BK-040', '電影藝術與角色研究全集', 178000, '演繹', 9, 10, False), ('BK-041', '世界藝術創作百科', 183000, '個人才藝', 9, 10, False), ('BK-042', '國際文化傳播研究大全', 187000, '公關', 10, 10, False), ('BK-043', '全球媒體危機處理實錄', 190000, '公關', 10, 10, False), ('BK-044', '文學藝術典藏精裝全集', 193000, None, 0, 0, False), ('BK-045', '頂級創意學術研究套組', 195000, '才智', 10, 10, False), ('BK-046', '百年傳承鋼筆典藏盒', 196000, None, 0, 0, False), ('BK-047', '皇家圖書館絕版典藏集', 197000, None, 0, 0, True), ('BK-048', '世界戲劇珍稀手稿複刻集', 198000, None, 0, 0, True), ('BK-049', '百年文學大師簽名典藏集', 199000, None, 0, 0, True), ('BK-050', '永恆文明皇家藏書套組', 200000, None, 0, 0, True)]
LIMITED = frozenset(x[0] for x in ITEMS if x[6])


def validate():
    if len(ITEMS) != 50 or len({x[0] for x in ITEMS}) != 50:
        raise ValueError("B06 必須有 50 件不同商品")
    if [x[2] for x in ITEMS] != sorted(x[2] for x in ITEMS):
        raise ValueError("B06 商品售價必須由低到高")
    if len(LIMITED) != 4:
        raise ValueError("B06 必須有四件限定商品")
    if ITEMS[0][2] != 800 or ITEMS[-1][2] != 200000:
        raise ValueError("B06 價格不符合核准版本")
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
        conn.execute("""CREATE TABLE IF NOT EXISTS rp_b06_v2_skus (
          guild_id TEXT NOT NULL, sku TEXT NOT NULL, product_id INTEGER NOT NULL,
          PRIMARY KEY(guild_id,sku), UNIQUE(guild_id,product_id))""")
        conn.execute("DROP TRIGGER IF EXISTS rp_b06_price_floor")


def seed_guild(guild_id):
    validate()
    gid = str(guild_id)
    init_db()
    with transaction() as conn:
        # 只停售舊 B06 商品，絕不刪除玩家已購入的物品及使用紀錄。
        conn.execute("""UPDATE shop_products SET active=0,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND active=1 AND
              (category LIKE ? OR description LIKE ?)
              AND description NOT LIKE ?""",
            (gid, 'B06%', 'B06%', VERSION + '%'))
        for sku, name, price, stat, bonus, uses, limited in ITEMS:
            old = conn.execute("""SELECT p.id,p.description FROM rp_b06_v2_skus m
                JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
                WHERE m.guild_id=? AND m.sku=?""", (gid,sku)).fetchone()
            if old and str(old['description'] or '').startswith(VERSION):
                continue  # 保留庫存；重啟不重複上架。
            if old:
                conn.execute('UPDATE shop_products SET active=0 WHERE guild_id=? AND id=?',
                             (gid,old['id']))
                conn.execute('DELETE FROM rp_b06_v2_skus WHERE guild_id=? AND sku=?', (gid,sku))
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
            conn.execute('INSERT INTO rp_b06_v2_skus(guild_id,sku,product_id) VALUES (?,?,?)',
                         (gid,sku,pid))
            if uses:
                conn.execute("""INSERT INTO item_use_settings
                    (guild_id,product_id,category_code,max_uses) VALUES (?,?,?,?)""",
                    (gid,pid,'B06',uses))


def get_catalog(guild_id, page=0):
    with get_connection() as conn:
        rows = conn.execute("""SELECT m.sku,p.name,p.price,p.effect_stat,p.effect_value,
            p.stock,u.max_uses FROM rp_b06_v2_skus m
            JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            LEFT JOIN item_use_settings u ON u.guild_id=p.guild_id AND u.product_id=p.id
            WHERE m.guild_id=? AND p.active=1 AND p.description LIKE ?
            ORDER BY p.price ASC,m.sku ASC""",(str(guild_id),VERSION+'%')).fetchall()
    last = max(0,(len(rows)-1)//10)
    page = min(max(0,int(page)),last)
    lines = ['📚 B06 書籍文具店｜' + f'{len(rows)} 件｜第 {page+1}/{last+1} 頁']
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
            WHERE guild_id=? AND id=(SELECT product_id FROM rp_b06_v2_skus
                WHERE guild_id=? AND sku=?)""",(amount,gid,gid,sku))
        if updated.rowcount != 1:
            raise ValueError('尚未上架該商品')


class B06BooksCatalogCog(commands.Cog):
    """商品開機自動同步，不額外註冊 slash command。"""
    def __init__(self,bot):
        self.bot=bot

    async def cog_load(self):
        await asyncio.to_thread(init_db)

    async def _publish_for_guild(self,guild):
        try:
            await asyncio.to_thread(seed_guild,guild.id)
            LOG.info('B06 已自動上架：guild=%s，共 50 件', guild.id)
        except Exception:
            LOG.exception('B06 自動上架失敗：guild=%s',guild.id)

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            await self._publish_for_guild(guild)

    @commands.Cog.listener()
    async def on_guild_join(self,guild):
        await self._publish_for_guild(guild)


async def setup(bot):
    await bot.add_cog(B06BooksCatalogCog(bot))
