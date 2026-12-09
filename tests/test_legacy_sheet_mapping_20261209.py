"""只測欄位解析純邏輯，無須連線 Discord 或真實 Turso。"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'modules' / 'legacy_sheet_mapping.py'
text = SOURCE.read_text(encoding='utf-8')
parsed = ast.parse(text)
needed = {'norm', 'normalize_target', 'fields_from_text', 'render_sheet', 'parse_reply'}
namespace = {'re': re}
for node in parsed.body:
    if isinstance(node, ast.Assign) and any(isinstance(t,ast.Name) and t.id in {
        'FIELD_RE','CANONICAL','_ALIASES','_CANON_BY_NORM','NUMERIC_FIELDS'
    } for t in node.targets):
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),'exec'),namespace)
    elif isinstance(node,ast.FunctionDef) and node.name in needed:
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),'exec'),namespace)


def test_old_labels_to_system_fields():
    normalize = namespace['normalize_target']
    assert normalize('人氣') == '流量熱度'
    assert normalize('知名度') == '大眾認知度'
    assert normalize('演技') == '演繹'
    assert normalize('未知欄位') is None


def test_no_invented_values_and_money():
    src='角色名字：阿梨\n人氣：900\n沒收錄的舊欄：內容\n持有金錢：25000'
    fields=namespace['fields_from_text'](src)
    assert fields['人氣']=='900'
    rendered=namespace['render_sheet'](src,{'角色名字':'角色姓名','人氣':'流量熱度','持有金錢':'持有金錢'})
    assert '流量熱度：900' in rendered
    assert '持有金錢：25000' in rendered  # 留在文字；真正發金錢仍需獨立核准。
    assert '沒收錄的舊欄：內容' in rendered


def test_reply_parsing_and_numeric_override():
    mapping,extra=namespace['parse_reply']('<@1234> 網路熱搜 = 流量熱度\n陣營：MCN\n容貌：150')
    assert mapping == {'網路熱搜':'流量熱度'}
    assert extra == {'陣營':'MCN','容貌':'150'}
    changed=namespace['render_sheet']('容貌：待填\n演技：40',{'容貌':'容貌','演技':'演繹'},extra)
    assert changed.count('容貌：')==1
    assert '容貌：150' in changed


def test_entry_integrations_present():
    registration=(ROOT/'modules/character_sheet_registration.py').read_text()
    rules=(ROOT/'modules/world_detail_rules_editor.py').read_text()
    assert 'await intercept_registration(' in registration
    assert 'sheet_text_override=converted' in text
    assert 'LegacyTemplateView' in rules
    assert 'status=\'processing\'' in text
