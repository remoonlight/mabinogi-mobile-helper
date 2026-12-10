import time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.config import AppConfig
from mm_assist.life_execute import repair_dialog, ui_logic, ui_nav
from mm_assist.memory.readers import inventory_ui, ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_inventory_close_native import close_memory, memory


def page(node, fact=None, names=()):
    return ui_logic.UiWhere(node, 0, 0, 0, 'declared-native-page', mmml_view=fact,
        stack_names=tuple(names), stack_ready=True, stack_sampled_ts=time.time())


@pytest.fixture
def scene(monkeypatch):
    s = NS(win=WindowInfo(0, 'declared', 0, 0, 1920, 1440), pages=[page('main_hud')],
           clicks=[], reads=[], grabs=0, released=0, advance=True, refused=False, guards=0, abort_at=0,
           stack_ready=True, stack_error='', stack_age=0, identity={'pid': 101, 'birth': 1, 'verified': True})
    frame = ClientGeometry((1440, 1920))
    def grab(*args, **kwargs):
        s.grabs += 1
        return s.win, frame
    def resolve(img, **kwargs):
        assert img is frame and kwargs == {'native_only': True}
        s.reads.append(s.pages[0].node)
        return s.pages[0]
    def click(win, x, y, **kwargs):
        s.clicks.append((win, x, y))
        if s.advance and not s.refused and len(s.pages) > 1:
            s.pages.pop(0)
        return not s.refused
    def guard():
        s.guards += 1
        if s.abort_at == s.guards:
            raise maps.AbortRequested('manual pause')
    def release(): s.released += 1
    def read(**kwargs):
        assert kwargs == {'force': True}
        return ui_stack.UiStackSnap(names=list(s.pages[0].stack_names), ready=s.stack_ready,
            error=s.stack_error, sampled_ts=time.time()-s.stack_age, process_identity=s.identity)
    def forbidden(*args, **kwargs):
        pytest.fail('native page dismissal used OCR, image, Escape or calibrated coordinates')
    monkeypatch.setattr(maps, '_foreground_grab', grab)
    monkeypatch.setattr(maps, '_steal_focus_allowed', lambda: False)
    monkeypatch.setattr(maps, '_click', click)
    monkeypatch.setattr(maps.time, 'sleep', lambda _: None)
    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: NS(read=read))
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda hwnd: 101)
    monkeypatch.setattr(repair_dialog, 'click_skip_dialog', lambda *a, **k: False)
    monkeypatch.setattr(repair_dialog, 'find_end_dialog_btn', lambda *a, **k: None)
    monkeypatch.setattr('mm_assist.perception.network_retry.observe_network_retry', lambda *a: None)
    monkeypatch.setattr('mm_assist.nav.compat.check_abort', guard)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', release)
    monkeypatch.setattr('mm_assist.safety.input.press_escape', forbidden)
    for name in ('snap',):
        monkeypatch.setattr(maps, name, forbidden)
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    return s


def controls(profile, facility=''):
    return {'profile': profile, 'facility': facility, 'screen_size': [1920, 1440],
            'fixture_adapter': 'declared-page-controls-for-navigation-branch',
            'buttons': {label: {'present': True, 'usable': True, 'rect': rect}
                for label, rect in [('關閉', [1824, 20, 76, 76]),
                                    ('返回', [20, 20, 76, 76]), ('加工', [10, 300, 100, 60])]}}


def test_inventory_close_consumes_real_reader_geometry(scene, close_memory):
    s = scene
    fact = inventory_ui.read_inventory(1, 1, 1, 1920, 1440, budget_s=2)
    assert fact['buttons']['關閉']['usable']
    s.pages = [page('inventory', fact), page('main_hud')]
    assert maps.dismiss_pre_map_blockers(AppConfig(), s.win) == s.win
    assert s.clicks == [(s.win, 1862, 58)] and s.reads == ['inventory', 'main_hud']
    assert s.grabs == 2 and s.released == 2


@pytest.mark.parametrize('node', ['craft_hub', 'craft_shell', 'craft_make', 'craft_quick', 'craft_alchemy'])
def test_craft_tabs_follow_registered_edges_to_hud_without_ocr(scene, node):
    s = scene
    s.pages = [page(node, controls('hub'))]
    if node not in {'craft_hub', 'craft_shell'}:
        s.pages.append(page('craft_hub', controls('hub')))
    s.pages.append(page('main_hud'))
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    expected = [(1862, 58)] if node in {'craft_hub', 'craft_shell'} else [(60, 330), (1862, 58)]
    assert [row[1:] for row in s.clicks] == expected
    assert s.reads[-1] == 'main_hud' and s.grabs == len(expected) + 1


def test_recipe_returns_through_facility_and_hub_with_fresh_geometry(scene):
    s = scene
    s.pages = [page('facility:wood:木柴', controls('recipe', 'wood')),
               page('facility:wood', controls(None, 'wood')),
               page('craft_hub', controls('hub')), page('main_hud')]
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert [row[1:] for row in s.clicks] == [(58, 58), (58, 58), (1862, 58)]
    assert s.reads == ['facility:wood:木柴', 'facility:wood', 'craft_hub', 'main_hud']


def test_craft_item_recipe_returns_each_parent_without_escape(scene):
    s = scene
    s.pages = [page('craft_item_recipe', controls('craft_recipe')),
               page('craft_items', controls('craft')), page('craft_make', controls('hub')),
               page('craft_hub', controls('hub')), page('main_hud')]
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert [row[1:] for row in s.clicks] == [(58, 58), (58, 58), (60, 330), (1862, 58)]
    assert s.grabs == len(s.reads) == 5


@pytest.mark.parametrize('node,names', [('main_hud', ()), ('map_continent', ('MapUIInstance',)),
    ('unknown', ('DialogueInteractionUIState',))])
def test_hud_map_and_current_unhandled_dialogue_need_no_ocr_or_click(scene, node, names):
    s = scene
    s.pages = [page(node, names=names)]
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert s.clicks == [] and s.grabs == len(s.reads) == 1


@pytest.mark.parametrize('fault', ['missing', 'disabled', 'diagnostic', 'invalid_rect'])
def test_native_page_without_available_button_never_uses_old_ocr_coordinates(scene, fault):
    s = scene
    fact = controls('inventory')
    if fault == 'missing': fact = None
    elif fault == 'disabled': fact['buttons']['關閉']['usable'] = False
    elif fault == 'diagnostic': fact['diagnostic_only'] = True
    else: fact['buttons']['關閉']['rect'] = [-10, 20, 40, 40]
    s.pages = [page('inventory', fact)]
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert s.clicks == [] and s.grabs == len(s.reads) == 1


def test_refused_page_close_never_repeats_or_reads_ocr(scene):
    s = scene
    s.pages, s.refused = [page('inventory', controls('inventory'))], True
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert len(s.clicks) == s.grabs == len(s.reads) == 1




@pytest.mark.parametrize('abort_at, clicks', [(1, 0), (2, 0), (3, 1)])
def test_pause_at_each_input_boundary_does_not_add_a_click(scene, abort_at, clicks):
    s = scene
    s.pages = [page('craft_hub', controls('hub'))]
    s.abort_at = abort_at
    with pytest.raises(maps.AbortRequested, match='manual pause'):
        maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert len(s.clicks) == clicks


def test_repeated_current_page_remains_within_original_eight_round_limit(scene):
    s = scene
    s.pages = [page('craft_hub', controls('hub'))]
    maps.dismiss_pre_map_blockers(AppConfig(), s.win)
    assert len(s.clicks) == len(s.reads) == s.grabs == 8
