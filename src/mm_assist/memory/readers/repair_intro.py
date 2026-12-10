import math

from mm_assist.memory.readers.button_hits import load_config,overlay_rect
from mm_assist.memory.readers.system_containers import current_entity_components

ADVANCE='繼續修理對話'
ATTENDANCE_ADVANCE='繼續出席對話'
GOODBYE='關閉告別對話'


def _inherited_field(o,obj,key):
    klass=o.ptr(obj)
    for _ in range(6):
        if not klass:break
        fields=o.fields(klass)
        if key in fields:
            offset=fields[key]
            if not 16<=offset<=4096:break
            return obj+offset
        klass=o.ptr(klass+0x58)
    raise ValueError('repair dialogue inherited field')


def _action_target(o,action):
    o.typed(action,'Action')
    if o.ptr(_inherited_field(o,action,'delegates')):raise ValueError('repair dialogue multicast')
    return o.ptr(_inherited_field(o,action,'m_target'))


def _click_spots(o,system):
    dispatcher=o.link(system,'clickEventDispatcher','ClickEventDispatcher')
    events=o.link(dispatcher,'eventSystem','UnityUIEventSystem')
    picker=o.link(events,'eventSpotPicker','UIEventSpotPicker')
    group=o.link(picker,'eventSpotTables','UIEventSpotTableGroup')
    for _,table in o.dictionary(o.link(group,'tables')):
        o.typed(table,'UIEventSpotTable`1')
        slots=o.link(table,'spotTable');first=o.dictionary(slots,max_entries=4096,first_only=True)
        if not first or o.name(first[0][1])!='ClickUIEventSpot':continue
        for gameobject,spot in o.dictionary(slots,max_entries=4096):
            if o.name(spot)=='ClickUIEventSpot':yield dispatcher,gameobject,spot


def _click_target(o,system,rect,ui):
    matches=[]
    for dispatcher,gameobject,spot in _click_spots(o,system):
        target=o.link(spot,'target')
        if o.name(target)!='UIChildTransform':continue
        if o.link(target,'<Transform>k__BackingField')!=rect:continue
        if o.link(target,'<UISystem>k__BackingField')!=system:raise ValueError('repair dialogue target system')
        node=o.link(target,'virtualObject','VirtualUIObjectNode')
        if o.flag(o.field(node,'<IsDisposed>k__BackingField')):raise ValueError('repair dialogue disposed')
        handler=o.link(spot,'handler','DelegateClickEventHandler')
        wrapper=_action_target(o,o.link(handler,'action','Action'))
        if (o.name(wrapper)!='<>c__DisplayClass3_0'
                or o.link(wrapper,'<>4__this')!=dispatcher):raise ValueError('repair dialogue dispatcher binding')
        binding=_action_target(o,o.link(wrapper,'action','Action'))
        o.typed(binding,'<>c__DisplayClass9_0')
        action=o.link(binding,'action','Action')
        invoker=o.link(binding,'localInvoker','ClickEventInvoker')
        if (o.link(invoker,'uiObject')!=target or _action_target(o,o.link(invoker,'clickAction','Action'))!=binding
                or _action_target(o,action)!=ui):raise ValueError('repair dialogue callback binding')
        graphic=o.link(invoker,'<TargetGraphic>k__BackingField','NonDrawingGraphic')
        off=load_config()['offsets']
        if (o.ptr(graphic+off['Graphic.m_RectTransform'])!=rect
                or not o.flag(graphic+off['Graphic.m_RaycastTarget'])
                or not o.flag(o.ptr(graphic+off['UnityObject.m_CachedPtr'])+off['NativeBehaviour.active'])):
            raise ValueError('repair dialogue raycast binding')
        matches.append((target,spot,gameobject,action,graphic))
    if len(matches)!=1:raise ValueError('repair dialogue click target count')
    return matches[0]


def read_owned_intro(o,fact,ga,framework_rva,presentation_rva,stacking,width,height,*,attendance=False,goodbye=False):
    from mm_assist.memory.readers.ui_stack import _read_current_state_stacks,_cfg
    config=_cfg()
    if attendance and goodbye:raise ValueError('dialogue profile')
    _,names,_,states=_read_current_state_stacks(o.snapshot,ga,presentation_rva,
        skip=config.get('skip_names') or (),active_only=config.get('active_only_names') or ())
    current=states.get('DialogueInteractionUIState',[])
    if not current:return
    allowed={'HudUIStepState','DialogueInteractionUIState','DialogueHistoryButtonUIState','TutorialTooltipUIState'}
    if not set(names)<=allowed:raise ValueError('repair dialogue covered')
    state,=current
    components,_=current_entity_components(o.snapshot,ga,framework_rva,
        {'DialogueInteractionUIComponent','DialoguePlayerComponent'})
    component,=components['DialogueInteractionUIComponent'];player,=components['DialoguePlayerComponent']
    o.typed(component,'DialogueInteractionUIComponent');o.typed(player,'DialoguePlayerComponent')
    play_type=3 if attendance else 2
    if (not o.flag(o.field(player,'<IsActive>k__BackingField'))
            or o.integer(o.field(player,'<DialoguePlayType>k__BackingField'))!=play_type
            or o.integer(o.field(player,'<DialoguePlayState>k__BackingField'))!=3
            or o.integer(o.field(player,'keyframeProgressState'))!=0
            or any(o.flag(o.field(player,key)) for key in ('<HasKeywords>k__BackingField',
                '<IsRequested>k__BackingField','<IsReloading>k__BackingField','<IsTriggeredByQuestAcceptable>k__BackingField'))):
        raise ValueError('repair dialogue player not ready')
    play=o.link(player,'<DialoguePlayData>k__BackingField','DialoguePlayData')
    action=o.link(play,'<DialogueAction>k__BackingField',
           'EndDialogueDialogueActionData' if goodbye else 'ShowAttendanceDialogueActionData' if attendance else 'OpenNPCRepairDialogueActionData')
    if goodbye:
        klass=o.ptr(action)
        if o.fields(klass)!={'Instance':0} or o.ptr(o.ptr(klass+0xb8))!=action:
            raise ValueError('goodbye action singleton')
    if (o.flag(o.field(component,'isKeywordDisplaying')) or o.flag(o.field(component,'hasAnyPlayerInUIStackingService'))
            or o.flag(o.field(o.link(component,'uiResourceScope','UIResourceScope'),'isDestroyed'))):
        raise ValueError('repair dialogue component not ready')
    ui=o.link(component,'ui','DialogueInteractionUI');slot=o.link(ui,'uiSlot','DialogueInteractionUISlot')
    if (o.link(component,'sourceGroup')!=o.link(slot,'<Sources>k__BackingField')
            or o.link(component,'inboxGroup')!=o.link(slot,'<Inboxes>k__BackingField')):
        raise ValueError('repair dialogue source binding')
    data=o.link(component,'uiData','DialogueInteractionUIData');panel=o.link(ui,'panelControl','DialogueInteractionUIPanelControl')
    text=o.text(o.link(data,'DialogueText'))
    if (not text or text!=o.text(o.link(panel,'currentText')) or o.integer(o.field(data,'DialoguePlayType'))!=play_type
            or o.integer(o.field(panel,'bubbleState'))!=0
            or any(o.flag(o.field(panel,key)) for key in ('characterPropertyUpdateReserved','startBubbleTweenReserved','resizeTweenReserved'))
            or o.integer(o.field(component,'currentSpeakerId'))!=o.integer(o.field(play,'<NPCSheetId>k__BackingField'))):
        raise ValueError('repair dialogue text binding')
    writer=o.link(panel,'typewriterEffect','TypewriterEffect');stack=o.link(writer,'tweenStack','Stack`1')
    wait=o.floating(o.field(writer,'waitTime'))
    if (o.integer(o.field(stack,'_size'))!=0 or not math.isfinite(wait) or wait>0
            or o.floating(o.field(writer,'finishPlayCallbackDelaySeconds'))!=0
            or o.link(writer,'onFinishPlayCallback')):raise ValueError('repair dialogue still writing')
    panel_slot=o.link(panel,'uiSlot','DialogueInteractionUIPanelSlot')
    if panel_slot!=o.link(slot,'<PanelSlot>k__BackingField'):raise ValueError('repair dialogue panel binding')
    shield=o.link(slot,'<ClickShieldSlot>k__BackingField','InvisibleClickShield');rect=o.link(shield,'Rect','RectTransform')
    off=load_config()['offsets']
    if not o.flag(o.ptr(shield+off['UnityObject.m_CachedPtr'])+off['NativeBehaviour.active']):raise ValueError('repair dialogue shield inactive')
    target,spot,gameobject,action,graphic=_click_target(o,o.ptr(slot+0x28),rect,ui)
    canvas=o.typed(o.ptr(graphic+off['Graphic.m_Canvas']),'Canvas')
    box=overlay_rect(o.snapshot,rect,canvas,width,height,allow_outside=True)
    if box is None or min(box[:2])<-.1 or box[0]+box[2]>width+.1 or box[1]+box[3]>height+.1:
        raise ValueError('repair dialogue shield geometry')
    x,y,w,h=box;x0=max(0.,x);y0=max(0.,y)
    box=[x0,y0,min(float(width),x+w)-x0,min(float(height),y+h)-y0]
    caption=GOODBYE if goodbye else ATTENDANCE_ADVANCE if attendance else ADVANCE
    fact.update(profile='npc_goodbye' if goodbye else 'attendance_intro' if attendance else 'repair_intro',present=True,
        owner_kind='current_npc_goodbye_dialogue' if goodbye else 'current_attendance_dialogue' if attendance else 'current_repair_dialogue',
        identity=[stacking,state,component,ui,slot,shield,target],model_identity=[player,play,data,spot,gameobject,action],
        dialogue_text=text,buttons={caption:{'present':True,'usable':True,'rect':box,'control':target,'graphic':graphic}})
