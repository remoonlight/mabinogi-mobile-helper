import math
import struct

from mm_assist.memory.readers.facility_ui import _element_tree, _stable_ancestors


def _outside_rect(screen,content):
    if not content:return None
    left,top,right,bottom=min(r[0] for r in content),min(r[1] for r in content),max(r[2] for r in content),max(r[3] for r in content)
    gaps=[(0,0,screen[0],top),(0,bottom,screen[0],screen[1]-bottom),(0,top,left,bottom-top),(right,top,screen[0]-right,bottom-top)]
    gaps=[r for r in gaps if min(r[2:])>=12]
    if not gaps:return None
    x,y,w,h=max(gaps,key=lambda r:r[2]*r[3])
    return [x+4,y+4,w-8,h-8],[left,top,right,bottom]


def read_obtain_close(o,render,instance):
    from mm_assist.memory.readers.button_hits import load_config,overlay_rect
    from mm_assist.memory.readers.repair_intro import _action_target,_inherited_field,_click_spots
    off=load_config()['offsets']
    screen=struct.unpack('<ff',bytes.fromhex(render['screen_size']))
    if any(not math.isfinite(v) or not 100<=v<=16384 for v in screen):raise ValueError('obtain screen')
    by,_=_element_tree(render);content=[]
    full=lambda r:max(abs(r[0]),abs(r[2]),abs(r[1]-screen[0]),abs(r[3]-screen[1]))<=1
    for row in by.values():
        if _stable_ancestors(row,by,render['window']) is None:raise ValueError('obtain layout')
        x,w,y,h=row['layout']
        if not all(math.isfinite(v) for v in (x,w,y,h)):raise ValueError('obtain rectangle')
        if full(row['layout']):
            if row['class']=='MMMLNonDrawingGraphicElement':
                slot=o.link(row['ptr'],'slot');graphic=o.typed(o.ptr(_inherited_field(o,slot,'<Raw>k__BackingField')),'NonDrawingGraphic')
                if o.flag(graphic+off['Graphic.m_RaycastTarget']):raise ValueError('obtain full screen blocker')
            elif row['class']!='MMMLTemplateElement':raise ValueError('obtain full screen content')
        else:
            area=max(0,x),max(0,y),min(screen[0],x+w),min(screen[1],y+h)
            if min(area[2]-area[0],area[3]-area[1])>=4:content.append(area)
    sheet,=[row for row in by.values() if row['class']=='MMMLBottomSheetElement']
    slot=o.link(sheet['ptr'],'uiSlot','BottomSheetUISlot');control=o.link(sheet['ptr'],'control','BottomSheetControl')
    panel=o.link(control,'draggablePanelControl','DraggablePanelControl')
    if (not o.flag(o.field(sheet['ptr'],'closable')) or o.link(control,'uiSlot')!=slot
            or o.integer(o.field(control,'<State>k__BackingField'))!=2
            or o.floating(o.field(control,'<NormalizedPanelPosition>k__BackingField'))!=1
            or not o.flag(o.field(panel,'<Closeable>k__BackingField'))
            or o.integer(o.field(panel,'<State>k__BackingField'))!=1):raise ValueError('obtain panel moving')
    player=o.typed(o.ptr(_inherited_field(o,instance,'player')),'UIStackingPlayer')
    if (o.link(player,'instance')!=instance or o.flag(o.field(player,'holdsEnteringGate'))
            or o.integer(_inherited_field(o,instance,'<BackgroundType>k__BackingField'))!=4):raise ValueError('obtain player')
    dimmer=o.link(player,'blackDimmer','BlackDimmerUI');target=o.link(dimmer,'<UIObject>k__BackingField','UIGameObject')
    system=o.ptr(_inherited_field(o,slot,'<UISystem>k__BackingField'))
    if o.link(target,'<UISystem>k__BackingField')!=system:raise ValueError('obtain mask system')
    graphic=o.link(dimmer,'image','Image')
    if (not o.flag(graphic+off['Graphic.m_RaycastTarget'])
            or not o.flag(o.ptr(graphic+off['UnityObject.m_CachedPtr'])+off['NativeBehaviour.active'])):raise ValueError('obtain mask inactive')
    rect=o.typed(o.ptr(graphic+off['Graphic.m_RectTransform']),'RectTransform');canvas=o.typed(o.ptr(graphic+off['Graphic.m_Canvas']),'Canvas')
    box=overlay_rect(o.snapshot,rect,canvas,*screen,allow_outside=True)
    if box is None:raise ValueError('obtain mask rectangle')
    width,height=box[2:];box=overlay_rect(o.snapshot,rect,canvas,width,height,allow_outside=True)
    if box is None or max(abs(box[0]),abs(box[1]))>1 or abs(width/screen[0]-height/screen[1])>.001:raise ValueError('obtain mask bounds')
    panel_box=overlay_rect(o.snapshot,o.link(panel,'target','RectTransform'),canvas,width,height,allow_outside=True)
    x,w,y,h=sheet['layout'];expected=[x,y,w,h]
    if panel_box is None or any(abs(v/s-expected[i])>1 for i,(v,s) in enumerate(zip(panel_box,[width/screen[0],height/screen[1]]*2))):raise ValueError('obtain panel rectangle')
    matches=[]
    for dispatcher,game,spot in _click_spots(o,system):
        if o.link(spot,'target')!=target:continue
        wrapper=_action_target(o,o.link(o.link(spot,'handler','DelegateClickEventHandler'),'action','Action'))
        o.typed(wrapper,'<>c__DisplayClass3_0')
        binding=_action_target(o,o.link(wrapper,'action','Action'));o.typed(binding,'<>c__DisplayClass8_0')
        action=o.link(binding,'action','Action')
        if (o.link(wrapper,'<>4__this')!=dispatcher or _action_target(o,action)!=instance
                or o.link(target,'gameObject')!=game):raise ValueError('obtain close binding')
        native=o.ptr(game+off['UnityObject.m_CachedPtr'])
        if not o.flag(native+off['GameObject.activeInHierarchy']):raise ValueError('obtain mask hidden')
        matches.append((spot,game,action))
    (spot,game,action),=matches
    selected=_outside_rect(screen,content)
    if selected is None:raise ValueError('obtain outside rectangle')
    outside,bounds=selected
    return {'present':True,'usable':True,'rect':outside,'element':sheet['ptr'],'control':target,'content_bounds':bounds},[player,dimmer,target,graphic,rect,canvas,spot,game,action]


def select_outside_close(render):
    try:
        screen=struct.unpack('<ff',bytes.fromhex(render['screen_size']))
        if any(not math.isfinite(v) or not 100<=v<=16384 for v in screen):return None
        allowed={'MMMLFlowElement','MMMLButtonElement','MMMLRoundRectElement','MMMLTemplateElement','MMMLUITextElement',
            'MMMLImageElement','MMMLNonDrawingGraphicElement','MMMLRectElement','MMMLScalerElement',
            'MMMLCanvasGroupElement','MMMLSpaceElement','MMMLCustomNonDrawingGraphicElement'}
        classes=set(render.get('element_classes',()))
        if not classes or not classes<=allowed or _element_tree(render) is None:return None
        rows=render['elements'];event=render['root_control_events']['關閉'];content=[];masks=[]
        full=lambda r:max(abs(r[0]),abs(r[2]),abs(r[1]-screen[0]),abs(r[3]-screen[1]))<=1
        if sorted(e['class'] for e in rows if not e['parent'])!=sorted(render['fullscreen_roots']):return None
        for row in rows:
            x,w,y,h=row['layout']
            if row['disposed'] or row['layout_dirty'] or any(not math.isfinite(v) for v in (x,w,y,h)):return None
            if not row['parent'] and not full(row['layout']):return None
            if row.get('click_event')==event:
                if row['class']!='MMMLButtonElement' or not full(row['layout']):return None
                masks.append(row)
            elif min(w,h)>=4 and (not full(row['layout']) or row['class'] in {'MMMLFlowElement','MMMLButtonElement'}):
                area=max(0,x),max(0,y),min(screen[0],x+w),min(screen[1],y+h)
                if min(area[2]-area[0],area[3]-area[1])>=4:content.append(area)
        if len(masks)!=2 or not content:return None
        selected=_outside_rect(screen,content)
        if selected is None:return None
        rect,bounds=selected
        usable=all(e['control_class']=='ButtonControl' and all(e[k]==1 for k in ('enabled','control_enabled','interactable'))
            and e['can_execute'] in ('0000','0101') for e in masks)
        hit={'present':True,'usable':usable,'rect':rect,'element':masks[0]['ptr'],'control':masks[0]['control'],
            'mask_controls':[[e['ptr'],e['control']] for e in masks],'content_bounds':bounds}
        return {'screen_size':list(screen),'window':render['window'],'view_root':list(render['view_root']),'buttons':{'關閉':hit}}
    except (KeyError,TypeError,ValueError,OverflowError,struct.error):return None


def model_button_permissions(rows, schema):
    permissions=[];events=set()
    for row in rows:
        attrs={a['name']:a for a in row}
        if not {'isEnabled','onClickItemEvent'} & attrs.keys():continue
        if sorted((a['name'],a['type']) for a in row)!=sorted(map(tuple,schema)):return None
        enabled,event=attrs['isEnabled'],attrs['onClickItemEvent']
        if (enabled['aux_high'] or enabled['aux_low'] or type(enabled['i32']) is not int
                or enabled['i32'] not in (1,2) or type(event['i32']) is not int or event['i32']<0):return None
        key=(event['i32'],((event['aux_high']<<16)|event['aux_low'])-1)
        if key in events or key[1]<1:return None
        events.add(key)
        permissions.append({'event':list(key),'enabled':enabled['i32']==1})
    return permissions or None


def select_buttons(render, *, root_controls_only=False):
    try:
        if (render['window_class'] != 'UnityMMMLWindow' or render['closing']
                or render['resource_class'] != 'UIResourceScope' or render['resource_destroyed']):
            return None
        screen = struct.unpack('<ff', bytes.fromhex(render['screen_size']))
        if any(not math.isfinite(v) or not 100 <= v <= 16384 for v in screen):
            return None
        tree = _element_tree(render)
        if tree is None:
            return None
        by, root = tree
        if any(not e['parent'] and (e['disposed'] or e['layout_dirty']) for e in by.values()):
            return None
        if any((e.get('virtual') and not root_controls_only) or any(not math.isfinite(v) for v in e['layout'])
               or any(not math.isfinite(v) for v in e.get('scroll_offset',(0,0))) for e in by.values()):
            return None
        def rect(element):
            x,w,y,h=element['layout']
            chain=_stable_ancestors(element,by,render['window'])
            for parent in chain[1:]:
                if parent['class']=='MMMLScrollElement':
                    dx,dy=parent.get('scroll_offset',(0,0));x+=dx;y+=dy
            return x,w,y,h
        roots=[e['class'] for e in by.values() if not e['parent']
               and max(abs(e['layout'][0]),abs(e['layout'][2]),
                       abs(e['layout'][1]-screen[0]),abs(e['layout'][3]-screen[1]))<=1]
        if (sorted(roots)!=sorted(render['fullscreen_roots']) if 'fullscreen_roots' in render
                else len(roots)!=1):return None
        attrs={a.get('name'):a for a in render.get('root_attributes',[])}
        root_events={label:[a['i32'],((a['aux_high']<<16)|a['aux_low'])-1]
                for key,label in [('closeButtonEvent','關閉'),('backButtonClick','返回')]
                if (a:=attrs.get(key,{})).get('type')==8}
        root_events.update(render.get('root_control_events',{}))
        events=dict(root_events)
        events.update(render.get('material_events',{}))
        candidates = {};positions={}
        for text in by.values():
            label = text.get('text')
            anonymous=next((label for label,event in events.items()
                            if text.get('click_event')==event),None)
            if not anonymous and (not label or label != text.get('raw_text')):continue
            if anonymous:label=anonymous
            root_control=label in root_events and text.get('click_event')==root_events[label]
            if root_controls_only and not root_control:continue
            chain = _stable_ancestors(text, by, render['window'])
            if chain is None or (root_controls_only and any(e.get('virtual') for e in chain)):
                continue
            button = next((e for e in chain if e['class'] == 'MMMLButtonElement'), None)
            if button is None or button['control_class'] != 'ButtonControl':
                continue
            x, w, y, h = rect(button)
            if any(not math.isfinite(v) for v in (x,y,w,h)) or min(w,h) < 4:
                continue
            if anonymous:
                bounds=render.get('root_control_bounds',{}).get(label,(.15,.15))
                if (len(bounds)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=1 for v in bounds)
                        or w>screen[0]*bounds[0] or h>screen[1]*bounds[1]):continue
            positions.setdefault(label,{})[button['ptr']]=[x,y,w,h]
            if min(x,y) < 0 or x+w > screen[0]+1 or y+h > screen[1]+1:
                continue
            clip=[0,0,*screen]
            for e in chain:
                if e['class'] == 'MMMLScrollElement':
                    sx,sw,sy,sh=rect(e)
                    clip=[max(clip[0],sx),max(clip[1],sy),min(clip[2],sx+sw),min(clip[3],sy+sh)]
            x,y,right,bottom=max(x,clip[0]),max(y,clip[1]),min(x+w,clip[2]),min(y+h,clip[3])
            tx,tw,ty,th=rect(text)
            if (right-x < 4 or bottom-y < 4 or tx < clip[0]-1 or ty < clip[1]-1
                    or tx+tw > clip[2]+1 or ty+th > clip[3]+1
                    or not x-1<=tx+tw/2<=right+1 or not y-1<=ty+th/2<=bottom+1):
                continue
            w,h=right-x,bottom-y
            hit = {'present': True, 'usable': all(button[k] == 1 for k in
                   ('enabled','control_enabled','interactable')) and button['can_execute'] in ('0000','0101'),
                   'rect': [x,y,w,h], 'element': button['ptr'], 'control': button['control']}
            if root_control and label=='返回':
                enabled=attrs.get('canGoBack',{})
                hit['usable'] &= (enabled.get('type')==1 and type(enabled.get('i32')) is int
                    and enabled['i32']==1 and not enabled.get('aux_high') and not enabled.get('aux_low'))
            if 'button_permissions' in render and not root_control:
                matches=[p for p in render['button_permissions'] if p['event']==button.get('click_event')]
                hit['usable'] &= len(matches)==1 and matches[0]['enabled'] is True
            if 'enabledMenuClickEventName' in attrs and not anonymous:
                hit['usable'] &= (button.get('click_event',[None,None])[1]
                                  == attrs['enabledMenuClickEventName']['i32'])
            candidates.setdefault(label, {})[button['ptr']] = hit
        rows={ptr:{**hit,'labels':[]} for hits in candidates.values() for ptr,hit in hits.items()}
        for label,hits in candidates.items():
            for ptr in hits:rows[ptr]['labels'].append(label)
        return {'screen_size': list(screen), 'window': render['window'],
                'view_root': list(render['view_root']),
                'button_rows':[{**rows[ptr],'labels':sorted(rows[ptr]['labels'])} for ptr in sorted(rows)],
                'positions':{label:next(iter(hits.values())) for label,hits in positions.items() if len(hits)==1},
                'buttons': {label: next(iter(hits.values())) for label,hits in candidates.items() if len(hits) == 1}}
    except (KeyError, TypeError, ValueError, IndexError, struct.error):
        return None
