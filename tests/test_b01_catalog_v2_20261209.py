
"""B01 服飾精品 V2 回歸測試。

僅使用臨時 SQLite 測試資料庫，不需要 Discord Token，也不會寫入 Turso。
"""

import ast
import sqlite3
from contextlib import contextmanager
from pathlib import Path


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "modules"
    / "zz_fashion_b01.py"
)


def load_catalog(tmp_path):
    """擷取商品清單與資料庫函式，避免在測試時啟動 Discord 機器人。"""

    module = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))

    functions = {
        "validate",
        "ensure_schema",
        "seed_guild",
        "set_limited_stock",
        "get_fashion_page",
    }

    constants = {
        "BRANDS",
        "ITEMS",
        "CATEGORY",
        "CATALOG_VERSION",
        "LIMITED_CODES",
    }

    body = []

    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            body.append(node)

        elif isinstance(node, ast.Assign):
            if any(
                isinstance(target, ast.Name)
                and target.id in constants
                for target in node.targets
            ):
                body.append(node)

    db = tmp_path / "sandbox.sqlite"

    def connect():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def transaction():
        with connect() as conn:
            yield conn

    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE guilds (
                guild_id TEXT PRIMARY KEY
            );

            CREATE TABLE shop_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT DEFAULT '',
                price INTEGER NOT NULL,
                stock INTEGER,
                scope TEXT NOT NULL,
                effect_kind TEXT NOT NULL,
                effect_stat TEXT,
                effect_value INTEGER NOT NULL,
                effect_context TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE shop_inventory (
                guild_id TEXT,
                character_id INTEGER,
                product_id INTEGER,
                quantity INTEGER,
                PRIMARY KEY (
                    guild_id,
                    character_id,
                    product_id
                )
            );
            """
        )

    namespace = {
        "transaction": transaction,
        "get_connection": connect,
    }

    exec(
        compile(
            ast.Module(body=body, type_ignores=[]),
            str(SOURCE),
            "exec",
        ),
        namespace,
    )

    return namespace, connect


def test_catalog_has_50_items_sorted_and_four_limited(tmp_path):
    """確認 50 件商品、價格排序及四件限定商品。"""

    catalog, connect = load_catalog(tmp_path)

    catalog["validate"]()
    catalog["ensure_schema"]()
    catalog["seed_guild"]("1")

    with connect() as conn:
        data = conn.execute(
            """
            SELECT price, stock
            FROM shop_products
            WHERE active = 1
            ORDER BY price, id
            """
        ).fetchall()

        assert len(data) == 50
        assert data[0]["price"] == 800
        assert data[-1]["price"] == 500000

        assert sum(
            row["stock"] == 0
            for row in data
        ) == 4

        assert sum(
            row["stock"] is None
            for row in data
        ) == 46

    page, page_index, max_page = catalog["get_fashion_page"]("1")

    assert page_index == 0
    assert max_page == 6

    assert page.index("純棉基本款") < page.index("簡約帆布帽")


def test_restart_retains_soldout_and_stock(tmp_path):
    """確認重新載入不會重複上架或重設限定庫存。"""

    catalog, connect = load_catalog(tmp_path)

    catalog["ensure_schema"]()
    catalog["seed_guild"]("1")

    catalog["set_limited_stock"](
        "1",
        "FS-034",
        17,
    )

    catalog["seed_guild"]("1")

    with connect() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM shop_products"
        ).fetchone()[0]

        assert count == 50

        stock = conn.execute(
            """
            SELECT stock
            FROM shop_products
            WHERE price = 57000
            """
        ).fetchone()[0]

        assert stock == 17


def test_migrate_preserves_owned_legacy_sku(tmp_path):
    """確認舊商品停售，但原有玩家背包資料保留。"""

    catalog, connect = load_catalog(tmp_path)

    catalog["ensure_schema"]()

    with connect() as conn:
        conn.execute(
            "INSERT INTO guilds(guild_id) VALUES ('1')"
        )

        conn.execute(
            """
            INSERT INTO shop_products (
                guild_id,
                name,
                category,
                description,
                price,
                stock,
                scope,
                effect_kind,
                effect_stat,
                effect_value,
                effect_context,
                created_at,
                updated_at
            )
            VALUES (
                '1',
                '舊T恤',
                '服飾精品店 B01',
                '歷史商品',
                600,
                NULL,
                'public',
                'context',
                '容貌',
                2,
                '穿戴中',
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            )
            """
        )

        old_id = conn.execute(
            "SELECT id FROM shop_products"
        ).fetchone()[0]

        conn.execute(
            """
            INSERT INTO rp_fashion_b01_codes
            VALUES ('1', 'FS-001', ?, '自由前線', '中性')
            """,
            (old_id,),
        )

        conn.execute(
            """
            INSERT INTO shop_inventory
            VALUES ('1', 7, ?, 1)
            """,
            (old_id,),
        )

        conn.execute(
            """
            CREATE TRIGGER rp_b01_price_floor
            BEFORE UPDATE OF price ON shop_products
            BEGIN
                SELECT RAISE(ABORT, 'legacy');
            END
            """
        )

    catalog["ensure_schema"]()
    catalog["seed_guild"]("1")

    with connect() as conn:
        name = conn.execute(
            """
            SELECT name
            FROM shop_products
            WHERE id = ?
            """,
            (old_id,),
        ).fetchone()[0]

        assert name == "舊T恤"

        active = conn.execute(
            """
            SELECT active
            FROM shop_products
            WHERE id = ?
            """,
            (old_id,),
        ).fetchone()[0]

        assert active == 0

        quantity = conn.execute(
            """
            SELECT quantity
            FROM shop_inventory
            WHERE product_id = ?
            """,
            (old_id,),
        ).fetchone()[0]

        assert quantity == 1

        active_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM shop_products
            WHERE active = 1
            """
        ).fetchone()[0]

        assert active_count == 50

        trigger = conn.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE name = 'rp_b01_price_floor'
            """
        ).fetchone()

        assert trigger is None

    catalog["seed_guild"]("1")

    with connect() as conn:
        total_count = conn.execute(
            "SELECT COUNT(*) FROM shop_products"
        ).fetchone()[0]

        assert total_count == 51


def test_readonly_catalog_and_gender_filter(tmp_path):
    """確認性別篩選不會限制實際穿戴資格。"""

    catalog, _ = load_catalog(tmp_path)

    catalog["ensure_schema"]()
    catalog["seed_guild"]("1")

    page, _, _ = catalog["get_fashion_page"](
        "1",
        gender="男",
    )

    assert "經典襯衫" in page
    assert "純棉基本款 T 恤" not in page
    assert "不限制穿戴" in page
