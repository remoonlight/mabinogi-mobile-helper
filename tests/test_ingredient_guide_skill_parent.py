from native_geometry import fixture_sha256
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import ingredient_guide_ui as guide, facility_ui, mmml_windows, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from test_ingredient_guide_native import install_reader, read_model, EDGE


@pytest.fixture(autouse=True)
def navigation_state():
    from mm_assist.safety import autofarm_gates
    ui_nav.reset_edge_memo_for_tests()
    autofarm_gates.reset_stage_gates_for_tests()
    yield
    ui_nav.reset_edge_memo_for_tests()
    autofarm_gates.reset_stage_gates_for_tests()


@pytest.fixture
def skill_model(monkeypatch):
    path = Path(__file__).parent / 'fixtures/mmml_controls/ingredient_guide_skill_20261208.json'
    row = json.loads(path.read_text('utf8'))
    assert row['input_count'] == 0 and row['stop_before'] == row['stop_after']
    assert row['before']['process_identity'] == row['after']['process_identity']
    assert row['window_unchanged'] and all(row['snapshots'][0]['validations'])
    assert fixture_sha256(path.with_suffix('.png')) == row['image_sha256']
    data = {}
    for field in row['snapshots'][0]['fields']:
        for i, value in enumerate(bytes.fromhex(field['hex'])):
            address = field['address'] + i
            assert address not in data or data[address] == value
            data[address] = value
    def read(handle, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            return None
    monkeypatch.setattr(process, 'read_mem', read)
    for module in (guide, facility_ui, mmml_windows):
        monkeypatch.setattr(module, 'resolve_klass', lambda h, ga, rva: row['klasses'][str(rva)])
    row.update(ga=row['before']['process_identity']['module_base'],
               rvas={'UIAPI': parse_int(ui_stack._cfg()['typeinfo_rva']['UIAPI'])})
    return NS(source=row, read=read, o=_Objects(process.MemorySnapshot(1, reader=read, deadline=float('inf'))))


def test_actual_skill_parent_guide_publishes_owned_cancel_and_formal_page(skill_model, monkeypatch):
    fact = read_model(skill_model)
    assert fact == {k: v for k, v in skill_model.source['view'].items() if k not in {'game_pid', 'process_identity'}}
    assert ui_nav.locate_edge(EDGE, None, memory_view=fact, client_size=(1920, 1440)) == (960, 1303)
    reader = install_reader(skill_model, monkeypatch)
    try:
        where = ui_logic.resolve_navigation(None, reader=reader, native_only=True, client_size=(1920, 1440))
        assert where.node == 'ingredient_guide' and where.known
    finally:
        reader._h = None


@pytest.mark.parametrize('fault', ['mixed_inventory', 'missing_profile', 'missing_skill', 'extra_popup', 'not_top'])
def test_only_complete_skill_parent_chain_can_supply_cancel(skill_model, monkeypatch, fault):
    original = guide._ui_instances
    def altered(*args, **kwargs):
        stacking, instances = original(*args, **kwargs)
        if fault == 'mixed_inventory':
            instances['EquipmentInventoryUIInstance'] = 0x10000
        elif fault == 'missing_profile':
            instances.pop('NewProfileUIInstance')
        elif fault == 'missing_skill':
            instances.pop('LivingSkillUIInstance')
        elif fault == 'extra_popup':
            instances['UnknownPopupUIInstance'] = 0x10000
        else:
            instances['DetailCardUIInstance'] = instances.pop('DetailCardUIInstance')
        return stacking, instances
    monkeypatch.setattr(guide, '_ui_instances', altered)
    assert read_model(skill_model) is None


def test_skill_guide_cancel_verifies_actual_gather_detail_parent_and_continues_cleanup(skill_model, monkeypatch):
    native = read_model(skill_model)
    pages = ['ingredient_guide', 'gather_detail:魔力藥草', 'gather_skill:herb', 'life_grid', 'main_hud']
    state = NS(index=0, clicks=[])
    names = skill_model.source['before']['names']
    def resolve(frame):
        return ui_logic.UiWhere(pages[state.index], 0, 0, None, 'direct+mem', stack_ready=True,
            stack_sampled_ts=time.time(), stack_names=tuple(names) if state.index == 0 else
                ('NewProfileUIInstance', 'LivingSkillUIInstance', 'DetailCardUIInstance') if state.index == 1 else (),
            mmml_view=native if state.index == 0 else None)
    original = ui_nav.locate_edge
    def locate(edge, frame, **kwargs):
        return original(edge, frame, memory_view=native, native_only=True, client_size=(1920, 1440)) if state.index == 0 else (100, 100)
    def click(x, y):
        state.clicks.append((x, y))
        state.index += 1
        return True
    monkeypatch.setattr(ui_nav, 'locate_edge', locate)
    monkeypatch.setattr(ui_nav, '_verify_late_edges', lambda *a, **kw: None)
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', lambda: False)
    result = ui_nav.ensure_node('main_hud', grab=lambda: None, click=click, resolve=resolve,
                               native_only=True, sleep_fn=lambda _: None)
    assert result.ok and state.index == 4
    assert state.clicks == [(960, 1303), (100, 100), (100, 100), (100, 100)]
