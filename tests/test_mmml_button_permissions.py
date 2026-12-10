import copy
import json
import struct
from pathlib import Path

import pytest

from test_mmml_controls import sample
from mm_assist.memory.readers import mmml_ui


def rows():
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/obtain_forest.json').read_text(encoding='utf8'))
    return [[{'name':a['name'],'type':a['type'],'aux_high':a['high'],'aux_low':a['low'],'i32':a['value']}
             for a in items] for items in raw['nodes'].values()]


def schema():
    return [(a['name'],a['type']) for a in rows()[2]]


def test_actual_source_model_distinguishes_disabled_tool_effect_from_enabled_woodcut():
    permissions=mmml_ui.model_button_permissions(rows(),schema())
    assert permissions is not None and len(permissions)==15
    render=sample('obtain')['render']
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    render['button_permissions']=permissions
    view=mmml_ui.select_buttons(render)
    assert view['buttons']['伐木']['usable']
    assert not view['buttons']['伐木(道具效果)']['usable']


@pytest.mark.parametrize('change',['unknown','wrong_type','aux','missing','extra','duplicate_event','negative_event'])
def test_incomplete_or_unknown_source_permission_is_rejected(change):
    items=rows();row=items[2]
    enabled=next(a for a in row if a['name']=='isEnabled')
    event=next(a for a in row if a['name']=='onClickItemEvent')
    if change=='unknown':enabled['i32']=0
    elif change=='wrong_type':enabled['type']=5
    elif change=='aux':enabled['aux_low']=1
    elif change=='missing':row.remove(enabled)
    elif change=='extra':row.append({**enabled,'name':'unknownEnabled'})
    elif change=='negative_event':event['i32']=-1
    else:items.append(copy.deepcopy(row))
    assert mmml_ui.model_button_permissions(items,schema()) is None


@pytest.mark.parametrize('change',['missing','duplicate','unknown'])
def test_source_control_without_one_true_permission_cannot_be_clicked(change):
    render=sample('obtain')['render']
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    permissions=mmml_ui.model_button_permissions(rows(),schema())
    permission=next(p for p in permissions if p['event'][0]==0)
    if change=='missing':permissions.remove(permission)
    elif change=='duplicate':permissions.append(copy.deepcopy(permission))
    else:permission['enabled']='true'
    render['button_permissions']=permissions
    assert not mmml_ui.select_buttons(render)['buttons']['伐木']['usable']


@pytest.mark.parametrize('enabled,changed',[(1,False),(2,False),(1,True)])
def test_reader_rechecks_model_permission_bytes_before_returning_controls(monkeypatch,enabled,changed):
    from test_facility_memory import arena,sample as facility_sample
    source=facility_sample();mod,read,put,field,off,roots,calls=arena(source,monkeypatch)
    cfg=copy.deepcopy(mod._config())
    cfg['profiles']={'test':{'class':'AlteringFacilityPopupUIInstance',
        'vmc_class':'AlteringFacilityPopupUIViewModelComponent','parents':[],
        'fields':{},'schema':cfg['semantic_model']['schema'],
        'button_model_schema':[['isEnabled',1],['onClickItemEvent',8]]}}
    monkeypatch.setattr(mod,'_config',lambda:cfg)
    def ptr(a):return struct.unpack('<Q',read(1,a,8))[0]
    attrs=ptr(source['forest']+off['Forest.attributes']);table=ptr(attrs+off['Attrs.table'])
    keys=ptr(table+off['Dict.keys']);values=ptr(table+off['Dict.values']);count=len(source['items'])
    field(table,'Dict.count',2,'I');field(keys,'Array.length',2,'I');field(values,'Array.length',2,'I')
    put(keys+off['Array.data']+4,struct.pack('<I',99))
    put(values+off['Array.data']+8,struct.pack('<iHH',count,2,2));field(roots['attrs'],'Array.length',count+2,'I')
    address=roots['attrs']+off['Array.data']+count*12
    put(address,struct.pack('<iBBHi',199990,1,0,0,enabled)+struct.pack('<iBBHi',199991,8,0,11,0))
    for index,label in enumerate(('isEnabled','onClickItemEvent')):
        text=0x9000000000+index*0x1000
        put(roots['name_array']+off['Array.data']+(199990+index)*8,struct.pack('<Q',text))
        field(text,'String.length',len(label),'I');put(text+off['String.data'],label.encode('utf-16-le'))
    for element in source['render']['elements']:
        if element['class']=='MMMLButtonElement':
            put(element['ptr']+off['Button.click_event'],struct.pack('<iI',0,10))
    if changed:
        seen=0
        def racing(h,a,n):
            nonlocal seen
            data=read(h,a,n)
            if a<=address+8<a+n:
                seen+=1
                if seen>1:
                    data=bytearray(data);data[address+8-a]=2;return bytes(data)
            return data
        monkeypatch.setattr(mod,'read_mem',racing)
    fact=mod.read_active_facility(1,1,1,_profile='test',budget_s=2)
    if changed:assert fact is None
    else:assert fact['buttons']['前往設備']['usable'] is (enabled==1)
