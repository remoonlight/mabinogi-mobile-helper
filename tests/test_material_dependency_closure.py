import copy
from types import SimpleNamespace

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_plan import planner, recipes
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS, FOOD_GOALS, MOUNTAIN_NAME


@pytest.mark.parametrize('stock,expected', [(0,10),(1,10),(2,0)])
def test_shared_intermediate_batches_are_merged_before_deducting_stock(monkeypatch,stock,expected):
    bom={name:recipes.Recipe('medicine',name,1,{'shared':1}) for name in ('a','b')}
    bom['shared']=recipes.Recipe('medicine','shared',3,{'raw':10})
    monkeypatch.setattr(recipes,'material_recipes',lambda:bom)
    have={'shared':stock};before=copy.deepcopy(have)
    wanted={'a':1,'b':1}
    totals={name:amount for name,_,amount in recipes.display_need_totals(have,wanted)}
    assert totals.get('raw',0)==expected
    assert recipes.explode_needs(have,wanted)==({'raw':expected} if expected else {})
    assert have==before


def test_intermediate_reserve_and_downstream_recipe_share_one_inventory_deduction(monkeypatch):
    bom={'a':recipes.Recipe('metal','a',1,{'shared':2}),
         'shared':recipes.Recipe('metal','shared',3,{'raw':10})}
    monkeypatch.setattr(recipes,'material_recipes',lambda:bom)
    assert recipes.explode_needs({'shared':2},{'a':1,'shared':1})=={'raw':10}
    assert recipes.explode_needs({'shared':3},{'a':1,'shared':1})=={}


def test_material_cycle_fails_without_infinite_recursion(monkeypatch):
    monkeypatch.setattr(recipes,'material_recipes',lambda:{
        'a':recipes.Recipe('metal','a',1,{'b':1}),
        'b':recipes.Recipe('metal','b',1,{'a':1})})
    with pytest.raises(ValueError,match='material recipe cycle'):
        recipes.display_need_totals({}, {'a':1})


@pytest.mark.parametrize('name', ['魔力藥草','黏土','高級羊毛+'])
def test_each_new_necessary_leaf_schedules_even_when_no_processing_slots_are_available(name):
    have={raw:100000 for raw in recipes.GATHER_NODE}
    have.update({'合金鋼錠':100,'高級木材':100,'高級布料':100,MOUNTAIN_NAME:40,**FOOD_GOALS})
    have[name]=0
    plan=planner.plan_life(LifeSnapshot(ok=True,items=have,facility_slot_caps={}))
    assert plan and all(p.kind=='gather' and p.recipe==name and p.gather_mode=='process_mat' for p in plan)
    have[name]=100000
    assert not any(p.recipe==name for p in planner.plan_life(LifeSnapshot(ok=True,items=have,facility_slot_caps={})))


def test_five_crystals_include_shared_herb_and_clay_at_real_batch_sizes():
    desired={name:4 for name in CRYSTAL_VARIANTS}
    raw=recipes.explode_needs({'魔力藥草':7,'黏土':2},desired)
    assert raw['魔力藥草']==93 and raw['黏土']==28
    assert all(raw[insect]==6 for insect in CRYSTAL_VARIANTS.values())


def test_unlisted_registered_leaf_is_not_removed_by_a_second_planner_whitelist(monkeypatch):
    from mm_assist.life_plan import acquisition
    monkeypatch.setitem(recipes.GATHER_NODE,'new_leaf',('採集藥草','new_leaf'))
    monkeypatch.setattr(planner,'WIRED_GATHER_DETAILS',planner.WIRED_GATHER_DETAILS|{'new_leaf'})
    monkeypatch.setattr(acquisition,'acquisition_plan',lambda *a:{'gather':[
        {'name':'new_leaf','missing':1,'ready':True}]})
    have={'合金鋼錠':100,'高級木材':100,'高級布料':100,MOUNTAIN_NAME:40,'卓越繃帶':100,**FOOD_GOALS}
    assert planner.plan_life(LifeSnapshot(ok=True,items=have))[0].recipe=='new_leaf'


def test_magic_herb_missing_native_model_never_uses_recipe_fallback(monkeypatch):
    import time
    from mm_assist.life_execute import menu_gather, obtain_gather, ui_act
    frame=ClientGeometry((1440,1920));calls=[]
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'prepare_to',lambda target,**kw: calls.append(target.page) or ExecuteResult(True,'at_node'))
    monkeypatch.setattr(obtain_gather,'execute_obtain_gather',lambda *a,**kw:
        calls.append(('source',kw['mat'])) or ExecuteResult(False,'gather_source_missing'))
    def resolve(*a):
        return SimpleNamespace(node='gather_skill:herb',stack_ready=True,stack_sampled_ts=time.time(),
            mmml_view={'profile':'skill','skill_id':'herb','models':['藥草']})
    out=menu_gather.execute_menu_gather(mat='魔力藥草',skill='採集藥草',items={},
        grab=lambda:frame,do_click=lambda *a:pytest.fail('unverified source'),resolve=resolve)
    assert calls==['gather_skill']
    assert out.status=='gather_source_missing' and not out.action_issued


def test_all_necessary_roots_reach_terminal_sources_without_hidden_catalog_recipes():
    import runpy
    from pathlib import Path
    audit=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/audit_necessary_materials.py'))
    result=audit['audit_snapshot'](LifeSnapshot(ok=True,items={}))
    assert len(result['graph']['roots'])==8
    assert not result['unexpanded_catalog_producers']
    assert result['graph']['nodes']['高級布料+']['inputs']['高級布料']==4
    assert result['graph']['nodes']['布料+']['inputs']['布料']==3
    assert result['terminals']['魔力藥草']['kind']=='gather'
    assert result['terminals']['糖']['source']['kind']=='purchase'
    assert result['terminals']['憤怒的碎片']['source']['kind']=='drop'


def test_necessary_display_keeps_purchased_and_unverified_terminal_materials():
    from mm_assist.life_plan import bar_ui
    from mm_assist.life_plan.acquisition import acquisition_plan
    text=bar_ui.format_need_items(status=True,have={})
    for row in acquisition_plan({})['manual_materials']:
        assert text.count(row['name']+' ')==1
        assert row['source']['verification'] in {'external_reference_only','unverified'}
    assert '购买待核对' in text and '掉落待核对' in text
    unknown=acquisition_plan({}, {'未登记材料':1})['manual_materials'][0]
    assert unknown['source']=={'kind':'unknown','verification':'unverified'}
