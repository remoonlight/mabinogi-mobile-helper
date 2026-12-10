"""Debug p7 clicked the correct mushroom but failed independent title recognition."""
from native_geometry import synthetic_frame
import pytest
import time
import copy,json
from types import SimpleNamespace
from mm_assist.config import ROOT
from mm_assist.life_execute import skill_nearby, ui_act, ui_logic
from mm_assist.life_plan import node_inspect as inspect


def pixels():
    return synthetic_frame(ROOT/'tests/fixtures/process_stance/herb_detail_20261020.png')


def native_view(extra=(),skill=True):
    names=['HudUIStepState','NewProfileUIState','DetailCardUIState','TutorialTooltipUIState',
        'UILayerHideState','NewProfileUIInstance','SizeAdjustmentSender','DetailCardUIInstance']
    if skill:
        names+=['LivingSkillUIState','LivingSkillUIInstance']
    fact=copy.deepcopy(json.loads((ROOT/'tests/fixtures/living_skill/native_cards_20261206.json').read_text('utf8'))['herb']['fact'])
    fact['item_name']='淨淨蘑菇'
    return SimpleNamespace(ui_stack_names=names+list(extra),ui_stack_ready=True,
        ui_stack_empty_ok=False,ui_stack_ts=time.time(),ui_stack_error='',mmml_view=fact)




def test_executor_resumes_actual_target_detail_with_one_nearby_click(monkeypatch):
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'prepare_to',lambda *a,**k:pytest.fail('already at target detail'))
    record=inspect.compute_inspect(pixels(),view=native_view())
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **kw:record)
    clicks=[]
    result=skill_nearby.execute_skill_nearby(skill_id='herb',item_name='淨淨蘑菇',output='淨淨蘑菇',
        grab=pixels,do_click=lambda *xy:clicks.append(xy) or False,read_stp=lambda:0,
        sleep_fn=lambda n:None,defer_completion=True,
        resolve=lambda f:SimpleNamespace(node=record['node'],stack_ready=True,stack_sampled_ts=time.time(),mmml_view=native_view().mmml_view))
    expected=json.loads((ROOT/'tests/fixtures/living_skill/native_cards_20261206.json').read_text('utf8'))['herb']['click_client']
    assert clicks==[tuple(expected)]
    assert not result.ok and not result.action_issued




def test_native_skill_card_is_skill_detail_without_image_proof(monkeypatch):
    result=inspect.compute_inspect(pixels(),view=native_view())
    assert result['node']=='gather_detail:淨淨蘑菇'
    assert result['cost']['ocr_n']==0
    assert inspect.compute_inspect(None,view=native_view())['node']=='gather_detail:淨淨蘑菇'


@pytest.mark.parametrize('case',['covered','other_context','no_native'])
def test_same_card_stack_without_safe_skill_context_is_not_gather_detail(case):
    image=pixels() if case!='no_native' else None
    view=native_view(extra=('UnknownPopup',) if case=='covered' else (),skill=case!='other_context')
    if case=='no_native':view.mmml_view=None
    result=inspect.compute_inspect(image,view=view)
    assert not result['node'].startswith('gather_detail')
