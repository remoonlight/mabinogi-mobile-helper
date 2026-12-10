from mm_assist.memory.readers.inventory_ui import _graphic_hit
from mm_assist.memory.readers.system_containers import current_entity_components


def read_reward_skip(o,fact,ga,framework_rva,presentation_rva,stacking,instances,width,height):
    from mm_assist.memory.readers.ui_stack import _read_current_state_stacks,_cfg
    if set(instances)!={'AttendanceDailyRewardUIInstance'}:
        raise ValueError('attendance reward covered')
    cfg=_cfg()
    _,names,_,states=_read_current_state_stacks(o.snapshot,ga,presentation_rva,
        skip=cfg.get('skip_names') or (),active_only=cfg.get('active_only_names') or ())
    if not set(names)<={'HudUIStepState','DialogueInteractionUIState','AttendanceDailyRewardUIState',
                       'TutorialTooltipUIState','DialogueHistoryButtonUIState'}:
        raise ValueError('attendance reward state covered')
    reward_states=states.get('AttendanceDailyRewardUIState',[])
    if not reward_states:raise ValueError('attendance reward state missing')
    for state in reward_states:
        o.typed(state,'AttendanceDailyRewardUIState')
        if not o.flag(o.field(state,'HACK_Initialized')):
            raise ValueError('attendance reward not initialized')
    instance=o.typed(instances['AttendanceDailyRewardUIInstance'],'AttendanceDailyRewardUIInstance')
    ui=o.link(instance,'ui','AttendanceDailyUI')
    component=o.link(instance,'attendanceDailyUIComponent','AttendanceDailyUIComponent')
    components,_=current_entity_components(o.snapshot,ga,framework_rva,
        {'AttendanceDailyUIComponent','AttendanceDailyComponent'})
    current,=components['AttendanceDailyUIComponent'];daily,=components['AttendanceDailyComponent']
    if (component!=current or o.link(component,'ui')!=ui
            or not o.flag(o.field(instance,'showing')) or not o.flag(o.field(component,'isOpened'))
            or o.flag(o.field(o.link(component,'uiResourceScope','UIResourceScope'),'isDestroyed'))
            or not o.flag(o.field(daily,'<IsPlayingAttendanceSequence>k__BackingField'))):
        raise ValueError('attendance reward owner')
    if o.flag(o.field(ui,'isSequenceSkip')):
        raise ValueError('attendance reward already skipped')
    slot=o.link(ui,'uiSlot','AttendanceDailyUISlot')
    top=o.link(ui,'topContentControl','AttendanceDailyTopContentControl')
    top_slot=o.link(top,'uiSlot','AttendanceDailyTopContentSlot')
    if top_slot!=o.link(slot,'<TopContentSlot>k__BackingField'):
        raise ValueError('attendance top slot binding')
    data=o.link(component,'topContentData','AttendanceDailyTopContentUIData')
    title=o.link(top_slot,'<Title>k__BackingField','UIText')
    title_text=o.text(o.ptr(title+0xe0))
    if not title_text or title_text!=o.text(o.link(data,'TitleText')):
        raise ValueError('attendance title binding')
    wrapper=o.link(top_slot,'<SkipButtonSlot>k__BackingField','UISlot`1')
    if o.flag(o.field(o.link(wrapper,'virtualObject','VirtualUIObjectNode'),'<IsDisposed>k__BackingField')):
        raise ValueError('attendance skip disposed')
    raw=o.typed(o.ptr(wrapper+0x28),'ButtonSlot')
    hit=_graphic_hit(o,raw,width,height)
    if hit is None:raise ValueError('attendance skip graphic')
    hit['usable'] &= o.flag(o.field(data,'CanSkip'))
    fact.update(profile='attendance_skip',present=True,owner_kind='current_attendance_reward',
        identity=[stacking,instance,reward_states[0],component,ui,top,raw],
        model_identity=[daily,data,title,wrapper,reward_states],display_text=title_text,
        buttons={'跳過':hit})


def read_result_confirm(o,fact,ga,framework_rva,presentation_rva,stacking,instances,width,height):
    from mm_assist.memory.readers.ui_stack import _read_current_state_stacks,_cfg
    from mm_assist.memory.readers.living_skill_ui import _button
    if set(instances)!={'AttendanceDailySkipResultUIInstance'}:
        raise ValueError('attendance result covered')
    cfg=_cfg()
    _,names,_,states=_read_current_state_stacks(o.snapshot,ga,presentation_rva,
        skip=cfg.get('skip_names') or (),active_only=cfg.get('active_only_names') or ())
    if ('AttendanceDailySkipResultUIState' not in names or not set(names)<=
            {'AttendanceDailySkipResultUIState','HudUIStepState','TutorialTooltipUIState'}):
        raise ValueError('attendance result state')
    instance=instances['AttendanceDailySkipResultUIInstance']
    ui=o.link(instance,'ui','TitledScrollUI')
    component=o.link(instance,'attendanceDailySkipResultUIComponent','AttendanceDailySkipResultUIComponent')
    components,_=current_entity_components(o.snapshot,ga,framework_rva,{'AttendanceDailySkipResultUIComponent'})
    current,=components['AttendanceDailySkipResultUIComponent']
    if (component!=current or o.link(component,'ui')!=ui or not o.flag(o.field(component,'isActive'))
            or o.flag(o.field(component,'isShowReserved')) or o.flag(o.field(component,'isModalOpened'))
            or o.flag(o.field(o.link(component,'uiResourceScope','UIResourceScope'),'isDestroyed'))
            or not o.flag(o.field(ui,'isShowState'))):
        raise ValueError('attendance result owner')
    parts=o.link(ui,'partsControls','MMList`1')
    count=o.integer(parts+0x1c);o.integer(parts+0x18);array=o.ptr(parts+0x10)
    if not 0<count<=32 or o.integer(array+0x18)<count:raise ValueError('attendance result parts')
    controls=[o.ptr(array+0x20+i*8) for i in range(count)]
    control,=[p for p in controls if o.name(p)=='TitledScrollUICommonButtonPartsControl']
    slot=o.link(control,'uiSlot','TitledScrollUICommonButtonPartsSlot')
    button=o.link(control,'confirmButton','ButtonControl')
    if (not o.flag(o.field(control,'isShowState'))
            or o.link(button,'uiSlot')!=o.link(slot,'<ConfirmButton>k__BackingField')):
        raise ValueError('attendance result button binding')
    hits=_button(o,button,width,height,caption='確認')
    if len(hits)!=1:raise ValueError('attendance result geometry')
    fact.update(profile='attendance_confirm',present=True,owner_kind='current_attendance_result',
        identity=[stacking,instance,component,ui,slot,control,button],
        model_identity=[parts,array,*states['AttendanceDailySkipResultUIState']],buttons=hits)
