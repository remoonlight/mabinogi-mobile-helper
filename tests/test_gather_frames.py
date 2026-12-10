import copy
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import insect_obtain, inventory_gather, menu_gather, obtain_gather, skill_nearby, ui_act, ui_logic, ui_nav
from mm_assist.life_plan import controller
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests


@pytest.fixture
def scenario(monkeypatch):
    controller.reset_controller_for_tests();insect_obtain.reset_insect_visits_for_tests()
    inventory_gather._scroll_pending.clear();reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_nav,'ensure_node',lambda *a,**k:ExecuteResult(True,'at_node'))
    monkeypatch.setattr(ui_act,'prepare_to',lambda *a,**k:ExecuteResult(True,'at_node'))
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('image recognition'))
    def build(chain, *, fault='', size=(1920,1440), grab=None):
        clicks=[];issued=[];observed=[];refreshed=[];clock=[time.time()];page=[0]
        win=NS(hwnd=123,width=640,height=480)
        def refresh(current):
            assert current is win
            refreshed.append(size)
            return NS(width=size[0],height=size[1])
        monkeypatch.setattr('mm_assist.platform.window.refresh_window',refresh)
        monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('unexpected screenshot'))
        def button(x):return {'present':True,'usable':True,'rect':[x,200,80,40]}
        def resolve(frame):
            assert isinstance(frame,ClientGeometry) and frame.shape==(size[1],size[0])
            observed.append(frame)
            if chain=='menu':
                node='gather_skill:mine';native={'profile':'skill','skill_id':'mine','models':['鐵礦脈']}
            elif chain=='inventory' and page[0]==0:
                node='inventory';native={'profile':'inventory','identity':[65536,65537,65538,65539],
                    'category':3,'models':['煤炭'],'buttons':{'煤炭':button(100)}}
            elif chain=='inventory' and page[0]==1:
                node='item_info:煤炭';native={'profile':'item_card','identity':[65536,65537,65538,65539,65540],
                    'item_name':'煤炭','buttons':{'獲得方法':button(200)}}
            elif chain=='insect' and page[0]==0:
                node='item_info:獨角仙';native={'profile':'item_card','item_name':'獨角仙',
                    'buttons':{'獲得方法':button(200)}}
            elif chain=='insect':
                node='obtain_method:獨角仙';native={'profile':'obtain','item_name':'獨角仙',
                    'buttons':{'昆蟲採集':button(300)}}
            elif chain=='inventory':
                node='obtain_method:煤炭';native={'profile':'obtain','item_name':'煤炭','buttons':{'採礦':button(300)}}
            else:
                node='obtain_method:高級原木'
                native=json.loads((Path(__file__).parent/'fixtures/mmml_controls/inventory_obtain_high_log_20261207.json').read_text('utf8'))['native']
            native.setdefault('screen_size',[1920,1440])
            if fault=='missing':native=None
            return NS(node=node,mmml_view=copy.deepcopy(native),stack_ready=True,
                stack_sampled_ts=time.time()-(10 if fault=='stale' else 0) if chain!='insect' else clock[0]+(.001 if fault!='stale' else -10))
        def click(*xy):clicks.append(xy);page[0]+=1;return True
        def sleep(seconds):clock[0]+=seconds
        def handed(*a,**k):
            frame=k['grab']()
            assert isinstance(frame,ClientGeometry) and frame.shape==(size[1],size[0])
            observed.append(frame)
            assert k['native_only'] and k['item_name']=='鐵礦脈'
            issued.append(True)
            return ExecuteResult(False,'action_pending',action_issued=True)
        monkeypatch.setattr(skill_nearby,'execute_skill_nearby',handed)
        options=dict(win=win,grab=grab,resolve=resolve,do_click=click,sleep_fn=sleep,
            native_only=True,defer_completion=True,on_action_issued=lambda:issued.append(True))
        def run():
            if chain=='menu':return menu_gather.execute_menu_gather(mat='鐵礦石',skill='採礦',detail='鐵礦脈',**options)
            if chain=='inventory':return inventory_gather.execute_inventory_gather(mat='煤炭',**options)
            if chain=='insect':return insect_obtain.execute_insect_obtain(mat='獨角仙',now_fn=lambda:clock[0],**options)
            return obtain_gather.execute_obtain_gather(mat='高級原木',obtain_open=True,**options)
        return run,clicks,issued,observed,refreshed
    yield build
    inventory_gather._scroll_pending.clear();insect_obtain.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests();controller.reset_controller_for_tests()


@pytest.mark.parametrize('chain',['menu','inventory','insect','obtain'])
@pytest.mark.parametrize('size',[(1920,1440),(1280,960)])
def test_native_gather_entries_refresh_geometry_without_screenshots(scenario,chain,size):
    run,clicks,issued,observed,refreshed=scenario(chain,size=size)
    result=run()
    assert result.status=='action_pending' and result.action_issued and issued==[True]
    points={'menu':[],'inventory':[(140,220),(240,220),(340,220)],
        'insect':[(240,220),(340,220)],'obtain':[(1450,344)]}[chain]
    sx,sy=size[0]/1920,size[1]/1440
    expected=[(round(x*sx),round(y*sy)) for x,y in points]
    if chain=='obtain' and size==(1280,960):expected=[(966,230)]
    assert clicks==expected
    assert len(refreshed)==len(observed)>=2


@pytest.mark.parametrize('chain',['menu','inventory','insect','obtain'])
@pytest.mark.parametrize('fault',['missing','stale'])
def test_geometry_alone_never_authorizes_gather(scenario,chain,fault):
    run,clicks,issued,observed,refreshed=scenario(chain,fault=fault)
    result=run()
    assert not result.ok and not result.action_issued and clicks==issued==[]
    assert observed and len(refreshed)==len(observed)


@pytest.mark.parametrize('chain',['menu','inventory','insect','obtain'])
def test_explicit_gather_frame_still_takes_priority(scenario,monkeypatch,chain):
    supplied=ClientGeometry((1440,1920))
    run,clicks,issued,observed,refreshed=scenario(chain,grab=lambda:supplied)
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',lambda *a:pytest.fail('explicit frame refreshed window'))
    result=run()
    assert result.status=='action_pending' and result.action_issued and issued==[True]
    assert observed and all(frame is supplied for frame in observed) and not refreshed


@pytest.mark.parametrize('error',[False,True])
def test_legacy_sampling_keeps_backend_result_and_exception(monkeypatch,error):
    from mm_assist.life_plan.game_stop import sample_client
    win=object();image=object();called=[]
    def grab(current):
        assert current is win
        called.append(current)
        if error:raise OSError('capture failed')
        return image
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',grab)
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',lambda *a:pytest.fail('legacy capture refreshed twice'))
    if error:
        with pytest.raises(OSError,match='capture failed'):sample_client(win,native_only=False)
    else:
        assert sample_client(win,native_only=False) is image
    assert called==[win] and sample_client(None,native_only=False) is None


def test_native_obtain_completion_observes_file_and_current_hud_without_screenshots(monkeypatch,tmp_path):
    from synthetic_hud_facts import install_hud
    from test_gather_wait import _write_state_ui
    install_hud(monkeypatch)
    clock=[1000.];refreshed=[]
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('completion requested screenshot'))
    def refresh(win):
        refreshed.append(win)
        return NS(width=1920,height=1440)
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',refresh)
    def sleep(seconds):
        clock[0]+=seconds
        _write_state_ui(tmp_path,now=clock[0],stp=0)
    _write_state_ui(tmp_path,now=clock[0],stp=0)
    win=NS(hwnd=123)
    result=obtain_gather.execute_obtain_gather(win=win,mat='樹液',native_only=True,
        observe_only=True,already_started=True,do_click=lambda *a:pytest.fail('observation clicked'),
        root=tmp_path,now_fn=lambda:clock[0],sleep_fn=sleep,hold_s=.1,wait_s=2)
    assert result.status=='done' and result.action_issued and result.action_started
    assert refreshed and all(current is win for current in refreshed)
