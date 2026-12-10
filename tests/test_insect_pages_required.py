from native_geometry import synthetic_frame
import time
from types import SimpleNamespace as NS

import pytest
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.config import ROOT
from mm_assist.life_plan import node_inspect
from mm_assist.perception import insect_obtain_sense as sense


@pytest.mark.parametrize('name,mat', [('firefly_recipe', '滴答螢火蟲'), ('beetle_recipe', '獨角仙')])
def test_registered_title_pixels_cannot_replace_missing_native_page(name, mat):
    frame = synthetic_frame(ROOT / 'tests/fixtures/insect_obtain' / (name + '.png'))
    assert frame is not None
    assert sense.phase(frame, mat) == ''


def test_bag_card_title_pixels_do_not_publish_a_native_item(monkeypatch):
    frame = synthetic_frame(ROOT / 'tests/fixtures/insect_obtain/firefly_bag_card_20261021.png')
    view = NS(ui_stack_names=['TutorialTooltipUIState', 'EquipmentInventoryUIInstance',
                             'SizeAdjustmentSender', 'DetailCardUIInstance'],
              ui_stack_ready=True, ui_stack_ts=time.time(), mmml_view=None)
    assert node_inspect.compute_inspect(frame, view=view)['node'] != 'item_info:滴答螢火蟲'


@pytest.mark.parametrize('mat', ['獨角仙', '滴答螢火蟲'])
def test_source_uses_named_native_button_instead_of_first_method(monkeypatch, mat):
    from synthetic_insect_facts import obtain
    from mm_assist.life_execute import insect_obtain as flow, ui_act
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('native source used pixels'))
    fact = obtain(mat, xy=(1200, 460), size=(1920, 1440))
    fact['buttons']['伐木'] = {'present': True, 'usable': True, 'rect': [1100, 300, 100, 40]}
    clicks = []
    ticks = [1000.]
    try:
        result = flow.execute_insect_obtain(mat=mat, grab=lambda: ClientGeometry((1440, 1920)),
            resolve=lambda _: NS(node='obtain_method', mmml_view=fact, stack_ready=True, stack_sampled_ts=ticks[0]+.001),
            do_click=lambda *xy: clicks.append(xy) or True, now_fn=lambda: ticks[0],
            sleep_fn=lambda n: ticks.__setitem__(0, ticks[0]+n), defer_completion=True)
        assert result.status == 'action_pending' and result.action_issued
        assert clicks == [(1200, 460)] and flow._visits == {mat: 1}
    finally:
        flow.reset_insect_visits_for_tests()
        reset_stage_gates_for_tests()
