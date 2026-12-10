import struct
import time

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.facility_ui import read_owned_mmml_render
from mm_assist.memory.readers.living_skill_ui import _Objects, _ui_instances
from mm_assist.memory.readers.mmml_windows import read_mmml_windows
from mm_assist.memory.readers.repair_intro import _inherited_field

INSTANCE = 'IngredientGuideUIInstance'
STATE = 'IngredientGuideUIState'
STACK_NAMES = frozenset({INSTANCE, STATE, 'UILayerHideState', 'HudUIStepState',
    'EquipmentInventoryUIState', 'DetailCardUIState', 'TutorialTooltipUIState',
    'EquipmentInventoryUIInstance', 'SizeAdjustmentSender', 'DetailCardUIInstance',
    'NewProfileUIState', 'NewProfileUIInstance', 'LivingSkillUIState', 'LivingSkillUIInstance'})
CONTROLS = {'roots': ['MMMLNonDrawingGraphicElement', 'MMMLTemplateElement'],
    'events': {'取消': ('uiData', 'onClickCloseEvent')}, 'bounds': {'取消': (.5, .15)}}


def read_ingredient_guide(handle, ga, uiapi_rva, width, height, *, budget_s=.18, diagnostics=None):
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter()+budget_s)
    o = _Objects(snapshot)
    try:
        if any(type(v) is not int or not 100 <= v <= 16384 for v in (width, height)):
            raise ValueError('ingredient guide client size')
        stacking, instances = _ui_instances(o, resolve_klass(handle, ga, uiapi_rva))
        if (set(instances) not in ({'EquipmentInventoryUIInstance', 'DetailCardUIInstance', INSTANCE},
                                  {'NewProfileUIInstance', 'LivingSkillUIInstance', 'DetailCardUIInstance', INSTANCE})
                or next(reversed(instances)) != INSTANCE):
            raise ValueError('ingredient guide parents')
        inst = instances[INSTANCE]
        if o.text(o.ptr(_inherited_field(o, inst, 'strTemplateName'))) != 'IngredientGuideUI':
            raise ValueError('ingredient guide template')
        player = o.typed(o.ptr(_inherited_field(o, inst, 'player')), 'UIStackingPlayer')
        players = o.ptr(stacking+0x18)
        array = o.ptr(players+0x10)
        if (o.ptr(player+0x28) != inst or player not in
                [o.ptr(array+0x20+8*i) for i in range(o.integer(players+0x1c))]):
            raise ValueError('ingredient guide player')
        state = o.typed(o.ptr(_inherited_field(o, inst, '<UIState>k__BackingField')), STATE)
        component = o.link(inst, 'viewModelComponent', 'IngredientGuideUIViewModelComponent')
        guides = o.link(component, 'ingredientGuides', 'Dictionary`2')
        if (guides != o.link(state, 'IngredientGuides') or o.integer(o.field(state, 'Type')) != 0
                or o.integer(o.field(component, 'Type')) != 0
                or struct.unpack('<q', snapshot.read(o.field(state, 'QuestStaticDataId'), 8))[0] != -1
                or o.integer(o.field(state, 'GuildShipDeliverItemSheetGroupId')) != 0):
            raise ValueError('ingredient guide model')
        ui = o.typed(o.ptr(_inherited_field(o, inst, '<uiHandle>k__BackingField')), 'MMMLUIHandle')
        vm = o.link(component, 'viewModel', 'MMMLUIViewModel`2')
        disabled = o.flag(o.field(ui, 'shouldDisableBackButton'))
        view = read_owned_mmml_render(snapshot, ga, ui, vm, root_controls_only=True,
                                     controls=CONTROLS, diagnostics=diagnostics, _validate=False)
        if not view:
            return None
        if ([(a['name'], a['type']) for a in view['render']['root_attributes']] != [('uiData', 7)]
                or abs((width/height)/(view['screen_size'][0]/view['screen_size'][1])-1) > .01):
            raise ValueError('ingredient guide client/model binding')
        windows = read_mmml_windows(handle, ga, uiapi_rva, _snapshot=snapshot, _validate=False)
        if not windows:
            raise ValueError('ingredient guide visibility')
        window, = [r for r in windows['windows'] if r['window'] == view['window']
                   and r['root_tag'] == 'IngredientGuideUI']
        hit = view['buttons'].get('取消')
        if not hit:
            raise ValueError('ingredient guide cancel geometry')
        hit['usable'] &= window['visible'] and not disabled
        if not snapshot.validate(diagnostics):
            return None
        return {'profile': 'ingredient_guide', 'src': 'mmml', 'owner_kind': 'ingredient_guide',
            'present': window['visible'], 'screen_size': view['screen_size'], 'buttons': {'取消': hit},
            'window': view['window'], 'view_root': view['view_root'],
            'identity': [stacking, inst, state, component, ui, vm, player, guides]}
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        if diagnostics is not None:
            diagnostics['error'] = str(exc)
        return None
