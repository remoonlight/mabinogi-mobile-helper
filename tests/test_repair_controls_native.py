import copy

import pytest

from mm_assist.life_execute import repair_dialog as repair
from mm_assist.memory.readers import ui_stack
from mm_assist.perception.ocr import OcrLine
from test_repair_equipped_native import equipped,WIN


def install_controls(mode,equipped,monkeypatch):
    label='跳過對話' if mode=='skip' else '修理'
    profile='repair_'+mode;kind='SkipButtonUIInstance' if mode=='skip' else 'EquipmentRepairListUIInstance'
    data=equipped.data;data['profile']=profile
    data['buttons']={label:data['buttons']['全部修理']}
    factory=ui_stack.shared_ui_stack_reader
    def reader():
        r=factory();read=r.read
        def stack(**kwargs):
            s=read(**kwargs);s.names=[kind]+(['UnknownPopup'] if equipped.fault=='covered' else []);return s
        def native(*args,**kwargs):
            equipped.reads+=1
            if equipped.fault=='cancel':equipped.cancelled=True
            result=copy.deepcopy(equipped.data)
            if result is not None and equipped.fault=='changed' and equipped.reads%2==0:
                result['buttons'][label]['rect'][0]+=30
            return result
        r.read=stack;r.read_repair_ui=native;r.read_repair_all_ui=native
        return r
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',reader)
    equipped.label=label;equipped.profile=profile;equipped.mode=mode
    return equipped


@pytest.fixture(params=['skip','confirm'])
def controls(request,equipped,monkeypatch):return install_controls(request.param,equipped,monkeypatch)


def click(controls,lines):
    if controls.mode=='skip':return repair.click_skip_dialog(WIN,lines,None)
    return repair.click_confirm_repair(WIN,lines,None)


def test_controls_use_current_native_geometry_without_text_or_pixels(controls):
    assert click(controls,[])==controls.label
    assert controls.clicks==[(1050,620)] and controls.reads==2


@pytest.mark.parametrize('controls,fault',[
    (mode,fault) for mode in ('skip','confirm')
    for fault in ('missing','disabled','covered','profile','changed','cancel')
    if mode=='skip' or fault=='missing'
], indirect=['controls'])
def test_controls_never_fall_back_to_ocr_when_current_native_is_invalid(controls,fault):
    controls.fault=fault
    if fault=='missing':controls.data=None
    elif fault=='disabled':controls.data['buttons'][controls.label]['usable']=False
    elif fault=='profile':controls.data['profile']='repair_equipped'
    y=40 if controls.mode=='skip' else 1100
    lines=[OcrLine(controls.label,.99,[[100,y],[500,y],[500,y+40],[100,y+40]])]
    assert click(controls,lines) is None and not controls.clicks


def test_controls_do_not_report_success_when_input_is_refused(controls):
    controls.fault='refused'
    assert click(controls,[]) is None and controls.clicks==[(1050,620)]


def test_dialog_capture_no_longer_invokes_map_snapshot_ocr(monkeypatch):
    marker=object()
    monkeypatch.setattr(repair,'_grab_frame',lambda *a:(WIN,marker))
    monkeypatch.setattr('mm_assist.nav.map_atlas.snap',lambda *a,**kw:pytest.fail('repair snapshot invoked OCR'))
    assert repair._snap_frame(None,WIN)==(WIN,marker,[])


@pytest.mark.parametrize('accepted',[False,True])
def test_confirmation_records_action_only_after_native_input_acceptance(equipped,monkeypatch,accepted):
    import numpy as np
    state=install_controls('confirm',equipped,monkeypatch);state.fault='' if accepted else 'refused'
    frame=np.zeros((1440,1920,3),np.uint8);facts=[];read=repair._repair_control_view
    monkeypatch.setattr(repair,'_repair_control_view',lambda win,profile='repair_all': {} if profile=='repair_all' else read(win,profile))
    monkeypatch.setattr(repair,'_peek_dialog_active',lambda:True)
    monkeypatch.setattr(repair,'_snap_frame',lambda *a:(WIN,frame,[]))
    monkeypatch.setattr(repair,'click_full_repair_button',lambda *a,**kw:'equipped')
    monkeypatch.setattr(repair,'_wait_and_end_dialog',lambda *a:(WIN,None))
    _,out=repair._repair_dialog_chain_once(None,WIN,lines=[],img=frame,
        on_action_issued=lambda:facts.append(len(state.clicks)))
    assert state.clicks==[(1050,620)] and not out['ok']
    assert facts==([1] if accepted else [])
    assert out['stage']==('end' if accepted else 'confirm')
