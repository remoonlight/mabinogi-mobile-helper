import copy,json,time
from pathlib import Path
from types import SimpleNamespace
import pytest
from mm_assist.life_execute import repair_dialog
from mm_assist.memory.readers import ui_stack
from mm_assist.memory import process
from test_repair_equipped_native import WIN


@pytest.fixture
def pulse():
    p=Path(__file__).parent/'fixtures/prefab_controls/repair_all_pulse_20261207.json'
    row=json.loads(p.read_text('utf8'))
    return copy.deepcopy(row['first']),copy.deepcopy(row['second'])


def test_actual_pulse_keeps_identity_model_and_stable_center(pulse):
    first,second=pulse
    view=repair_dialog._paired_repair_view(first,second,'repair_all')
    assert view and view['identity']==second['identity']
    box=view['buttons']['全部修理']['rect']
    for x,y,w,h in (first['buttons']['全部修理']['rect'],second['buttons']['全部修理']['rect']):
        assert x<=box[0]<box[0]+box[2]<=x+w
        assert y<=box[1]<box[1]+box[3]<=y+h
    assert [round(box[0]+box[2]/2),round(box[1]+box[3]/2)]==[733,1370]


@pytest.mark.parametrize('fault',['moved','identity','process','disabled','caption','graphic','profile','nan','small','extra'])
def test_pulse_pair_rejects_any_change_besides_centered_native_rectangle(pulse,fault):
    first,second=pulse;hit=second['buttons']['全部修理']
    if fault=='moved':hit['rect'][0]+=2
    elif fault=='identity':second['identity'][0]+=16
    elif fault=='process':second['process_identity']['birth']+=1
    elif fault=='disabled':hit['usable']=False
    elif fault=='caption':hit['caption']='工具修理'
    elif fault=='graphic':hit['graphic']+=16
    elif fault=='profile':second['profile']='repair_equipped'
    elif fault=='nan':hit['rect'][0]=float('nan')
    elif fault=='small':hit['rect'][2]=2
    else:second['buttons']['工具修理']=copy.deepcopy(hit)
    assert repair_dialog._paired_repair_view(first,second,'repair_all') is None


@pytest.mark.parametrize('profile',['repair_confirm'])
def test_other_repair_controls_keep_exact_pair_requirement(pulse,profile):
    assert repair_dialog._paired_repair_view(*pulse,profile) is None


def test_current_pulse_passes_full_stack_process_and_window_guard(pulse,monkeypatch):
    first,second=pulse;reads=iter((first,second))
    def stack(**kw):return ui_stack.UiStackSnap(ready=True,sampled_ts=time.time(),
        names=['HudUIStepState','DialogueInteractionUIState','EquipmentRepairUIInstance','EquipmentRepairUIState','ItemListPanelUIState'],
        process_identity=first['process_identity'])
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=stack,read_repair_all_ui=lambda *a:next(reads)))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:first['game_pid'])
    assert repair_dialog._repair_control_view(WIN)['geometry_pair']==[first['buttons']['全部修理']['rect'],second['buttons']['全部修理']['rect']]


def test_all_button_moving_after_entry_is_not_clicked_until_a_later_frame_is_stable(pulse,monkeypatch):
    stable,_=pulse;clock=SimpleNamespace(now=100.)
    def sleep(seconds):clock.now+=seconds
    def stack(**kw):return ui_stack.UiStackSnap(ready=True,sampled_ts=clock.now,
        names=['HudUIStepState','DialogueInteractionUIState','EquipmentRepairUIInstance','EquipmentRepairUIState','ItemListPanelUIState'],
        process_identity=stable['process_identity'])
    def native(*args,**kwargs):
        fact=copy.deepcopy(stable)
        if clock.now<100.079:
            fact['buttons']['全部修理']['rect']=[1170.8,843.6,270.4,76.8]
        return fact
    clicks=[]
    monkeypatch.setattr(repair_dialog.time,'time',lambda:clock.now)
    monkeypatch.setattr(repair_dialog.time,'sleep',sleep)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=stack,read_repair_all_ui=native))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:stable['game_pid'])
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:False)
    monkeypatch.setattr(repair_dialog,'click_client',lambda w,x,y,**k:clicks.append((x,y)) or True)
    assert repair_dialog.click_full_repair_button(WIN,[]) is None and not clicks
    assert repair_dialog.click_full_repair_button(WIN,[])=='全部修理'
    x,y,w,h=stable['buttons']['全部修理']['rect']
    assert clicks==[(round(x+w/2),round(y+h/2))] and clock.now>100.
