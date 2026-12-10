import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog as repair
from mm_assist.memory.readers import ui_stack
from mm_assist.perception.ocr import OcrLine

WIN=NS(hwnd=123,width=1920,height=1440)
LINES=[OcrLine('修理已配戴的裝備',.99,[[100,1180],[600,1180],[600,1220],[100,1220]])]


@pytest.fixture
def equipped(monkeypatch):
    process={'pid':77,'birth':'synthetic-repair-equipped'}
    native={'profile':'repair_all','src':'unity_prefab','present':True,'game_pid':77,
            'process_identity':process,'screen_size':[1920,1440],
            'identity':[0x10000+i*0x10000 for i in range(7)],
            'buttons':{'全部修理':{'present':True,'usable':True,'rect':[1000,600,100,40]}}}
    state=NS(data=native,reads=0,stacks=0,fault='',pid=77,cancelled=False,clicks=[])
    class Reader:
        def read(self,**kwargs):
            state.stacks+=1
            names=['EquipmentRepairUIInstance','HudUIStepState']
            if state.fault=='covered':names.append('ButtonCommonPopupInstance')
            return ui_stack.UiStackSnap(names=names,ready=state.fault!='unready',
                sampled_ts=time.time()-(10 if state.fault=='stale' else 0),process_identity=process)
        def read_repair_ui(self,*args,**kwargs):
            state.reads+=1
            if state.fault=='cancel':state.cancelled=True
            result=copy.deepcopy(state.data)
            if result is not None and state.fault=='changed' and state.reads%2==0:
                result['buttons']['全部修理']['rect'][0]+=30
            return result
        read_repair_all_ui=read_repair_ui
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',lambda _:state.pid)
    monkeypatch.setattr(repair,'click_client',lambda w,x,y,**kw:state.clicks.append((x,y)) or state.fault!='refused')
    monkeypatch.setattr(repair,'op_cancelled',lambda:state.cancelled)
    monkeypatch.setattr(repair.time,'sleep',lambda _:None)
    monkeypatch.setattr('mm_assist.platform.window.focus_window',lambda *a,**kw:None)
    monkeypatch.setattr(repair,'refresh_window',lambda w:w)
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**kw:pytest.fail('equipped used image'))
    return state


def test_equipped_uses_native_control_center_without_pixels_or_text(equipped):
    assert repair.click_full_repair_button(WIN,[],img=None)
    assert equipped.clicks==[(1050,620)]
    assert equipped.reads==2


@pytest.mark.parametrize('fault',['missing','disabled','unready','stale','covered','process','window','identity','changed','cancel'])
def test_equipped_invalid_native_never_uses_old_ocr_or_offset(equipped,fault):
    equipped.fault=fault
    if fault=='missing':equipped.data=None
    elif fault=='disabled':equipped.data['buttons']['全部修理']['usable']=False
    elif fault=='process':equipped.data['process_identity']={'pid':77,'birth':'other'}
    elif fault=='window':equipped.pid=88
    elif fault=='identity':equipped.data['identity'][0]=0
    assert repair.click_full_repair_button(WIN,LINES,img=None) is None
    assert not equipped.clicks


def test_equipped_explicit_input_refusal_is_not_success(equipped):
    equipped.fault='refused'
    assert repair.click_full_repair_button(WIN,[],img=None) is None
    assert equipped.clicks==[(1050,620)]


@pytest.mark.parametrize('cancel',[False,True])
def test_entry_without_equipped_fact_never_clicks_blank_or_reuses_text(equipped,monkeypatch,cancel):
    import numpy as np
    frame=np.zeros((1440,1920,3),np.uint8);reads=[]
    def pending(win,profile='repair_all'):
        if profile!='repair_all':return None
        reads.append(1)
        if cancel and len(reads)>=3:equipped.cancelled=True
        return None
    monkeypatch.setattr(repair,'_repair_control_view',pending)
    monkeypatch.setattr(repair,'_repair_keyword_hit',lambda *a,**kw:object())
    monkeypatch.setattr(repair,'locate_repair_entry_click',lambda *a:(10,20,'修理'))
    monkeypatch.setattr(repair,'_has_skip_dialog',lambda *a:False)
    monkeypatch.setattr(repair,'click_skip_dialog',lambda *a,**kw:None)
    monkeypatch.setattr(repair,'_peek_dialog_active',lambda:True)
    monkeypatch.setattr(repair,'_snap_frame',lambda *a,**kw:(WIN,frame,LINES))
    monkeypatch.setattr(repair,'click_full_repair_button',lambda *a,**kw:pytest.fail('unready equipped page advanced'))
    _,out=repair._repair_dialog_chain_once(None,WIN,lines=LINES,img=frame)
    assert equipped.clicks==[(10,20)] and not out['ok']
    assert out['stage']==('cancel' if cancel else 'equipped')
    if not cancel:assert out['waiting_native'] and len(reads)<=23
