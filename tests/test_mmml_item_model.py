import copy
import struct
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from test_facility_memory import arena,sample


@pytest.mark.parametrize('change',['none','model_class','string_class','empty','changed'])
def test_item_model_is_typed_bounded_and_rechecked(monkeypatch,change):
    mod,read,put,field,off,roots,calls=arena(sample(),monkeypatch)
    cfg=copy.deepcopy(mod._config())
    cfg['profiles']={'test':{'class':'AlteringFacilityPopupUIInstance',
        'vmc_class':'AlteringFacilityPopupUIViewModelComponent','parents':[],
        'fields':{'model':'0x70'},'schema':cfg['semantic_model']['schema'],
        'item_model':{'class':'HowToGetSelectUIModelComponent','name':'0x18'}}}
    monkeypatch.setattr(mod,'_config',lambda:cfg)
    model,klass,class_name,text,text_klass,text_class_name=range(0x9000000000,0x9000006000,0x1000)
    for ptr,kind,label,address in [(model,klass,class_name,'HowToGetSelectUIModelComponent'),
                                   (text,text_klass,text_class_name,'String')]:
        put(ptr,struct.pack('<Q',kind));put(kind+off['klass.name'],struct.pack('<Q',label))
        put(label,address.encode()+b'\0'*128)
    put(roots['inst']+0x70,struct.pack('<Q',model));put(model+0x18,struct.pack('<Q',text))
    put(text+off['String.length'],struct.pack('<I',2));put(text+off['String.data'],'樹液'.encode('utf-16-le'))
    if change=='model_class':put(class_name,b'Wrong\0')
    elif change=='string_class':put(text_class_name,b'Wrong\0')
    elif change=='empty':put(text+off['String.length'],struct.pack('<I',0))
    elif change=='changed':
        seen=0;address=text+off['String.data']
        def changing(h,a,n):
            nonlocal seen
            raw=read(h,a,n)
            if a<=address<a+n:
                seen+=1
                if seen>1:
                    raw=bytearray(raw);raw[address-a]^=1;return bytes(raw)
            return raw
        monkeypatch.setattr(mod,'read_mem',changing)
    fact=mod.read_active_facility(1,1,1,_profile='test',budget_s=2)
    if change=='none':
        assert fact['item_name']=='樹液'
        assert fact['item_identity']==[model,text]
    else:assert fact is None


def item_view(**updates):
    values=dict(ui_stack_names=['CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance',
        'AlteringPanelPopupUIInstance','DetailCardUIInstance','HowToGetSelectUIInstance'],
        ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='',
        mmml_view={'profile':'obtain','item_name':'樹液','identity':[0x10000,0x20000,0x30000,1,0x40000],
                   'item_identity':[0x50000,0x60000]})
    return NS(**{**values,**updates})


def test_current_item_model_replaces_obtain_page_ocr(monkeypatch):
    from mm_assist.life_plan import node_inspect as inspect
    result=inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=item_view())
    assert result['node']=='obtain_method:樹液'
    assert result['source']=='stack+mem' and result['cost']['ocr_n']==result['cost']['tpl_n']==0


@pytest.mark.parametrize('change',['stale','future','not_ready','stack_error','unknown_popup',
    'wrong_profile','missing_name','invalid_identity','invalid_item_identity','dead','not_fresh'])
def test_invalid_item_model_cannot_replace_obtain_ocr(change):
    from mm_assist.life_plan import node_inspect as inspect
    view=item_view()
    if change=='stale':view.ui_stack_ts=time.time()-10
    elif change=='future':view.ui_stack_ts=time.time()+10
    elif change=='not_ready':view.ui_stack_ready=False
    elif change=='stack_error':view.ui_stack_error='stack_read_reused'
    elif change=='unknown_popup':view.ui_stack_names.append('UnknownPopup')
    elif change=='wrong_profile':view.mmml_view['profile']='profile'
    elif change=='missing_name':view.mmml_view['item_name']=''
    elif change=='invalid_identity':view.mmml_view['identity'][0]=1
    elif change=='invalid_item_identity':view.mmml_view['item_identity']=[1,2]
    elif change=='dead':view.pid_alive=False
    else:view.fresh=False
    assert inspect._obtain_node_from_view(view)==''


def test_late_image_result_does_not_replace_newer_obtain_model():
    from mm_assist.life_plan import node_inspect as inspect
    previous=inspect.compute_inspect(None,view=item_view())
    older={**previous,'node':'obtain_method:煤炭','source':'ocr','obtain_mem':False,
           'stack_sampled_ts':previous['stack_sampled_ts']-1}
    result,streak=inspect.hold_inspect_payload(previous,older,hud_streak=0)
    assert result==previous and streak==0
