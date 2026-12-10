import json
from pathlib import Path

import pytest

from mm_assist.life_plan import planner,recipes
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS,FOOD_GOALS,MOUNTAIN_NAME
from mm_assist.life_plan.types import LifeSnapshot,QueueSlot


@pytest.mark.parametrize('row',[r for r in json.loads((Path(__file__).resolve().parents[1]/
    'knowledge/items/altering_process_catalog.json').read_text('utf8'))['recipes']
    if r['result_name'] in CRYSTAL_VARIANTS and r['variant_hint']==CRYSTAL_VARIANTS[r['result_name']]])
def test_current_crystal_variants_resolve_exact_sheet_and_display_name(row):
    assert recipes.queue_output(row['display_name'],sheet_id=row['altering_sheet_id'],facility='medicine')==(
        row['result_name'],row['result_amount'])
    assert recipes.queue_output(row['display_name'],facility='medicine')==(row['result_name'],row['result_amount'])
    assert recipes.queue_output(row['display_name'],sheet_id=row['altering_sheet_id'],facility='food') is None


@pytest.mark.parametrize('name,sid',[('光輝結晶(不存在)',1972350094),
    ('光輝結晶(幽靈螢火蟲)',1),('火苗結晶',1972350094),('光輝結晶(幽靈螢火蟲)',True)])
def test_unknown_or_mismatched_queue_identity_never_guesses_output(name,sid):
    assert recipes.queue_output(name,sheet_id=sid,facility='medicine') is None


def test_unknown_sheet_keeps_slot_occupied_without_crediting_named_output():
    snap=LifeSnapshot(ok=True,items={'光輝結晶':2},facilities={'medicine':(
        QueueSlot('光輝結晶',False,sheet_id=1),)})
    assert planner._virtual_have(snap)['光輝結晶']==2
    assert planner._slot_free(snap,'medicine')==4


def test_live_queue_variant_counts_toward_reserve_but_cannot_fund_feed(monkeypatch):
    have={'合金鋼錠':100,'高級木材':100,'高級布料':100,MOUNTAIN_NAME:40,**FOOD_GOALS,
          '卓越繃帶':0,'高級布料+':102,'傷痕花粉末':120,**dict.fromkeys(CRYSTAL_VARIANTS,201),
          '光輝結晶':198,'魔力藥草':0,'黏土':100,'幽靈螢火蟲':100}
    snap=LifeSnapshot(ok=True,items=have,facilities={'medicine':(
        QueueSlot('光輝結晶(幽靈螢火蟲)',False,sheet_id=1972350094),)})
    projected=planner._virtual_have(snap)
    assert projected['光輝結晶']==201 and '光輝結晶(幽靈螢火蟲)' not in projected
    seen=[]
    original=planner._pick_feed
    def pick(facility,available,*args,**kwargs):
        if facility=='medicine':seen.append((available['光輝結晶'],kwargs['projected']['光輝結晶']))
        return original(facility,available,*args,**kwargs)
    monkeypatch.setattr(planner,'_pick_feed',pick)
    plan=planner.plan_life(snap)
    assert seen and seen[0]==(198,201)
    assert not any(p.kind=='feed' and p.recipe=='光輝結晶' for p in plan)
    assert not any(p.kind=='gather' and p.recipe=='魔力藥草' for p in plan)
    assert snap.items['光輝結晶']==198


def test_completed_variant_uses_actual_output_after_scheduled_claim(monkeypatch):
    seen=[]
    original=planner._pick_feed
    def pick(facility,have,*a,**kw):
        if facility=='medicine':seen.append(dict(have))
        return original(facility,have,*a,**kw)
    monkeypatch.setattr(planner,'_pick_feed',pick)
    finished={'合金鋼錠':100,'高級木材':100,'高級布料':100,MOUNTAIN_NAME:40,'卓越繃帶':100,**FOOD_GOALS}
    snap=LifeSnapshot(ok=True,items=finished,facilities={'medicine':(
        QueueSlot('光輝結晶(幽靈螢火蟲)',True,sheet_id=1972350094),)*3})
    plan=planner.plan_life(snap)
    assert plan[0].kind=='claim'
    assert seen and all(h['光輝結晶']==9 and '光輝結晶(幽靈螢火蟲)' not in h for h in seen)
