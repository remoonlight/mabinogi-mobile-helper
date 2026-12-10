import pytest

from mm_assist.life_execute import insect_obtain, menu_gather
from mm_assist.life_plan import execute, planner
from mm_assist.life_plan import controller
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot
from test_insect_acquisition import thirty_remaining
from test_zero_stock_menu_gather import menu


@pytest.mark.parametrize('mat',['滴答螢火蟲','獨角仙'])
def test_generated_zero_stock_insect_plan_checks_menu_before_registered_recipe(monkeypatch,mat):
    navigation,gathered,options=menu(monkeypatch,{'insect':['其他已登记采集点']})
    events=[];result=ExecuteResult(True,'action_pending',action_issued=True)
    def fallback(*args,**kwargs):
        events.append((list(navigation),dict(kwargs)))
        return result
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',fallback)
    plan=planner.plan_life(LifeSnapshot(ok=True,items={**thirty_remaining(),mat:0}))[0]
    assert plan.recipe==mat and plan.gather_mode=='process_mat'
    actual=execute.try_execute(plan,items={mat:0},**options)
    assert actual is result and not gathered and len(events)==1
    after,kwargs=events[0]
    assert after==['insect'] and kwargs['mat']==mat and kwargs['items']=={mat:0}
    assert kwargs['resolve'] is options['resolve'] and kwargs['native_only'] is True


@pytest.mark.parametrize('fault',['stale','unready','changed','wrong_skill','pause'])
def test_unverified_insect_menu_never_reaches_recipe_fallback(monkeypatch,fault):
    navigation,gathered,options=menu(monkeypatch,{},fault=fault)
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',lambda *a,**k:pytest.fail('unverified menu used recipe fallback'))
    result=menu_gather.execute_menu_gather(mat='滴答螢火蟲',skill='昆蟲採集',detail='獲得方法',**options)
    assert not result.ok and not result.action_issued and navigation==['insect'] and not gathered


def test_matching_native_insect_source_keeps_menu_priority(monkeypatch):
    navigation,gathered,options=menu(monkeypatch,{'insect':['滴答螢火蟲']})
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',lambda *a,**k:pytest.fail('matching menu skipped to recipe'))
    result=menu_gather.execute_menu_gather(mat='滴答螢火蟲',skill='昆蟲採集',detail='獲得方法',**options)
    assert result.action_issued and navigation==['insect'] and len(gathered)==1
    assert gathered[0]['item_name']=='滴答螢火蟲' and gathered[0]['native_only'] is True


def test_unknown_material_menu_miss_does_not_borrow_insect_recipe(monkeypatch):
    navigation,gathered,options=menu(monkeypatch,{})
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',lambda *a,**k:pytest.fail('unregistered material borrowed insect recipe'))
    result=menu_gather.execute_menu_gather(mat='未登记虫料',skill='昆蟲採集',detail='獲得方法',**options)
    assert result.status=='gather_source_missing' and navigation==['insect'] and not gathered


def test_standalone_insect_fallback_enforces_native_navigation_and_preserves_failure(monkeypatch):
    navigation,gathered,options=menu(monkeypatch,{})
    seen=[];refused=ExecuteResult(False,'click_yield','declared refusal')
    def fallback(*args,**kwargs):seen.append(kwargs);return refused
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',fallback)
    result=menu_gather.execute_menu_gather(mat='獨角仙',skill='昆蟲採集',detail='獲得方法',native_only=False,**options)
    assert result is refused and navigation==['insect'] and not gathered
    assert len(seen)==1 and seen[0]['native_only'] is True


@pytest.mark.parametrize('event',['pause','new_start'])
def test_owner_change_after_last_menu_read_prevents_recipe_handoff(monkeypatch,event):
    navigation,gathered,options=menu(monkeypatch,{})
    original=options['resolve'];reads=[]
    def resolve(frame):
        where=original(frame);reads.append(1)
        if len(reads)==2:
            if event=='pause':controller.pause_life()
            else:controller.start_life(snapshot=LifeSnapshot(ok=True),now=2000)
        return where
    options['resolve']=resolve
    monkeypatch.setattr(insect_obtain,'execute_insect_obtain',lambda *a,**k:pytest.fail('changed owner reached recipe fallback'))
    result=menu_gather.execute_menu_gather(mat='滴答螢火蟲',skill='昆蟲採集',detail='獲得方法',**options)
    assert result.status=='cancel' and not result.action_issued and navigation==['insect'] and not gathered
