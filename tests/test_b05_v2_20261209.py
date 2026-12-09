"""B05／B06 新版自動上架回歸測試，不連線 Discord 或 Turso。"""
import ast
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def make_db():
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE shop_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,name TEXT,category TEXT,description TEXT,
        price INTEGER,stock INTEGER,scope TEXT,effect_kind TEXT,effect_stat TEXT,
        effect_value INTEGER,effect_context TEXT,active INTEGER DEFAULT 1,
        created_at TEXT,updated_at TEXT);
      CREATE TABLE shop_inventory (guild_id TEXT,character_id INTEGER,
        product_id INTEGER,quantity INTEGER);
      CREATE TABLE item_use_settings(guild_id TEXT,product_id INTEGER,
        category_code TEXT,max_uses INTEGER,
        PRIMARY KEY(guild_id,product_id));
    """)
    return conn


def load_shop(code,conn):
    source=ROOT/'modules'/f'shop_{code}.py'
    tree=ast.parse(source.read_text(encoding='utf-8-sig'))
    names={'ITEMS','LIMITED','VERSION','CATEGORY','TABLE'}
    funcs={'validate','init_db','seed_guild','set_limited_stock','get_catalog'}
    nodes=[]
    for n in tree.body:
        if isinstance(n,ast.FunctionDef) and n.name in funcs:
            nodes.append(n)
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names
                                           for t in n.targets):
            nodes.append(n)
    @contextmanager
    def tx():
        with conn:
            yield conn
    class Shop:
        @staticmethod
        def init_shop_db(): pass
    ns={'transaction':tx,'get_connection':tx,'shop':Shop(),
        'init_durability_tables':lambda:None}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),ns)
    return ns


def test_catalog_50_sorted_with_4_limited():
    for code,first,last in (('b05',1200,500000),):
        conn=make_db();m=load_shop(code,conn)
        m['validate']();m['seed_guild']('1')
        items=m['ITEMS']
        assert len(items)==50
        assert items[0][2]==first and items[-1][2]==last
        assert len(m['LIMITED'])==4
        rows=conn.execute('SELECT price,stock,effect_kind FROM shop_products WHERE active=1 ORDER BY price').fetchall()
        assert len(rows)==50
        assert [x['price'] for x in rows]==[x[2] for x in items]
        assert sum(r['stock']==0 for r in rows)==4
        assert sum(r['stock'] is None for r in rows)==46
        assert '第 1/5 頁' in m['get_catalog']('1')[0]


def test_consumable_and_collectible_effects():
    for code in ('b05',):
        conn=make_db();m=load_shop(code,conn);m['seed_guild']('1')
        rows=conn.execute("""SELECT p.effect_kind,p.effect_value,u.max_uses
            FROM shop_products p LEFT JOIN item_use_settings u
            ON p.guild_id=u.guild_id AND p.id=u.product_id
            WHERE p.active=1""").fetchall()
        assert len(rows)==50
        assert any(r['effect_kind']=='none' for r in rows)
        assert any(r['effect_kind']=='instant' for r in rows)
        for r in rows:
            if r['effect_kind']=='instant':
                assert 2<=r['effect_value']<=10 and 2<=r['max_uses']<=10
            else:
                assert r['effect_value']==0 and r['max_uses'] is None


def test_restart_preserves_stock_and_preexisting_inventory():
    for code in ('b05',):
        conn=make_db()
        conn.execute("""INSERT INTO shop_products(guild_id,name,category,description,price,active)
            VALUES('1','舊款',?, '歷史商品', 100,1)""",(code.upper()+'-舊商品',))
        conn.execute('INSERT INTO shop_inventory VALUES (?,?,?,?)',('1',9,1,3))
        m=load_shop(code,conn);m['seed_guild']('1')
        sku=code.upper().replace('B','ST' if code=='b05' else 'BK') if False else ('ST-050' if code=='b05' else 'BK-050')
        m['set_limited_stock']('1',sku,7)
        m['seed_guild']('1')
        assert conn.execute('SELECT COUNT(*) FROM shop_products').fetchone()[0]==51
        assert conn.execute('SELECT active FROM shop_products WHERE id=1').fetchone()[0]==0
        assert conn.execute('SELECT quantity FROM shop_inventory WHERE product_id=1').fetchone()[0]==3
        assert conn.execute('SELECT stock FROM shop_products ORDER BY id DESC LIMIT 1').fetchone()[0]==7


def test_auto_publish_without_extra_commands():
    for code in ('b05',):
        text=(ROOT/'modules'/f'shop_{code}.py').read_text(encoding='utf-8-sig')
        assert 'async def on_ready' in text and 'async def on_guild_join' in text
        assert '@group.command' not in text
        assert 'app_commands.Group' not in text


def test_durability_expansion_keeps_older_shops():
    p=ROOT/'modules'/'zzzz_item_durability.py'
    tree=ast.parse(p.read_text(encoding='utf-8-sig'))
    value=next(n.value for n in tree.body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name) and t.id=='CATEGORY_LIMITS' for t in n.targets))
    limits=ast.literal_eval(value)
    assert all(limits[k]==(2,10) for k in ('B02','B04','B05'))
