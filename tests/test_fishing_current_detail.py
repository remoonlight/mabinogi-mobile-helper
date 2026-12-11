import base64
import copy
import json
import struct
import time
import zlib
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import skill_nearby, ui_act, ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers import living_skill_ui as native
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception import item_sense

pytestmark=pytest.mark.no_images


@pytest.fixture
def current():
    return json.loads((Path(__file__).parent/'fixtures/living_skill/fishing_detail_current_20261211.json').read_text(encoding='utf8'))


def arena(monkeypatch,current):
    pages={int(a):bytearray(zlib.decompress(base64.b64decode(b))) for a,b in current['memory_pages_zlib_base64'].items()}
    def read(handle,address,size):
        chunks=[]
        while size:
            base=address-address%4096
            if base not in pages:return None
            count=min(size,4096-address%4096)
            chunks.append(bytes(pages[base][address%4096:address%4096+count]));address+=count;size-=count
        return b''.join(chunks)
    def put(address,fmt,*values):
        for i,b in enumerate(struct.pack(fmt,*values)):
            a=address+i;pages[a-a%4096][a%4096]=b
    monkeypatch.setattr('mm_assist.memory.process.read_mem',read)
    monkeypatch.setattr(native,'resolve_klass',lambda *a:current['uiapi_klass'])
    return native._Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10)),put


def test_current_fishery_memory_pairs_card_and_locates_actual_go_link(monkeypatch,current):
    arena(monkeypatch,current)
    fact=native.read_living_skill(1,2,3,1920,1440,budget_s=2)
    expected={k:v for k,v in current['fact'].items() if k not in {'process_identity','game_pid'}}
    assert fact==expected
    process=current['stack']['process_identity']
    reader=NS(_h=1,read=lambda **k:UiStackSnap(ready=True,names=current['stack']['names'],
        sampled_ts=time.time(),process_identity=process),
        read_skill_ui=lambda w,h:{**native.read_living_skill(1,2,3,w,h,budget_s=2),'process_identity':process})
    frame=ClientGeometry((1440,1920))
    where=ui_logic.resolve_navigation(frame,reader=reader,native_only=True)
    assert where.node=='gather_detail:河口釣魚場' and where.source=='direct+mem'
    hit=item_sense.locate_find_nearby(frame,memory_view=where.mmml_view)
    assert hit['ok'] and hit['name']=='前往釣魚場' and hit['click_client']==[758,753]
    assert '尋找附近位置' not in fact['buttons']


@pytest.mark.parametrize('change',['top_owner','context_owner','dirty','wrong_sheet','locked','motion','closing'])
def test_fishery_card_refuses_changed_owner_or_unready_target(monkeypatch,current,change):
    o,put=arena(monkeypatch,current)
    _,_,detail,_,info,_,data=current['fact']['identity']
    context=o.link(detail,'cardContext')
    if change=='top_owner':put(o.field(o.link(detail,'topContext'),'<CardInfo>k__BackingField'),'<Q',0)
    elif change=='context_owner':put(o.field(context,'<CardInfo>k__BackingField'),'<Q',detail)
    elif change=='dirty':put(o.field(o.link(context,'UpdateChecker'),'isDirty'),'<B',1)
    elif change=='wrong_sheet':put(o.field(info,'SheetId'),'<i',0)
    elif change=='locked':put(o.field(data,'IsUnlocked'),'<B',0)
    else:put(o.field(detail,'isMotioning' if change=='motion' else 'isClosing'),'<B',1)
    assert native.read_living_skill(1,2,3,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('disabled',[False,True])
def test_fishery_executor_dispatches_only_go_link_and_records_action(monkeypatch,current,disabled):
    card=copy.deepcopy(current['fact'])
    card['buttons']['前往釣魚場']['usable']=not disabled
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:河口釣魚場','zh':'技能详情'})
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **k:pytest.fail('deferred fishing go link must return to prompt reader immediately'))
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    clicks=[];issued=[]
    result=skill_nearby.execute_skill_nearby(skill_id='fish',item_name='河口釣魚場',output='河口釣魚場',
        grab=lambda:ClientGeometry((1440,1920)),
        resolve=lambda f:NS(node='gather_detail:河口釣魚場',stack_ready=True,stack_sampled_ts=time.time(),mmml_view=card),
        do_click=lambda x,y:clicks.append((x,y)) or True,on_action_issued=lambda:issued.append(True),defer_completion=True)
    assert bool(result.action_issued)==(not disabled)
    assert clicks==([] if disabled else [(758,753)])
    assert issued==([] if disabled else [True])
    if not disabled:assert result.status=='action_pending'


def test_fishery_missing_go_link_cannot_use_generic_gather_link(current):
    card=copy.deepcopy(current['fact'])
    card['buttons']['尋找附近位置']=card['buttons'].pop('前往釣魚場')
    view=NS(mmml_view=card,ui_stack_names=current['stack']['names'],ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')
    assert node_inspect._skill_node_from_view(view)==''
    assert not item_sense.locate_find_nearby(ClientGeometry((1440,1920)),memory_view=card)['ok']
