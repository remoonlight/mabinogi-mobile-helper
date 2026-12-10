from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_plan import bar_ui,planner
from mm_assist.life_plan.elixir_reserve import FOOD_GOALS,CRYSTAL_VARIANTS,MOUNTAIN_NAME
from mm_assist.life_plan.recipes import RECIPES,display_need_totals
from mm_assist.life_plan.types import LifeSnapshot
from mm_assist.perception import process_sense

COMPLETE={'合金鋼錠':100,'高級木材':100,'高級布料':100,MOUNTAIN_NAME:40,'卓越繃帶':100,**FOOD_GOALS}
CRYSTALS=('火苗結晶','冰霜結晶','電氣結晶','光輝結晶','封印結晶')


def test_food_goals_share_processing_and_round_actual_batch_outputs():
    assert FOOD_GOALS=={'南瓜湯':8,'綠茶可麗餅蛋糕':6,'咖哩飯':4}
    have={**COMPLETE,**dict.fromkeys(FOOD_GOALS,0)}
    desired=planner.necessary_desired(have)
    assert {name:desired[name] for name in FOOD_GOALS}==FOOD_GOALS
    assert {name:desired[name] for name in ('鮮奶油','乾燥茶葉','麵粉','飯')}=={'鮮奶油':78,'乾燥茶葉':60,'麵粉':24,'飯':12}
    totals={name:want for name,got,want in display_need_totals(have,desired)}
    assert {name:totals[name] for name in ('泡水的米','稻米','裝水的瓶子','糖','牛奶','雞蛋','小麥','茶葉')}=={
        '泡水的米':32,'稻米':210,'裝水的瓶子':50,'糖':88,'牛奶':312,'雞蛋':156,'小麥':120,'茶葉':600}
    text=bar_ui.format_need_items(status=True,have=have)
    for name,count in (('鮮奶油',78),('乾燥茶葉',60),('麵粉',24),('飯',12),('泡水的米',32)):
        assert f'{name} 0/{count}' in text
        assert f'{name} 0/{count}（人工加工）' not in text


def test_finished_food_and_processing_stock_deduct_once():
    assert planner.necessary_desired(COMPLETE)==COMPLETE
    have={**COMPLETE,'南瓜湯':0,'綠茶可麗餅蛋糕':0,'鮮奶油':48,'乾燥茶葉':40,'麵粉':16}
    original=dict(have);desired=planner.necessary_desired(have)
    assert desired['鮮奶油']==78 and desired['乾燥茶葉']==61 and desired['麵粉']==25
    totals={name:(got,want) for name,got,want in display_need_totals(have,desired)}
    assert totals['糖']==(0,56) and totals['牛奶']==(0,120) and totals['雞蛋']==(0,60)
    assert have==original


@pytest.mark.parametrize('crystal',CRYSTALS)
def test_each_bandage_crystal_has_processing_batches_and_a_feed_plan(crystal):
    have={**COMPLETE,'卓越繃帶':0,'高級布料+':100,'傷痕花粉末':120,**dict.fromkeys(CRYSTAL_VARIANTS,200)}
    have[crystal]=199;have.update(RECIPES[crystal].inputs)
    desired=planner.necessary_desired(have)
    assert desired[crystal]==202
    plan=planner.plan_life(LifeSnapshot(ok=True,items=have,facility_slot_caps={'medicine':1}))
    assert any(item.kind=='feed' and item.recipe==crystal and item.facility=='medicine' for item in plan)
    assert not any(item.kind=='gather' and item.recipe=='魔力藥草' for item in plan)


def test_missing_all_crystals_rounds_two_hundred_to_sixty_seven_batches():
    assert set(CRYSTAL_VARIANTS)==set(CRYSTALS)
    desired=planner.necessary_desired({**COMPLETE,'卓越繃帶':0})
    assert {name:desired[name] for name in CRYSTALS}==dict.fromkeys(CRYSTALS,201)


@pytest.mark.parametrize('crystal',CRYSTALS)
def test_crystal_feed_requires_matching_native_ingredients_without_image_fallback(monkeypatch,crystal):
    def forbidden(*a,**k):pytest.fail('crystal processing requested image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    frame=ClientGeometry((1440,1920))
    native={'profile':'recipe','facility':'medicine','texts':[crystal],'screen_size':[1920,1440],
        'buttons':{'加工':{'present':True,'usable':True,'rect':[100,100,100,60]}},'materials':dict(RECIPES[crystal].inputs)}
    assert process_sense.locate_process_button(frame,facility='medicine',recipe=crystal,memory_view=native)['ok']
    native['materials']['魔力藥草']+=1
    assert not process_sense.locate_process_button(frame,facility='medicine',recipe=crystal,memory_view=native)['ok']
    assert not process_sense.locate_process_button(frame,facility='medicine',recipe=crystal)['ok']
    assert not process_sense.locate_process_recipe(frame,facility='medicine',name=crystal)['ok']
    partial={'profile':'facility','facility':'medicine','identity':[1,2,3,4,5],
        'window':5,'view_root':[3,4],'screen_size':[1920,1440]}
    assert not process_sense.locate_process_recipe(frame,facility='medicine',name=crystal,memory_view=partial)['ok']
