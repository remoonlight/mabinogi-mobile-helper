import json,struct,time
from pathlib import Path
import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.fixture
def current_confirm(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_all_confirm_current_20261207.json').read_text('utf8'));data={}
    for f in row['memory_fields']:
        for i,b in enumerate(bytes.fromhex(f['hex'])):
            a=f['address']+i;assert a not in data or data[a]==b;data[a]=b
    def read(h,a,n):
        try:return bytes(data[a+i] for i in range(n))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read);monkeypatch.setattr(repair_ui,'resolve_klass',lambda h,ga,rva:row['klasses'][str(rva)])
    def put(a,fmt,*v):
        for i,b in enumerate(struct.pack(fmt,*v)):data[a+i]=b
    return row,put


def native(row,**kw):return repair_ui.read_repair(1,row['ga'],row['rva'],1920,1440,budget_s=2,all_equipment=True,**kw)


def test_current_all_list_ready_footer_is_independent_of_retained_parts_dirty_flag(current_confirm):
    row,_=current_confirm;fact=native(row)
    assert fact and fact['present'] and fact['profile']=='repair_confirm'
    assert fact['identity']==row['fact']['identity']
    assert fact['buttons']==row['fact']['buttons']
    assert fact['cost']==5590 and fact['repairable_count']==16 and fact['repair_type']==1


@pytest.mark.parametrize('fault',['disabled_component','disabled_model','poor','negative_cost','empty','other_type','hidden_footer','modal','destroyed','wrong_ui'])
def test_current_all_confirm_rejects_unready_model_owner_or_footer(current_confirm,fault):
    row,put=current_confirm;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+2));_,_,component,ui,slot,control,button=row['fact']['identity'];model=row['fact']['prepare_model']
    if fault=='disabled_component':put(o.field(component,'isConfirmButtonEnabled'),'<?',False)
    elif fault=='disabled_model':
        put(o.field(model,'CanRepairEquipments'),'<?',False)
        put(o.field(model,'CanRepairEquipmentTools'),'<?',False)
    elif fault=='poor':put(o.field(model,'CurrentMoney'),'<q',1)
    elif fault=='negative_cost':put(o.field(model,'CostAmount'),'<q',-1)
    elif fault=='empty':put(o.field(o.link(model,'RepairableEquipments'),'_size'),'<i',0)
    elif fault=='other_type':put(o.field(component,'type'),'<i',0)
    elif fault=='hidden_footer':put(o.field(control,'isShowState'),'<?',False)
    elif fault=='modal':put(o.field(component,'isModalOpened'),'<?',True)
    elif fault=='destroyed':put(o.field(o.link(component,'resourceScope'),'isDestroyed'),'<?',True)
    else:put(o.field(component,'ui'),'<Q',0)
    assert native(row) is None


def test_resume_current_all_confirmation_never_repeats_entry_or_all_button(current_confirm,monkeypatch):
    from mm_assist.life_plan.game_stop import ClientGeometry
    from mm_assist.life_execute import repair_dialog
    from test_repair_equipped_native import WIN
    row,_=current_confirm;frame=ClientGeometry((1440,1920));clicks=[];issued=[]
    monkeypatch.setattr(repair_dialog,'_repair_control_view',lambda win,profile='repair_all':row['fact'] if profile=='repair_confirm' else None)
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:False)
    monkeypatch.setattr(repair_dialog,'_snap_frame',lambda *a:(WIN,frame,[]))
    monkeypatch.setattr(repair_dialog,'_wait_repair_entry',lambda *a:pytest.fail('confirmation resume must not repeat keyword'))
    monkeypatch.setattr(repair_dialog,'click_full_repair_button',lambda *a,**kw:pytest.fail('confirmation resume must not repeat all repair'))
    monkeypatch.setattr(repair_dialog,'_wait_and_end_dialog',lambda *a:(WIN,None))
    monkeypatch.setattr(repair_dialog,'refresh_window',lambda w:w)
    monkeypatch.setattr('mm_assist.platform.window.focus_window',lambda *a,**kw:None)
    monkeypatch.setattr(repair_dialog.time,'sleep',lambda *a:None)
    monkeypatch.setattr(repair_dialog,'click_client',lambda win,x,y,**kw:clicks.append((x,y)) or True)
    _,out=repair_dialog._repair_dialog_chain_once(None,WIN,lines=[],img=frame,on_action_issued=lambda:issued.append(len(clicks)))
    assert out['resumed_confirmation'] and out['confirm']=='修理'
    assert out['stage']=='end' and clicks==[(960,1354)] and issued==[1]
