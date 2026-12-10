import json
import struct
import time
import copy
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import facility_ui, map_ui, mmml_windows, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.mmml_ui import select_buttons
from mm_assist.nav import map_atlas
from mm_assist.platform.window import WindowInfo

SOURCE = Path(__file__).parent/'fixtures/mmml_controls/map_npc_nerys_20261208.json'


@pytest.fixture
def current(monkeypatch):
    source = json.loads(SOURCE.read_text('utf8'))
    metadata = json.loads(SOURCE.with_name('map_npc_types_20261208.json').read_text('utf8'))
    assert metadata['valid'] and metadata['process_identity']==source['before']['process_identity']
    fields = source['checked_fields']+metadata['checked_fields']
    data = {}
    for row in fields:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address = row['address']+i
            assert address not in data or data[address]==value
            data[address] = value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):
        data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    names = {row['address'] for row in fields if bytes.fromhex(row['hex']).split(b'\0')[0]==b'UniqueStringErinn'}
    classes = {row['address']-16 for row in fields if len(bytes.fromhex(row['hex']))==8
               and struct.unpack('<Q',bytes.fromhex(row['hex']))[0] in names}
    assert len(classes)==1
    klass = classes.pop()
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(map_ui,'resolve_klass',lambda *a:source['uiapi_class'])
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda *a:klass)
    monkeypatch.setattr(mmml_windows,'resolve_klass',lambda h,ga,rva:
        source['uiapi_class'] if rva==source['rvas']['UIAPI'] else klass)
    return NS(source=source,data=data,put=put,read=read,o=_Objects(process.MemorySnapshot(1,reader=read,deadline=float('inf'))))


def read_current(current, diagnostics=None):
    row=current.source
    return map_ui.read_map_npc(1,row['ga'],row['rvas']['UIAPI'],1920,1440,
        stacking=row['stacking'],map_identity=row['before']['map_identity'],
        offsets={k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()},
        budget_s=3,diagnostics=diagnostics)


def test_current_nerys_actual_model_and_main_button_are_native(current):
    diagnostic={}
    fact=read_current(current,diagnostic)
    assert fact,diagnostic
    assert fact['npc_name']=='奈麗絲' and fact['npc_sheet_id']==298166348
    assert fact['buttons']['前往此處']['usable']
    assert fact['buttons']['前往此處']['rect']==pytest.approx([895.9990234375,1088,624,80])


@pytest.fixture
def navigation(current,monkeypatch):
    row=current.source;identity=row['before']['process_identity']
    reader=ui_stack.Il2CppUiStackReader()
    reader._h,reader._pid,reader._ga=1,identity['pid'],row['ga']
    state=NS(current=current,reader=reader,fault='',stacks=0,reads=0)
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    monkeypatch.setattr(reader,'_names_from_players',lambda:([],row['stacking']))
    monkeypatch.setattr(reader,'_active_map_listener',lambda *a:tuple(row['before']['map_identity']))
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda *a:99 if state.fault=='window_pid' else identity['pid'])
    def stack(**kwargs):
        state.stacks+=1
        names=copy.deepcopy(row['before']['names'])
        if state.fault=='covered' or state.fault=='stack_changed' and state.stacks%2==0:names.append('UnknownPopupUIState')
        return ui_stack.UiStackSnap(ready=state.fault!='unready',error='busy' if state.fault=='stack_error' else '',
            names=names,map_identity=tuple(row['before']['map_identity']),map_view=copy.deepcopy(row['before']['map_view']),
            sampled_ts=time.time()+(-10 if state.fault=='stale' else 10 if state.fault=='future' else 0),
            process_identity={**identity,'birth':0} if state.fault=='process' and state.stacks>1 else identity)
    monkeypatch.setattr(reader,'read',stack)
    monkeypatch.setattr('cv2.inRange',lambda *a,**kw:pytest.fail('NPC image color'))
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**kw:pytest.fail('NPC template'))
    yield state
    reader._h=None


def test_formal_goto_uses_paired_current_native_button_without_image(navigation):
    win=WindowInfo(123,'offline',0,0,1920,1440)
    hit=map_atlas.resolve_goto_click([],None,win)
    assert hit and hit.kind=='native' and hit.text=='前往此處'
    assert (round(hit.nx*win.width),round(hit.ny*win.height))==(1450,1354)
    assert navigation.stacks==2


@pytest.mark.parametrize('fault',['unready','stale','future','covered','stack_changed','stack_error','process','window_pid'])
def test_goto_binding_fault_does_not_use_old_pixels_or_ocr(navigation,fault):
    navigation.fault=fault
    assert map_atlas.resolve_goto_click([],None,WindowInfo(123,'offline',0,0,1920,1440)) is None


@pytest.mark.parametrize('fault',['state_data','location_type','sheet','title','vm','main_event','control_disabled','auto_move','move_event','window_hidden','snapshot'])
def test_real_card_owner_model_permission_faults_reject_input(current,monkeypatch,fault):
    row=current.source;o=current.o;put=current.put
    control=next(e['control'] for e in row['raw_render']['elements'] if e['class']=='MMMLButtonElement')
    if fault=='state_data':put(o.field(row['state'],'LocationDetailControlData'),'<Q',row['base_data'])
    elif fault=='location_type':put(o.field(row['control_data'],'MapLocationType'),'<i',6)
    elif fault=='sheet':put(o.field(row['npc'],'NPCSheetId'),'<i',0)
    elif fault=='title':put(o.field(row['base_data'],'Title'),'<Q',0)
    elif fault=='vm':put(o.field(row['controller'],'viewModel'),'<Q',row['ui'])
    elif fault=='main_event':put(o.ptr(o.ptr(row['controller'])+0xb8)+row['controller_fields']['mainButtonEvent'],'<iI',0,1)
    elif fault=='control_disabled':put(control+parse_int(facility_ui._config()['offsets']['Control.enabled']),'<B',0)
    elif fault=='auto_move':put(o.field(row['base_data'],'<IsAutoMoveEnabled>k__BackingField'),'<B',0)
    elif fault=='move_event':put(o.field(row['base_data'],'<MoveButtonEvent>k__BackingField'),'<Q',0)
    elif fault=='window_hidden':
        original=mmml_windows.read_mmml_windows
        def hidden(*a,**kw):
            result=original(*a,**kw)
            for window in result['windows']:window['visible']=False
            return result
        monkeypatch.setattr(mmml_windows,'read_mmml_windows',hidden)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    fact=read_current(current)
    assert fact is None or fact['buttons']['前往此處']['usable'] is False


def test_unrelated_dirty_space_does_not_remove_current_main_button(current):
    dirty=[e for e in current.source['raw_render']['elements'] if e['layout_dirty']]
    assert len(dirty)==1 and dirty[0]['class']=='MMMLSpaceElement'
    assert read_current(current)['buttons']['前往此處']['usable']


def test_target_button_layout_changes_invalidate_the_read(current,monkeypatch):
    button=next(e['ptr'] for e in current.source['raw_render']['elements'] if e['class']=='MMMLButtonElement')
    offset=parse_int(facility_ui._config()['offsets']['Element.layout'])
    original=current.read;sequence=[0]
    def moving(handle,address,size):
        sequence[0]+=1
        current.put(button+offset,'<f',895.999+sequence[0]*.1)
        return original(handle,address,size)
    monkeypatch.setattr(process,'read_mem',moving)
    assert read_current(current) is None


@pytest.mark.parametrize('name,expected',[('奈麗絲',True),('鐵匠',False)])
def test_goto_rechecks_requested_npc_before_returning_point(navigation,name,expected):
    point=map_atlas.resolve_goto_click([],None,WindowInfo(123,'offline',0,0,1920,1440),npc=name)
    assert bool(point) is expected


@pytest.mark.parametrize('bounds',[None,(.15,.15),(.5,.15),(1.1,.15),(True,.15),(float('nan'),.15),(-.5,.15)])
def test_large_main_control_needs_explicit_valid_bounds(current,bounds):
    render=copy.deepcopy(current.source['raw_render'])
    render['root_attributes']=copy.deepcopy(current.source['root_attributes'])
    render['root_control_events']={'前往此處':[0,current.source['static_names']['name_click_main']]}
    if bounds is not None:render['root_control_bounds']={'前往此處':bounds}
    view=select_buttons(render,root_controls_only=True)
    hit=(view or {}).get('buttons',{}).get('前往此處')
    assert bool(hit) is (bounds==(.5,.15))
