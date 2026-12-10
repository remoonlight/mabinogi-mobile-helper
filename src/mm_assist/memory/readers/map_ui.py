import struct
import time

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.inventory_ui import _graphic_hit
from mm_assist.memory.readers.living_skill_ui import _Objects


def _map_owner(o, api, stacking, map_identity, width, height, offsets):
    if (any(type(v) is not int or not 100 <= v <= 16384 for v in (width,height))
            or len(map_identity)!=3 or any(type(v) is not int or v<0x10000 for v in map_identity)):
        raise ValueError('map size/identity')
    if o.ptr(o.ptr(api+offsets['Il2CppClass.static_fields'])+offsets['UIAPI.static.Stacking'])!=stacking:
        raise ValueError('map stacking binding')
    o.typed(stacking,'UIStackingService')
    instance,scope,resource=map_identity
    o.typed(instance,'MapUIInstance')
    if (o.link(instance,'mapShowHideResourceScope','MapResourceScope')!=scope
            or o.ptr(scope+offsets['MapResourceScope.ResourceScope'])!=resource
            or not o.flag(o.field(instance,'isComponentCreated'))
            or not o.flag(o.field(instance,'isRegisteredAsStackingListener'))):
        raise ValueError('map instance binding')
    o.typed(resource,'UIResourceScope')
    if o.flag(resource+offsets['UIResourceScope.isDestroyed']):raise ValueError('map scope destroyed')
    return instance


def read_map_marker(handle,ga,uiapi_rva,width,height,*,stacking,map_identity,npc=None,place=None,offsets,
                    budget_s=.18,diagnostics=None,pan=False):
    from mm_assist.memory.readers.button_hits import load_config,overlay_rect
    from mm_assist.memory.readers.living_skill_ui import _ui_instances
    from mm_assist.memory.readers.repair_intro import _inherited_field
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        if (npc is None)==(place is None):raise ValueError('map marker target')
        target=npc if place is None else place
        api=resolve_klass(handle,ga,uiapi_rva)
        instance=_map_owner(o,api,stacking,map_identity,width,height,offsets)
        current,players=_ui_instances(o,api,allow_empty=True)
        if current!=stacking or players:raise ValueError('map marker covered')
        image=o.link(instance,'mapImageUI','MapImageUI')
        if o.flag(o.field(image,'<IsLoadingMap>k__BackingField')):raise ValueError('map loading')
        ui=o.link(instance,'mapMarkerUI','MapMarkerUI')
        pool=o.link(ui,'MapMarkerPool','TotalMapMarkerPool')
        table=o.link(pool,'activeControls','MMDictionary`2')
        count=o.integer(_inherited_field(o,table,'count'))
        keys=o.ptr(_inherited_field(o,table,'keys'));values=o.ptr(_inherited_field(o,table,'values'))
        o.integer(_inherited_field(o,table,'version'))
        if not 0<count<=2048 or min(o.integer(keys+0x18),o.integer(values+0x18))<count:
            raise ValueError('map marker count')
        key_class=o.ptr(keys);value_class=o.ptr(values)
        if (o.integer(key_class+0x100)!=8 or o.integer(value_class+0x100)!=16
                or o.fields(o.ptr(key_class+0x40)).get('Object')!=16
                or o.fields(o.ptr(value_class+0x40)).get('Item2')!=24):
            raise ValueError('map marker arrays')
        rows=[];targets=[];seen_data=set();seen_control=set()
        for i in range(count):
            data=o.typed(o.ptr(keys+0x20+i*8),'MapMarkerControlData')
            control=o.typed(o.ptr(values+0x28+i*16),'MapMarkerControl')
            if data in seen_data or control in seen_control:raise ValueError('map marker duplicates')
            seen_data.add(data);seen_control.add(control)
            active=o.flag(o.field(control,'active'));show=o.flag(o.field(control,'show'))
            if not active or not show:continue
            rows.append(control)
            detail=o.link(data,'LocationDetailControlData')
            if not detail or o.integer(o.field(detail,'MapLocationType'))!=(7 if place is None else 3):continue
            o.typed(detail,'LocationDetailControlData')
            base=o.link(detail,'<BaseData>k__BackingField','LocationDetailBaseData')
            title=o.text(o.link(base,'Title'))
            if title!=target:continue
            model=sheet=0
            if place is None:
                model=o.link(detail,'<NpcData>k__BackingField','LocationDetailNpcData')
                sheet=o.integer(o.field(model,'NPCSheetId'))
                if sheet<=0:raise ValueError('map marker NPC ID')
            targets.append((data,control,detail,base,model,sheet))
        if len(targets)!=1:raise ValueError('map marker target count')
        data,control,detail,base,model,sheet=targets[0]
        slot=o.link(control,'uiSlot','SmallMapMarkerSlot')
        kind=o.link(control,'Kind','SmallMapMarkerControl')
        if o.link(kind,'uiSlot')!=slot:raise ValueError('map marker slot binding')
        text=o.link(slot,'<NameText>k__BackingField','UIText')
        native=load_config()['offsets']
        canvas=o.typed(o.ptr(text+native['Graphic.m_Canvas']),'Canvas')
        viewport=o.link(image,'viewPort','RectTransform')
        view=overlay_rect(snapshot,viewport,canvas,width,height,allow_outside=True)
        touch=o.link(instance,'mapTouchUI','MapTouchUI')
        touch_control=o.link(touch,'detailMapTouchControl','DetailMapTouchControl')
        handler=o.link(touch_control,'handler','DetailMapTouchControlEventHandler')
        if o.link(handler,'mapImageUI')!=image:raise ValueError('map touch image binding')
        touch_slot=o.link(touch,'uiSlot','MapTouchUISlot')
        wrapper=o.link(touch_slot,'<TouchPad>k__BackingField','UISlot`1')
        graphic=o.typed(o.ptr(wrapper+0x28),'NonDrawingGraphic')
        transform=o.typed(o.ptr(graphic+native['Graphic.m_RectTransform']),'RectTransform')
        pad=overlay_rect(snapshot,transform,canvas,width,height,allow_outside=True)
        enabled=(o.flag(o.ptr(graphic+0x10)+native['NativeBehaviour.active'])
                 and o.flag(graphic+native['Graphic.m_RaycastTarget']))
        if view is None or pad is None:raise ValueError('map viewport geometry')
        rects={}
        for other in rows:
            raw=o.link(other,'uiSlot');areas=o.link(raw,'<ClickableAreas>k__BackingField')
            label=o.link(raw,'<NameText>k__BackingField','UIText')
            if o.ptr(label+native['Graphic.m_Canvas'])!=canvas:raise ValueError('map marker canvas binding')
            size=o.integer(areas+0x18)
            if not 0<size<=16:raise ValueError('map marker areas')
            rects[other]=[overlay_rect(snapshot,o.typed(o.ptr(areas+0x20+8*j),'RectTransform'),
                canvas,width,height,allow_outside=True,min_size=0) for j in range(size)]
            if any(rect is None for rect in rects[other]):raise ValueError('map marker geometry')
        candidates=[]
        for rect in rects[control]:
            left=max(0,rect[0],view[0],pad[0]);top=max(0,rect[1],view[1],pad[1])
            right=min(width,*(r[0]+r[2] for r in (rect,view,pad)))
            bottom=min(height,*(r[1]+r[3] for r in (rect,view,pad)))
            x,y=round((left+right)/2),round((top+bottom)/2)
            covered=any(r[0]<=x<=r[0]+r[2] and r[1]<=y<=r[1]+r[3]
                for owner,areas in rects.items() if owner!=control for r in areas)
            if min(right-left,bottom-top)>=4 and left<x<right and top<y<bottom and not covered:
                candidates.append([left,top,right-left,bottom-top])
        hit={'present':True,'usable':enabled and bool(candidates),'rect':candidates[0] if candidates else None,
             'control':control,'graphic':graphic,'canvas':canvas}
        fact={'profile':'map_marker','src':'unity_prefab','screen_size':[width,height],
            **({'npc_name':npc,'npc_sheet_id':sheet} if place is None else {'place_name':place,'location_type':3}),
            'map_identity':list(map_identity),'buttons':{target:hit},
            'identity':[stacking,*map_identity,ui,pool,table,image,touch,touch_control,handler,data,control,slot],
            'viewport':view,'rectangles':rects[control]}
        if pan:
            fact['pan']=_map_pan_context(o,instance,handler,ui,image,canvas,view,pad,enabled,
                [r for areas in rects.values() for r in areas],width,height)
        return fact if snapshot.validate(diagnostics) else None
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def _map_pan_context(o,instance,handler,ui,image,canvas,view,pad,enabled,blockers,width,height):
    from mm_assist.memory.readers.button_hits import load_config,overlay_rect
    native=load_config()['offsets']
    component=o.link(handler,'mapMarkerUIComponent','MapMarkerUIComponent')
    data=o.link(component,'data','MapMarkerUIData')
    image_component=o.link(handler,'mapImageUIComponent','MapImageUIComponent')
    if (o.link(component,'ui')!=ui or o.link(image_component,'ui')!=image
            or o.flag(o.field(component,'IsMapChanging')) or o.flag(o.field(data,'HideByTransition'))):
        raise ValueError('map pan transition/binding')
    following=o.flag(o.field(image_component,'trackAnimationRunning'))
    panel=o.link(instance,'mapQuestPanelUI','MapQuestPanelUI')
    control=o.link(panel,'minimizablePanelControl','MinimizablePanelControl')
    slot=o.link(control,'uiSlot','MinimizablePanelUISlot')
    def canvas_root(value):
        current=o.ptr(o.typed(value,'Canvas')+native['UnityObject.m_CachedPtr']);seen=set()
        while current:
            if current in seen or len(seen)>=64:raise ValueError('map pan canvas cycle')
            seen.add(current);parent=o.ptr(current+native['Canvas.parent'])
            if not parent:return current
            current=parent
        raise ValueError('map pan canvas missing')
    root=canvas_root(canvas)
    def graphic_area(graphic):
        if not o.flag(o.ptr(graphic+0x10)+native['NativeBehaviour.active']):return
        own_canvas=o.ptr(graphic+native['Graphic.m_Canvas'])
        if canvas_root(own_canvas)!=root:raise ValueError('map pan canvas')
        transform=o.typed(o.ptr(graphic+native['Graphic.m_RectTransform']) or
            o.ptr(graphic+native['UIBehaviour.rectTransformCached']),'RectTransform')
        rect=overlay_rect(o.snapshot,transform,own_canvas,width,height,allow_outside=True)
        if rect is None:raise ValueError('map pan exclusion geometry')
        blockers.append(rect)
    for key in ('BackgroundArea','TouchHandleArea','PanelHandleArea','ScrollHandleArea'):
        wrapper=o.link(slot,'<'+key+'>k__BackingField','UISlot`1')
        graphic_area(o.ptr(wrapper+0x28))
    buttons=o.link(o.link(instance,'mapButtonUI','MapButtonUI'),'UISlot','MapButtonUISlot')
    for key in ('MyLocationButton','MyHomeButton','CloseButton'):
        wrapper=o.link(buttons,'<'+key+'>k__BackingField','UISlot`1')
        raw=o.typed(o.ptr(wrapper+0x28),'ButtonSlot')
        graphic_area(o.link(raw,'RaycastTarget'))
    player_data=o.link(data,'PlayerMapMarker','PlayerMapMarkerControlData')
    player=o.link(ui,'playerMapMarkerControl','PlayerMapMarkerControl')
    player_slot=o.link(player,'uiSlot','PlayerMapMarkerSlot')
    if o.flag(o.field(player_data,'IsVisible')):
        transform=o.link(player_slot,'<PlayerMarkerTransform>k__BackingField','RectTransform')
        rect=overlay_rect(o.snapshot,transform,canvas,width,height,allow_outside=True)
        if rect is None:raise ValueError('map player geometry')
        blockers.append(rect)
    left=max(0,view[0],pad[0]);top=max(0,view[1],pad[1])
    right=min(width,view[0]+view[2],pad[0]+pad[2]);bottom=min(height,view[1]+view[3],pad[1]+pad[3])
    return {'enabled':enabled,'following_player':following,'area':[left,top,right-left,bottom-top],'blockers':blockers,
        'identity':[component,data,image_component,panel,control,slot,player,player_slot]}


def read_map_npc(handle, ga, uiapi_rva, width, height, *, stacking, map_identity,
                 offsets, budget_s=.18, diagnostics=None):
    from mm_assist.memory.readers.facility_ui import read_owned_mmml_render
    from mm_assist.memory.readers.living_skill_ui import _ui_instances
    from mm_assist.memory.readers.mmml_windows import read_mmml_windows
    from mm_assist.memory.readers.repair_intro import _inherited_field
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter()+budget_s)
    o = _Objects(snapshot)
    try:
        if (any(type(v) is not int or not 100 <= v <= 16384 for v in (width,height))
                or len(map_identity)!=3 or any(type(v) is not int or v<0x10000 for v in map_identity)):
            raise ValueError('map NPC size/identity')
        current, instances = _ui_instances(o, resolve_klass(handle, ga, uiapi_rva))
        if current != stacking or set(instances) != {'MapLocationPanelUIInstance'}:
            raise ValueError('map NPC covered')
        instance = instances['MapLocationPanelUIInstance']
        state = o.typed(o.ptr(_inherited_field(o,instance,'<UIState>k__BackingField')), 'MapLocationPanelUIState')
        player = o.typed(o.ptr(_inherited_field(o,instance,'player')), 'UIStackingPlayer')
        players = o.ptr(stacking+0x18)
        if (o.ptr(player+0x28)!=instance or player not in [o.ptr(o.ptr(players+0x10)+0x20+i*8)
                for i in range(o.integer(players+0x1c))]
                or o.text(o.ptr(_inherited_field(o,instance,'strTemplateName')))!='MapLocationPanelUI'):
            raise ValueError('map NPC instance binding')
        controller = o.link(instance,'controller','MapLocationUIController')
        data = o.link(controller,'detailControlData','LocationDetailControlData')
        if o.link(state,'LocationDetailControlData')!=data or o.integer(o.field(data,'MapLocationType'))!=7:
            raise ValueError('map NPC data binding')
        npc = o.link(data,'<NpcData>k__BackingField','LocationDetailNpcData')
        sheet = o.integer(o.field(npc,'NPCSheetId'))
        base = o.link(data,'<BaseData>k__BackingField','LocationDetailBaseData')
        title = o.text(o.link(base,'Title'))
        if sheet<=0 or not title or title!=title.strip():raise ValueError('map NPC title')
        move = o.link(base,'<MoveButtonEvent>k__BackingField')
        auto_move = o.flag(o.field(base,'<IsAutoMoveEnabled>k__BackingField'))
        ui = o.typed(o.ptr(_inherited_field(o,instance,'<uiHandle>k__BackingField')),'MMMLUIHandle')
        vm = o.link(controller,'viewModel','MMMLUIViewModel`2')
        view = read_owned_mmml_render(snapshot,ga,ui,vm,root_controls_only=True,diagnostics=diagnostics,_validate=False,
            controls={'roots':['MMMLTemplateElement'],'events':{'前往此處':('mainButtonEvent',)},
                      'texts':[title],'bounds':{'前往此處':(.5,.15)}})
        if not view or abs((width/height)/(view['screen_size'][0]/view['screen_size'][1])-1)>.01:return None
        texts = [row for row in view['render']['elements'] if row.get('text')==title and row.get('raw_text')==title]
        fields = o.fields(o.ptr(controller));static = o.ptr(o.ptr(controller)+0xb8)
        event = list(struct.unpack('<iI',snapshot.read(static+fields['mainButtonEvent'],8)))
        if (not texts or event!=[0,o.integer(static+fields['name_click_main'])]
                or event!=view['render']['root_control_events']['前往此處']):
            raise ValueError('map NPC main binding')
        windows = read_mmml_windows(handle,ga,uiapi_rva,_snapshot=snapshot,_validate=False)
        if not windows:raise ValueError('map NPC visibility')
        window, = [row for row in windows['windows'] if row['window']==view['window'] and row['root_tag']=='MapLocationPanelUI']
        hit = view['buttons'].get('前往此處')
        if not hit:raise ValueError('map NPC geometry')
        hit['usable'] &= window['visible'] and auto_move and bool(move)
        if not snapshot.validate(diagnostics):return None
        return {'profile':'map_npc','src':'mmml','present':window['visible'],'npc_name':title,'npc_sheet_id':sheet,
            'screen_size':view['screen_size'],'buttons':{'前往此處':hit},'map_identity':list(map_identity),
            'identity':[stacking,*map_identity,instance,state,controller,ui,vm,player,data,npc,base],
            'window':view['window'],'view_root':view['view_root'],'auto_move_enabled':auto_move}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def read_map_controls(handle, ga, uiapi_rva, width, height, *, stacking, map_identity,
                      offsets, budget_s=.18, diagnostics=None):
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter()+budget_s)
    o = _Objects(snapshot)
    try:
        api = resolve_klass(handle, ga, uiapi_rva)
        instance = _map_owner(o,api,stacking,map_identity,width,height,offsets)
        ui = o.link(instance, 'mapButtonUI', 'MapButtonUI')
        slot = o.link(ui, 'UISlot', 'MapButtonUISlot')
        wrapper = o.link(slot, '<CloseButton>k__BackingField', 'UISlot`1')
        raw = o.typed(o.ptr(wrapper+0x28), 'ButtonSlot')
        control = o.link(ui, 'closeButton', 'ButtonControl')
        if o.link(control, 'uiSlot', 'UISlot`1') != wrapper:
            raise ValueError('map close slot binding')
        hit = _graphic_hit(o, raw, width, height, control=control) if o.flag(o.field(ui, 'isVisible')) else None
        if not snapshot.validate(diagnostics):
            return None
        return {'profile': 'map_controls', 'src': 'unity_prefab', 'screen_size': [width, height],
                'map_identity': list(map_identity),
                'identity': [stacking, *map_identity, ui, slot, wrapper, raw, control],
                'buttons': {'關閉': hit or {'present': False, 'usable': False, 'rect': None}}}
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        if diagnostics is not None:
            diagnostics['error'] = str(exc)
        return None
