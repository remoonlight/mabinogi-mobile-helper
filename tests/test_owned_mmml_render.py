import copy,json,struct,time
from pathlib import Path

import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui

SOURCE=Path(__file__).parent/'fixtures/mmml_controls/dialogue_owned_20261207.json'


def arena(monkeypatch,module=facility_ui):
    source=json.loads(SOURCE.read_text('utf8'));data={}
    for field in source['memory_fields']:
        for index,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+index
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(module,'resolve_klass',lambda *a:source['name_table_klass'])
    return source,process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3),put


def test_actual_owned_keyword_window_renders_without_a_stacking_player(monkeypatch):
    source,snapshot,put=arena(monkeypatch)
    result=facility_ui.read_owned_mmml_render(snapshot,source['ga'],source['ui'],source['vm'])
    expected=copy.deepcopy(source['result']);expected['render']['multiple_roots']=True
    assert result==expected and result['diagnostic_only']
    from mm_assist.memory.readers.mmml_ui import select_buttons
    assert source['keyword_displaying'] is False and select_buttons(result['render'])['buttons']=={}
    assert len(result['render']['elements'])==2
    assert {row['name'] for row in result['render']['root_attributes']}=={
        'specialGroups','generalButtons','hasBubbleButton','playInAnimation','onCreatedKeywords','forceShakeEpoch',
        'displayTooltipKeywordId','displayTooltipText','displayTooltipEpoch','displayTooltipNegative'}


@pytest.mark.parametrize('fault',['root','backlink','scope','closing','snapshot'])
def test_changed_owned_model_or_window_never_returns_a_render(monkeypatch,fault):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    source,snapshot,put=arena(monkeypatch);o=_Objects(snapshot)
    if fault=='root':address=o.field(source['vm'],'<ViewModelRoot>k__BackingField');put(address,'<Q',source['ui'])
    elif fault=='backlink':put(o.field(source['ui'],'viewModel'),'<Q',source['ui'])
    elif fault in ('scope','closing'):
        window=source['result']['render']['window'];off=facility_ui._config()['offsets']
        def offset(key):return int(off[key],0) if isinstance(off[key],str) else off[key]
        if fault=='scope':put(o.ptr(window+offset('Window.scope'))+offset('Scope.destroyed'),'<B',1)
        else:put(window+offset('Window.closing'),'<B',1)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    fresh=process.MemorySnapshot(1,reader=snapshot.reader,deadline=time.perf_counter()+3)
    assert facility_ui.read_owned_mmml_render(fresh,source['ga'],source['ui'],source['vm']) is None


def test_expired_owner_snapshot_cannot_start_another_read(monkeypatch):
    source,snapshot,put=arena(monkeypatch);snapshot.deadline=time.perf_counter()-1
    assert facility_ui.read_owned_mmml_render(snapshot,source['ga'],source['ui'],source['vm']) is None
