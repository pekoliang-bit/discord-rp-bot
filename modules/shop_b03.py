"""B03 珠寶鐘錶 V2｜正式核准 50 件，與舊版 SKU 隔離。

重新部署不重設限定庫存；舊商品停售但保留既有背包紀錄。
"""
from __future__ import annotations
import asyncio
import logging
import sqlite3
import discord
from discord import app_commands
from discord.ext import commands
from core.database import transaction, get_connection
from modules import shop


LOG = logging.getLogger(__name__)
VERSION = 'B03-V2-20261209'
CATEGORY = 'B03 珠寶鐘錶店'
# (商品代碼, 品牌, 名稱, 售價, 屬性加成, 使用次數, 限定)
ITEMS = [
    ('JW-001', '晨星序曲', '簡約銀戒', 1500, None, 0, 0, False),
    ('JW-002', '晨星序曲', '珍珠耳釘', 2000, None, 0, 0, False),
    ('JW-003', '晨星序曲', '月牙銀手鍊', 2600, '容貌', 2, 0, False),
    ('JW-004', '晨星序曲', '星芒耳環', 3200, '容貌', 2, 0, False),
    ('JW-005', '晨星序曲', '水晶吊墜', 3900, None, 0, 0, False),
    ('JW-006', '緋紅盛典', '紅曜石戒指', 4700, '容貌', 3, 0, False),
    ('JW-007', '晨星序曲', '珍珠細項鍊', 5600, '容貌', 3, 0, False),
    ('JW-008', '緋紅盛典', '玫瑰金手環', 6600, None, 0, 0, False),
    ('JW-009', '晨星序曲', '流光銀腕錶', 7800, '容貌', 4, 0, False),
    ('JW-010', '緋紅盛典', '紅寶石耳釘', 9200, '容貌', 4, 0, False),
    ('JW-011', '月影珠寶', '月光石戒指', 10800, None, 0, 0, False),
    ('JW-012', '月影珠寶', '星砂手鍊', 12500, '容貌', 4, 0, False),
    ('JW-013', '緋紅盛典', '薔薇寶石胸針', 14500, '容貌', 5, 0, False),
    ('JW-014', '月影珠寶', '白珍珠耳墜', 17000, None, 0, 0, False),
    ('JW-015', '時序工坊', '極簡機械腕錶', 20000, '容貌', 5, 0, False),
    ('JW-016', '月影珠寶', '月華藍寶項鍊', 24000, '容貌', 5, 0, False),
    ('JW-017', '緋紅盛典', '紅蓮鑽石手鍊', 28000, '容貌', 6, 0, False),
    ('JW-018', '時序工坊', '銀河計時腕錶', 33000, None, 0, 0, False),
    ('JW-019', '月影珠寶', '冰晶水滴耳墜', 39000, '容貌', 6, 0, False),
    ('JW-020', '緋紅盛典', '赤焰寶石戒指', 46000, '容貌', 7, 0, False),
    ('JW-021', '星河典藏', '繁星鑽石吊墜', 54000, '容貌', 7, 0, False),
    ('JW-022', '時序工坊', '曜黑機械腕錶', 63000, None, 0, 0, False),
    ('JW-023', '星河典藏', '紫晶花冠胸針', 73000, '容貌', 7, 0, False),
    ('JW-024', '月影珠寶', '銀月珍珠頸鍊', 84000, '容貌', 8, 0, False),
    ('JW-025', '緋紅盛典', '烈焰玫瑰耳環', 96000, '容貌', 8, 0, False),
    ('JW-026', '時序工坊', '天際線自動腕錶', 110000, '容貌', 8, 0, False),
    ('JW-027', '星河典藏', '白金星辰戒指', 125000, None, 0, 0, False),
    ('JW-028', '月影珠寶', '極光寶石項鍊', 145000, '容貌', 9, 0, False),
    ('JW-029', '緋紅盛典', '紅寶石王冠胸針', 165000, '容貌', 9, 0, False),
    ('JW-030', '時序工坊', '深海陀飛輪腕錶', 190000, None, 0, 0, False),
    ('JW-031', '星河典藏', '永恆鑽光耳環', 220000, '容貌', 10, 0, False),
    ('JW-032', '月影珠寶', '星月白金手鐲', 250000, '容貌', 10, 0, False),
    ('JW-033', '緋紅盛典', '深紅之心寶石戒', 285000, '容貌', 11, 0, False),
    ('JW-034', '時序工坊', '永夜星盤腕錶', 320000, None, 0, 0, False),
    ('JW-035', '星河典藏', '星塵銀河項鍊', 360000, '容貌', 11, 0, False),
    ('JW-036', '月影珠寶', '月之女神珍珠冠', 400000, '容貌', 12, 0, False),
    ('JW-037', '緋紅盛典', '皇家血鑽胸針', 450000, '容貌', 12, 0, False),
    ('JW-038', '時序工坊', '蒼穹陀飛輪典藏錶', 500000, None, 0, 0, False),
    ('JW-039', '星河典藏', '星光寶石王冠', 560000, '容貌', 13, 0, False),
    ('JW-040', '月影珠寶', '冰雪女王珠寶套組', 620000, '容貌', 13, 0, False),
    ('JW-041', '緋紅盛典', '玫瑰皇室鑽鍊', 690000, '容貌', 14, 0, False),
    ('JW-042', '時序工坊', '百年傳承機械懷錶', 760000, None, 0, 0, False),
    ('JW-043', '星河典藏', '天穹之眼鑽石戒', 840000, '容貌', 14, 0, False),
    ('JW-044', '月影珠寶', '月蝕珍珠皇家冠', 920000, '容貌', 15, 0, False),
    ('JW-045', '緋紅盛典', '血月皇家珠寶組', 1000000, '容貌', 15, 0, False),
    ('JW-046', '時序工坊', '永恆天文陀飛輪', 1100000, None, 0, 0, False),
    ('JW-047', '星河典藏', '銀河之主珠寶王冠', 1200000, None, 0, 0, True),
    ('JW-048', '月影珠寶', '永晝之月寶石套組', 1300000, '容貌', 15, 0, True),
    ('JW-049', '緋紅盛典', '帝國紅鑽典藏冠', 1400000, None, 0, 0, True),
    ('JW-050', '時序工坊', '創世紀皇家典藏錶', 1500000, None, 0, 0, True),
]
LIMITED = frozenset(x[0] for x in ITEMS if x[7])
TABLE = 'rp_b03_v2_skus'
OLD_TABLE = 'b03_catalog'

def validate():
    if len(ITEMS) != 50 or len({x[0] for x in ITEMS}) != 50:
        raise ValueError('必須有50件不同商品')
    if [x[3] for x in ITEMS] != sorted(x[3] for x in ITEMS):
        raise ValueError('商品價格必須由低到高')
    if len(LIMITED) != 4:
        raise ValueError('必須有四件限定商品')
    if ITEMS[0][3] != 1500 or ITEMS[-1][3] != 1500000:
        raise ValueError('售價範圍與核准版本不符')
    for sku, brand, name, price, stat, bonus, uses, limited in ITEMS:
        if not (0 < len(name) <= 100 and price > 0):
            raise ValueError(f'商品資料錯誤：{sku}')
        if uses != 0 or not 0 <= bonus <= 15 or bool(stat) != bool(bonus): raise ValueError(f'{sku} 珠寶效果錯誤')

def init_db():
    shop.init_shop_db()
    pass
    with transaction() as conn:
        conn.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            guild_id TEXT NOT NULL, sku TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, sku), UNIQUE(guild_id, product_id))''')
        conn.execute('DROP TRIGGER IF EXISTS rp_b03_price_floor')

def seed_guild(guild_id):
    validate()
    gid = str(guild_id)
    init_db()
    with transaction() as conn:
        # 歷史商品停售；不刪任何舊背包或使用次數紀錄。
        conn.execute('''UPDATE shop_products SET active=0, updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND active=1 AND (
                category LIKE ? OR description LIKE ?
            ) AND description NOT LIKE ?''',
            (gid, 'B03%', 'B03%', VERSION + '%'))
        for sku, brand, name, price, stat, bonus, uses, limited in ITEMS:
            old = conn.execute(f'''SELECT p.id, p.description FROM {TABLE} m
                JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
                WHERE m.guild_id=? AND m.sku=?''', (gid,sku)).fetchone()
            if old and str(old['description'] or '').startswith(VERSION):
                continue
            if old:
                conn.execute('UPDATE shop_products SET active=0 WHERE guild_id=? AND id=?', (gid,old['id']))
                conn.execute(f'DELETE FROM {TABLE} WHERE guild_id=? AND sku=?', (gid,sku))
            description = f'{VERSION}｜{sku}｜{brand}｜' + (f'穿戴期間容貌 +{bonus}；卸下取消。' if bonus else '永久收藏／送禮，不加數值。')
            cursor = conn.execute('''INSERT INTO shop_products (
                guild_id,name,category,description,price,stock,scope,
                effect_kind,effect_stat,effect_value,effect_context,
                active,created_at,updated_at) VALUES (?,?,?,?,?,?,'public',?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)''',
                (gid,name,CATEGORY,description,price,0 if limited else None,
                 'context' if bonus else 'none',stat,bonus,'穿戴期間' if bonus else None))
            pid = int(cursor.lastrowid)
            conn.execute(f'INSERT INTO {TABLE} (guild_id,sku,product_id) VALUES (?,?,?)', (gid,sku,pid))
            pass

def get_catalog(guild_id, page=0):
    with get_connection() as conn:
        rows = conn.execute(f'''SELECT m.sku,p.name,p.price,p.effect_stat,p.effect_value,p.stock
            FROM {TABLE} m JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            
            WHERE m.guild_id=? AND p.active=1 AND p.description LIKE ?
            ORDER BY p.price ASC,m.sku ASC''', (str(guild_id),VERSION+'%')).fetchall()
    last=max(0,(len(rows)-1)//8)
    page=min(max(0,int(page)),last)
    lines=[f'💎 {CATEGORY}｜{len(rows)} 件｜第 {page+1}/{last+1} 頁']
    for row in rows[page*8:page*8+8]:
        effect = f"容貌 +{row['effect_value']}（穿戴期間）" if row['effect_value'] else '純收藏／送禮'
        stock='無限庫存' if row['stock'] is None else f"限定庫存 {row['stock']}"
        lines.append(f"{row['sku']}｜{row['name']}｜{row['price']:,} 金幣｜{effect}｜{stock}")
    return '\n'.join(lines),page,last

def set_limited_stock(guild_id,sku,amount):
    sku=str(sku).upper().strip()
    if sku not in LIMITED or type(amount) is not int or amount<0:
        raise ValueError('只可設定四件限定商品；數量須為非負整數。')
    gid=str(guild_id)
    with transaction() as conn:
        cursor=conn.execute(f'''UPDATE shop_products SET stock=?,updated_at=CURRENT_TIMESTAMP
          WHERE guild_id=? AND id=(SELECT product_id FROM {TABLE} WHERE guild_id=? AND sku=?)''',
          (amount,gid,gid,sku))
        if cursor.rowcount!=1:
            raise ValueError('尚未上架該商品。')

class ShopCog(commands.Cog):
    group=app_commands.Group(name='b03',description='B03 珠寶鐘錶管理',guild_only=True)
    def __init__(self,bot): self.bot=bot
    async def cog_load(self): await asyncio.to_thread(init_db)
    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            try: await asyncio.to_thread(seed_guild,guild.id)
            except Exception: LOG.exception('b03 自動上架失敗 guild=%s',guild.id)
    @group.command(name='上架',description='群主核對並上架核准的50件商品')
    async def publish(self,interaction:discord.Interaction):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('只有群主可上架。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(seed_guild,interaction.guild_id)
            message='✅ 已核對 b03 正式50件商品。限定款初始缺貨，請另設庫存。'
        except Exception:
            LOG.exception('b03 上架失敗');message='⚠️ 上架失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)
    @group.command(name='查詢',description='依售價從低到高查詢商品')
    async def query(self,interaction:discord.Interaction,頁數:int=1):
        await interaction.response.defer(ephemeral=True)
        try: result,_,_=await asyncio.to_thread(get_catalog,interaction.guild_id,max(0,頁數-1))
        except Exception:
            LOG.exception('b03 查詢失敗');result='⚠️ 查詢失敗，請查看 Render Logs。'
        await interaction.followup.send(result[:1900],ephemeral=True)
    @group.command(name='庫存',description='群主設定限定款庫存')
    @app_commands.describe(商品代碼='四件限定款的代碼',數量='現有可販售數量')
    async def stock(self,interaction:discord.Interaction,商品代碼:str,數量:int):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('只有群主可設定庫存。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(set_limited_stock,interaction.guild_id,商品代碼,數量)
            result=f'✅ {商品代碼.upper()} 庫存已設定為 {數量}。'
        except ValueError as exc: result=f'⚠️ {exc}'
        except Exception:
            LOG.exception('b03 庫存操作失敗');result='⚠️ 庫存操作失敗，請查看 Render Logs。'
        await interaction.followup.send(result,ephemeral=True)

async def setup(bot): await bot.add_cog(ShopCog(bot))
