import struct
import time

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects,_ui_instances,_button

TITLE='網路連線狀態不穩定'
LABELS={'回到開始畫面':(0,True),'重新嘗試':(1,False)}


def _popup_text(o,popup,kind):
    if kind=='ButtonCommonPopupInstance' and not o.flag(o.field(popup,'showingTriggered')):raise ValueError('popup not shown')
    transition=o.link(popup,'transition','UITransitionController')
    if o.integer(o.field(transition,'state'))!=2:raise ValueError('popup transition')
    control=o.link(popup,'content' if kind=='SimpleCommonPopupInstance' else 'control','ButtonCommonPopupControl')
    slot=o.link(control,'uiSlot','ButtonCommonPopupSlot')
    tween=o.link(transition,'ui','TweenTransitionControl')
    if o.link(tween,'<RootObject>k__BackingField')!=slot:raise ValueError('popup root')
    sources=o.link(slot,'<Sources>k__BackingField','SourceGroup')
    source=o.link(sources,'<DataSource>k__BackingField','DataSource`1')
    if not o.flag(o.field(source,'<IsValid>k__BackingField')):raise ValueError('popup data unavailable')
    data=o.link(source,'data','CommonPopupUIData')
    texts={}
    for key,kind,field in (('Title','frame','CommonPopupFrameSlot'),('Message','content','CommonPopupContentSlot')):
        ui=o.link(control,kind,'CommonPopup'+('FrameControl' if kind=='frame' else 'ContentControl'))
        ui_slot=o.link(ui,'uiSlot',field)
        if o.link(slot,'<'+('Frame' if kind=='frame' else 'Content')+'>k__BackingField')!=ui_slot:raise ValueError('popup text binding')
        text=o.link(ui_slot,'<'+key+'>k__BackingField','UIText')
        displayed=o.ptr(text+0xe0);model=o.link(data,key)
        value=o.text(displayed) if displayed else '';expected=o.text(model) if model else ''
        active=o.flag(o.ptr(text+0x10)+0x39)
        if value!=expected or (value and not active):raise ValueError('popup text')
        texts[key]=value
    return control,slot,data,texts


def read_network_dialog(handle,ga,uiapi_rva,width,height,*,budget_s=.18,diagnostics=None):
    return read_button_dialog(handle,ga,uiapi_rva,width,height,budget_s=budget_s,diagnostics=diagnostics,network_only=True)


def read_button_dialog(handle,ga,uiapi_rva,width,height,*,budget_s=.18,diagnostics=None,network_only=False):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        api=resolve_klass(handle,ga,uiapi_rva)
        if not api:raise ValueError('typeinfo_unready')
        stacking,instances=_ui_instances(o,api,allow_empty=True)
        fact={'profile':'network_retry' if network_only else 'common_popup','src':'unity_prefab','present':False,'screen_size':[width,height],
              'buttons':{},'identity':[stacking]}
        if 'ButtonCommonPopupInstance' not in instances:
            return fact if snapshot.validate(diagnostics) else None
        popup=instances['ButtonCommonPopupInstance']
        if next(reversed(instances))!='ButtonCommonPopupInstance':raise ValueError('covered popup')
        control,slot,data,texts=_popup_text(o,popup,'ButtonCommonPopupInstance')
        fact.update(title=texts['Title'],message=texts['Message'],identity=[stacking,popup,control,data])
        network=texts['Title']==TITLE
        if network:fact['profile']='network_retry'
        if network_only and not network:return fact if snapshot.validate(diagnostics) else None
        original=o.link(control,'originalMessage')
        if (o.text(original) if original else '')!=texts['Message']:raise ValueError('popup message model')
        group=o.link(control,'buttons','CommonPopupButtonGroupControl')
        if o.link(group,'uiSlot')!=o.link(slot,'<ButtonGroup>k__BackingField'):raise ValueError('popup group')
        helper=o.link(group,'buttonCollectionProxyHelper','CollectionItemProxyHelper`1')
        proxies=o.link(helper,'itemProxies','List`1');array=o.link(proxies,'_items')
        count=o.integer(o.field(proxies,'_size'));o.integer(o.field(proxies,'_version'))
        if (count!=2 if network else not 1<=count<=16) or o.integer(array+0x18)<count:raise ValueError('popup button count')
        models={}
        for i in range(count):
            proxy=o.typed(o.ptr(array+0x20+8*i),'CollectionItemProxy`1')
            if o.flag(o.field(proxy,'<IsDestroyed>k__BackingField')):raise ValueError('popup proxy destroyed')
            model=o.link(proxy,'modelElement','CollectionModelElement`1')
            if o.flag(o.field(model,'isDirty')):raise ValueError('popup model dirty')
            item=o.link(model,'<CurrentData>k__BackingField','CommonPopupButtonData');label=o.text(o.link(item,'Label'))
            index=o.integer(o.field(item,'Index'));cancel=o.flag(o.field(item,'IsCancel'))
            if (not label or not 0<=index<count or model in models
                    or any(label==v[0] or index==v[2] for v in models.values())
                    or (network and LABELS.get(label)!=(index,cancel))):raise ValueError('popup button model')
            models[model]=(label,item,index,cancel)
        button_data=o.link(o.link(data,'ButtonGroupData','CommonPopupButtonGroupData'),'ButtonDataList','List`1')
        values=o.link(button_data,'_items');o.integer(o.field(button_data,'_version'))
        if (o.integer(o.field(button_data,'_size'))!=count or o.integer(values+0x18)<count
                or {o.ptr(values+0x20+8*i) for i in range(count)}!={v[1] for v in models.values()}):raise ValueError('popup data/proxy binding')
        delegate=o.link(helper,'addBack');klass=o.ptr(delegate);offset=None
        for _ in range(4):
            fields=o.fields(klass)
            if 'm_target' in fields:offset=fields['m_target'];break
            klass=o.ptr(klass+0x58)
        if offset is None:raise ValueError('popup collection delegate')
        collection=o.link(o.ptr(delegate+offset),'collectionControl','FixedCollectionControl')
        alignment=o.link(collection,'alignmentModule','CollectionControlItemAlignmentModule')
        if o.flag(o.field(alignment,'needDataUpdate')) or o.flag(o.field(alignment,'needLayoutUpdate')):raise ValueError('popup layout dirty')
        entries=o.dictionary(o.link(alignment,'collectionEntries'))
        if len(entries)!=1:raise ValueError('popup collection count')
        entry=o.typed(entries[0][1],'CollectionControlAlignmentModuleCollectionEntry')
        table=o.link(entry,'modelToControlTable','CollectionControlModelToControlTable');seen=set()
        for model,mapping in o.dictionary(o.link(table,'table')):
            label,item,index,cancel=models[model];seen.add(model)
            wrapper=o.link(mapping,'ControlWrapper','CollectionItemControlWrapper')
            item_control=o.link(wrapper,'control','ButtonCollectionItemControl`1')
            if o.link(item_control,'dataCache')!=item:raise ValueError('popup control model')
            button=o.link(item_control,'buttonControl','ButtonControl')
            hit=_button(o,button,width,height,caption=label)
            if label not in hit:raise ValueError('popup button geometry')
            hit[label]['usable'] &= not o.flag(o.field(item,'IsDisabled'))
            if not network:hit[label].update(index=index,is_cancel=cancel)
            fact['buttons'].update(hit)
        if seen!=models.keys():raise ValueError('popup unmapped model')
        fact['present']=True
        return fact if snapshot.validate(diagnostics) else None
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def read_popup_messages(snapshot,ga,uiapi_rva):
    o=_Objects(snapshot)
    api=resolve_klass(snapshot.handle,ga,uiapi_rva)
    if not api:raise ValueError('typeinfo_unready')
    stacking,instances=_ui_instances(o,api,allow_empty=True)
    rows=[]
    for name,popup in instances.items():
        if name not in {'ButtonCommonPopupInstance','SimpleCommonPopupInstance'}:continue
        control,slot,data,texts=_popup_text(o,popup,name)
        original=o.link(control,'originalMessage')
        if (o.text(original) if original else '')!=texts['Message']:raise ValueError('popup message model')
        rows.append({'title':texts['Title'],'message':texts['Message'],'instance_class':name,
                     'identity':[stacking,popup,control,data]})
    return rows
