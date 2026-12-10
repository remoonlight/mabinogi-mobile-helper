import struct
import time

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.facility_ui import read_owned_mmml_render
from mm_assist.memory.readers.living_skill_ui import _Objects, _ui_instances
from mm_assist.memory.readers.mmml_windows import read_mmml_windows
from mm_assist.memory.readers.repair_intro import _inherited_field

INSTANCE = 'StellaPickRecommendUIInstance'
STATE = 'StellaPickRecommendUIState'
STACK_NAMES = frozenset({INSTANCE, STATE, 'HudUIStepState', 'CraftingHubUIState',
                         'TutorialTooltipUIState', 'AlteringFacilityPopupUIInstance'})
CONTROLS = {'roots': ['MMMLTweenShowSlotElement', 'MMMLTemplateElement'],
            'events': {'關閉': ('uiData', 'onClose')}}
CASH_INSTANCE='CashShopUIInstance'
CASH_STATE='CashShopUIState'
CASH_STACK_NAMES=frozenset({CASH_INSTANCE,CASH_STATE,'UILayerHideState','HudUIStepState','TutorialTooltipUIState'})
CASH_CONTROLS={'roots':['MMMLCanvasGroupElement','MMMLNonDrawingGraphicElement'],
               'events':{'關閉':('closeButtonEvent',)}}
CURRENCY_INSTANCE='CurrencyUIInstance'
CURRENCY_STATE='CurrencyUIState'
CURRENCY_STACK_NAMES=frozenset({CURRENCY_INSTANCE,CURRENCY_STATE,'HudUIStepState','TutorialTooltipUIState'})
CURRENCY_CONTROLS={'roots':['MMMLTemplateElement'],'events':{'關閉':('uiData','onClose')}}
QUICK_INSTANCE='QuickNavigatorUIInstance'
QUICK_STATE='QuickNavigatorUIState'
QUICK_STACK_NAMES=frozenset({QUICK_INSTANCE,QUICK_STATE,'HudUIStepState','TutorialTooltipUIState'})
QUICK_CONTROLS={'roots':['MMMLScalerElement','MMMLCanvasGroupElement','MMMLButtonElement','MMMLTemplateElement'],
    'events':{'關閉':('closeButtonEvent',)},'content':['MMMLFlowElement','MMMLButtonElement']}
ARRANGEMENT_INSTANCE='SimpleArrangementUIPopup'
ARRANGEMENT_STACK_NAMES=frozenset({ARRANGEMENT_INSTANCE,'EquipmentInventoryUIInstance','EquipmentInventoryUIState',
    'UILayerHideState','HudUIStepState','TutorialTooltipUIState','SizeAdjustmentSender'})
ABYSS_INSTANCE='AbyssDungeonSelectUIInstance'
ABYSS_STATE='AbyssDungeonSelectUIState'
ABYSS_STACK_NAMES=frozenset({ABYSS_INSTANCE,ABYSS_STATE,'HudUIStepState','TutorialTooltipUIState'})
ABYSS_CONTROLS={'roots':['MMMLTemplateElement'],'events':{'關閉':('uiData','closeButtonEvent')}}
DAILY_INSTANCE='NewDailyMissionUIInstance'
DAILY_STATE='NewDailyMissionUIState'
DAILY_STACK_NAMES=frozenset({DAILY_INSTANCE,DAILY_STATE,'HudUIStepState','TutorialTooltipUIState'})
DAILY_CONTROLS={'roots':['MMMLNonDrawingGraphicElement'],'events':{'關閉':('uiData','closeButtonEvent')}}
DUNGEON_INSTANCES=frozenset({'DungeonListUIInstance','DungeonEntryUIInstance'})
DUNGEON_STACK_NAMES=DUNGEON_INSTANCES|{'DungeonListUIState','DungeonEntryUIState',
    'HudUIStepState','TutorialTooltipUIState','UILayerHideState'}


def read_cash_shop(handle,ga,uiapi_rva,width,height,*,presentation_rva,budget_s=.18,diagnostics=None):
    return _read_model_overlay(handle,ga,uiapi_rva,width,height,presentation_rva=presentation_rva,
        budget_s=budget_s,diagnostics=diagnostics,profile='cash_shop')


def read_currency_wallet(handle,ga,uiapi_rva,width,height,*,presentation_rva,budget_s=.18,diagnostics=None):
    return _read_model_overlay(handle,ga,uiapi_rva,width,height,presentation_rva=presentation_rva,
        budget_s=budget_s,diagnostics=diagnostics,profile='currency_wallet')


def read_quick_navigator(handle,ga,uiapi_rva,width,height,*,presentation_rva,budget_s=.18,diagnostics=None):
    return _read_model_overlay(handle,ga,uiapi_rva,width,height,presentation_rva=presentation_rva,
        budget_s=budget_s,diagnostics=diagnostics,profile='quick_navigator')


def _read_model_overlay(handle,ga,uiapi_rva,width,height,*,presentation_rva,budget_s,diagnostics,profile):
    from mm_assist.memory.il2cpp import parse_int
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.readers.ui_stack import _read_current_state_stacks,_cfg
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    currency=profile=='currency_wallet';quick=profile=='quick_navigator';stella=profile=='overlay'
    error='overlay' if stella else 'cash shop'
    instance_name,state_name,stack_names,controls,template=(
        (INSTANCE,STATE,STACK_NAMES,CONTROLS,'Stellagram.StellaPickRecommendUI') if stella else
        (QUICK_INSTANCE,QUICK_STATE,QUICK_STACK_NAMES,QUICK_CONTROLS,'QuickNavigator.QuickNavigatorUI') if quick else
        (CURRENCY_INSTANCE,CURRENCY_STATE,CURRENCY_STACK_NAMES,CURRENCY_CONTROLS,'CurrencyUI') if currency else
        (CASH_INSTANCE,CASH_STATE,CASH_STACK_NAMES,CASH_CONTROLS,'CashShop.CashShopUI'))
    try:
        if any(type(v) is not int or not 100<=v<=16384 for v in (width,height)):raise ValueError(error+' client size')
        api=resolve_klass(handle,ga,uiapi_rva);stacking,instances=_ui_instances(o,api)
        abyss=stella and ABYSS_INSTANCE in instances
        daily=stella and DAILY_INSTANCE in instances
        if abyss:
            instance_name,state_name,stack_names,controls,template=(
                ABYSS_INSTANCE,ABYSS_STATE,ABYSS_STACK_NAMES,ABYSS_CONTROLS,'AbyssDungeon.AbyssDungeonSelect')
        elif daily:
            instance_name,state_name,stack_names,controls,template=(
                DAILY_INSTANCE,DAILY_STATE,DAILY_STACK_NAMES,DAILY_CONTROLS,'DailyMissionUI')
        config=_cfg()
        _,names,_,states=_read_current_state_stacks(snapshot,ga,presentation_rva,
            skip=config.get('skip_names') or (),active_only=config.get('active_only_names') or ())
        if stella and DUNGEON_INSTANCES & set(instances):
            return _dungeon(o,api,width,height,stacking,instances,names,states,diagnostics)
        if stella and ARRANGEMENT_INSTANCE in instances:
            return _simple_arrangement(o,ga,uiapi_rva,width,height,stacking,instances,names,diagnostics)
        if ((not set(names+list(instances))<=stack_names or instance_name not in instances) if stella else
                (set(instances)!={instance_name} or not set(names+list(instances))<=stack_names)):
            raise ValueError(error+' covered')
        state,=states.get(state_name,[]);instance=instances[instance_name]
        player=o.typed(o.ptr(_inherited_field(o,instance,'player')),'UIStackingPlayer')
        players=o.ptr(stacking+0x18);array=o.ptr(players+0x10)
        if stella:
            invalid=(o.ptr(player+0x28)!=instance
                or player not in [o.ptr(array+0x20+8*i) for i in range(o.integer(players+0x1c))]
                or o.ptr(_inherited_field(o,instance,'<UIState>k__BackingField'))!=state
                or o.text(o.ptr(_inherited_field(o,instance,'strTemplateName')))!=template)
        else:
            invalid=(o.ptr(player+0x28)!=instance or o.ptr(_inherited_field(o,instance,'<UIState>k__BackingField'))!=state
                or player not in [o.ptr(array+0x20+8*i) for i in range(o.integer(players+0x1c))]
                or not (currency or quick) and not o.flag(o.field(instance,'isCreated'))
                or o.text(o.ptr(_inherited_field(o,instance,'strTemplateName')))!=template)
        if invalid:raise ValueError(error+' instance binding')
        if (abyss or daily) and o.flag(o.field(player,'holdsEnteringGate')):raise ValueError('overlay entering')
        if not stella:o.typed(state,state_name)
        if abyss or daily:
            component=o.link(instance,'viewModelComponent','DailyMissionUIViewModelComponent' if daily else 'AbyssDungeonSelectUIViewModelComponent')
            ui=o.typed(o.ptr(_inherited_field(o,instance,'<uiHandle>k__BackingField')),'MMMLUIHandle')
            if daily:
                controller=o.link(instance,'controller','DailyMissionUIController')
                scope=o.link(component,'resourceScope','UIResourceScope')
                if (o.link(controller,'viewModelComponent')!=component or o.link(controller,'uiState')!=state
                        or o.ptr(_inherited_field(o,controller,'handle'))!=ui
                        or o.flag(o.field(component,'<IsNeedInit>k__BackingField'))
                        or o.flag(scope+parse_int(_config()['offsets']['Scope.destroyed']))):raise ValueError('daily model binding')
            elif o.link(component,'uiHandle')!=ui or o.typed(o.link(component,'uiState'),state_name)!=state:
                raise ValueError('abyss model binding')
            disabled=o.flag(o.field(ui,'shouldDisableBackButton'))
        elif stella:
            component=o.link(instance,'controller','StellaPickRecommendUIController')
            recommendations=o.link(component,'recommendations')
            disabled=o.flag(o.field(instance,'isOpenStellagramMainUIOnClose'))
            if (not recommendations or recommendations!=o.link(state,'Recommendations')
                    or disabled!=o.flag(o.field(state,'IsOpenStellagramMainUIOnClose'))):
                raise ValueError('overlay state binding')
            ui=o.typed(o.ptr(_inherited_field(o,instance,'<uiHandle>k__BackingField')),'MMMLUIHandle')
        elif quick:
            component=o.link(instance,'viewModelComponent','QuickNavigatorUIViewModelComponent')
            scope=o.link(instance,'uiComponent','QuickNavigatorUIComponent')
            if (not o.flag(o.field(scope,'<IsUIActive>k__BackingField')) or any(o.flag(o.field(scope,key)) for key in
                    ('isJustCreated','<IsStageObjectLoading>k__BackingField','<IsToggleGroupDropdownOpen>k__BackingField'))):
                raise ValueError('quick navigator not ready')
        elif currency:
            component=o.link(instance,'viewModelComponent','CurrencyUIViewModelComponent')
            scope=o.link(instance,'controller','CurrencyUIController')
            if o.link(scope,'viewModelComponent')!=component or o.link(scope,'uiState')!=state:
                raise ValueError('currency controller binding')
        else:
            component=o.link(instance,'viewComponent','CashShopUIViewComponent')
            scope=o.link(component,'resourceScope','UIResourceScope')
            offsets=_config()['offsets']
            if o.flag(scope+parse_int(offsets['Scope.destroyed'])):raise ValueError('cash shop resources destroyed')
        vm=o.link(component,'_viewModel' if daily else 'viewModel','MMMLUIViewModel`2')
        if (abyss or daily) and (o.link(vm,'handle')!=ui or daily and o.link(instance,'viewModel')!=vm):raise ValueError('overlay model handle')
        if not stella:
            ui=o.typed(o.ptr(_inherited_field(o,instance,'<uiHandle>k__BackingField')),'MMMLUIHandle')
            if o.link(vm,'handle')!=ui:raise ValueError('cash shop model handle')
            disabled=o.flag(o.field(ui,'shouldDisableBackButton'))
        view=read_owned_mmml_render(snapshot,ga,ui,vm,root_controls_only=not quick,controls=controls,diagnostics=diagnostics,_validate=False)
        if not view:return None
        if quick:
            from mm_assist.memory.readers.mmml_ui import select_outside_close
            selected=select_outside_close(view['render'])
            if not selected:return None
            photo,=[a for a in view['render']['root_attributes'] if a['name']=='isPhotomode']
            if photo['i32']!=2 or photo['aux_low'] or photo['aux_high']:raise ValueError('quick navigator photo mode')
            view={**selected,'render':view['render']}
        if stella and not (abyss or daily):
            if abs((width/height)/(view['screen_size'][0]/view['screen_size'][1])-1)>.01:
                raise ValueError('overlay client aspect')
            if view['render']['root_control_events']['關閉']!=[0,o.integer(o.field(component,'name_close'))]:
                raise ValueError('overlay close event')
        else:
            schema=([('closeButtonEvent',8),('isPhotomode',1),('uiData',7)] if quick else
                [('uiData',7)] if currency or abyss or daily else [('closeButtonEvent',8),('uiData',7)])
            if (sorted((a['name'],a['type']) for a in view['render']['root_attributes'])!=schema
                    or abs((width/height)/(view['screen_size'][0]/view['screen_size'][1])-1)>.01):
                raise ValueError('cash shop model/client binding')
        windows=read_mmml_windows(handle,ga,uiapi_rva,_snapshot=snapshot,_validate=False)
        if not windows:raise ValueError(error+' visibility')
        window,=[r for r in windows['windows'] if r['window']==view['window'] and r['root_tag']==template]
        hit=view['buttons'].get('關閉')
        if not hit:raise ValueError(error+' close geometry')
        hit['usable']&=window['visible'] and not disabled
        if not snapshot.validate(diagnostics):return None
        return {'profile':profile,'src':'mmml','owner_kind':'daily_mission' if daily else 'abyss_select' if abyss else 'stella_recommend' if stella else profile,'present':window['visible'],
            'screen_size':view['screen_size'],'buttons':{'關閉':hit},'window':view['window'],'view_root':view['view_root'],
            **({'opens_main_on_close':disabled} if stella and not (abyss or daily) else {}),
            'stack_names':names+list(instances),'identity':[stacking,instance,state,component,ui,vm,player]+([] if stella else [scope])}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def read_overlay(handle, ga, uiapi_rva, width, height, *, presentation_rva, budget_s=.18, diagnostics=None):
    return _read_model_overlay(handle,ga,uiapi_rva,width,height,presentation_rva=presentation_rva,
        budget_s=budget_s,diagnostics=diagnostics,profile='overlay')


def _dungeon(o,api,width,height,stacking,instances,names,states,diagnostics):
    from mm_assist.memory.il2cpp import parse_int
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.readers.inventory_ui import _graphic_hit
    entry='DungeonEntryUIInstance' in instances
    kind='DungeonEntry' if entry else 'DungeonList';owner='dungeon_entry' if entry else 'dungeon_list'
    instance_name,state_name=kind+'UIInstance',kind+'UIState'
    allowed=DUNGEON_STACK_NAMES if entry else DUNGEON_STACK_NAMES-{'DungeonEntryUIInstance','DungeonEntryUIState'}
    if (list(instances)[-1]!=instance_name or not set(instances)<=DUNGEON_INSTANCES
            or not set(names+list(instances))<=allowed):raise ValueError('dungeon covered')
    state,=states.get(state_name,[]);instance=instances[instance_name]
    player=o.typed(o.ptr(_inherited_field(o,instance,'player')),'UIStackingPlayer')
    if (o.link(player,'instance')!=instance or o.flag(o.field(player,'holdsEnteringGate'))
            or o.ptr(_inherited_field(o,instance,'<UIState>k__BackingField'))!=state):raise ValueError('dungeon state binding')
    ui=o.link(instance,'ui','GoddessDungeonEntryUI' if entry else 'DungeonListUI')
    component=o.link(instance,'dungeonEntryUIComponent' if entry else 'dungeonListUIComponent',kind+'UIComponent')
    scope=o.link(instance if entry else component,'resourceScope','UIResourceScope')
    if o.link(component,'ui')!=ui or o.flag(scope+parse_int(_config()['offsets']['Scope.destroyed'])):
        raise ValueError('dungeon component binding')
    slot=o.link(ui,'uiSlot','GoddessDungeonEntryUISlot' if entry else 'DungeonListUISlot')
    if o.ptr(_inherited_field(o,instance,'rootUIObject'))!=slot:raise ValueError('dungeon root binding')
    offset=o.fields(api)['<System>k__BackingField']
    if not 0<=offset<=4096:raise ValueError('dungeon UI system offset')
    system=o.typed(o.ptr(o.ptr(api+0xb8)+offset),'UISystem')
    wrapper=o.link(slot,'<CloseButton>k__BackingField','UISlot`1')
    for obj in [slot,wrapper]:
        if o.ptr(_inherited_field(o,obj,'<UISystem>k__BackingField'))!=system:raise ValueError('dungeon UI system')
        node=o.link(obj,'virtualObject','VirtualUIObjectNode')
        if o.flag(o.field(node,'<IsDisposed>k__BackingField')):raise ValueError('dungeon disposed')
    root=o.link(slot,'virtualObject');seen=set()
    while node!=root:
        if not node or node in seen or len(seen)>=64:raise ValueError('dungeon close ownership')
        seen.add(node);o.typed(node,'VirtualUIObjectNode')
        if o.flag(o.field(node,'<IsDisposed>k__BackingField')):raise ValueError('dungeon disposed parent')
        node=o.link(node,'<Parent>k__BackingField')
    raw=o.typed(o.ptr(_inherited_field(o,wrapper,'<Raw>k__BackingField')),'ButtonSlot')
    hit=_graphic_hit(o,raw,width,height)
    if hit is None or hit['rect'][2]>width*.15 or hit['rect'][3]>height*.15:raise ValueError('dungeon close geometry')
    if not o.snapshot.validate(diagnostics):return None
    return {'profile':'overlay','src':'unity_prefab','owner_kind':owner,'present':True,'buttons':{'關閉':hit},
        'screen_size':[width,height],'stack_names':names+list(instances),
        'identity':[stacking,instance,state,component,ui,slot,player]}


def _simple_arrangement(o,ga,uiapi_rva,width,height,stacking,instances,names,diagnostics):
    from mm_assist.memory.readers.facility_ui import _element_tree,_stable_ancestors
    from mm_assist.memory.readers.mmml_ui import select_buttons
    if (list(instances)!=['EquipmentInventoryUIInstance',ARRANGEMENT_INSTANCE]
            or not set(names+list(instances))<=ARRANGEMENT_STACK_NAMES):raise ValueError('arrangement covered')
    instance=instances[ARRANGEMENT_INSTANCE];parent=instances['EquipmentInventoryUIInstance']
    player=o.typed(o.ptr(_inherited_field(o,instance,'player')),'UIStackingPlayer')
    players=o.ptr(stacking+0x18);array=o.ptr(players+0x10)
    current=[o.ptr(array+0x20+8*i) for i in range(o.integer(players+0x1c))]
    if (player not in current or o.link(player,'instance')!=instance
            or o.flag(o.field(player,'holdsEnteringGate')) or o.flag(_inherited_field(o,instance,'resultIsSet'))):
        raise ValueError('arrangement player binding')
    ui=o.typed(o.ptr(_inherited_field(o,instance,'handle')),'MMMLUIHandle')
    vm=o.link(instance,'viewModel','MMMLUIViewModel`2')
    cancel=o.integer(o.field(instance,'nameCancel'));confirm=o.integer(o.field(instance,'nameConfirm'))
    if o.link(vm,'handle')!=ui or min(cancel,confirm)<1 or cancel==confirm:raise ValueError('arrangement event binding')
    view=read_owned_mmml_render(o.snapshot,ga,ui,vm,_validate=False,diagnostics=diagnostics)
    if not view:return None
    render=view['render']
    if ([(a['name'],a['type'],a['aux_high'],a['aux_low']) for a in render['root_attributes']]
            !=[('uiData',7,0,0)]):raise ValueError('arrangement model schema')
    render['fullscreen_roots']=['MMMLNonDrawingGraphicElement']
    render['root_control_events']={'關閉':[0,cancel]}
    selected=select_buttons(render,root_controls_only=True)
    if not selected or '關閉' not in selected['buttons']:raise ValueError('arrangement cancel geometry')
    hit=selected['buttons']['關閉'];by,_=_element_tree(render)
    if not any(e.get('text')==e.get('raw_text')=='取消'
            and any(p['ptr']==hit['element'] for p in _stable_ancestors(e,by,render['window']) or []) for e in by.values()):
        raise ValueError('arrangement cancel caption')
    screen=selected['screen_size']
    if abs((width/height)/(screen[0]/screen[1])-1)>.01:raise ValueError('arrangement client aspect')
    windows=read_mmml_windows(o.snapshot.handle,ga,uiapi_rva,_snapshot=o.snapshot,_validate=False)
    if windows is None:raise ValueError('arrangement visibility')
    window,=[r for r in windows['windows'] if r['window']==render['window'] and r['root_tag']=='SimpleArrangementUI']
    hit['usable']&=window['visible'];stack_names=names+list(instances)
    if any(o.name(p)=='SizeAdjustmentSender' for p in current):stack_names.append('SizeAdjustmentSender')
    if not o.snapshot.validate(diagnostics):return None
    return {'profile':'overlay','src':'mmml','owner_kind':'simple_arrangement','present':window['visible'],
        'screen_size':screen,'buttons':{'關閉':hit},'window':render['window'],'view_root':selected['view_root'],
        'stack_names':stack_names,'identity':[stacking,instance,parent,ui,vm,player,render['window']]}
