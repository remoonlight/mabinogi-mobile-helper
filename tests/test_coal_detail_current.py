from native_geometry import synthetic_frame
import json, time
from types import SimpleNamespace
import pytest
from mm_assist.config import ROOT
from mm_assist.life_plan import node_inspect
from mm_assist.life_execute import ui_logic,ui_act
from mm_assist.life_execute.skill_nearby import execute_skill_nearby
from mm_assist.memory.readers.ui_stack import UiStackSnap

FIXTURES=ROOT/'tests/fixtures/life_faults_20261024'
def pixels(name='coal_detail.png'):
    result=synthetic_frame(FIXTURES/name)
    assert result is not None
    return result
def names():return json.loads((FIXTURES/'coal_detail.json').read_text('utf-8'))['stack_names']


def test_default_shared_resolver_uses_current_native_card_and_complete_name(monkeypatch):
    fact=json.loads((ROOT/'tests/fixtures/living_skill/native_cards_20261206.json').read_text('utf8'))['mine']['fact']
    fact['item_name']='煤炭礦脈'
    reader=SimpleNamespace(_h=1,read_skill_ui=lambda *a:fact,
        read=lambda **k:UiStackSnap(ready=True,names=names(),sampled_ts=time.time()))
    actual=ui_logic.resolve_navigation(pixels(),reader=reader)
    assert actual.stack_ready and actual.node=='gather_detail:煤炭礦脈'

def test_executor_from_current_detail_dispatches_one_nearby_without_reopening(monkeypatch):
    from synthetic_skill_facts import detail as native_detail, resolver

    def native_resolve(image):
        return resolver([(image, native_detail(image, 'mine', '煤炭礦脈'))])(image)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **k: pytest.fail('already on detail'))
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **k: {'node': 'gather_detail', 'zh': '技能详情'})
    clicks = []
    issued = []
    result = execute_skill_nearby(skill_id='mine', item_name='煤炭礦脈', output='煤炭', grab=pixels, do_click=lambda *xy: clicks.append(xy) or True, on_action_issued=lambda: issued.append(True), defer_completion=True, resolve=native_resolve)
    assert result.action_issued and result.status == 'action_pending'
    assert len(clicks) == 1 and issued == [True]
    assert 675 < clicks[0][0] < 860 and 780 < clicks[0][1] < 835

def test_default_reader_without_native_fact_never_trusts_stale_coal_display(monkeypatch):
    image=pixels()
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:煤炭礦脈','zh':'技能详情-煤炭礦脈'})
    result=execute_skill_nearby(skill_id='mine',item_name='煤炭礦脈',output='煤炭',
        grab=lambda:image,do_click=lambda *xy:pytest.fail('unknown native reader cannot click'),defer_completion=True)
    assert result.status=='wrong_gather_detail' and not result.ok and not result.action_issued

@pytest.mark.parametrize('case',['unknown_cover','missing_skill_context'])
def test_same_pixels_do_not_override_unknown_or_wrong_stack(case):
    stack=names()
    if case=='unknown_cover':stack.append('UnknownPopup')
    else:stack=[n for n in stack if n not in ('LivingSkillUIInstance','LivingSkillUIState')]
    view=SimpleNamespace(ui_stack_names=stack,ui_stack_ready=True,ui_stack_empty_ok=False,
                         ui_stack_ts=time.time(),ui_stack_error='')
    assert not node_inspect.compute_inspect(pixels(),view=view)['node'].startswith('gather_detail')
