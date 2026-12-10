import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception.scene import SceneMonitor


@pytest.mark.parametrize('instance,method', [
    ('HudUIStepState','read_hud_ui'),
    ('ButtonCommonPopupInstance','read_network_ui'),
    ('LivingSkillUIInstance','read_skill_ui'),
    ('SideNavigationUIInstance','read_mmml_ui'),
])
def test_background_rechecks_the_current_reader_after_replacement(instance,method):
    names=[instance]
    if instance=='LivingSkillUIInstance':names.insert(0,'NewProfileUIInstance')
    if instance=='DetailCardUIInstance':names.insert(0,'EquipmentInventoryUIInstance')
    identity={'pid':123,'birth':456}
    snap=UiStackSnap(names=names,ready=True,sampled_ts=time.time(),process_identity=identity)
    native={'present':True,'process_identity':identity,'revision':1}
    reader=NS(read=lambda **kw:copy.deepcopy(snap))
    calls=[]
    def replacement(*args):
        calls.append('replacement')
        return {**native,'revision':2}
    def first(*args):
        calls.append('first')
        setattr(reader,method,replacement)
        return copy.deepcopy(native)
    setattr(reader,method,first)
    monitor=object.__new__(SceneMonitor)
    monitor._stack_reader=reader
    monitor._last_win=NS(hwnd=7,width=1920,height=1440)
    monitor._stack_reuse_started=None
    monitor._stack_reuse_n=0
    result=monitor._stack_snap()
    assert result.mmml_view is None
    assert calls==['first','replacement']


def test_changed_overlay_route_cannot_publish_the_previous_native_owner():
    identity={'pid':123,'birth':456}
    snap=UiStackSnap(names=['IngredientGuideUIInstance'],ready=True,
        sampled_ts=time.time(),process_identity=identity)
    native={'present':True,'process_identity':identity,'revision':1}
    calls=[]
    def guide(*args):
        calls.append('guide')
        snap.names=['QuickNavigatorUIInstance']
        return copy.deepcopy(native)
    def quick(*args):
        calls.append('quick')
        return {**native,'revision':2}
    monitor=object.__new__(SceneMonitor)
    monitor._stack_reader=NS(read=lambda **kw:snap,read_ingredient_guide_ui=guide,read_quick_navigator_ui=quick)
    monitor._last_win=NS(hwnd=7,width=1920,height=1440)
    monitor._stack_reuse_started=None
    monitor._stack_reuse_n=0
    result=monitor._stack_snap()
    assert result.mmml_view is None
    assert calls==['guide','quick']
