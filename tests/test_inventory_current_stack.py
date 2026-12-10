import copy
import time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_execute.ui_logic import resolve_navigation
from mm_assist.memory.readers.ui_stack import UiStackSnap, inventory_stack_supported

NAMES = ['UILayerHideState', 'HudUIStepState', 'EquipmentInventoryUIState',
         'TutorialTooltipUIState', 'EquipmentInventoryUIInstance', 'SizeAdjustmentSender']


@pytest.mark.parametrize('extra', ['', 'UnknownPopup', 'DetailCardUIInstance', 'EquipmentInventoryUIInstance'])
def test_current_inventory_shell_is_paired_without_accepting_other_layers(extra):
    names = NAMES + ([extra] if extra else [])
    identity = {'pid': 77}
    native = {'profile': 'inventory', 'screen_size': [1920, 1440], 'process_identity': identity}
    reader = NS(_h=1, read=lambda **k: UiStackSnap(names=names, ready=True,
        sampled_ts=time.time(), process_identity=identity),
        read_inventory_ui=lambda *a: copy.deepcopy(native))
    assert inventory_stack_supported(names) is (not extra)
    assert resolve_navigation(ClientGeometry((1440, 1920)), reader=reader, native_only=True).node == (
        'unknown' if extra else 'inventory')
