"""虛構遊戲發票 V1.0：交易內開立、退款作廢、開獎、手動領獎。

付款來源須在成功扣款的同一個 transaction(conn) 中呼叫 issue_invoice。
不可在一般轉帳、贈款、押金等非合格消費呼叫。
"""
from __future__ import annotations
import secrets
from datetime import datetime, timedelta, timezone
from core.database import get_connection, transaction, get_or_create_account
from core.economy import _payment

TZ = timezone(timedelta(hours=8))
PRIZES = (
    ('特別獎', 1000000), ('特獎', 500000), ('頭獎', 200000),
    ('二獎', 50000), ('三獎', 20000), ('四獎', 8000),
    ('五獎', 3000), ('六獎', 1000), ('普獎', 300),
)
VALID_SOURCES = frozenset(('official_shop','player_shop','channel_shop','pet','asset','paid_event','paid_service'))


def now_taipei():
    return datetime.now(TZ)


def ensure_schema(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS rp_invoice_periods (
        guild_id TEXT NOT NULL, period INTEGER NOT NULL, begins_at TEXT NOT NULL,
        ends_at TEXT NOT NULL, draws_at TEXT NOT NULL,
        special TEXT, grand TEXT, first TEXT, drawn_at TEXT,
        PRIMARY KEY(guild_id,period))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS rp_invoices (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        source TEXT NOT NULL, source_key TEXT NOT NULL,
        character_id INTEGER NOT NULL, period INTEGER NOT NULL,
        number TEXT NOT NULL, amount INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'valid', prize TEXT, reward INTEGER NOT NULL DEFAULT 0,
        claimed_at TEXT, created_at TEXT NOT NULL,
        UNIQUE(guild_id,source,source_key), UNIQUE(guild_id,number,period))''')
    conn.execute('''CREATE INDEX IF NOT EXISTS rp_invoice_owners
        ON rp_invoices(guild_id,character_id,period)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS rp_invoice_settings (
        guild_id TEXT PRIMARY KEY, anchor_at TEXT NOT NULL)''')


def _period(conn, guild_id, when):
    gid=str(guild_id)
    row=conn.execute('SELECT anchor_at FROM rp_invoice_settings WHERE guild_id=?',(gid,)).fetchone()
    if row is None:
        anchor=when.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        conn.execute('INSERT INTO rp_invoice_settings(guild_id,anchor_at) VALUES (?,?)',(gid,anchor.isoformat()))
    else:
        anchor=datetime.fromisoformat(row['anchor_at'])
    if when < anchor:
        raise ValueError('發票日期不能早於本伺服器啟用日期')
    idx=(when-anchor).days//14 + 1
    start=anchor+timedelta(days=14*(idx-1))
    end=start+timedelta(days=14)
    drawing=end+timedelta(days=7,hours=20)
    conn.execute('''INSERT OR IGNORE INTO rp_invoice_periods
        (guild_id,period,begins_at,ends_at,draws_at) VALUES (?,?,?,?,?)''',
        (gid,idx,start.isoformat(),end.isoformat(),drawing.isoformat()))
    return idx


def issue_invoice(conn,guild_id,character_id,source,source_key,amount,*,when=None):
    """在已成功扣款的資料庫交易內執行；相同來源訂單只會開出一張。"""
    gid=str(guild_id)
    if source not in VALID_SOURCES or not str(source_key).strip() or len(str(source_key))>200:
        raise ValueError('發票來源或原始訂單識別碼無效')
    if type(amount) is not int or amount<1:
        return None  # 0 金幣訂單不取得發票
    ensure_schema(conn)
    previous=conn.execute('SELECT * FROM rp_invoices WHERE guild_id=? AND source=? AND source_key=?',
                          (gid,source,str(source_key))).fetchone()
    if previous:
        if int(previous['character_id'])!=int(character_id):
            raise ValueError('同筆訂單不得轉給不同角色開票')
        return previous['number']
    when=(when or now_taipei()).astimezone(TZ)
    idx=_period(conn,gid,when)
    alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    for _ in range(50):
        number=''.join(secrets.choice(alphabet) for _ in range(2))+f'{secrets.randbelow(100000000):08d}'
        exists=conn.execute('SELECT 1 FROM rp_invoices WHERE guild_id=? AND period=? AND number=?',
                            (gid,idx,number)).fetchone()
        if not exists:
            conn.execute('''INSERT INTO rp_invoices(guild_id,source,source_key,character_id,period,
                number,amount,created_at) VALUES (?,?,?,?,?,?,?,?)''',
                (gid,source,str(source_key),int(character_id),idx,number,amount,when.isoformat()))
            return number
    raise RuntimeError('無法產生唯一發票號碼')


def void_or_adjust(conn,guild_id,source,source_key,remaining_amount):
    """成功退款時在同一交易中呼叫；爭議案件須另鎖定兌獎。"""
    if type(remaining_amount) is not int or remaining_amount<0:
        raise ValueError('餘額不可為負')
    ensure_schema(conn)
    row=conn.execute('SELECT id,claimed_at FROM rp_invoices WHERE guild_id=? AND source=? AND source_key=?',
                     (str(guild_id),source,str(source_key))).fetchone()
    if not row: return False
    if row['claimed_at']:
        raise ValueError('已領獎發票退款需由管理員處理獎金追回，不可直接作廢')
    conn.execute('UPDATE rp_invoices SET amount=?,status=? WHERE id=?',
                 (remaining_amount,'valid' if remaining_amount>=1 else 'void',row['id']))
    return True


def _draw_numbers():
    nums=[f'{secrets.randbelow(100000000):08d}' for _ in range(3)]
    while len(set(nums))!=3:
        nums=[f'{secrets.randbelow(100000000):08d}' for _ in range(3)]
    return nums


def _prize(digits,special,grand,first):
    if digits==special: return PRIZES[0]
    if digits==grand: return PRIZES[1]
    if digits==first: return PRIZES[2]
    for width, entry in zip(range(7,1,-1), PRIZES[3:]):
        if digits[-width:]==first[-width:]: return entry
    return (None,0)


def draw_due(conn,guild_id,*,when=None):
    """補開所有已建立且到期的期別；同一期絕不重抽。"""
    ensure_schema(conn)
    when=(when or now_taipei()).astimezone(TZ)
    rows=conn.execute('''SELECT period,draws_at FROM rp_invoice_periods
        WHERE guild_id=? AND drawn_at IS NULL ORDER BY period''',(str(guild_id),)).fetchall()
    drawn=[]
    for p in rows:
        if when<datetime.fromisoformat(p['draws_at']): continue
        special,grand,first=_draw_numbers()
        cur=conn.execute('''UPDATE rp_invoice_periods SET special=?,grand=?,first=?,drawn_at=?
            WHERE guild_id=? AND period=? AND drawn_at IS NULL''',
            (special,grand,first,when.isoformat(),str(guild_id),p['period']))
        if cur.rowcount!=1: continue
        tickets=conn.execute('''SELECT id,number FROM rp_invoices WHERE guild_id=? AND period=? AND status='valid' ''',
                             (str(guild_id),p['period'])).fetchall()
        for ticket in tickets:
            label,reward=_prize(ticket['number'][-8:],special,grand,first)
            if reward:
                conn.execute('UPDATE rp_invoices SET prize=?,reward=? WHERE id=?',(label,reward,ticket['id']))
        drawn.append((p['period'],special,grand,first,len(tickets)))
    return drawn


def claim(guild_id,character_id,invoice_id,*,when=None):
    """事務性領獎，同張發票只會發一次；正式錢包由財務核心入帳。"""
    with transaction() as conn:
        ensure_schema(conn)
        gid=str(guild_id)
        row=conn.execute('''SELECT i.*,p.drawn_at FROM rp_invoices i
            JOIN rp_invoice_periods p ON p.guild_id=i.guild_id AND p.period=i.period
            WHERE i.guild_id=? AND i.character_id=? AND i.id=?''',
            (gid,int(character_id),int(invoice_id))).fetchone()
        if not row: raise ValueError('找不到該角色的發票')
        if row['status']!='valid' or row['claimed_at']:
            raise ValueError('發票已作廢或已領取')
        if not row['drawn_at'] or not row['reward']:
            raise ValueError('尚未開獎或本張沒有中獎')
        when=(when or now_taipei()).astimezone(TZ)
        if when>datetime.fromisoformat(row['drawn_at'])+timedelta(days=30):
            raise ValueError('已超過開獎後 30 天領獎期限')
        src=get_or_create_account(conn,gid,'system','invoice_prize_pool','treasury')
        dst=get_or_create_account(conn,gid,'character',str(character_id),'wallet')
        _payment(conn,gid,f'invoice:claim:{invoice_id}',src,dst,int(row['reward']),f'發票 {row["number"]} {row["prize"]}獎金')
        conn.execute("UPDATE rp_invoices SET claimed_at=?,status='claimed' WHERE id=? AND claimed_at IS NULL",
                     (when.isoformat(),invoice_id))
        return int(row['reward']),row['prize']


def list_invoices(guild_id,character_id,limit=12):
    with get_connection() as conn:
        ensure_schema(conn)
        return conn.execute('''SELECT id,number,period,amount,status,prize,reward,claimed_at
            FROM rp_invoices WHERE guild_id=? AND character_id=? ORDER BY id DESC LIMIT ?''',
            (str(guild_id),int(character_id),max(1,min(int(limit),50)))).fetchall()


def list_draws(guild_id,limit=6):
    with get_connection() as conn:
        ensure_schema(conn)
        return conn.execute('''SELECT period,draws_at,special,grand,first FROM rp_invoice_periods
            WHERE guild_id=? AND drawn_at IS NOT NULL ORDER BY period DESC LIMIT ?''',
            (str(guild_id),max(1,min(int(limit),30)))).fetchall()
