"""B02 美妝保養 V2：核准的 50 件商品與永久可重購消耗品。

舊版 B02 商品停售，不更改已購商品 ID／背包紀錄。
四件限定商品初始庫存 0；由群主使用 /b02 庫存 設定。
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
VERSION = "B02-V2-20261209"
CATEGORY = "B02 美妝保養店"
# 商品代碼、商品名稱、售價、每次容貌增加、每件使用次數、限定
ITEMS = [('BM-001', '清新薄荷護唇膏', 800, 5, 2, False),
 ('BM-002', '柔潤護手霜', 1100, 5, 2, False),
 ('BM-003', '溫和潔顏慕斯', 1500, 5, 3, False),
 ('BM-004', '水潤保濕面膜組', 1900, 5, 3, False),
 ('BM-005', '絲滑護髮精華', 2400, 5, 4, False),
 ('BM-006', '柔光保濕潔面乳', 3000, 5, 4, False),
 ('BM-007', '玫瑰潤色護唇膏', 3600, 6, 3, False),
 ('BM-008', '水晶亮澤指甲油', 4300, 6, 3, False),
 ('BM-009', '晨露舒緩化妝水', 5000, 6, 4, False),
 ('BM-010', '輕透持妝粉底液', 5800, 6, 4, False),
 ('BM-011', '櫻粉腮紅盤', 6800, 6, 5, False),
 ('BM-012', '雲霧柔焦蜜粉', 7800, 6, 5, False),
 ('BM-013', '晶透光澤精華液', 9000, 7, 4, False),
 ('BM-014', '月光修容盤', 10500, 7, 4, False),
 ('BM-015', '玫瑰晨曦淡香水', 12000, 0, 0, False),
 ('BM-016', '絲絨妝前乳', 14800, 7, 7, False),
 ('BM-017', '霧感絲絨唇釉', 17000, 7, 5, False),
 ('BM-018', '星光立體眼影盤', 19500, 7, 5, False),
 ('BM-019', '極光修護晚霜', 22000, 7, 6, False),
 ('BM-020', '白茶木質香氛禮盒', 25000, 0, 0, False),
 ('BM-021', '璀璨光采精華液', 28000, 8, 5, False),
 ('BM-022', '專業妝容造型套組', 31000, 8, 5, False),
 ('BM-023', '奢華潤澤唇彩組', 34000, 8, 6, False),
 ('BM-024', '雪絨修護面膜禮盒', 37000, 8, 6, False),
 ('BM-025', '星鑽高光修容盤', 40000, 8, 6, False),
 ('BM-026', '典藏花漾香水組', 43000, 0, 0, False),
 ('BM-027', '夜幕抗倦美容精華', 46000, 8, 7, False),
 ('BM-028', '水晶煥膚護理組', 49000, 8, 7, False),
 ('BM-029', '絲綢光澤美妝套盒', 52000, 9, 5, False),
 ('BM-030', '午夜繁花限定香水', 55000, 0, 0, True),
 ('BM-031', '白金修護精華霜', 58000, 9, 6, False),
 ('BM-032', '星河專業彩妝禮箱', 62000, 9, 6, False),
 ('BM-033', '極致光采護膚套組', 66000, 9, 7, False),
 ('BM-034', '月華寶石香氛典藏盒', 70000, 0, 0, False),
 ('BM-035', '皇室御用護膚禮盒', 75000, 9, 8, False),
 ('BM-036', '霓光舞台彩妝套組', 80000, 9, 8, False),
 ('BM-037', '冰晶美肌護理禮箱', 85000, 9, 9, False),
 ('BM-038', '高級訂製香氛組', 90000, 0, 0, False),
 ('BM-039', '星燦頂級美容套組', 95000, 10, 7, False),
 ('BM-040', '永恆玫瑰限量香水', 100000, 0, 0, True),
 ('BM-041', '鑽光御顏精華禮盒', 105000, 10, 8, False),
 ('BM-042', '絕色高訂彩妝箱', 110000, 10, 8, False),
 ('BM-043', '天鵝絨御用護膚箱', 115000, 10, 9, False),
 ('BM-044', '寶石花園香氛典藏', 120000, 0, 0, False),
 ('BM-045', '皇室星鑽美妝禮箱', 125000, 10, 9, False),
 ('BM-046', '永晝煥采美容典藏組', 130000, 10, 10, False),
 ('BM-047', '月蝕玫瑰限定香氛', 135000, 0, 0, True),
 ('BM-048', '極夜珍珠御顏套組', 140000, 10, 10, False),
 ('BM-049', '星辰秘境皇家香水珍藏', 145000, 0, 0, True),
 ('BM-050', '永恆花冠奢華美容禮箱', 150000, 10, 10, False)]
LIMITED = frozenset(x[0] for x in ITEMS if x[5])

def validate():
    assert len(ITEMS) == 50 and len({x[0] for x in ITEMS}) == 50
    assert [x[2] for x in ITEMS] == sorted(x[2] for x in ITEMS)
    assert (ITEMS[0][2], ITEMS[-1][2]) == (800, 150000)
    assert len(LIMITED) == 4
    for sku, name, price, bonus, uses, limited in ITEMS:
        assert len(name) <= 100 and price >= 800
        assert (5 <= bonus <= 10 and 2 <= uses <= 10) or (bonus == uses == 0)

def init_db():
    shop.init_shop_db()
    init_durability_tables()
    with transaction() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS rp_b02_v2_skus (
            guild_id TEXT NOT NULL, sku TEXT NOT NULL, product_id INTEGER NOT NULL,
            PRIMARY KEY(guild_id,sku), UNIQUE(guild_id,product_id)
        )""")
        # 舊款不可再阻擋新核准定價；舊商品資料不刪除。
        conn.execute('DROP TRIGGER IF EXISTS rp_b02_price_floor')

def seed_guild(guild_id):
    validate()
    gid = str(guild_id)
    init_db()
    with transaction() as conn:
        # 舊版 B02 商品只停售，不刪除背包或使用實例。
        conn.execute("""UPDATE shop_products SET active=0,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND active=1 AND (
                category LIKE 'B02%' OR description LIKE 'B02 美妝保養%'
            ) AND description NOT LIKE ?""", (gid, VERSION + '%'))
        for sku, name, price, bonus, uses, limited in ITEMS:
            old = conn.execute("""SELECT p.id,p.description FROM rp_b02_v2_skus m
                JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
                WHERE m.guild_id=? AND m.sku=?""", (gid,sku)).fetchone()
            if old and str(old['description'] or '').startswith(VERSION):
                continue  # 重啟不重設已售罄商品的庫存
            if old:
                conn.execute('UPDATE shop_products SET active=0 WHERE guild_id=? AND id=?',(gid,old['id']))
                conn.execute('DELETE FROM rp_b02_v2_skus WHERE guild_id=? AND sku=?',(gid,sku))
            info = f"{VERSION}｜{sku}｜" + (f"使用一次容貌 +{bonus}；每件可使用 {uses} 次。" if bonus else "純收藏／送禮，無屬性加成。")
            cursor = conn.execute("""INSERT INTO shop_products (
                guild_id,name,category,description,price,stock,scope,effect_kind,
                effect_stat,effect_value,effect_context,active,created_at,updated_at)
                VALUES (?,?,?,?,?,?,'public',?,?,?,?,1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                (gid, name, CATEGORY, info, price, 0 if limited else None,
                 'instant' if bonus else 'none', '容貌' if bonus else None,bonus,None))
            pid = cursor.lastrowid
            conn.execute('INSERT INTO rp_b02_v2_skus(guild_id,sku,product_id) VALUES (?,?,?)',(gid,sku,pid))
            if bonus:
                conn.execute("""INSERT INTO item_use_settings(guild_id,product_id,category_code,max_uses)
                    VALUES (?,?,?,?)""",(gid,pid,'B02',uses))

def get_catalog(guild_id, page=0):
    gid=str(guild_id)
    with get_connection() as conn:
        rows=conn.execute("""SELECT m.sku,p.name,p.price,p.effect_value,p.stock,u.max_uses
            FROM rp_b02_v2_skus m JOIN shop_products p ON p.guild_id=m.guild_id AND p.id=m.product_id
            LEFT JOIN item_use_settings u ON u.guild_id=p.guild_id AND u.product_id=p.id
            WHERE m.guild_id=? AND p.active=1 AND p.description LIKE ?
            ORDER BY p.price ASC,m.sku ASC""",(gid,VERSION+'%')).fetchall()
    last=max(0,(len(rows)-1)//10)
    page=min(max(0,int(page)),last)
    lines=[f'💄 B02 美妝保養｜{len(rows)} 件｜第 {page+1}/{last+1} 頁']
    for row in rows[page*10:page*10+10]:
        effect=(f"容貌 +{row['effect_value']}／次，{row['max_uses']} 次" if row['max_uses'] else '純收藏／送禮')
        stock='無限庫存' if row['stock'] is None else f"限定庫存 {row['stock']}"
        lines.append(f"{row['sku']}｜{row['name']}｜{row['price']:,} 金幣｜{effect}｜{stock}")
    return '\n'.join(lines),page,last

def set_limited_stock(guild_id, sku, amount):
    sku=str(sku).upper().strip()
    if sku not in LIMITED or type(amount) is not int or amount<0:
        raise ValueError('僅支援四件限定商品，庫存必須是非負整數。')
    gid=str(guild_id)
    with transaction() as conn:
        updated=conn.execute("""UPDATE shop_products SET stock=?,updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND id=(SELECT product_id FROM rp_b02_v2_skus WHERE guild_id=? AND sku=?)""",
            (amount,gid,gid,sku))
        if updated.rowcount!=1:
            raise ValueError('未上架此限定商品，請先執行 /b02 上架。')

def import_catalog(guild_id):
    seed_guild(guild_id)
    return '✅ B02 V2 已核對 50 件正式商品（不重設限定庫存）。'


def catalog_status(guild_id):
    text, _, _ = get_catalog(guild_id,0)
    return text

class B02Modal(discord.ui.Modal):
    """相容舊官方管理面板；不再允許匯入已廢止的舊文字商品。"""
    def __init__(self):
        super().__init__(title='確認上架 B02 正式 50 件', timeout=300)
        self.confirm=discord.ui.TextInput(label='請輸入「上架」確認', required=True,max_length=4)
        self.add_item(self.confirm)
    async def on_submit(self,interaction):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('僅限群主操作。',ephemeral=True);return
        if self.confirm.value.strip()!='上架':
            await interaction.response.send_message('未輸入「上架」，已取消。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(seed_guild,interaction.guild_id)
            msg='✅ 已核對 B02 正式 50 件商品；舊版文字批量匯入已停用。'
        except Exception:
            LOG.exception('B02 管理面板上架失敗');msg='⚠️ B02 上架失敗，請查看 Render Logs。'
        await interaction.followup.send(msg,ephemeral=True)

class B02Shop(commands.Cog):
    group=app_commands.Group(name='b02',description='B02 美妝保養管理',guild_only=True)
    def __init__(self,bot): self.bot=bot
    async def cog_load(self): await asyncio.to_thread(init_db)
    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            try: await asyncio.to_thread(seed_guild,str(guild.id))
            except Exception: LOG.exception('B02 V2 上架失敗，guild=%s',guild.id)
    @group.command(name='上架',description='群主核對並上架 B02 全部 50 件商品')
    async def publish(self,interaction:discord.Interaction):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('僅限群主操作。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(seed_guild,interaction.guild_id)
            message='✅ B02 已上架 50 件正式商品，限定款庫存預設 0。'
        except Exception:
            LOG.exception('B02 上架失敗');message='⚠️ 上架失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)
    @group.command(name='查詢',description='查看 B02 依價格排序的商品')
    async def status(self,interaction:discord.Interaction,頁數:int=1):
        await interaction.response.defer(ephemeral=True)
        try: content,_,_=await asyncio.to_thread(get_catalog,interaction.guild_id,max(0,頁數-1))
        except Exception:
            LOG.exception('B02 查詢失敗');content='⚠️ 查詢失敗，請查看 Render Logs。'
        await interaction.followup.send(content[:1900],ephemeral=True)
    @group.command(name='庫存',description='群主設定 B02 限定商品庫存')
    @app_commands.describe(商品代碼='BM-030、BM-040、BM-047、BM-049',數量='目前可販售數量')
    async def stock(self,interaction:discord.Interaction,商品代碼:str,數量:int):
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            await interaction.response.send_message('僅限群主操作。',ephemeral=True);return
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(set_limited_stock,interaction.guild_id,商品代碼,數量)
            message=f'✅ {商品代碼.upper()} 庫存已設定為 {數量}。'
        except ValueError as exc: message=f'⚠️ {exc}'
        except Exception: LOG.exception('B02 庫存修改失敗');message='⚠️ 更新失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)

async def setup(bot): await bot.add_cog(B02Shop(bot))
