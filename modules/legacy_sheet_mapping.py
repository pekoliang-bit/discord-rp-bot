"""舊版人設單對照：每服範本、確定性欄位匹配、補正回覆與繼續登記。

管理員設定範本連結及欄位對應；不存取外站內容，不猜測未知欄位。
未完成補正絕不建立角色；玩家要回覆 bot 提示訊息並 @bot（可在無 Message Content Intent 下運作）。
"""
from __future__ import annotations
import hashlib
import json
import logging
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

import discord
from discord.ext import commands

from core.database import get_connection, transaction

LOG = logging.getLogger(__name__)
FIELD_RE = re.compile(r'^\s*(?:[-*]\s*)?([^：:\n]{1,45})\s*[：:]\s*(.*?)\s*$')
LINK_RE = re.compile(r'^https://(?:www\.)?discord(?:app)?\.com/channels/\d+/\d+/\d+/?$')
# 固定系統欄位 + 識別欄位；不接受把自由文字當成金幣或任意 SQL 欄位。
CANONICAL = (
    '本名／藝名','角色姓名','姓名','陣營','生日','年齡','性別','國籍','學歷','職業','擅長語言',
    '外貌氣質','性格','標籤','身高／體重','角色照片','生平簡述','主攻賽道','出道資歷',
    '流量熱度','商業價值','路人緣','公關','影響指數','容貌','才智','歌唱','舞蹈',
    '演繹','主持','綜藝','個人才藝','死忠粉絲數','活躍黑粉數','大眾認知度',
    '持有金錢','健康值','CP 好感度'
)
_ALIASES = {
    '藝名':'本名／藝名','本名':'本名／藝名','名字':'角色姓名','角色名字':'角色姓名',
    '所屬':'陣營','所屬陣營':'陣營','歸屬':'陣營','所屬勢力':'陣營',
    '出生日期':'生日','出生月日':'生日','民族':'國籍','工作':'職業',
    '外貌':'外貌氣質','性格特質':'性格','人物標籤':'標籤',
    '才藝':'個人才藝','唱跳':'舞蹈','演技':'演繹','演戲':'演繹',
    '人氣':'流量熱度','熱度':'流量熱度','知名度':'大眾認知度',
    '粉絲數':'死忠粉絲數','黑粉數':'活躍黑粉數',
}
NUMERIC_FIELDS = {'流量熱度','商業價值','路人緣','公關','影響指數','容貌','才智',
                  '歌唱','舞蹈','演繹','主持','綜藝','個人才藝',
                  '死忠粉絲數','活躍黑粉數','大眾認知度','年齡','健康值'}
_CANON_BY_NORM = {re.sub(r'[\s_／/()（）【】\-]+','',n).casefold():n for n in CANONICAL}


def norm(label):
    return re.sub(r'[\s_／/()（）【】\-]+','',str(label)).casefold()


def normalize_target(raw):
    text=str(raw or '').strip()
    if text in _ALIASES:
        return _ALIASES[text]
    return _CANON_BY_NORM.get(norm(text))


def fields_from_text(text):
    result={}
    for line in (text or '').splitlines():
        hit=FIELD_RE.match(line)
        if hit:
            key=hit.group(1).strip().lstrip('# ').strip()
            result.setdefault(key,hit.group(2).strip())
    return result


def ensure_tables():
    with transaction() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS rp_legacy_sheet_templates (
            guild_id TEXT NOT NULL, template_url TEXT NOT NULL, title TEXT NOT NULL,
            fields_json TEXT NOT NULL, aliases_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(guild_id,template_url))''')
        db.execute('''CREATE TABLE IF NOT EXISTS rp_legacy_sheet_pending (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
            source_message_id TEXT NOT NULL, source_channel_id TEXT NOT NULL,
            source_url TEXT NOT NULL, source_hash TEXT NOT NULL,
            prompt_message_id TEXT, prompt_channel_id TEXT,
            actor_id TEXT NOT NULL, owner_id TEXT NOT NULL,
            kind TEXT NOT NULL, role_name TEXT NOT NULL, character_id INTEGER,
            matched_template_url TEXT NOT NULL, sheet_text TEXT NOT NULL,
            mapping_json TEXT NOT NULL, unresolved_json TEXT NOT NULL,
            extra_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(guild_id,source_message_id))''')
        db.execute('''CREATE INDEX IF NOT EXISTS idx_rp_legacy_prompt
            ON rp_legacy_sheet_pending(guild_id,prompt_message_id,status)''')


def save_template(gid, url, title, fields):
    if not url.startswith('https://') or urlsplit(url).username or urlsplit(url).password:
        raise ValueError('範本必須使用 https:// 開頭的正式連結。')
    if len(url)>800 or not fields or len(fields)>120:
        raise ValueError('範本連結過長，或未提供有效欄位（最多 120 欄）。')
    with transaction() as db:
        db.execute('''INSERT INTO rp_legacy_sheet_templates(guild_id,template_url,title,fields_json)
            VALUES(?,?,?,?) ON CONFLICT(guild_id,template_url)
            DO UPDATE SET title=excluded.title,fields_json=excluded.fields_json''',
            (str(gid),url,title[:80],json.dumps(fields,ensure_ascii=False)))


def update_alias(gid, old, target):
    canonical=normalize_target(target)
    if not canonical:
        raise ValueError('目標欄位不在系統支援清單，請填寫系統標準名稱。')
    with transaction() as db:
        rows=db.execute('SELECT template_url,aliases_json FROM rp_legacy_sheet_templates WHERE guild_id=?', (str(gid),)).fetchall()
        if not rows:
            raise ValueError('請先設定舊版空白人設單範本。')
        for row in rows:
            mapping=json.loads(row['aliases_json'] or '{}')
            mapping[old.strip()]=canonical
            db.execute('UPDATE rp_legacy_sheet_templates SET aliases_json=? WHERE guild_id=? AND template_url=?',
                       (json.dumps(mapping,ensure_ascii=False),str(gid),row['template_url']))
    return canonical


def templates(gid):
    with get_connection() as db:
        return db.execute('SELECT * FROM rp_legacy_sheet_templates WHERE guild_id=? ORDER BY created_at', (str(gid),)).fetchall()


def match_legacy(gid, text):
    """沒有已設定範本或找不到明確的範本欄位時，不攔截一般角色單。"""
    data=fields_from_text(text)
    if not data:
        return None
    choices=[]
    for row in templates(gid):
        try:
            labels=json.loads(row['fields_json'])
            custom=json.loads(row['aliases_json'] or '{}')
        except (ValueError,TypeError):
            continue
        found=sum(1 for f in data if norm(f) in {norm(s) for s in labels})
        if found >= 2 and found >= min(3,max(2,len(labels)//5)):
            choices.append((found,row,custom))
    if not choices:
        return None
    _, selected, custom=max(choices,key=lambda v:v[0])
    mapping={};unresolved=[]
    for key in data:
        target=custom.get(key) or normalize_target(key)
        if target:
            mapping[key]=target
        else:
            unresolved.append(key)
    return selected, mapping, unresolved


def render_sheet(text,mapping,extra=None):
    extra=extra or {}
    rendered=[]
    for line in text.splitlines():
        m=FIELD_RE.match(line)
        if m and m.group(1).strip().lstrip('# ').strip() in mapping:
            label=m.group(1).strip().lstrip('# ').strip()
            rendered.append(f'{mapping[label]}：{m.group(2).strip()}')
        else:
            rendered.append(line)
    for k,v in extra.items():
        if k in CANONICAL:
            rendered=[line for line in rendered if not (FIELD_RE.match(line) and
                       normalize_target(FIELD_RE.match(line).group(1).strip()) == k)]
            rendered.append(f'{k}：{v}')
    return '\n'.join(rendered)


async def intercept_registration(interaction, *, kind, name, source_message, owner_id, character_id=None):
    """建立角色前執行。傳回修正後文字；有疑問則送出補正通知並中斷。"""
    result=match_legacy(interaction.guild_id,source_message.content or '')
    if result is None:
        # 已登記舊單範本時，不允許來源格式完全無法辨識卻默默略過對照。
        defined = templates(interaction.guild_id)
        if defined:
            source_fields = fields_from_text(source_message.content or '')
            clear_modern = sum(1 for k in source_fields if normalize_target(k) is not None) >= 3
            if not clear_modern:
                raise ValueError('角色單無法辨識為已登記舊版範本或新版格式；請管理員確認範本欄位，避免錯誤登記。')
        return source_message.content or ''
    row,mapping,missing=result
    converted=render_sheet(source_message.content or '',mapping)
    if kind=='official_npc':
        from modules.official_npc_channels import extract_faction
        if extract_faction(converted)=='未分配':
            missing.append('陣營（請回覆「陣營：實際陣營名稱」）')
    for original,target in mapping.items():
        if target in NUMERIC_FIELDS:
            raw=fields_from_text(source_message.content or '').get(original,'')
            if not re.fullmatch(r'\d{1,12}',raw.replace(',','').replace('，','')):
                missing.append('數值待補：'+target)
    missing=list(dict.fromkeys(missing))
    if not missing:
        return converted
    ensure_tables()
    guild=interaction.guild
    channel=interaction.channel
    if not isinstance(channel,(discord.TextChannel,discord.Thread)):
        raise ValueError('補正通知需要在伺服器文字頻道操作。')
    with transaction() as db:
        previous=db.execute('SELECT prompt_message_id,status FROM rp_legacy_sheet_pending WHERE guild_id=? AND source_message_id=?',
                            (str(guild.id),str(source_message.id))).fetchone()
        if previous and previous['status'] in ('pending','processing'):
            raise ValueError('這張角色單已有待補正通知，請先回覆該通知，不要重複登記。')
    lines='\n'.join(f'• {x}' for x in missing[:25])
    notice=await channel.send(
        f'📝 <@{owner_id}> 舊版人設單欄位尚未對應完成，**目前尚未登記角色**。\n'
        f'角色：**{discord.utils.escape_markdown(name)}**｜類型：{kind}\n'
        f'需補正：\n{lines[:1150]}\n\n'
        '請**回覆這則機器人訊息並 @機器人**，逐行填寫：\n'
        '`舊欄位名稱 = 系統欄位名稱`\n'
        '數值有誤時填 `容貌：150`（依實際欄位）。缺少陣營時填 `陣營：實際陣營名稱`。\n'
        '也可以點擊下方「📝 補正人設單欄位」按鈕。\n'
        '只允許原提交人或管理員補正；完成後機器人會自動繼續原登記流程。',
        allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=int(owner_id))]),
        view=LegacyCorrectionView())
    with transaction() as db:
        db.execute('''INSERT INTO rp_legacy_sheet_pending
            (guild_id,source_message_id,source_channel_id,source_url,source_hash,
             prompt_message_id,prompt_channel_id,actor_id,owner_id,kind,role_name,character_id,
             matched_template_url,sheet_text,mapping_json,unresolved_json,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending')
            ON CONFLICT(guild_id,source_message_id) DO UPDATE SET
              prompt_message_id=excluded.prompt_message_id,prompt_channel_id=excluded.prompt_channel_id,
              actor_id=excluded.actor_id,owner_id=excluded.owner_id,kind=excluded.kind,
              role_name=excluded.role_name,character_id=excluded.character_id,
              matched_template_url=excluded.matched_template_url,sheet_text=excluded.sheet_text,
              source_hash=excluded.source_hash,mapping_json=excluded.mapping_json,
              unresolved_json=excluded.unresolved_json,status='pending' ''',
            (str(guild.id),str(source_message.id),str(source_message.channel.id),source_message.jump_url,
             hashlib.sha256((source_message.content or '').encode()).hexdigest(),
             str(notice.id),str(channel.id),str(interaction.user.id),str(owner_id),kind,name,character_id,
             row['template_url'],source_message.content or '',json.dumps(mapping,ensure_ascii=False),
             json.dumps(missing,ensure_ascii=False)))
    raise ValueError(f'已發送補正通知：{notice.jump_url}。請回覆該訊息，全部完成後才會正式登記。')


def parse_reply(text):
    data={};extra={}
    text=re.sub(r'^<@!?\d+>\s*','',text or '').strip()
    for line in text.splitlines():
        if '=' in line:
            key,target=[s.strip() for s in line.split('=',1)]
            if key and target:
                canonical=normalize_target(target)
                if not canonical:
                    raise ValueError(f'「{target}」不是已知系統欄位，請改用系統標準欄位名。')
                data[key]=canonical
        else:
            m=FIELD_RE.match(line)
            if m:
                name=normalize_target(m.group(1))
                value=m.group(2).strip()
                if name=='陣營':
                    extra['陣營']=value
                elif name in NUMERIC_FIELDS and re.fullmatch(r'\d{1,12}',value.replace(',','').replace('，','')):
                    extra[name]=value.replace(',','').replace('，','')
    return data,extra


async def apply_correction(bot,guild,actor,source_prompt_id,reply_text):
    ensure_tables()
    with get_connection() as db:
        row=db.execute('''SELECT * FROM rp_legacy_sheet_pending
            WHERE guild_id=? AND prompt_message_id=? AND status='pending' ''',
            (str(guild.id),str(source_prompt_id))).fetchone()
    if row is None:
        raise ValueError('找不到待補正的通知，或這張角色單已完成登記。')
    if int(actor.id) not in (int(row['actor_id']),int(row['owner_id'])) and not (
        actor.id==guild.owner_id or actor.guild_permissions.administrator):
        raise PermissionError('只有原登記人、角色擁有者或管理員可以補正。')
    supplied,extra=parse_reply(reply_text)
    mapping=json.loads(row['mapping_json']);pending=json.loads(row['unresolved_json'])
    pending_real=[x for x in pending if not x.startswith('陣營（')]
    for source,target in supplied.items():
        if source not in pending_real:
            raise ValueError(f'「{source}」不在這張人設單的待補正欄位內。')
        mapping[source]=target
    remaining=[x for x in pending_real if (x not in supplied if not x.startswith('數值待補：')
              else x.split('：',1)[1] not in extra)]
    faction_pending=any(x.startswith('陣營（') for x in pending)
    if faction_pending and not (extra.get('陣營') or json.loads(row['extra_json'] or '{}').get('陣營')):
        remaining.append('陣營（請填「陣營：名稱」）')
    existing_extra=json.loads(row['extra_json'] or '{}')
    existing_extra.update(extra)
    with transaction() as db:
        db.execute('UPDATE rp_legacy_sheet_pending SET mapping_json=?,unresolved_json=?,extra_json=? WHERE id=? AND status=?',
                   (json.dumps(mapping,ensure_ascii=False),json.dumps(remaining,ensure_ascii=False),
                    json.dumps(existing_extra,ensure_ascii=False),row['id'],'pending'))
    if remaining:
        return '已保存本次補正，仍缺少：'+ '、'.join(remaining[:20])
    # 第一次成功補正後更新欄位對照庫，讓後續同服舊單自動辨識。
    role_owner=await guild.fetch_member(int(row['owner_id']))
    initiator=await guild.fetch_member(int(row['actor_id']))
    source_channel=guild.get_channel_or_thread(int(row['source_channel_id'])) or await guild.fetch_channel(int(row['source_channel_id']))
    original=await source_channel.fetch_message(int(row['source_message_id']))
    if hashlib.sha256((original.content or '').encode()).hexdigest()!=row['source_hash']:
        raise ValueError('原始角色單在補正期間被修改，請重新提交角色單，以免套用過期數值。')
    from modules.character_sheet_registration import do_register
    context=SimpleNamespace(guild=guild,guild_id=guild.id,user=initiator,channel=source_channel)
    converted=render_sheet(row['sheet_text'],mapping,existing_extra)
    with transaction() as db:
        cursor=db.execute("UPDATE rp_legacy_sheet_pending SET status='processing' WHERE id=? AND status='pending'",(row['id'],))
        if cursor.rowcount!=1:
            raise ValueError('本次補正已被其他人處理，請勿重複提交。')
    try:
        created_id, _, _, _ = await do_register(
            context, row['kind'],row['role_name'], row['source_url'],row['character_id'],
            role_owner if int(row['owner_id']) != int(row['actor_id']) else None,
            original, sheet_text_override=converted, skip_legacy_check=True)
    except Exception:
        with transaction() as db:
            registered=db.execute('SELECT character_id FROM character_sheet_links WHERE guild_id=? AND message_id=?',
                                  (str(guild.id),str(row['source_message_id']))).fetchone()
            if registered:
                db.execute("UPDATE rp_legacy_sheet_pending SET status='completed' WHERE id=?",(row['id'],))
            else:
                db.execute("UPDATE rp_legacy_sheet_pending SET status='pending' WHERE id=? AND status='processing'",(row['id'],))
        if registered:
            return f'✅ 角色 #{registered["character_id"]} 已登記，但部分後續步驟發生錯誤，請管理員檢查論壇或通知。'
        raise
    with transaction() as db:
        db.execute("UPDATE rp_legacy_sheet_pending SET status='completed' WHERE id=?",(row['id'],))
    # 玩家提交的補正只作用於自己的角色單；全服欄位規則僅管理員可編輯。
    if actor.id==guild.owner_id or actor.guild_permissions.administrator:
        for old,new in supplied.items():
            update_alias(guild.id,old,new)
    return f'✅ 舊版人設單補正完成，角色 #{created_id} 已正式登記。若需要標籤設定，請至角色設定繼續操作。'


class TemplateModal(discord.ui.Modal,title='舊版人設單｜新增空白範本'):
    source_url=discord.ui.TextInput(label='空白人設單連結（HTTPS）',max_length=800)
    title_field=discord.ui.TextInput(label='範本名稱',default='舊版人設單',max_length=80)
    raw_fields=discord.ui.TextInput(label='空白單欄位（每行一個，可貼整份空白單）',style=discord.TextStyle.paragraph,
                                    required=False,max_length=3500)
    async def on_submit(self,i):
        if not is_admin(i):
            return await i.response.send_message('⛔ 僅管理員可設定範本。',ephemeral=True)
        await i.response.defer(ephemeral=True)
        url=self.source_url.value.strip()
        fields=fields_from_text(self.raw_fields.value or '')
        labels=list(fields) if fields else [line.strip().lstrip('-* ').strip() for line in (self.raw_fields.value or '').splitlines() if line.strip()]
        if not labels and LINK_RE.match(url):
            try:
                from modules.character_sheet_registration import fetch_sheet
                _,m=await fetch_sheet(i,url)
                labels=list(fields_from_text(m.content or ''))
            except (ValueError,discord.HTTPException):
                pass
        if not labels:
            return await i.followup.send('⚠️ 請貼上空白單的欄位列表。Google Docs 等外部連結不會被機器人自動開啟讀取。',ephemeral=True)
        try:
            save_template(i.guild_id,url,self.title_field.value,labels)
            await i.followup.send(f'✅ 已保存「{self.title_field.value}」：{len(labels)} 個欄位。之後提交的角色單會依這些欄位比對。',ephemeral=True)
        except ValueError as exc:
            await i.followup.send(f'⚠️ {exc}',ephemeral=True)


class AliasModal(discord.ui.Modal,title='舊版人設單｜欄位對應'):
    old=discord.ui.TextInput(label='舊版欄位名稱',max_length=45)
    new=discord.ui.TextInput(label='系統標準欄位名稱',max_length=45)
    async def on_submit(self,i):
        if not is_admin(i):
            return await i.response.send_message('⛔ 僅管理員可設定。',ephemeral=True)
        try:
            target=update_alias(i.guild_id,self.old.value,self.new.value)
            await i.response.send_message(f'✅ 已設定：{self.old.value} → {target}',ephemeral=True)
        except ValueError as exc:
            await i.response.send_message(f'⚠️ {exc}',ephemeral=True)



class RemoveTemplateModal(discord.ui.Modal,title='舊版人設單｜移除範本'):
    url=discord.ui.TextInput(label='要移除的範本連結',max_length=800)
    async def on_submit(self,i):
        if not is_admin(i):
            return await i.response.send_message('⛔ 僅管理員可移除範本。',ephemeral=True)
        with transaction() as db:
            result=db.execute('DELETE FROM rp_legacy_sheet_templates WHERE guild_id=? AND template_url=?',
                              (str(i.guild_id),self.url.value.strip()))
        await i.response.send_message('✅ 範本已移除。' if result.rowcount else '找不到這份範本。',ephemeral=True)

def is_admin(i):
    from core.npc_owner_access_v24 import is_server_admin
    return is_server_admin(i)


class LegacyTemplateView(discord.ui.View):
    def __init__(self,interaction):
        super().__init__(timeout=600)
        self.author=interaction.user.id;self.guild_id=interaction.guild_id
    async def interaction_check(self,i):
        if i.user.id!=self.author or i.guild_id!=self.guild_id or not is_admin(i):
            await i.response.send_message('⛔ 僅原管理員可使用此面板。',ephemeral=True)
            return False
        return True
    @discord.ui.button(label='➕ 登記空白範本連結',style=discord.ButtonStyle.primary)
    async def add(self,i,b):
        await i.response.send_modal(TemplateModal())
    @discord.ui.button(label='🔗 舊欄位對應',style=discord.ButtonStyle.secondary)
    async def alias(self,i,b):
        await i.response.send_modal(AliasModal())
    @discord.ui.button(label='🗑️ 移除範本',style=discord.ButtonStyle.danger)
    async def remove(self,i,b):
        await i.response.send_modal(RemoveTemplateModal())
    @discord.ui.button(label='📋 查看範本',style=discord.ButtonStyle.secondary)
    async def listing(self,i,b):
        rows=templates(i.guild_id)
        content='\n'.join(f'• {row["title"]}：{row["template_url"]}' for row in rows) or '尚未設定。'
        await i.response.send_message(content[:1900],ephemeral=True)


class CorrectionModal(discord.ui.Modal,title='舊版人設單｜補正資料'):
    corrections=discord.ui.TextInput(
        label='依通知填寫欄位對應或數值（每行一筆）',
        style=discord.TextStyle.paragraph,max_length=3800)
    def __init__(self,prompt_id):
        super().__init__()
        self.prompt_id=prompt_id
    async def on_submit(self,i):
        await i.response.defer(ephemeral=True)
        try:
            result=await apply_correction(i.client,i.guild,i.user,self.prompt_id,self.corrections.value)
        except (PermissionError,ValueError) as exc:
            result=f'⚠️ {exc}'
        except Exception:
            LOG.exception('舊版人設單補正表單失敗')
            result='⚠️ 補正發生錯誤，角色可能尚未建立，請管理員查看 Render Logs。'
        await i.followup.send(result[:1900],ephemeral=True)


class LegacyCorrectionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    @discord.ui.button(label='📝 補正人設單欄位',style=discord.ButtonStyle.primary,
                       custom_id='rp_legacy_sheet:correct:v1')
    async def correct(self,i,b):
        if i.guild is None or i.message is None:
            return await i.response.send_message('請在原通知所在伺服器操作。',ephemeral=True)
        await i.response.send_modal(CorrectionModal(str(i.message.id)))


class LegacySheetCog(commands.Cog):
    def __init__(self,bot):self.bot=bot
    async def cog_load(self):
        ensure_tables()
        self.bot.add_view(LegacyCorrectionView())
    @commands.Cog.listener()
    async def on_message(self,message):
        if message.guild is None or message.author.bot or not message.reference or not message.content:
            return
        text=message.content
        mentioned=self.bot.user and self.bot.user.id in {m.id for m in message.mentions}
        if not mentioned:
            return  # 未開啟 message_content intent 時也可讀取 @bot 的訊息。
        with get_connection() as db:
            active=db.execute("SELECT 1 FROM rp_legacy_sheet_pending WHERE guild_id=? AND prompt_message_id=? AND status='pending'",
                              (str(message.guild.id),str(message.reference.message_id))).fetchone()
        if not active:
            return
        try:
            answer=await apply_correction(self.bot,message.guild,message.author,message.reference.message_id,text)
        except (ValueError,PermissionError) as exc:
            answer=f'⚠️ {exc}'
        except Exception:
            LOG.exception('舊版角色單補正失敗')
            answer='⚠️ 補正失敗，請管理員查看 Render Logs；角色尚未新增。'
        await message.reply(answer[:1900],mention_author=False)

    @discord.app_commands.command(name='舊單補正',description='回覆舊人設單缺漏欄位（不需開啟訊息內容 Intent）')
    @discord.app_commands.guild_only()
    async def correct(self,i:discord.Interaction,通知訊息id:str,補正內容:str):
        await i.response.defer(ephemeral=True)
        try:
            text=await apply_correction(self.bot,i.guild,i.user,通知訊息id,補正內容)
        except (ValueError,PermissionError) as exc:
            text=f'⚠️ {exc}'
        except Exception:
            LOG.exception('舊版角色單 slash 補正失敗')
            text='⚠️ 操作失敗，請管理員查看 Render Logs。'
        await i.followup.send(text[:1900],ephemeral=True)


async def setup(bot):
    await bot.add_cog(LegacySheetCog(bot))
