import struct
import time
from functools import wraps

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.button_hits import geometry_offsets, overlay_rect

SKILL_NAMES=dict(daily='日常採集',woodcut='伐木',mine='採礦',herb='採集藥草',
                 shear='剪羊毛',harvest='收割',hoe='鋤地',insect='昆蟲採集',fish='釣魚')
SKILL_DETAIL_ACTIONS={'fish':'前往釣魚場'}


_FIELD_LAYOUT_CACHE={}

def _metadata_spans(reads):
    groups=[]
    for address,raw in sorted(reads,key=lambda row:row[0]):
        if groups and groups[-1][0]<=address<=groups[-1][0]+len(groups[-1][1]):
            start,old=groups[-1];offset=address-start;overlap=min(len(old)-offset,len(raw))
            if old[offset:offset+overlap]!=raw[:overlap]:return None
            if max(len(old),offset+len(raw))<=32768:
                groups[-1]=(start,old+raw[overlap:]);continue
        groups.append((address,raw))
    return tuple(groups)

def _cached_fields(read_fields):
    @wraps(read_fields)
    def cached(self,klass):
        if klass in self.layouts:return self.layouts[klass]
        key=(int(self.snapshot.handle),klass);row=_FIELD_LAYOUT_CACHE.get(key)
        if row is not None:
            prefix,strings,layout=row
            try:valid=all(self.raw(a,len(raw))==raw for a,raw in (*prefix,*strings))
            except (ValueError,OSError):valid=False
            if valid:
                self.layouts[klass]=dict(layout)
                return self.layouts[klass]
        reads=[];read=self.raw
        def recorded(address,size):
            raw=read(address,size);reads.append((address,raw));return raw
        self.raw=recorded
        try:value=read_fields(self,klass)
        finally:self.raw=read
        count=struct.unpack('<H',reads[0][1])[0]
        prefix_size=2+bool(count)
        if len(reads)==prefix_size+count:
            strings=_metadata_spans(reads[prefix_size:])
            if strings is not None:
                if len(_FIELD_LAYOUT_CACHE)>=512:_FIELD_LAYOUT_CACHE.clear()
                _FIELD_LAYOUT_CACHE[key]=(tuple(reads[:prefix_size]),strings,tuple(value.items()))
        return value
    return cached


class _Objects:
    def __init__(self,snapshot):
        self.snapshot=snapshot
        self.raw=snapshot.read
        self.layouts,self.names=snapshot.__dict__.setdefault('_object_metadata',({},{}))

    def ptr(self,address):return struct.unpack('<Q',self.raw(address,8))[0]
    def integer(self,address):return struct.unpack('<i',self.raw(address,4))[0]
    def floating(self,address):return struct.unpack('<f',self.raw(address,4))[0]
    def flag(self,address):
        value=self.raw(address,1)[0]
        if value not in (0,1):raise ValueError('boolean')
        return bool(value)

    def cstring(self,address):
        raw=self.raw(address,160)
        if b'\0' not in raw:raise ValueError('class string')
        return raw.split(b'\0',1)[0].decode('utf8')

    def name(self,obj):
        klass=self.ptr(obj)
        if klass not in self.names:self.names[klass]=self.cstring(self.ptr(klass+0x10))
        return self.names[klass]

    def typed(self,obj,kind):
        if not obj or self.name(obj)!=kind:raise ValueError('type:'+kind)
        return obj

    @_cached_fields
    def fields(self,klass):
        if klass not in self.layouts:
            count=struct.unpack('<H',self.raw(klass+0x120,2))[0]
            table=self.ptr(klass+0x80);layout={}
            if count>256 or (count and not table):raise ValueError('field count')
            for label,_,owner,offset,_ in struct.iter_unpack('<QQQiI',self.raw(table,count*32) if count else b''):
                key=self.cstring(label)
                if owner!=klass or key in layout:raise ValueError('field owner/name')
                layout[key]=offset
            self.layouts[klass]=layout
        return self.layouts[klass]

    def field(self,obj,key):
        offset=self.fields(self.ptr(obj))[key]
        if not 16<=offset<=4096:raise ValueError('field offset')
        return obj+offset

    def link(self,obj,key,kind=None):
        value=self.ptr(self.field(obj,key))
        return self.typed(value,kind) if kind else value

    def text(self,obj):
        self.typed(obj,'String');length=self.integer(obj+0x10)
        if not 0<=length<=150:raise ValueError('string bound')
        return self.raw(obj+0x14,length*2).decode('utf-16-le') if length else ''

    def dictionary(self,obj,*,integer_keys=False,max_entries=256,first_only=False):
        self.typed(obj,'Dictionary`2');count=self.integer(self.field(obj,'_count'))
        if not 0<=count<=max_entries<=4096:raise ValueError('dictionary bound')
        if not count:return []
        array=self.link(obj,'_entries');klass=self.ptr(array)
        if self.integer(array+0x18)<count or self.integer(klass+0x100)!=24:raise ValueError('dictionary array')
        layout=self.fields(self.ptr(klass+0x40));result=[]
        for i in range(count):
            entry=array+0x20+i*24
            if self.integer(entry+layout['hashCode']-16)>=0:
                key=(self.integer if integer_keys else self.ptr)(entry+layout['key']-16)
                result.append((key,self.ptr(entry+layout['value']-16)))
                if first_only:break
        if len({key for key,value in result})!=len(result):raise ValueError('duplicate dictionary key')
        return result


def _ui_instances(o,api,*,allow_empty=False):
    stacking=o.typed(o.ptr(o.ptr(api+0xb8)+0x50),'UIStackingService')
    players=o.typed(o.ptr(stacking+0x18),'MMList`1');array=o.ptr(players+0x10)
    size=o.integer(players+0x1c);o.integer(players+0x18)
    if not (0 if allow_empty else 1)<=size<=8 or o.integer(array+0x18)<size:raise ValueError('players bound')
    instances={};senders=0
    for i in range(size):
        player=o.ptr(array+0x20+8*i);kind=o.name(player)
        if kind=='SizeAdjustmentSender':senders+=1;continue
        o.typed(player,'UIStackingPlayer');instance=o.ptr(player+0x28);kind=o.name(instance)
        if kind in instances:raise ValueError('duplicate instance')
        instances[kind]=instance
    if senders>1:raise ValueError('senders')
    return stacking,instances


def read_living_skill(handle,ga,uiapi_rva,width,height,*,budget_s=.18,diagnostics=None):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        stacking,instances=_ui_instances(o,resolve_klass(handle,ga,uiapi_rva))
        if set(instances) not in ({'NewProfileUIInstance','LivingSkillUIInstance'},
                {'NewProfileUIInstance','LivingSkillUIInstance','DetailCardUIInstance'}):raise ValueError('players')
        instance=instances['LivingSkillUIInstance'];ui=o.link(instance,'ui','LivingSkillUI')
        ui_slot=o.link(ui,'uiSlot','LivingSkillUISlot');header=o.link(ui_slot,'<Title>k__BackingField','UIText')
        title=o.text(o.ptr(header+0xe0));sid=next((sid for sid,label in SKILL_NAMES.items() if title==label),None)
        if not sid or not o.flag(o.ptr(header+0x10)+0x39):raise ValueError('skill header')
        panel=o.link(ui,'panelControl','MinimizablePanelControl')
        if (o.integer(o.field(panel,'<State>k__BackingField'))!=2
                or o.floating(o.field(panel,'<NormalizedPanelPosition>k__BackingField'))!=1.):raise ValueError('panel not shown')
        helper=o.link(ui,'itemProxyHelper','CollectionItemProxyHelper`1')
        proxies=o.link(helper,'itemProxies','List`1');count=o.integer(o.field(proxies,'_size'))
        values=o.link(proxies,'_items');o.integer(o.field(proxies,'_version'))
        if not 0<count<=256 or o.integer(values+0x18)<count:raise ValueError('models bound')
        models={};labels=set()
        for i in range(count):
            proxy=o.typed(o.ptr(values+0x20+8*i),'CollectionItemProxy`1')
            if o.flag(o.field(proxy,'<IsDestroyed>k__BackingField')):raise ValueError('destroyed proxy')
            element=o.link(proxy,'modelElement','CollectionModelElement`1')
            if o.flag(o.field(element,'isDirty')):raise ValueError('dirty model')
            data=o.link(element,'<CurrentData>k__BackingField','LivingSkillElementData')
            name=o.text(o.link(data,'Name'));skill=o.text(o.link(data,'LivingSkillName'))
            if not name or name in labels or element in models or skill!=title:raise ValueError('model identity')
            labels.add(name);models[element]=(name,data,o.flag(o.field(data,'IsUnlocked')))
        if 'DetailCardUIInstance' in instances:
            fact=_skill_detail(o,instances['DetailCardUIInstance'],models,stacking,instance,sid,width,height)
            return fact if snapshot.validate(diagnostics) else None
        collection=o.link(ui,'collectionControl','CollectionControl')
        alignment=o.link(collection,'alignmentModule','CollectionControlItemAlignmentModule')
        if o.flag(o.field(alignment,'needDataUpdate')) or o.flag(o.field(alignment,'needLayoutUpdate')):raise ValueError('dirty layout')
        area=o.link(collection,'layoutArea','UnityCollectionControlLayoutArea')
        viewport=o.link(area,'viewportTransform','RectTransform');buttons={};viewport_rect=None
        entries=o.dictionary(o.link(alignment,'collectionEntries'))
        if len(entries)!=1:raise ValueError('collection count')
        for key,entry in entries:
            o.typed(key,'CollectionControlItemElementCollection')
            o.typed(entry,'CollectionControlAlignmentModuleCollectionEntry')
            table=o.link(entry,'modelToControlTable','CollectionControlModelToControlTable')
            for model,mapping in o.dictionary(o.link(table,'table')):
                o.typed(mapping,'Entry');wrapper=o.link(mapping,'ControlWrapper','CollectionItemControlWrapper')
                control=o.link(wrapper,'control','LivingSkillElementControl')
                slot=o.link(control,'uiSlot','LivingSkillElementSlot');root=o.link(wrapper,'rootTransform','RectTransform')
                text=o.link(slot,'<Title>k__BackingField','UIText');canvas=o.typed(o.ptr(text+0x70),'Canvas')
                name,data,unlocked=models[model]
                if o.link(control,'data')!=data or o.text(o.ptr(text+0xe0))!=name or name in buttons:raise ValueError('row binding')
                rect=overlay_rect(snapshot,root,canvas,width,height,allow_outside=True)
                clip=overlay_rect(snapshot,viewport,canvas,width,height)
                if clip is None or (viewport_rect is not None and clip!=viewport_rect):raise ValueError('viewport')
                viewport_rect=clip
                if rect is None:raise ValueError('row geometry')
                x,y,w,h=rect;vx,vy,vw,vh=clip
                if min(w,h)<4 or x<vx-1 or y<vy-1 or x+w>vx+vw+1 or y+h>vy+vh+1:continue
                buttons[name]={'present':True,'usable':unlocked and o.flag(o.ptr(text+0x10)+0x39),
                               'rect':rect,'element':model,'control':control}
        buttons.update(_close_button(o,ui_slot,width,height))
        if not snapshot.validate(diagnostics):return None
        catalog=[]
        if sid=='fish':
            for name,data,unlocked in models.values():
                level=o.integer(o.field(data,'Level'))
                field=o.field(data,'FisherySheetId')
                if not o.flag(field) or not 0<=level<=1000:raise ValueError('fishery catalog')
                catalog.append({'name':name,'level':level,'unlocked':unlocked,'id':o.integer(field+4)})
            if not snapshot.validate(diagnostics):return None
        return {'profile':'skill','src':'unity_collection','skill_id':sid,'screen_size':[width,height],
                'identity':[stacking,instance,ui,collection],'buttons':buttons,'viewport':viewport_rect,
                'models':[name for name,data,unlocked in models.values()],
                **({'catalog':catalog} if sid=='fish' else {})}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def _close_button(o,slot,width,height,*,field='<CloseButton>k__BackingField'):
    from mm_assist.memory.readers.inventory_ui import _graphic_hit
    try:
        wrapper=o.link(slot,field,'UISlot`1')
        raw=o.typed(o.ptr(wrapper+0x28),'ButtonSlot')
        hit=_graphic_hit(o,raw,width,height)
        return {'關閉':hit} if hit is not None else {}
    except (OSError,ValueError,KeyError,TypeError,struct.error):return {}


def _card_close_button(o,detail,width,height):
    try:
        slot=o.link(detail,'topSlot','DetailCardUITopSlot')
        facade=o.link(detail,'ui','DetailCardUIFacade')
        top=o.link(facade,'topControl','DetailCardUITopControl')
        close=o.link(top,'closeButtonControl','CloseButtonControl')
        if (o.link(top,'uiSlot')!=slot
                or o.link(close,'uiSlot')!=o.link(slot,'<Button_X>k__BackingField','UISlot`1')):
            raise ValueError('card close binding')
        return _close_button(o,slot,width,height,field='<Button_X>k__BackingField')
    except (OSError,ValueError,KeyError,TypeError,struct.error):return {}


def _card_layout(o,detail):
    if (not o.flag(o.field(detail,'isActivated')) or not o.flag(o.field(detail,'isInitialized'))
            or o.flag(o.field(detail,'isClosing')) or o.flag(o.field(detail,'isMotioning'))
            or o.link(detail,'reservedCardUIInfo')):raise ValueError('detail not ready')
    info=o.link(detail,'cardInfo')
    context=o.link(detail,'cardContext','DetailCardUIUpdateContext')
    context_info=o.link(context,'<CardInfo>k__BackingField')
    if o.name(info)=='FisheryCardUIInfo':
        top=o.link(detail,'topContext','DetailCardUITopUpdateContext')
        checker=o.link(context,'UpdateChecker','DetailCardUIComponentUpdateChecker')
        if (context_info not in (0,info) or o.link(top,'<CardInfo>k__BackingField')!=info
                or o.flag(o.field(checker,'isDirty'))):
            raise ValueError('fishery detail info binding')
    elif context_info!=info:raise ValueError('detail info binding')
    facade=o.link(detail,'ui','DetailCardUIFacade');control=o.link(facade,'cardControl','DetailCardUIControl')
    slot=o.link(detail,'cardSlot','DetailCardUIModalSlot')
    if o.link(control,'uiSlot')!=slot:raise ValueError('detail slot binding')
    layouts=o.link(control,'layoutControls');index=o.integer(o.field(control,'foreIndex'))
    if not 0<=index<o.integer(layouts+0x18)<=2:raise ValueError('detail layout bound')
    layout=o.typed(o.ptr(layouts+0x20+8*index),'DetailCardUILayoutControl')
    layout_slot=o.link(layout,'uiSlot','DetailCardUILayoutSlot')
    if layout_slot not in (o.link(slot,'<LayoutSlot>k__BackingField'),o.link(slot,'<LayoutBSlot>k__BackingField')):
        raise ValueError('detail layout binding')
    explain=o.link(layout,'explainAreaControl','ExplainAreaControl')
    left=o.link(explain,'leftGroupControl','LeftGroupControl')
    left_slot=o.link(left,'uiSlot','DetailCardUILeftGroupSlot')
    name_slot=o.link(left_slot,'<Button_Name>k__BackingField','UISlot`1')
    button=o.typed(o.ptr(name_slot+0x28),'ButtonSlot');elements=o.link(button,'Elements')
    count=o.integer(elements+0x18)
    if not 0<count<=16:raise ValueError('detail name bound')
    titles=[]
    for i in range(count):
        element=o.typed(o.ptr(elements+0x20+8*i),'ButtonElement')
        if o.text(o.link(element,'Name'))!='UIText':continue
        text=o.link(element,'Target','UIText')
        if o.flag(o.ptr(text+0x10)+0x39):titles.append((text,o.text(o.ptr(text+0xe0))))
    if len(titles)!=1:raise ValueError('detail title binding')
    return info,control,layout,*titles[0]


def _skill_detail(o,detail,models,stacking,living,sid,width,height):
    info,control,layout,text,title=_card_layout(o,detail)
    fish=sid=='fish'
    o.typed(info,'FisheryCardUIInfo' if fish else 'GatherableSheetIdCardUIInfo')
    selected=o.raw(o.field(info,'SheetId' if fish else 'GatherableSheetId'),4);matches=[]
    for name,data,unlocked in models.values():
        if fish and not unlocked:continue
        address=o.field(data,'FisherySheetId' if fish else 'GatherableSheetId')
        if o.flag(address) and o.raw(address+4,4)==selected:matches.append((name,data))
    if len(matches)!=1:raise ValueError('detail model identity')
    expected,data=matches[0]
    if title!=expected:raise ValueError('detail title binding')
    buttons=_nearby_button(o,layout,width,height,caption=SKILL_DETAIL_ACTIONS.get(sid,'尋找附近位置'))
    buttons.update(_card_close_button(o,detail,width,height))
    return {'profile':'skill_detail','src':'unity_collection','skill_id':sid,'item_name':expected,
            'screen_size':[width,height],'buttons':buttons,
            'identity':[stacking,living,detail,control,info,text,data]}


def _nearby_button(o,layout,width,height,*,caption='尋找附近位置'):
    try:
        description=o.link(layout,'descriptionAreaControl','DescriptionAreaControl')
        bottom=o.link(description,'bottomAreaControl','BottomAreaControl')
        slot=o.link(bottom,'uiSlot','DetailCardUIBottomAreaSlot')
        button=o.link(bottom,'howToGetButtonControl','ButtonControl')
        ui_slot=o.link(slot,'<Button_HowToGet>k__BackingField','UISlot`1')
        if o.link(button,'uiSlot')!=ui_slot:raise ValueError('nearby slot binding')
        return _button(o,button,width,height,caption=caption)
    except (OSError,ValueError,KeyError,TypeError,struct.error):return {}


def _button(o,button,width,height,*,caption,text=None):
    try:
        ui_slot=o.link(button,'uiSlot','UISlot`1')
        raw=o.typed(o.ptr(ui_slot+0x28),'ButtonSlot');elements=o.link(raw,'Elements')
        if text is None:
            if o.integer(elements+0x18)!=1:raise ValueError('nearby caption count')
            entry=o.typed(o.ptr(elements+0x20),'ButtonElement')
            if o.text(o.link(entry,'Name'))!='':raise ValueError('nearby caption key')
            text=o.link(entry,'Target','UIText')
        else:o.typed(text,'UIText')
        label=o.text(o.ptr(text+0xe0))
        if label!=caption:raise ValueError('nearby caption')
        caption_active=o.flag(o.ptr(text+0x10)+0x39)
        graphic=o.link(raw,'RaycastTarget','NonDrawingGraphic')
        if o.ptr(o.link(button,'<RaycastTarget>k__BackingField')+0x28)!=graphic:raise ValueError('nearby ray binding')
        off=geometry_offsets(o.snapshot)
        if (not caption_active or not o.flag(o.ptr(graphic+0x10)+off['NativeBehaviour.active'])
                or not o.flag(graphic+off['Graphic.m_RaycastTarget'])):
            return {label:{'present':False,'usable':False,'rect':None,'control':button,'graphic':graphic}}
        rect=o.typed(o.ptr(graphic+off['Graphic.m_RectTransform']) or o.ptr(graphic+off['UIBehaviour.rectTransformCached']),'RectTransform')
        canvas=o.typed(o.ptr(graphic+off['Graphic.m_Canvas']),'Canvas')
        box=overlay_rect(o.snapshot,rect,canvas,width,height,offsets=off)
        if box is None:return {}
        execute=o.field(button,'canExecuteNullable')
        usable=o.flag(o.field(button,'enabled')) and o.flag(o.field(button,'interactable'))
        if o.flag(execute):usable=usable and o.flag(execute+1)
        return {label:{'present':True,'usable':usable,'rect':box,'control':button,'graphic':graphic}}
    except (OSError,ValueError,KeyError,TypeError,struct.error):return {}
