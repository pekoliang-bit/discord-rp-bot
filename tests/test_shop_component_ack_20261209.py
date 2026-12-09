"""商城互動須先回覆 Discord，再執行較慢的 Turso 查詢。

不需 Discord Token，也不會修改正式資料庫。
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'modules'


def _method(filepath, class_name, method_name):
    source = (ROOT / filepath).read_text(encoding='utf-8-sig')
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    return next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == method_name)


def _first_await_expression(method):
    for stmt in method.body:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Await):
            return ast.unparse(stmt.value.value)
    return ''


def test_official_browse_acks_before_query():
    for cls, name in [('ShopHome', 'move'), ('ShopHome', 'back'),
                      ('ShopHome', 'ordinary_ticket'), ('OrdinaryTicketConfirm', 'confirm')]:
        node = _method('zzz_shop_home.py', cls, name)
        expression = _first_await_expression(node)
        assert 'response.defer' in expression, (cls, name, expression)
        assert 'asyncio.to_thread' in ast.unparse(node), (cls, name)


def test_official_buy_modal_responds_without_sync_database():
    node = _method('zzz_shop_home.py', 'ShopHome', 'buy_button')
    text = ast.unparse(node)
    assert 'send_modal' in text
    assert 'require_access' not in text
    node = _method('shop.py', 'ShopActionModal', 'on_submit')
    text = ast.unparse(node)
    assert 'get_connection' not in text.split('await interaction.response.defer', 1)[0]


def test_player_store_deferred_navigation():
    source = (ROOT / 'player_store_portal.py').read_text(encoding='utf-8-sig')
    tree = ast.parse(source)
    deferred = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                    and node.name == '_deferred_edit')
    text = ast.unparse(deferred)
    assert text.index('response.defer') < text.index('asyncio.to_thread')
    assert 'await _deferred_edit' in source
    assert 'await i.response.defer(ephemeral=True, thinking=True)' in source


def test_player_store_modal_deferred_before_purchase():
    node = _method('player_store_portal.py', 'BuyModal', 'on_submit')
    text = ast.unparse(node)
    assert text.index('response.defer') < text.index('storefront.purchase')
    assert 'asyncio.to_thread' in text
