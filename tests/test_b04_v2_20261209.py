import ast


import sqlite3


from contextlib import contextmanager


from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_shop(file, conn):
    tree = ast.parse((ROOT / 'modules' / file).read_text(encoding='utf-8-sig'))
    names = {'ITEMS', 'LIMITED', 'VERSION', 'CATEGORY', 'TABLE'}
    funcs = {'validate', 'init_db', 'seed_guild', 'set_limited_stock', 'get_catalog'}
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in funcs:
            selected.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            selected.append(node)

    @contextmanager
    def tx():
        with conn:
            yield conn

    class Shop:
        @staticmethod
        def init_shop_db():
            pass

    ns = {'transaction': tx, 'get_connection': tx, 'shop': Shop(),
          'init_durability_tables': lambda: None}
    exec(compile(ast.Module(body=selected, type_ignores=[]), file, 'exec'), ns)
    return ns


def make_db():
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.executescript('''
    CREATE TABLE shop_products (
      id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
      name TEXT NOT NULL, category TEXT NOT NULL, description TEXT,
      price INTEGER, stock INTEGER, scope TEXT, effect_kind TEXT,
      effect_stat TEXT, effect_value INTEGER, effect_context TEXT,
      active INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT
    );
    CREATE TABLE shop_inventory(guild_id TEXT,character_id INTEGER,product_id INTEGER,quantity INTEGER);
    CREATE TABLE item_use_settings(
      guild_id TEXT,product_id INTEGER,category_code TEXT,max_uses INTEGER,
      PRIMARY KEY(guild_id,product_id));
    ''')
    return conn


def test_b04_catalog_approved_50_consumable():
    conn = make_db()
    ns = load_shop('shop_b04.py',conn)
    ns['validate']()
    assert {x[0] for x in ns['ITEMS'] if x[7]} == {'DT-047','DT-048','DT-049','DT-050'}
    ns['seed_guild']('1')
    rows=conn.execute('''SELECT p.price,p.stock,p.effect_kind,p.effect_value,u.max_uses
         FROM shop_products p JOIN item_use_settings u ON u.guild_id=p.guild_id AND u.product_id=p.id
         WHERE p.active=1 ORDER BY p.price''').fetchall()
    assert len(rows)==50
    assert (rows[0]['price'], rows[-1]['price']) == (1800,800000)
    assert all(r['effect_kind']=='instant' and 2<=r['effect_value']<=10 and 2<=r['max_uses']<=10 for r in rows)
    assert sum(r['stock'] is None for r in rows)==46
    ns['set_limited_stock']('1','DT-050',6)
    ns['seed_guild']('1')
    assert conn.execute('SELECT COUNT(*) FROM shop_products').fetchone()[0]==50
    assert conn.execute('SELECT stock FROM shop_products WHERE price=800000').fetchone()[0]==6
    assert '磁吸充電線' in ns['get_catalog']('1')[0]


def test_old_shop_inventory_preserved():
    for module in ('shop_b04.py',):
        conn=make_db()
        conn.execute('''INSERT INTO shop_products(guild_id,name,category,description,price,active)
            VALUES('1','舊商品',?, '歷史資料',100,1)''',('B03-舊' if 'b03' in module else 'B04-舊',))
        conn.execute('INSERT INTO shop_inventory VALUES (?,?,?,?)',('1',2,1,3))
        ns=load_shop(module,conn)
        ns['seed_guild']('1')
        assert conn.execute('SELECT active FROM shop_products WHERE id=1').fetchone()[0]==0
        assert conn.execute('SELECT quantity FROM shop_inventory WHERE product_id=1').fetchone()[0]==3
        assert conn.execute('SELECT COUNT(*) FROM shop_products WHERE active=1').fetchone()[0]==50


def test_b04_durability_range():
    tree=ast.parse((ROOT/'modules/zzzz_item_durability.py').read_text(encoding='utf-8-sig'))
    config=next(node.value for node in tree.body if isinstance(node,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=='CATEGORY_LIMITS' for t in node.targets))
    limits=ast.literal_eval(config)
    assert limits['B04']==(2,10)
    assert limits['B02']==(2,10)
