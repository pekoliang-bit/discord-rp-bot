"""B02 與遊戲發票 V1.0 離線測試，不連線 Turso 或 Discord。"""
import ast
import sqlite3
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def extracted(path, selected_functions, selected_names, namespace=None):
    tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    chosen=[]
    for n in tree.body:
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in selected_functions:
            chosen.append(n)
        if isinstance(n,(ast.Assign,ast.AnnAssign)):
            targets=n.targets if isinstance(n,ast.Assign) else [n.target]
            if any(isinstance(x,ast.Name) and x.id in selected_names for x in targets):
                chosen.append(n)
    scope=dict(namespace or {})
    exec(compile(ast.Module(body=chosen,type_ignores=[]),str(path),'exec'),scope)
    return scope


def test_b02_exact_approved_50():
    ns=extracted(ROOT/'modules/shop_b02.py',{'validate'}, {'ITEMS','LIMITED','VERSION'})
    ns['validate']()
    items=ns['ITEMS']
    assert len(items)==50
    assert (items[0][2],items[-1][2])==(800,150000)
    assert [x[2] for x in items]==sorted(x[2] for x in items)
    assert ns['LIMITED']=={'BM-030','BM-040','BM-047','BM-049'}
    assert all((5<=x[3]<=10 and 2<=x[4]<=10) or x[3]==x[4]==0 for x in items)


def test_durability_allows_b02_10():
    tree=ast.parse((ROOT/'modules/zzzz_item_durability.py').read_text(encoding='utf-8-sig'))
    config=next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CATEGORY_LIMITS' for t in n.targets))
    assert ast.literal_eval(config)['B02']==(2,10)


def invoice_engine():
    conn=sqlite3.connect(':memory:')
    conn.row_factory=sqlite3.Row
    ns=extracted(ROOT/'core/invoice_v1.py',
        {'ensure_schema','_period','issue_invoice','void_or_adjust','_draw_numbers','_prize','draw_due'},
        {'TZ','PRIZES','VALID_SOURCES'},
        {'secrets':secrets,'datetime':datetime,'timedelta':timedelta,'timezone':timezone})
    ns['now_taipei']=lambda:datetime(2027,1,1,12,tzinfo=ns['TZ'])
    return conn,ns


def test_invoice_one_per_order_and_refund():
    conn,ns=invoice_engine()
    a=ns['issue_invoice'](conn,'g',11,'official_shop','checkout:001',100)
    b=ns['issue_invoice'](conn,'g',11,'official_shop','checkout:001',100)
    c=ns['issue_invoice'](conn,'g',11,'official_shop','checkout:002',1)
    assert a==b and a!=c and len(a)==10
    assert conn.execute('SELECT COUNT(*) FROM rp_invoices').fetchone()[0]==2
    ns['void_or_adjust'](conn,'g','official_shop','checkout:001',0)
    assert conn.execute('SELECT status FROM rp_invoices WHERE source_key="checkout:001"').fetchone()[0]=='void'


def test_draw_after_seven_days_twenty_hours_idempotent():
    conn,ns=invoice_engine()
    t=datetime(2027,1,1,12,tzinfo=ns['TZ'])
    ns['issue_invoice'](conn,'g',11,'official_shop','order1',1,when=t)
    assert ns['draw_due'](conn,'g',when=datetime(2027,1,22,19,59,tzinfo=ns['TZ']))==[]
    results=ns['draw_due'](conn,'g',when=datetime(2027,1,22,20,0,tzinfo=ns['TZ']))
    assert len(results)==1 and results[0][0]==1
    assert ns['draw_due'](conn,'g',when=datetime(2027,1,23,tzinfo=ns['TZ']))==[]


def test_invoice_prize_endings():
    _,ns=invoice_engine()
    assert ns['_prize']('88776655','00000000','11111111','12346655')[0]=='五獎'
    assert ns['_prize']('88776655','00000000','11111111','12345655')[0]=='六獎'
    assert ns['_prize']('88776655','00000000','11111111','12345655')[1]==1000
    assert ns['_prize']('88776655','00000000','11111111','87654355')[1]==300


def test_b02_seed_idempotent_keeps_old_inventory_and_limited_stock():
    from contextlib import contextmanager
    conn=sqlite3.connect(':memory:')
    conn.row_factory=sqlite3.Row
    conn.executescript('''
        CREATE TABLE shop_products (
          id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
          name TEXT NOT NULL,category TEXT NOT NULL,description TEXT,
          price INTEGER,stock INTEGER,scope TEXT,effect_kind TEXT,
          effect_stat TEXT,effect_value INTEGER,effect_context TEXT,
          active INTEGER DEFAULT 1,created_at TEXT,updated_at TEXT
        );
        CREATE TABLE shop_inventory(guild_id TEXT,character_id INTEGER,product_id INTEGER,quantity INTEGER);
        CREATE TABLE item_use_settings(guild_id TEXT,product_id INTEGER,category_code TEXT,max_uses INTEGER,
          PRIMARY KEY(guild_id,product_id));
    ''')
    conn.execute('''INSERT INTO shop_products (
       guild_id,name,category,description,price,stock,active)
       VALUES ('1','歷史護唇膏','B02-old','舊 B02',3000,NULL,1)''')
    conn.execute('INSERT INTO shop_inventory VALUES (?,?,?,?)',('1',7,1,2))
    @contextmanager
    def tx():
        with conn: yield conn
    ns=extracted(ROOT/'modules/shop_b02.py',
        {'validate','init_db','seed_guild','set_limited_stock'},
        {'ITEMS','LIMITED','VERSION','CATEGORY'},
        {'transaction':tx,'shop':type('S',(),{'init_shop_db':staticmethod(lambda:None)}),
         'init_durability_tables':lambda:None})
    ns['seed_guild']('1')
    assert conn.execute('SELECT COUNT(*) FROM shop_products WHERE active=1').fetchone()[0]==50
    assert conn.execute('SELECT active FROM shop_products WHERE id=1').fetchone()[0]==0
    assert conn.execute('SELECT quantity FROM shop_inventory WHERE product_id=1').fetchone()[0]==2
    ns['set_limited_stock']('1','BM-030',12)
    ns['seed_guild']('1')
    assert conn.execute('SELECT COUNT(*) FROM shop_products').fetchone()[0]==51
    assert conn.execute('''SELECT stock FROM shop_products p JOIN rp_b02_v2_skus m
      ON m.product_id=p.id WHERE m.guild_id='1' AND m.sku='BM-030' ''').fetchone()[0]==12
    assert conn.execute('SELECT COUNT(*) FROM item_use_settings').fetchone()[0]==40
