import time
from types import SimpleNamespace

import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import ui_logic, ui_recover
from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot, PlanItem
from mm_assist.platform.window import WindowInfo
from native_geometry import recorded_geometry
from mm_assist.memory.readers.ui_stack import UiStackSnap


def frame(name):
    return recorded_geometry(ROOT / 'tests/fixtures/process_stance' / name)


def stack_reader(names=(), ready=True):
    return SimpleNamespace(read=lambda **kw: UiStackSnap(names=list(names), ready=ready,
        empty_confirmed=not names, sampled_ts=time.time()))




def test_failed_map_reaches_real_pump_recovery_then_continues_same_item(monkeypatch):
    controller.reset_controller_for_tests()
    bar_ui.reset_pump_settle()
    item = PlanItem('p1', 'feed', '投料 布料+', facility='cloth', recipe='布料+')
    following = PlanItem('p2', 'gather', '下一项')
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **kw: [item, following])
    images = [frame('input_page_timeout_20261012T200720Z.png'),
              frame('map_open_stale_point.png')]
    from test_repair_stall import reader as recorded_map_reader
    from synthetic_hud_facts import install_hud
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',
        lambda: recorded_map_reader(native_map=True) if len(images)==2 else stack_reader())
    install_hud(monkeypatch, lambda: len(images)==1, base=True)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client', lambda win: images[0])
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',
        lambda: SimpleNamespace(stp=0, fresh=True, timestamp=time.time()))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    calls = []
    def escape():
        calls.append('esc')
        images.pop(0)
    real_recover = ui_recover.recover_once
    monkeypatch.setattr(ui_recover, 'recover_once',
        lambda *a, **kw: real_recover(*a, **kw, press_esc=escape, sleep_fn=lambda _: None))
    def execute(actual, **kw):
        calls.append(actual.id)
        return (ExecuteResult(False, 'nav_verify_timeout') if len(images) == 2
                else ExecuteResult(True, 'done'))
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    monkeypatch.setattr('mm_assist.platform.window.refresh_window', lambda win: win)
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=1000)
    try:
        bar_ui.pump_life_once(None, WindowInfo(7, 'offline', 0, 0, 1920, 1440))
        assert calls == ['p1', 'esc', 'p1']
        assert controller.get_controller().current == following
        assert bar_ui._RECOVERY_COUNT == 1
    finally:
        controller.reset_controller_for_tests()
        bar_ui.reset_pump_settle()


@pytest.mark.parametrize('case', ['missing_native', 'unready', 'blocked', 'extra_layer'])
def test_missing_native_map_never_promotes_stack_to_map(case):
    image = frame('input_page_timeout_20261012T200720Z.png')
    names, ready = ('TutorialTooltipUIState',), True
    if case == 'unready': ready = False
    if case == 'blocked': names += ('ClickShieldUIState',)
    if case == 'extra_layer': names += ('EquipmentRepairUIInstance',)
    where = ui_logic.resolve_navigation(image, reader=stack_reader(names, ready))
    assert not where.node.startswith('map')
