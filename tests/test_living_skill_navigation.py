from native_geometry import synthetic_frame
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception import item_sense

SKILLS=('daily','woodcut','mine','herb','shear','harvest','hoe','insect','fish')


def sample(sid='mine'):
    return json.loads((Path(__file__).parent/f'fixtures/living_skill/{sid}.json').read_text(encoding='utf8'))['fact']


@pytest.mark.parametrize('sid',SKILLS)
def test_native_rows_reach_production_locator_without_images_or_ocr(monkeypatch,sid):
    fact=sample(sid);name,button=next(iter(fact['buttons'].items()))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('image locator ran'))
    frame=np.zeros((1440,1920,3),np.uint8)
    result=item_sense.locate_skill_item(frame,skill_id=sid,name=name,memory_view=fact)
    x,y,w,h=button['rect'];expected=(round(x+w/2),round(y+h/2))
    assert result['ok'] and result['src']=='memory' and tuple(result['click_client'])==expected
    assert ui_nav.locate_edge({'id':'gather_skill_item_item_info'},frame,
        skill_id=sid,item_name=name,memory_view=fact)==expected


@pytest.mark.parametrize('change',['disabled','wrong_skill','wrong_profile','outside','missing'])
def test_native_row_failure_does_not_fall_back_to_image_or_ocr(monkeypatch,change):
    fact=sample();name=next(iter(fact['buttons']))
    if change=='disabled':fact['buttons'][name]['usable']=False
    elif change=='wrong_skill':fact['skill_id']='daily'
    elif change=='wrong_profile':fact['profile']='profile'
    elif change=='outside':fact['buttons'][name]['rect'][1]=2000
    else:fact['buttons'].pop(name)
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('image fallback ran'))
    result=item_sense.locate_skill_item(np.zeros((1440,1920,3),np.uint8),skill_id='mine',name=name,memory_view=fact)
    assert result['ok'] is False


def test_native_rows_match_registered_full_name_alias_without_ocr(monkeypatch):
    fact=sample('woodcut');frame=np.zeros((1440,1920,3),np.uint8)
    result=item_sense.locate_skill_item(frame,skill_id='woodcut',name='粗壮樹',memory_view=fact)
    assert result['ok'] and result['name']=='粗壮樹'
    fact['buttons']['粗壮樹']=copy.deepcopy(fact['buttons']['粗壯樹'])
    assert item_sense.locate_skill_item(frame,skill_id='woodcut',name='粗壮樹',memory_view=fact)['error']=='ambiguous_native_row'


@pytest.mark.parametrize('sid',SKILLS)
def test_native_page_identity_skips_all_image_and_ocr_recognition(sid):
    from mm_assist.life_plan import node_inspect
    view=NS(mmml_view=sample(sid),ui_stack_names=['NewProfileUIInstance','LivingSkillUIInstance','SizeAdjustmentSender'],
            ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')
    result=node_inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=view)
    assert result['node']=='gather_skill:'+sid and result['skill_mem']
    assert result['cost']['ocr_n']==result['cost']['tpl_n']==0


def test_late_ocr_cannot_replace_newer_native_skill_identity():
    from mm_assist.life_plan import node_inspect
    view=NS(mmml_view=sample(),ui_stack_names=['NewProfileUIInstance','LivingSkillUIInstance'],
            ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')
    previous=node_inspect.compute_inspect(None,view=view)
    older={**previous,'node':'gather_skill:daily','skill_mem':False,'source':'ocr',
           'stack_sampled_ts':previous['stack_sampled_ts']-1}
    assert node_inspect.hold_inspect_payload(previous,older,hud_streak=0)==(previous,0)


def test_native_card_name_recovers_actual_basic_ore_failure_without_ocr(monkeypatch):
    from mm_assist.life_plan import node_inspect
    folder=Path(__file__).parent/'fixtures/living_skill'
    frame=synthetic_frame(folder/'mine_card_unrecognized.png')
    fact=sample('daily_card');fact.update(skill_id='mine',item_name='礦脈')
    view=NS(mmml_view=fact,ui_stack_names=['NewProfileUIInstance','LivingSkillUIInstance',
        'LivingSkillUIState','DetailCardUIInstance','DetailCardUIState','SizeAdjustmentSender'],
        ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')
    result=node_inspect.compute_inspect(frame,view=view)
    assert result['node']=='' and result['cost']['ocr_n']==result['cost']['tpl_n']==0
    actual=json.loads((folder/'native_cards_20261206.json').read_text(encoding='utf8'))['mine']['fact']
    assert actual['item_name']=='礦脈'
    view.mmml_view=actual
    result=node_inspect.compute_inspect(frame,view=view)
    assert result['node']=='gather_detail:礦脈' and result['skill_mem'] and result['cost']['ocr_n']==0
    list_frame=synthetic_frame(folder/'mine.png')
    view.ui_stack_names.remove('DetailCardUIInstance')
    assert node_inspect._skill_node_from_view(view,list_frame)==''


@pytest.mark.parametrize('change',['none','disabled','outside','nan','pointer','stale','overlay'])
def test_current_card_and_native_button_replace_detail_image_recognition(monkeypatch,change):
    from mm_assist.life_plan import node_inspect
    fact=sample('insect_card_buttons')
    button=fact['buttons']['尋找附近位置']
    if change=='disabled':button['usable']=False
    elif change=='outside':button['rect'][0]=3000
    elif change=='nan':button['rect'][0]=float('nan')
    elif change=='pointer':button['control']=0
    names=['NewProfileUIInstance','LivingSkillUIInstance','DetailCardUIInstance']
    if change=='overlay':names.append('UnknownPopupUIState')
    view=NS(mmml_view=fact,ui_stack_names=names,ui_stack_ready=True,
        ui_stack_ts=time.time()-(5 if change=='stale' else 0),ui_stack_error='')
    if change in {'none','disabled'}:
        result=node_inspect.compute_inspect(None,view=view)
        assert result['node']=='gather_detail:光群' and result['skill_mem']
        assert result['cost']['ocr_n']==result['cost']['tpl_n']==0
        assert not node_inspect.inspect_needs_grab('gather_detail',view)
    else:assert node_inspect._skill_node_from_view(view)==''


@pytest.mark.parametrize('change',['none','changed','covered','stale','malformed'])
def test_navigation_pairs_current_skill_controls_before_publishing(monkeypatch,change):
    from mm_assist.life_plan import node_inspect
    fact=sample();names=['NewProfileUIInstance','LivingSkillUIInstance','SizeAdjustmentSender']
    if change=='covered':names.append('UnknownPopupUIState')
    snap=UiStackSnap(names=names,ready=True,sampled_ts=time.time()-(5 if change=='stale' else 0))
    reads=[]
    def read_native(width,height):
        reads.append((width,height));result=copy.deepcopy(fact)
        if change=='malformed':result['identity']=[1]
        if change=='changed' and len(reads)==2:result['buttons'].clear()
        return result
    if change in {'stale','malformed'}:
        view=NS(mmml_view=read_native(1920,1440),ui_stack_names=names,ui_stack_ready=True,
                ui_stack_ts=snap.sampled_ts,ui_stack_error='')
        assert node_inspect._skill_node_from_view(view)==''
        return
    reader=NS(_h=1,read=lambda **k:snap,read_skill_ui=read_native)
    if change=='covered':monkeypatch.setattr(node_inspect,'compute_inspect',lambda *a,**k:{'node':'unknown'})
    where=ui_logic.resolve_navigation(np.zeros((1440,1920,3),np.uint8),reader=reader)
    if change=='none':
        assert where.node=='gather_skill:mine' and where.source=='direct+mem'
        assert where.mmml_view==fact and len(reads)==2
    elif change in {'changed','covered'}:
        assert where.node=='unknown' and where.mmml_view is None
    else:
        assert where.node!='gather_skill:mine'
