
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_execute import ui_nav,ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.readers import item_card_ui as mod
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.perception import sap_sense,process_sense


def arena(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/sap_item_card_20261206.json').read_text(encoding='utf8'))
    data={}
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(h,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(mod,'resolve_klass',lambda *a:source['uiapi_klass'])
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    return source,o,put


def test_captured_item_card_replaces_title_and_method_images_and_ocr(monkeypatch):
    source,*_=arena(monkeypatch)
    native=mod.read_item_card(1,1,1,1920,1440,budget_s=2)
    assert native==source['fact'] and native['item_sheet_id']==1644179994
    def forbidden(*a,**k):pytest.fail('native material card requested image or OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    view=NS(ui_stack_names=source['stack'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=native)
    assert not node_inspect.inspect_needs_grab('item_info',view)
    result=node_inspect.compute_inspect(None,view=view)
    assert result['node']=='item_info:樹液' and result['source']=='stack+mem' and result['item_mem']
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0
    assert ui_logic.node_from_mem(view)==('item_info:樹液','')
    frame=ClientGeometry((1440,1920))
    xy=sap_sense.locate(frame,'obtain_link',memory_view=native)
    assert xy==(746,898)
    assert node_inspect.locate_spot('item_info','获得方法',frame,memory_view=native)==xy
    assert ui_nav.locate_edge({'id':'sap_obtain_link','sap_control':'obtain_link'},frame,memory_view=native)==xy
    assert ui_nav.locate_edge({'id':'item_info_open_obtain_method'},frame,memory_view=native)==xy


@pytest.mark.parametrize('change',['preview_type','sheet_id','title','dirty_context','foreign_parent'])
def test_item_card_requires_registered_current_model_and_title(monkeypatch,change):
    source,o,put=arena(monkeypatch)
    stacking,detail,control,info,text=source['fact']['identity']
    if change=='preview_type':put(info,'<Q',o.ptr(control))
    elif change=='sheet_id':put(o.field(o.link(info,'<Blueprint>k__BackingField'),'<SheetId>k__BackingField'),'<i',1365845276)
    elif change=='title':
        slot=o.link(source['fact']['buttons']['獲得方法']['control'],'uiSlot')
        elements=o.link(o.ptr(slot+0x28),'Elements')
        put(text+0xe0,'<Q',o.link(o.ptr(elements+0x20),'Name'))
    elif change=='dirty_context':put(o.field(o.link(o.link(detail,'cardContext'),'UpdateChecker'),'isDirty'),'<B',1)
    else:
        players=o.ptr(stacking+0x18);array=o.ptr(players+0x10);parent=o.ptr(o.ptr(array+0x20)+0x28)
        put(parent,'<Q',o.ptr(text))
    assert mod.read_item_card(1,1,1,1920,1440,budget_s=2) is None


def test_disabled_native_method_stays_on_card_without_image_fallback(monkeypatch):
    source,o,put=arena(monkeypatch)
    put(o.field(source['fact']['buttons']['獲得方法']['control'],'enabled'),'<B',0)
    native=mod.read_item_card(1,1,1,1920,1440,budget_s=2)
    assert native['item_name']=='樹液' and not native['buttons']['獲得方法']['usable']
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('disabled method used pixels'))
    assert sap_sense.locate(ClientGeometry((1440,1920)),'obtain_link',memory_view=native) is None


def test_obtain_popup_keeps_mmml_priority_over_its_covered_material_card():
    from test_mmml_item_model import item_view
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    view=item_view()
    stack=UiStackSnap(names=view.ui_stack_names,ready=True,sampled_ts=time.time())
    def forbidden(*a,**k):pytest.fail('covered material card took priority over the MMML obtain popup')
    reader=NS(_h=1,read=lambda **k:stack,read_mmml_ui=lambda *a,**k:view.mmml_view,
              read_facility_ui=forbidden,read_item_card_ui=forbidden)
    where=ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=reader)
    assert where.node=='obtain_method:樹液' and where.source=='direct+mem'


@pytest.mark.parametrize('kind', ['ConsumableCardUIInfo', 'ConsumableBundleCardUIInfo'])
def test_transformed_owned_inventory_card_uses_inline_stack_key(monkeypatch, kind):
    source,o,put=arena(monkeypatch)
    stacking,detail,control,info,text=source['fact']['identity']
    klass, name, table, field = 0x700000,0x710000,0x720000,0x730000
    put(klass,'<512s',bytes(512));put(name,'<256s',kind.encode())
    put(field,'<256s',b'<Key>k__BackingField');put(table,'<QQQiI',field,0,klass,0x80,0)
    put(klass+0x10,'<Q',name);put(klass+0x80,'<Q',table);put(klass+0x120,'<H',1)
    put(info,'<Q',klass);put(info+0x80,'<i',source['fact']['item_sheet_id'])
    monkeypatch.setattr(mod,'_ui_instances',lambda *a:(stacking,{
        'EquipmentInventoryUIInstance':0x740000,'DetailCardUIInstance':detail}))
    fact=mod.read_item_card(1,1,1,1920,1440,budget_s=2)
    assert fact['item_name']=='樹液' and fact['item_sheet_id']==source['fact']['item_sheet_id']
    put(info+0x80,'<i',-1)
    assert mod.read_item_card(1,1,1,1920,1440,budget_s=2) is None
