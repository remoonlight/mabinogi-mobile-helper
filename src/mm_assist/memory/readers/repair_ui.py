import struct
import time

from mm_assist.memory.il2cpp import resolve_klass,parse_int
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects,_ui_instances,_button
from mm_assist.memory.readers.facility_ui import _config

EQUIPPED='修理已配戴的裝備'
ALL='全部修理'
SKIP='跳過對話'
CONFIRM='修理'
PROFILES={'repair_equipped':('EquipmentRepairUIInstance',EQUIPPED),
          'repair_skip':('SkipButtonUIInstance',SKIP),
          'repair_confirm':('EquipmentRepairListUIInstance',CONFIRM),
          'repair_intro':('DialogueInteractionUIState','繼續修理對話'),
          'attendance_intro':('DialogueInteractionUIState','繼續出席對話'),
          'attendance_skip':('AttendanceDailyRewardUIInstance','跳過'),
          'attendance_confirm':('AttendanceDailySkipResultUIInstance','確認'),
          'npc_goodbye':('DialogueInteractionUIState','關閉告別對話'),
          'repair_all':('EquipmentRepairUIInstance',ALL)}


def read_repair(handle,ga,uiapi_rva,width,height,*,budget_s=.18,diagnostics=None,
                framework_rva=None,presentation_rva=None,intro=False,all_equipment=False,attendance_intro=False,attendance_skip=False,evidence=None,goodbye=False):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        stacking,instances=_ui_instances(o,resolve_klass(handle,ga,uiapi_rva),allow_empty=True)
        fact={'profile':'repair_equipped','src':'unity_prefab','present':False,
              'screen_size':[width,height],'buttons':{},'identity':[stacking]}
        if attendance_skip:
            fact['profile']='attendance_skip'
            if 'AttendanceDailyRewardUIInstance' in instances:
                from mm_assist.memory.readers.attendance_ui import read_reward_skip
                read_reward_skip(o,fact,ga,framework_rva,presentation_rva,stacking,instances,width,height)
            elif 'AttendanceDailySkipResultUIInstance' in instances:
                from mm_assist.memory.readers.attendance_ui import read_result_confirm
                read_result_confirm(o,fact,ga,framework_rva,presentation_rva,stacking,instances,width,height)
        elif instances.keys() & {row[0] for row in PROFILES.values()}:
            top=next(reversed(instances))
            profile=next((key for key,(kind,label) in PROFILES.items() if kind==top),None)
            if profile in ('attendance_skip','attendance_confirm'):raise ValueError('repair covered by attendance reward')
            if profile is None:raise ValueError('repair covered')
            if profile=='repair_equipped' and all_equipment:profile='repair_all'
            instance=instances[top];fact.update(profile=profile,present=True)
            read={'repair_equipped':_equipped,'repair_all':_equipped,'repair_skip':_skip,'repair_confirm':_confirm}[profile]
            options={'all_equipment':True} if all_equipment and profile in ('repair_all','repair_confirm') else {}
            read(o,fact,stacking,instance,width,height,**options)
        elif not instances and framework_rva is not None and presentation_rva is not None:
            if intro:
                from mm_assist.memory.readers.repair_intro import read_owned_intro
                read_owned_intro(o,fact,ga,framework_rva,presentation_rva,stacking,width,height,attendance=attendance_intro,goodbye=goodbye)
            else:
                _owned_skip(o,fact,ga,framework_rva,presentation_rva,stacking,width,height)
        if not snapshot.validate(diagnostics):return None
        if (attendance_skip or attendance_intro) and evidence is not None and fact.get('present'):
            rvas={'UIAPI':uiapi_rva,'FrameworkSingleton':framework_rva,'PresentationSingleton':presentation_rva}
            evidence.update(ga=ga,rvas=rvas,klasses={str(v):resolve_klass(handle,ga,v) for v in rvas.values()},
                memory_fields=[{'address':a,'hex':v.hex()} for (a,n),v in snapshot.checked.items()])
        return fact
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def _equipped(o,fact,stacking,instance,width,height,*,all_equipment=False):
    ui=o.link(instance,'ui','EquipmentRepairUI')
    component=o.link(instance,'equipmentRepairUIComponent','EquipmentRepairUIComponent')
    scope=o.link(component,'resourceScope','UIResourceScope')
    if o.flag(o.field(scope,'isDestroyed')) or o.link(component,'ui')!=ui:raise ValueError('repair owner')
    slot=o.link(ui,'uiSlot','EquipmentRepairUISlot');data=o.link(ui,'uiData','EquipmentRepairUIData')
    if (o.link(component,'uiData')!=data
            or o.link(component,'sourceGroup')!=o.link(slot,'<Sources>k__BackingField')):raise ValueError('repair model binding')
    caption=ALL if all_equipment else EQUIPPED
    control=o.link(ui,'allEquipmentButtonControl' if all_equipment else 'equippedEquipmentButtonControl','ButtonWithPriceControl')
    price=o.link(control,'uiSlot','ButtonWithPriceSlot')
    if price!=o.link(slot,'<RepairAllEquipmentsButton>k__BackingField' if all_equipment else '<RepairEquippedEquipmentsButton>k__BackingField'):raise ValueError('repair price slot')
    button=o.link(control,'buttonControl','ButtonControl')
    if o.link(button,'uiSlot')!=o.link(price,'<ButtonSlot>k__BackingField'):raise ValueError('repair button slot')
    raw=o.typed(o.ptr(o.link(button,'uiSlot')+0x28),'ButtonSlot')
    elements=o.link(raw,'Elements');count=o.integer(elements+0x18);text=None
    if count==2:
        rows={}
        for i in range(count):
            element=o.typed(o.ptr(elements+0x20+i*8),'ButtonElement')
            name=o.text(o.link(element,'Name'))
            if name in rows:raise ValueError('repair element duplicate')
            rows[name]=o.link(element,'Target')
        if set(rows)!={'','QuestTargetMarkSlot'}:raise ValueError('repair element names')
        o.typed(rows['QuestTargetMarkSlot'],'UISlotComponent')
        text=o.typed(rows[''],'UIText')
    hits=_button(o,button,width,height,caption=caption,text=text)
    if len(hits)!=1:raise ValueError('repair button geometry')
    caption,hit=next(iter(hits.items()));enabled=o.flag(o.field(data,'CanRepairAllEquipments' if all_equipment else 'CanRepairEquippedEquipments'))
    if all_equipment and not enabled:enabled=o.flag(o.field(data,'CanRepairAllEquipmentTools'))
    fact.update(identity=[stacking,instance,component,ui,slot,data,button],
                buttons={caption:{**hit,'caption':caption,'usable':hit['usable'] and enabled}})


def _source(o,group,key,kind):
    source=o.link(group,key,'DataSource`1')
    if (not o.flag(o.field(source,'<IsValid>k__BackingField'))
            or not o.flag(o.field(source,'<HasAnyActualData>k__BackingField'))):raise ValueError('skip source not ready')
    o.raw(o.field(source,'<Version>k__BackingField'),8)
    return o.link(source,'data',kind)


def _skip(o,fact,stacking,instance,width,height):
    ui=o.link(instance,'ui','SkipButtonUI');component=o.link(instance,'component','SkipButtonUIComponent')
    _skip_control(o,fact,stacking,instance,ui,component,width,height)


def _owned_skip(o,fact,ga,framework_rva,presentation_rva,stacking,width,height):
    from mm_assist.memory.readers.ui_stack import _read_current_state_stacks,_cfg
    from mm_assist.memory.readers.system_containers import current_entity_components
    config=_cfg()
    _,names,_,states=_read_current_state_stacks(o.snapshot,ga,presentation_rva,
        skip=config.get('skip_names') or (),active_only=config.get('active_only_names') or ())
    current=states.get('SkipButtonUIState',[])
    if not current:return
    allowed={'HudUIStepState','DialogueInteractionUIState','SkipCircleUIState','SkipButtonUIState',
             'DialogueHistoryButtonUIState','TutorialTooltipUIState'}
    if not set(names)<=allowed:raise ValueError('owned skip covered')
    state,=current
    components,_=current_entity_components(o.snapshot,ga,framework_rva,{'SkipButtonUIComponent'})
    component,=components['SkipButtonUIComponent'];o.typed(component,'SkipButtonUIComponent')
    if (o.integer(o.field(state,'EventType'))!=1 or o.text(o.link(state,'Text'))!=SKIP
            or o.link(state,'OnSkipped','Action`1')!=o.link(component,'onSkipped','Action`1')):
        raise ValueError('skip current state binding')
    ui=o.link(component,'ui','SkipButtonUI')
    fact.update(profile='repair_skip',present=True,owner_kind='current_state_component')
    _skip_control(o,fact,stacking,state,ui,component,width,height)


def _skip_control(o,fact,stacking,owner,ui,component,width,height):
    if (o.link(component,'ui')!=ui or o.flag(o.field(component,'isHiding'))
            or o.integer(o.field(component,'eventType'))!=1):raise ValueError('dialogue skip not ready')
    slot=o.link(ui,'uiSlot','SkipButtonUISlot');group=o.link(slot,'<Sources>k__BackingField')
    if (o.link(component,'sourceGroup')!=group
            or o.link(component,'inboxGroup')!=o.link(slot,'<Inboxes>k__BackingField')):raise ValueError('skip source binding')
    action=o.link(component,'onSkipped','Action`1')
    text_data=_source(o,group,'<TextDataSource>k__BackingField','SkipButtonUITextData')
    enabled_data=_source(o,group,'<InteractableDataSource>k__BackingField','SkipButtonInteractableData')
    if o.text(o.link(text_data,'Text'))!=SKIP:raise ValueError('skip model text')
    button=o.link(ui,'buttonControl','ButtonControl');text=o.link(slot,'<Text>k__BackingField','UIText')
    if o.link(button,'uiSlot')!=o.link(slot,'<ButtonSkipSlot>k__BackingField'):raise ValueError('skip button binding')
    hits=_button(o,button,width,height,caption=SKIP,text=text)
    if len(hits)!=1:raise ValueError('skip button geometry')
    hit=hits[SKIP];enabled=o.flag(o.field(enabled_data,'Interatable'))
    fact.update(identity=[stacking,owner,component,ui,slot,button,group],model_identity=[text_data,enabled_data,action],
                buttons={SKIP:{**hit,'usable':hit['usable'] and enabled}})


def _confirm(o,fact,stacking,instance,width,height,*,all_equipment=False):
    ui=o.link(instance,'ui','TitledScrollUI')
    component=o.link(instance,'equipmentRepairListUIComponent','EquipmentRepairListUIComponent')
    scope=o.link(component,'resourceScope','UIResourceScope')
    parts_dirty=o.flag(o.field(ui,'isPartsDirty'))
    if (o.link(component,'ui')!=ui or o.flag(o.field(scope,'isDestroyed'))
            or not o.flag(o.field(component,'isActive')) or o.flag(o.field(component,'isModalOpened'))
            or o.flag(o.field(component,'isShowReserved')) or o.integer(o.field(component,'type'))!=(1 if all_equipment else 0)
            or not o.flag(o.field(ui,'isShowState')) or (parts_dirty and not all_equipment)):raise ValueError('repair list not ready')
    model=o.link(component,'prepareUIData','EquipmentRepairListPrepareUIData')
    if all_equipment:
        cost=struct.unpack('<q',o.raw(o.field(model,'CostAmount'),8))[0]
        money=struct.unpack('<q',o.raw(o.field(model,'CurrentMoney'),8))[0]
        repair_items=o.link(model,'RepairableEquipments','List`1')
        repair_count=o.integer(o.field(repair_items,'_size'))
        o.integer(o.field(repair_items,'_version'));repair_array=o.link(repair_items,'_items')
        can_repair=o.flag(o.field(model,'CanRepairEquipments'))
        if not can_repair:can_repair=o.flag(o.field(model,'CanRepairEquipmentTools'))
        if (not o.flag(o.field(component,'isConfirmButtonEnabled'))
                or not can_repair or not 0<=cost<=money
                or not 1<=repair_count<=4096 or o.integer(repair_array+0x18)<repair_count):
            raise ValueError('all repair confirmation model not ready')
        fact.update(repair_type=1,cost=cost,repairable_count=repair_count,
            model_identity=[model,repair_items,repair_array],retained_parts_dirty=parts_dirty)
    parts=o.link(ui,'partsControls','MMList`1');off=_config()['offsets']
    count=o.integer(parts+parse_int(off['MMList.size']));o.integer(parts+parse_int(off['MMList.version']))
    array=o.ptr(parts+parse_int(off['MMList.items']))
    if not 0<count<=32 or o.integer(array+0x18)<count:raise ValueError('repair parts bound')
    controls=[o.ptr(array+0x20+i*8) for i in range(count)]
    matches=[p for p in controls if o.name(p)=='TitledScrollUIRepairListButtonPartsControl']
    if len(matches)!=1:raise ValueError('repair confirm parts')
    control=matches[0];slot=o.link(control,'uiSlot','TitledScrollUIRepairListButtonPartsSlot')
    if not o.flag(o.field(control,'isShowState')):raise ValueError('repair confirm hidden')
    button=o.link(control,'confirmButton','ButtonControl');text=o.link(slot,'<ConfirmButtonName>k__BackingField','UIText')
    if o.link(button,'uiSlot')!=o.link(slot,'<ConfirmButton>k__BackingField'):raise ValueError('repair confirm binding')
    hits=_button(o,button,width,height,caption=CONFIRM,text=text)
    if len(hits)!=1:raise ValueError('repair confirm geometry')
    fact.update(identity=[stacking,instance,component,ui,slot,control,button],prepare_model=model,buttons=hits)
