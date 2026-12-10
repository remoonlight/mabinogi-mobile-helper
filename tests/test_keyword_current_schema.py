import pytest
import json
from pathlib import Path
import time

from mm_assist.memory import process
from mm_assist.memory.readers import dialogue_ui
from test_dialogue_keywords import arena,synthetic_model


def model_with_schema(monkeypatch,schema):
    source,o,put=arena(monkeypatch)
    original=dialogue_ui.BUTTON_SCHEMA
    monkeypatch.setattr(dialogue_ui,'BUTTON_SCHEMA',schema)
    row=synthetic_model(source,o,put)
    monkeypatch.setattr(dialogue_ui,'BUTTON_SCHEMA',original)
    return source,o,put,row


def test_observed_current_keyword_schema_accepts_typed_control_key_and_focus_flag(monkeypatch):
    schema={**dialogue_ui.BUTTON_SCHEMA,'controlKey':5,'needFocusing':1}
    source,o,put,row=model_with_schema(monkeypatch,schema)
    result=dialogue_ui._keyword_descriptors(dialogue_ui.MemorySnapshot(),source['ga'],source['result']['render'])
    assert len(result)==1 and result[0]['displayName']=='修理'
    assert result[0]['controlKey']==301 and result[0]['needFocusing'] is True
    assert result[0]['onClickEvent']==[0,1234] and result[0]['isEnable'] is True


@pytest.mark.parametrize('fault',['partial_control','partial_focus','control_type','focus_type','extra','boolean'])
def test_current_variant_requires_exact_complete_schema_and_valid_boolean(monkeypatch,fault):
    schema={**dialogue_ui.BUTTON_SCHEMA,'controlKey':5,'needFocusing':1}
    if fault=='partial_control':del schema['needFocusing']
    elif fault=='partial_focus':del schema['controlKey']
    elif fault=='control_type':schema['controlKey']=3
    elif fault=='focus_type':schema['needFocusing']=5
    elif fault=='extra':schema['unregisteredExtra']=1
    source,o,put,row=model_with_schema(monkeypatch,schema)
    if fault=='boolean':put(row+list(schema).index('needFocusing')*12+8,'<i',0x80)
    with pytest.raises(ValueError):
        dialogue_ui._keyword_descriptors(dialogue_ui.MemorySnapshot(),source['ga'],source['result']['render'])


@pytest.fixture
def current_menu(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/mmml_controls/keyword_active_20261207.json').read_text('utf8'))
    return replay_keywords(monkeypatch,row)


def replay_keywords(monkeypatch,row):
    from mm_assist.memory.readers import system_containers,facility_ui
    data={}
    for field in row['memory_fields']:
        for i,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    for module in (dialogue_ui,system_containers,facility_ui):
        monkeypatch.setattr(module,'resolve_klass',lambda handle,ga,rva:row['klasses'][str(rva)])
    original=process.MemorySnapshot
    monkeypatch.setattr(dialogue_ui,'MemorySnapshot',lambda *a,**kw:original(1,deadline=time.perf_counter()+3))
    return row


def read_current(row,diagnostics=None):
    return dialogue_ui.read_dialogue_keywords(1,row['ga'],row['framework_rva'],row['uiapi_rva'],diagnostics=diagnostics)


def test_real_current_menu_replays_exact_repair_model_event_and_control(current_menu):
    row=current_menu
    native=read_current(row)
    expected={k:v for k,v in row['fact'].items() if k not in {'game_pid','process_identity'}}
    assert native==expected and native['buttons']['修理']['usable']
    assert native['buttons']['修理']['keyword_id']==140559
    assert native['buttons']['修理']['rect']==pytest.approx([337.999939,878,300,80])
    assert not native['buttons']['解除詛咒']['usable']


def test_real_current_packet_still_fails_when_only_old_schema_is_registered(current_menu,monkeypatch):
    monkeypatch.setattr(dialogue_ui,'BUTTON_SCHEMAS',(dialogue_ui.BUTTON_SCHEMA,))
    diagnostics={}
    assert read_current(current_menu,diagnostics) is None
    assert diagnostics['error']=='keyword schema'
