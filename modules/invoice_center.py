"""遊戲發票中心 V1.0：本人查詢、手動領獎、開獎公告查詢。

公開頻道公告及角色固定通知帖的自動投遞尚需綁定頻道設定。
"""
from __future__ import annotations
import asyncio
import logging
import discord
from discord import app_commands
from discord.ext import commands, tasks
from core.database import transaction
from core import invoice_v1 as invoice

LOG = logging.getLogger(__name__)


def _my_character(gid, user_id, character_id):
    with transaction() as conn:
        row=conn.execute('SELECT id,owner_id,status FROM characters WHERE guild_id=? AND id=?',
                         (str(gid),int(character_id))).fetchone()
        if not row or str(row['owner_id'])!=str(user_id) or row['status']!='active':
            raise ValueError('只能查詢自己已啟用角色的發票。')


class InvoiceCenter(commands.Cog):
    group=app_commands.Group(name='發票',description='消費發票、中獎號碼及獎金領取',guild_only=True)

    def __init__(self,bot):
        self.bot=bot

    async def cog_load(self):
        self.draw_sweep.start()

    def cog_unload(self):
        self.draw_sweep.cancel()

    @tasks.loop(minutes=30)
    async def draw_sweep(self):
        for guild in self.bot.guilds:
            try:
                def task():
                    with transaction() as conn:
                        return invoice.draw_due(conn,guild.id)
                results=await asyncio.to_thread(task)
                if results:
                    LOG.info('發票開獎 guild=%s periods=%s',guild.id,results)
            except Exception:
                LOG.exception('發票開獎失敗 guild=%s',guild.id)

    @draw_sweep.before_loop
    async def wait_ready(self):
        await self.bot.wait_until_ready()

    @group.command(name='我的',description='查看自己角色最近的遊戲發票')
    async def mine(self,interaction:discord.Interaction,角色編號:int):
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(_my_character,interaction.guild_id,interaction.user.id,角色編號)
            rows=await asyncio.to_thread(invoice.list_invoices,interaction.guild_id,角色編號)
            lines=['🧾 最近的發票（僅本人可見）']
            for r in rows:
                detail=f"#{r['id']}｜{r['number'][:2]}-{r['number'][2:]}｜第{r['period']}期｜{r['amount']}金幣｜{r['status']}"
                if r['prize']: detail+=f"｜{r['prize']} {r['reward']} 金幣"
                lines.append(detail)
            if not rows: lines.append('尚無發票。')
            message='\n'.join(lines)[:1900]
        except ValueError as exc: message=f'⚠️ {exc}'
        except Exception: LOG.exception('發票查詢失敗');message='⚠️ 查詢失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)

    @group.command(name='開獎',description='查詢已開獎的公開號碼')
    async def results(self,interaction:discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            rows=await asyncio.to_thread(invoice.list_draws,interaction.guild_id)
            lines=['🎊 已開獎期別']
            for r in rows:
                lines.append(f"第{r['period']}期｜特別獎 {r['special']}｜特獎 {r['grand']}｜頭獎 {r['first']}")
            if not rows:lines.append('目前尚未開獎。')
            message='\n'.join(lines)[:1900]
        except Exception: LOG.exception('發票開獎查詢失敗');message='⚠️ 查詢失敗。'
        await interaction.followup.send(message,ephemeral=True)

    @group.command(name='領獎',description='領取自己角色已中獎且未過期的發票獎金')
    async def collect(self,interaction:discord.Interaction,角色編號:int,發票序號:int):
        await interaction.response.defer(ephemeral=True)
        try:
            await asyncio.to_thread(_my_character,interaction.guild_id,interaction.user.id,角色編號)
            money,prize=await asyncio.to_thread(invoice.claim,interaction.guild_id,角色編號,發票序號)
            message=f'🎉 {prize}已領取：{money:,} 金幣已發放至角色錢包！'
        except ValueError as exc:message=f'⚠️ {exc}'
        except Exception:LOG.exception('發票領獎失敗');message='⚠️ 領獎失敗，請查看 Render Logs。'
        await interaction.followup.send(message,ephemeral=True)

async def setup(bot):
    await bot.add_cog(InvoiceCenter(bot))
