from synthetic_insect_facts import recipe_material
from types import SimpleNamespace
import pytest
from native_geometry import recorded_geometry
from mm_assist.config import ROOT
from mm_assist.life_execute import insect_obtain as flow,ui_act
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

NAMES=('CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance','CraftingPanelPopupUIInstance')

def pixels():return recorded_geometry(ROOT/'tests/fixtures/insect_obtain/firefly_recipe_20261014.png')


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    flow.reset_insect_visits_for_tests();reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    yield
    flow.reset_insect_visits_for_tests();reset_stage_gates_for_tests()




def test_open_current_recipe_clicks_only_material_without_reopening_potion(monkeypatch):
    ticks=[1000.0];clicks=[]
    monkeypatch.setattr(ui_act,'prepare_to',lambda *a,**k:pytest.fail('already at the target recipe'))
    result=flow.execute_insect_obtain(mat='滴答螢火蟲',grab=pixels,
        do_click=lambda *xy:clicks.append(xy) or False,
        resolve=lambda _:SimpleNamespace(node='craft_shell',stack_ready=True,
            mmml_view=recipe_material('滴答螢火蟲', (1530, 950), tuple(pixels().shape[1::-1])),
            stack_names=NAMES,stack_sampled_ts=ticks[0]+.001),
        now_fn=lambda:ticks[0],sleep_fn=lambda n:ticks.__setitem__(0,ticks[0]+n))
    assert clicks==[(1530,950)] and not result.ok and not result.action_issued


@pytest.mark.parametrize('bad',['covered','missing_native'])
def test_unknown_or_wrong_popup_cannot_click_its_material(monkeypatch,bad):
    frame=pixels();names=NAMES
    if bad=='covered':names=NAMES+('UnknownPopup',)
    monkeypatch.setattr(ui_act,'prepare_to',lambda *a,**k:ExecuteResult(False,'not_current_recipe'))
    clicks=[]
    result=flow.execute_insect_obtain(mat='滴答螢火蟲',grab=lambda:frame,
        do_click=lambda *xy:clicks.append(xy) or False,
        resolve=lambda _:SimpleNamespace(node='craft_shell',stack_ready=True,
            stack_names=names,stack_sampled_ts=1000.001),now_fn=lambda:1000,sleep_fn=lambda n:None)
    assert not result.ok and not clicks and not result.action_issued
