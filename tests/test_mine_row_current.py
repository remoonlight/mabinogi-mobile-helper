import pytest
from native_geometry import recorded_geometry
from mm_assist.config import ROOT
from mm_assist.perception import item_sense
from mm_assist.life_execute import skill_list

def pixels(path):
    frame=recorded_geometry(ROOT/path)
    assert frame is not None
    return frame

@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    skill_list._pending.clear()
    yield
    skill_list._pending.clear()

def test_current_iron_row_needs_independent_full_name():
    frame = pixels('tests/fixtures/life_faults_20261023/mine_list.png')
    from test_item_native_required import fact
    from types import SimpleNamespace as NS
    native = fact('mine')
    hit = item_sense.locate_skill_item(frame, skill_id='mine', name='鐵礦脈', memory_view=native)
    assert hit['ok'] and hit['src'] == 'memory', hit
    result = skill_list.seek_item(frame, hit, skill_id='mine', name='鐵礦脈', grab=lambda: pixels('tests/fixtures/life_faults_20261023/mine_list.png'), drag=lambda *a: pytest.fail('visible target cannot scroll'), validate=lambda *a: NS(mmml_view=native), sleep=lambda _: None)
    assert result[2] is None and result[1]['ok']
