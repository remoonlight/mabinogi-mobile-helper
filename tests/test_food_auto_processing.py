import copy

import numpy as np
import pytest

from mm_assist.life_plan import acquisition,bar_ui,execute,facility_sim,planner,recipes,types
from mm_assist.life_plan.elixir_reserve import FOOD_GOALS
from mm_assist.memory.readers import facility_queue
from mm_assist.perception import process_sense
from mm_assist.life_execute import medicine_process
from test_food_crystal_reserves import COMPLETE

FOODS=('飯','乾燥茶葉','鮮奶油','麵粉','泡水的米')


@pytest.mark.parametrize('name',FOODS)
def test_each_food_is_scheduled_from_stock_and_dispatched_to_the_food_executor(monkeypatch,name):
    assert name in recipes.RECIPES and recipes.feed_registered(name)
    have={**COMPLETE,**dict.fromkeys(FOOD_GOALS,0),'鮮奶油':78,'乾燥茶葉':60,'麵粉':24,'飯':12,'泡水的米':35,
          **recipes.RECIPES[name].inputs,name:0}
    if name=='泡水的米':have['飯']=0
    before=copy.deepcopy(have)
    plan=planner.plan_life(types.LifeSnapshot(ok=True,items=have,facility_slot_caps={'food':1}))
    item=next(item for item in plan if item.kind=='feed')
    assert item.facility=='food' and item.recipe==name and have==before
    calls=[]
    monkeypatch.setattr(medicine_process,'_run_process',lambda *a,**kw:calls.append(kw) or types.ExecuteResult(True,'done'))
    assert execute.try_execute(item,items=have,facility_slot_caps={'food':1}).ok
    assert calls[0]['facility']=='food' and calls[0]['recipe']==name


@pytest.mark.parametrize('name',FOODS)
def test_food_process_controls_require_native_name_and_exact_materials(monkeypatch,name):
    assert name in recipes.RECIPES
    def forbidden(*a,**kw):pytest.fail('food processing used image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    frame=np.zeros((1440,1920,3),np.uint8)
    fact={'profile':'recipe','facility':'food','texts':[name],'screen_size':[1920,1440],
          'buttons':{'加工':{'present':True,'usable':True,'rect':[100,100,100,60]}},'materials':dict(recipes.RECIPES[name].inputs)}
    assert process_sense.locate_process_button(frame,facility='food',recipe=name,memory_view=fact)['ok']
    first=next(iter(fact['materials']));fact['materials'][first]+=1
    assert not process_sense.locate_process_button(frame,facility='food',recipe=name,memory_view=fact)['ok']
    assert not process_sense.locate_process_button(frame,facility='food',recipe=name)['ok']
    assert not process_sense.locate_process_recipe(frame,facility='food',name=name)['ok']


def test_food_acquisition_status_and_queue_simulation_share_the_registered_facility():
    assert 'food' in types.FACILITY_ORDER and facility_queue._KEY_TO_FACILITY[5]=='food'
    have={**COMPLETE,**dict.fromkeys(FOOD_GOALS,0)};routes=acquisition.acquisition_plan(have)
    assert set(FOODS)<={row['name'] for row in routes['processing']}
    assert not set(FOODS)&{row['name'] for row in routes['manual_processing']}
    text=bar_ui.format_need_items(status=True,have=have)
    assert all(f'{name} 0/' in text and not any(line.startswith(name+' ') and '人工加工' in line for line in text.splitlines()) for name in FOODS)
    slot=types.QueueSlot('飯',False,start_ms=1000,end_ms=3000)
    facility_sim.seed_facility_slots({'food':(slot,)},now=2)
    assert facility_sim.peek_facility_sim().slots['food']==(slot,)
    result=facility_sim.tick_facility_sim(running=False,now=3)
    assert result.slots['food'][0].done
    status=bar_ui.format_process_status(ok=True,last_scan_at=1,slots=result.slots,slot_caps={'food':6})
    assert '食材加工：1 — — — — —' in status


def test_one_finished_food_batch_is_claimed_and_pending_rice_is_not_double_fed(monkeypatch):
    assert 'food' in types.FACILITY_ORDER
    snap=types.LifeSnapshot(ok=True,items=COMPLETE,facilities={'food':(types.QueueSlot('飯',True),)},facility_slot_caps={'food':1})
    item=next(item for item in planner.plan_life(snap) if item.kind=='claim')
    assert item.facility=='food';calls=[]
    monkeypatch.setattr(medicine_process,'_run_process',lambda *a,**kw:calls.append(kw) or types.ExecuteResult(True,'done'))
    assert execute.try_execute(item,items=COMPLETE).ok and calls[0]['facility']=='food'
    have={**COMPLETE,'咖哩飯':0,'飯':3,'稻米':300,'裝水的瓶子':100}
    pending=tuple(types.QueueSlot('泡水的米',False) for _ in range(5))
    plan=planner.plan_life(types.LifeSnapshot(ok=True,items=have,facilities={'food':pending},facility_slot_caps={'food':6}))
    assert not any(i.kind=='feed' and i.facility=='food' for i in plan)


def test_food_queue_decodes_type_five_and_missing_food_is_unknown(monkeypatch):
    fq=facility_queue;off={k:int(v,0) for k,v in fq._cfg()['offsets'].items()}
    pairs=[(0,100),(1,101),(2,102),(4,104),(5,105)]
    monkeypatch.setattr(fq,'read_u32',lambda *a:len(pairs))
    monkeypatch.setattr(fq,'iter_key_ptr_pairs',lambda *a:iter(pairs))
    monkeypatch.setattr(fq,'_read_ptr_list',lambda h,p,o:[200] if p==105 else [300] if p==201 else [])
    monkeypatch.setattr(fq,'read_ptr',lambda h,a:201 if a==200+off['AlteringWorkStatusQueue.workQueue'] else None)
    slot=types.QueueSlot('飯',True,sheet_id=1807094144)
    monkeypatch.setattr(fq,'_work_to_slot',lambda h,p,o:slot if p==300 else None)
    assert fq._read_status_queues(1,10,off)['food']==(slot,)
    pairs.pop()
    assert fq._read_status_queues(1,10,off)=={}
