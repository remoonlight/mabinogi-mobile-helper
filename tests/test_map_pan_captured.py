import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import map_ui,ui_stack
from mm_assist.memory.readers.button_hits import load_config
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.nav import map_atlas
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def captured(monkeypatch):
    directory=Path(__file__).parent/'fixtures/prefab_controls'
    source=json.loads((directory/'map_pan_current_20261208.json').read_text('utf8'))
    metadata=json.loads((directory/'map_markers_types_20261208.json').read_text('utf8'))
    assert source['source']==source['source_after']=='417b3d1bd7a9ff77'
    assert source['same_map'] and source['same_process'] and source['window_unchanged']
    assert source['stop_before']==source['stop_after'] and source['input_count']==source['screenshots']==0
    assert metadata['process_identity']==source['before']['process_identity']
    state=NS(source=source,data={},o=None,npc='')
    def select(npc):
        index=0 if npc=='奈麗絲' else 3;state.data={};state.npc=npc
        snapshot=source['snapshots'][index];assert snapshot['validations']==[True]
        for row in snapshot['fields']:
            for i,value in enumerate(bytes.fromhex(row['hex'])):
                address=row['address']+i
                assert address not in state.data or state.data[address]==value
                state.data[address]=value
        state.o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
        return source['samples'][0 if npc=='奈麗絲' else 1]
    def read(handle,address,size):
        try:return bytes(state.data[address+i] for i in range(size))
        except KeyError as exc:
            if size==4096:return None
            raise AssertionError(f'unrecorded field {address:#x}/{size}') from exc
    def put(address,fmt,*values):
        state.data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(map_ui,'resolve_klass',lambda *a:metadata['uiapi_class'])
    state.select=select;state.put=put
    return state


def replay(state,diagnostics=None):
    fact=state.source['samples'][0]['fact']
    return map_ui.read_map_marker(1,0,0,1920,1440,stacking=fact['identity'][0],
        map_identity=fact['map_identity'],npc=state.npc,pan=True,budget_s=3,diagnostics=diagnostics,
        offsets={k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()})


@pytest.mark.parametrize('npc',['奈麗絲','馬努斯'])
def test_actual_visible_and_offscreen_markers_replay_with_native_pan_exclusions(captured,npc):
    sample=captured.select(npc);diagnostics={};fact=replay(captured,diagnostics)
    assert fact,diagnostics
    expected={k:v for k,v in sample['fact'].items() if k not in {'game_pid','process_identity'}}
    expected['pan']['following_player']=False
    assert fact==expected and len(fact['pan']['blockers'])==132
    assert fact['buttons'][npc]['usable']==(npc=='奈麗絲')
    window=WindowInfo(**captured.source['window'])
    assert map_atlas._map_pan_step(fact,window)==(tuple(sample['suggested_pan']) if sample['suggested_pan'] else None)
    if npc=='奈麗絲':
        x,y,w,h=fact['buttons'][npc]['rect']
        assert (round(x+w/2),round(y+h/2))==(880,714)
    else:
        assert fact['rectangles'][0][1]>window.height
        assert fact['buttons'][npc]['rect'] is None


@pytest.mark.parametrize('fault',['panel_other_root','button_other_root','canvas_cycle','missing_native_canvas',
    'wrong_canvas_type','dirty_panel','busy_panel_hierarchy','transition','inactive_panel_activated'])
def test_current_pan_rejects_unrelated_or_unresolved_exclusion_geometry(captured,fault):
    sample=captured.select('奈麗絲');o=captured.o;put=captured.put;native=load_config()['offsets']
    fact=sample['fact'];instance=fact['map_identity'][0]
    slot=o.link(o.link(o.link(instance,'mapQuestPanelUI'),'minimizablePanelControl'),'uiSlot')
    key='BackgroundArea' if fault=='inactive_panel_activated' else 'TouchHandleArea'
    graphic=o.ptr(o.link(slot,'<'+key+'>k__BackingField')+0x28)
    if fault=='button_other_root':
        buttons=o.link(o.link(instance,'mapButtonUI'),'UISlot')
        raw=o.ptr(o.link(buttons,'<MyHomeButton>k__BackingField')+0x28);graphic=o.link(raw,'RaycastTarget')
    if fault=='inactive_panel_activated':
        put(o.ptr(graphic+0x10)+native['NativeBehaviour.active'],'<B',1)
        put(graphic+native['Graphic.m_Canvas'],'<Q',0)
    elif fault=='transition':
        component=fact['pan']['identity'][0];put(o.field(component,'IsMapChanging'),'<B',1)
    elif fault in {'dirty_panel','busy_panel_hierarchy'}:
        transform=o.ptr(graphic+native['Graphic.m_RectTransform']) or o.ptr(graphic+native['UIBehaviour.rectTransformCached'])
        current=o.ptr(transform+native['UnityObject.m_CachedPtr'])
        if fault=='dirty_panel':put(current+native['Transform.rect_dirty'],'<B',1)
        else:put(o.ptr(current+native['Transform.access'])+native['Hierarchy.job'],'<Q',1)
    else:
        canvas=o.ptr(graphic+native['Graphic.m_Canvas']);current=o.ptr(canvas+native['UnityObject.m_CachedPtr'])
        if fault in {'panel_other_root','button_other_root'}:put(current+native['Canvas.parent'],'<Q',0)
        elif fault=='canvas_cycle':put(current+native['Canvas.parent'],'<Q',current)
        elif fault=='missing_native_canvas':put(canvas+native['UnityObject.m_CachedPtr'],'<Q',0)
        elif fault=='wrong_canvas_type':put(graphic+native['Graphic.m_Canvas'],'<Q',instance)
    assert replay(captured) is None
