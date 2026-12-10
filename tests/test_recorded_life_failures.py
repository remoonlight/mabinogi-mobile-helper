from types import SimpleNamespace

import pytest

from mm_assist.config import ROOT
from native_geometry import recorded_geometry




def frame(name):
    return recorded_geometry(ROOT/'tests/fixtures/process_stance'/name)


def test_copper_real_detail_without_ocr_dispatches_only_nearby(monkeypatch):
    from synthetic_skill_facts import detail as native_detail, resolver

    def native_resolve(image):
        return resolver([(image, native_detail(image, 'mine', '銅礦脈'))])(image)
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_detail', 'zh': '技能详情'})
    clicks = []
    result = execute_skill_nearby(skill_id='mine', item_name='銅礦脈', output='銅礦石', grab=lambda: frame('copper_detail_20261011.png'), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 1 and 680 <= clicks[0][0] <= 860 and (765 <= clicks[0][1] <= 815)


@pytest.mark.parametrize('name', ['iron_detail_failed_20261010.png', 'mushroom_detail_20261008.png'])
def test_copper_rejects_other_registered_popups(monkeypatch, name):
    from synthetic_skill_facts import detail as native_detail,resolver
    image=frame(name)
    sid,title=('mine','鐵礦脈') if name.startswith('iron') else ('herb','咻咻蘑菇')
    native_resolve=resolver([(image,native_detail(image,sid,title))])
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record',
                        lambda **kw: {'node': 'gather_detail:銅礦脈', 'zh': '技能详情-銅礦脈'})
    clicks = []
    result = execute_skill_nearby(skill_id='mine', item_name='銅礦脈', output='銅礦石',
        grab=lambda: image, do_click=lambda x, y: clicks.append((x, y)) or True,
        defer_completion=True,resolve=native_resolve)
    assert result.status == 'wrong_gather_detail' and not result.action_issued and not clicks
    assert native_resolve.reads == ['gather_detail:'+title]






@pytest.mark.parametrize('fresh', [False, True])
def test_real_items_page_only_clears_pending_entry_on_new_stack(monkeypatch, fresh):
    from mm_assist.life_execute import insect_obtain as flow, ui_act
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()
    stage = '虫料入口:滴答螢火蟲:道具'
    flow._entry_attempts[stage] = 2
    flow._entry_after[stage] = ('items', 1000.0)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    clicks = []
    try:
        flow.execute_insect_obtain(mat='滴答螢火蟲',
            grab=lambda: frame('insect_items_20261011.png'),
            resolve=lambda f: SimpleNamespace(node='craft_shell', stack_ready=True,
                mmml_view={'profile':'craft','texts':['道具'],'buttons':{}},
                stack_sampled_ts=1001 if fresh else 999), now_fn=lambda: 1000.5,
            do_click=lambda x, y: clicks.append((x, y)) or True)
        assert (stage not in flow._entry_attempts) == fresh
        assert not clicks
    finally:
        flow.reset_insect_visits_for_tests()
        reset_stage_gates_for_tests()
