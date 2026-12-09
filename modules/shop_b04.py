"""B04 數位科技 V2｜正式核准 50 件，與舊版 SKU 隔離。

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
from modules.zzzz_item_durability import init_durability_tables

LOG = logging.getLogger(__name__)
VERSION = 'B04-V2-20261209'
CATEGORY = 'B04 數位科技店'
# (商品代碼, 品牌, 名稱, 售價, 屬性加成, 使用次數, 限定)
ITEMS = [
    ('DT-001', '星雲科技', '磁吸充電線', 1800, '個人才藝', 2, 2, False),
    ('DT-002', '聲域紀元', '入門有線耳機', 2500, '歌唱', 2, 2, False),
    ('DT-003', '享樂主義', '迷你藍牙喇叭', 3300, '個人才藝', 2, 3, False),
    ('DT-004', '零界工坊', '數位繪圖入門教材', 4200, '個人才藝', 2, 3, False),
    ('DT-005', '星雲科技', '行動電源', 5200, '才智', 3, 3, False),
    ('DT-006', '聲域紀元', '無線藍牙耳機', 6400, '歌唱', 3, 3, False),
    ('DT-007', '零界工坊', '基礎程式設計課程', 7800, '才智', 3, 3, False),
    ('DT-008', '享樂主義', '掌上型遊戲機', 9500, '個人才藝', 3, 4, False),
    ('DT-009', '星雲科技', '入門智慧手機', 11500, '才智', 3, 4, False),
    ('DT-010', '聲域紀元', '降噪頭戴耳機', 14000, '歌唱', 4, 4, False),
    ('DT-011', '零界工坊', '剪輯基礎教學套組', 17000, '個人才藝', 4, 4, False),
    ('DT-012', '星雲科技', '智慧運動手錶', 20500, '才智', 4, 4, False),
    ('DT-013', '享樂主義', '家用遊戲主機', 25000, '個人才藝', 4, 5, False),
    ('DT-014', '聲域紀元', '直播入門麥克風', 30000, '主持', 4, 5, False),
    ('DT-015', '星雲科技', '多功能平板電腦', 36000, '才智', 5, 5, False),
    ('DT-016', '零界工坊', '數位插畫進階課程', 43000, '個人才藝', 5, 5, False),
    ('DT-017', '聲域紀元', '專業監聽耳機', 51000, '歌唱', 5, 5, False),
    ('DT-018', '星雲科技', '高階智慧手機', 60000, '才智', 5, 6, False),
    ('DT-019', '享樂主義', '沉浸式 VR 裝置', 70000, '個人才藝', 5, 6, False),
    ('DT-020', '零界工坊', '資料分析進階教材', 82000, '才智', 6, 6, False),
    ('DT-021', '聲域紀元', '直播音訊混音器', 95000, '主持', 6, 6, False),
    ('DT-022', '星雲科技', '輕薄筆記型電腦', 110000, '才智', 6, 6, False),
    ('DT-023', '零界工坊', '攝影後製專業課程', 128000, '個人才藝', 6, 7, False),
    ('DT-024', '享樂主義', '高階遊戲主機套組', 148000, '個人才藝', 7, 7, False),
    ('DT-025', '聲域紀元', '錄音室級 USB 麥克風', 170000, '歌唱', 7, 7, False),
    ('DT-026', '星雲科技', '專業繪圖平板', 190000, '個人才藝', 7, 7, False),
    ('DT-027', '零界工坊', '程式架構專業課程', 210000, '才智', 7, 7, False),
    ('DT-028', '聲域紀元', '錄音介面控制台', 230000, '歌唱', 7, 8, False),
    ('DT-029', '星雲科技', '旗艦數位單眼相機', 250000, '個人才藝', 7, 8, False),
    ('DT-030', '享樂主義', '頂級遊戲電競套組', 270000, '個人才藝', 7, 8, False),
    ('DT-031', '零界工坊', '高級影像剪輯課程', 290000, '個人才藝', 8, 8, False),
    ('DT-032', '聲域紀元', '專業錄音室監聽套組', 310000, '歌唱', 8, 8, False),
    ('DT-033', '星雲科技', '高效能工作筆電', 330000, '才智', 8, 8, False),
    ('DT-034', '享樂主義', '沉浸式環繞音響系統', 350000, '歌唱', 8, 8, False),
    ('DT-035', '零界工坊', '人工智慧應用教材', 375000, '才智', 8, 9, False),
    ('DT-036', '聲域紀元', '專業直播聲學套組', 400000, '主持', 8, 9, False),
    ('DT-037', '星雲科技', '旗艦攝影工作站', 425000, '個人才藝', 9, 9, False),
    ('DT-038', '零界工坊', '高階數位創作課程', 450000, '個人才藝', 9, 9, False),
    ('DT-039', '享樂主義', '全景 VR 娛樂系統', 475000, '個人才藝', 9, 9, False),
    ('DT-040', '星雲科技', '專業影視後製電腦', 500000, '個人才藝', 9, 9, False),
    ('DT-041', '聲域紀元', '錄音室全套控制系統', 530000, '歌唱', 9, 9, False),
    ('DT-042', '零界工坊', '演算法研究訓練課程', 560000, '才智', 9, 10, False),
    ('DT-043', '星雲科技', '專業電影攝影套組', 590000, '個人才藝', 10, 10, False),
    ('DT-044', '享樂主義', '極致沉浸式娛樂艙', 620000, '個人才藝', 10, 10, False),
    ('DT-045', '零界工坊', '頂級創作技術課程', 650000, '個人才藝', 10, 10, False),
    ('DT-046', '聲域紀元', '旗艦錄音室主控台', 680000, '歌唱', 10, 10, False),
    ('DT-047', '星雲科技', '星際概念手機', 710000, '才智', 10, 10, True),
    ('DT-048', '享樂主義', '極光典藏遊戲主機', 740000, '個人才藝', 10, 10, True),
    ('DT-049', '聲域紀元', '永恆聲學典藏套組', 770000, '歌唱', 10, 10, True),
    ('DT-050', '零界工坊', '未來創作工作站', 800000, '個人才藝', 10, 10, True),
]
LIMITED = frozenset(x[0] for x in ITEMS if x[7])
TABLE = 'rp_b04_v2_skus'
OLD_TABLE = 'b04_catalog'

def validate():
    if len(ITEMS) != 50 or len({x[0] for x in ITEMS}) != 50:
        raise ValueError('必須有50件不同商品')
    if [x[3] for x in ITEMS] != sorted(x[3] for x in ITEMS):
        raise ValueError('商品價格必須由低到高')
    if len(LIMITED) != 4:
        raise ValueError('必須有四件限定商品')
    if ITEMS[0][3] != 1800 or ITEMS[-1][3] != 800000:
        raise ValueError('售價範圍與核准版本不符')
    for sku, brand, name, price, stat, bonus, uses, limited in ITEMS:
        if not (0 < len(name) <= 100 and price > 0):
            raise ValueError(f'商品資料錯誤：{sku}')
        if not (2 <= bonus <= 10 and 2 <= uses <= 10 and stat in {'個人才藝','歌唱','才智','主持'}): raise ValueError(f'{sku} 消耗商品錯誤')

def init_db():
    shop.init_shop_db()
    init_durability_tables()
    with transaction() as conn:
        conn.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            guild_id TEXT NOT NULL, sku TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, sku), UNIQUE(guild_id, product_id))''')
        conn.execute('DROP TRIGGER IF EXISTS rp_b04_price_floor')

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
            (gid, 'B04%', 'B04%', VERSION + '%'))
        for sku, brand, name, price, stat, bonus, uses, limited in ITEMS:
            old = conn.execute(f'''SELECT p.id, p.description FROM {TABLE} m
                JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
                WHERE m.guild_id=? AND m.sku=?''', (gid,sku)).fetchone()
            if old and str(old['description'] or '').startswith(VERSION):
                continue
            if old:
                conn.execute('UPDATE shop_products SET active=0 WHERE guild_id=? AND id=?', (gid,old['id']))
                conn.execute(f'DELETE FROM {TABLE} WHERE guild_id=? AND sku=?', (gid,sku))
            description = f'{VERSION}｜{sku}｜{brand}｜' + (f'每次使用{stat} +{bonus}；可使用 {uses} 次；次數耗盡即消失。')
            cursor = conn.execute('''INSERT INTO shop_products (
                guild_id,name,category,description,price,stock,scope,
                effect_kind,effect_stat,effect_value,effect_context,
                active,created_at,updated_at) VALUES (?,?,?,?,?,?,'public',?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)''',
                (gid,name,CATEGORY,description,price,0 if limited else None,
                 'instant',stat,bonus,None))
            pid = int(cursor.lastrowid)
            conn.execute(f'INSERT INTO {TABLE} (guild_id,sku,product_id) VALUES (?,?,?)', (gid,sku,pid))
            conn.execute('''INSERT INTO item_use_settings (guild_id,product_id,category_code,max_uses) VALUES (?,?,?,?)''', (gid,pid,'B04',uses))

def get_catalog(guild_id, page=0):
    with get_connection() as conn:
        rows = conn.execute(f'''SELECT m.sku,p.name,p.price,p.effect_stat,p.effect_value,p.stock,u.max_uses
            FROM {TABLE} m JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            LEFT JOIN item_use_settings u ON u.guild_id=p.guild_id AND u.product_id=p.id
            WHERE m.guild_id=? AND p.active=1 AND p.description LIKE ?
            ORDER BY p.price ASC,m.sku ASC''', (str(guild_id),VERSION+'%')).fetchall()
    last=max(0,(len(rows)-1)//8)
    page=min(max(0,int(page)),last)
    lines=[f'📱 {CATEGORY}｜{len(rows)} 件｜第 {page+1}/{last+1} 頁']
    for row in rows[page*8:page*8+8]:
        effect = f"{row['effect_stat']} +{row['effect_value']}／次，{row['max_uses']} 次"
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
    group=app_commands.Group(name='b04',description='B04 數位科技管理',guild_only=True)
    def __init__(self,bot): self.bot=bot
    async def cog_load(self): await asyncio.to_thread(init_db)
    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            try: await asyncio.to_thread(seed_guild,guild.id)
            except Exception: LOG.exception('b04 自動上架失敗 guild=%s',guild.id)
    @group.command(name='上架',description='群主核對並上架核准的50件商品')
    async def publish(self,interaction:discord.Interaction):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('只有群主可上架。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(seed_guild,interaction.guild_id)
            message='✅ 已核對 b04 正式50件商品。限定款初始缺貨，請另設庫存。'
        except Exception:
            LOG.exception('b04 上架失敗');message='⚠️ 上架失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)
    @group.command(name='查詢',description='依售價從低到高查詢商品')
    async def query(self,interaction:discord.Interaction,頁數:int=1):
        await interaction.response.defer(ephemeral=True)
        try: result,_,_=await asyncio.to_thread(get_catalog,interaction.guild_id,max(0,頁數-1))
        except Exception:
            LOG.exception('b04 查詢失敗');result='⚠️ 查詢失敗，請查看 Render Logs。'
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
            LOG.exception('b04 庫存操作失敗');result='⚠️ 庫存操作失敗，請查看 Render Logs。'
        await interaction.followup.send(result,ephemeral=True)

async def setup(bot): await bot.add_cog(ShopCog(bot))
