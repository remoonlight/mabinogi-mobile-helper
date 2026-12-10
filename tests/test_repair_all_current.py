import copy,json,struct,time
from pathlib import Path
from types import SimpleNamespace
import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.life_execute import repair_dialog
from test_repair_equipped_native import WIN


@pytest.fixture
def current_all(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_all_current_20261207.json').read_text('utf8'));data={}
    for f in row['memory_fields']:
        for i,b in enumerate(bytes.fromhex(f['hex'])):
            a=f['address']+i;assert a not in data or data[a]==b;data[a]=b
    def read(h,a,n):
        try:return bytes(data[a+i] for i in range(n))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(repair_ui,'resolve_klass',lambda h,ga,rva:row['klasses'][str(rva)])
    def put(a,fmt,*v):
        for i,b in enumerate(struct.pack(fmt,*v)):data[a+i]=b
    return row,put


def read(row):return repair_ui.read_repair(1,row['ga'],row['rva'],1920,1440,budget_s=2,all_equipment=True)


def test_actual_all_button_is_bound_to_all_equipment_control(current_all):
    row,_=current_all;fact=read(row)
    assert fact=={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
    assert fact['buttons'][repair_ui.ALL]['usable']


def test_user_requested_all_repair_uses_current_native_center(current_all,monkeypatch):
    row,_=current_all;clicks=[]
    def stack(**kw):return ui_stack.UiStackSnap(names=row['names'],ready=True,sampled_ts=time.time(),process_identity=row['fact']['process_identity'])
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=stack,read_repair_all_ui=lambda *a,**kw:copy.deepcopy(row['fact'])))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:16012)
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:False)
    monkeypatch.setattr(repair_dialog,'click_client',lambda win,x,y,**kw:clicks.append((x,y)) or True)
    assert repair_dialog.click_full_repair_button(WIN,[],img=None)==repair_ui.ALL
    assert clicks==[(733,1370)]


@pytest.mark.parametrize('fault',['unknown_marker','duplicate_caption','wrong_marker_type','caption','disabled','raycast'])
def test_current_all_button_faults_reject_or_disable_control(current_all,fault):
    row,put=current_all;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+2));button=row['fact']['identity'][-1]
    raw=o.ptr(o.link(button,'uiSlot')+0x28);elements=o.link(raw,'Elements');caption=o.ptr(elements+0x20);marker=o.ptr(elements+0x28)
    if fault=='unknown_marker':
        name=o.link(marker,'Name');put(name+0x10,'<i',7);put(name+0x14,'<14s','Unknown'.encode('utf-16-le'))
    elif fault=='duplicate_caption':put(o.field(marker,'Name'),'<Q',o.link(caption,'Name'))
    elif fault=='wrong_marker_type':put(o.field(marker,'Target'),'<Q',o.link(caption,'Target'))
    elif fault=='caption':
        text=o.ptr(o.link(caption,'Target')+0xe0);put(text+0x10,'<i',2);put(text+0x14,'<4s','商店'.encode('utf-16-le'))
    elif fault=='disabled':put(o.field(button,'interactable'),'<?',False)
    elif fault=='raycast':put(row['fact']['buttons'][repair_ui.ALL]['graphic']+0x4a,'<?',False)
    fact=read(row)
    assert fact is None or not fact['buttons'][repair_ui.ALL]['usable']

@pytest.mark.parametrize('kind',[0,1,2,3])
def test_all_repair_confirmation_requires_all_equipment_list_not_equipped_or_tools(monkeypatch,kind):
    from test_repair_controls_memory import synthetic_controls
    s=synthetic_controls(monkeypatch,'confirm');s.set(s.component,'type',kind)
    fact=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2,all_equipment=True)
    if kind==1:
        assert fact and fact['profile']=='repair_confirm' and fact['buttons'][repair_ui.CONFIRM]['usable']
    else:assert fact is None
