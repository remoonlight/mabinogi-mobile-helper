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
def current_equipped(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_equipment_current_20261207.json').read_text('utf8'));data={}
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


def read(row):return repair_ui.read_repair(1,row['ga'],row['rva'],1920,1440,budget_s=2)


def test_actual_equipped_button_with_quest_marker_keeps_exact_caption_and_raycast(current_equipped):
    row,_=current_equipped;fact=read(row)
    assert fact=={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
    assert fact['buttons'][repair_ui.EQUIPPED]['usable']


def test_actual_equipment_page_companion_reaches_existing_native_click(current_equipped,monkeypatch):
    row,_=current_equipped;clicks=[]
    def stack(**kw):return ui_stack.UiStackSnap(names=row['names'],ready=True,sampled_ts=time.time(),process_identity=row['fact']['process_identity'])
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=stack,read_repair_ui=lambda *a,**kw:copy.deepcopy(row['fact'])))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:16012)
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:False)
    monkeypatch.setattr(repair_dialog,'click_client',lambda win,x,y,**kw:clicks.append((x,y)) or True)
    assert repair_dialog._click_repair_control(WIN,'repair_equipped')==repair_ui.EQUIPPED
    assert clicks==[(365,1370)]


@pytest.mark.parametrize('fault',['unknown_marker','duplicate_caption','wrong_marker_type','caption','disabled','raycast'])
def test_current_button_faults_reject_or_disable_equipped_control(current_equipped,fault):
    row,put=current_equipped;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+2));button=row['fact']['identity'][-1]
    raw=o.ptr(o.link(button,'uiSlot')+0x28);elements=o.link(raw,'Elements');caption=o.ptr(elements+0x20);marker=o.ptr(elements+0x28)
    if fault=='unknown_marker':
        name=o.link(marker,'Name');put(name+0x10,'<i',7);put(name+0x14,'<14s','Unknown'.encode('utf-16-le'))
    elif fault=='duplicate_caption':put(o.field(marker,'Name'),'<Q',o.link(caption,'Name'))
    elif fault=='wrong_marker_type':put(o.field(marker,'Target'),'<Q',o.link(caption,'Target'))
    elif fault=='caption':
        text=o.ptr(o.link(caption,'Target')+0xe0);put(text+0x10,'<i',2);put(text+0x14,'<4s','商店'.encode('utf-16-le'))
    elif fault=='disabled':put(o.field(button,'interactable'),'<?',False)
    elif fault=='raycast':put(row['fact']['buttons'][repair_ui.EQUIPPED]['graphic']+0x4a,'<?',False)
    fact=read(row)
    assert fact is None or not fact['buttons'][repair_ui.EQUIPPED]['usable']
