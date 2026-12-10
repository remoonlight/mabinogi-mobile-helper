from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.life_execute.ui_logic import UiWhere
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers.mmml_ui import select_buttons

FIX = Path(__file__).parent / 'fixtures'
CRAFT_EDGE_ID = 'system_menu_craft_craft_hub'
EVIDENCE_CLICK = (1573, 266)


def _native_menu():
    render = json.loads((FIX / 'mmml_controls/menu.json').read_text('utf8'))['fact']['render']
    render['multiple_roots'] = True
    native = select_buttons(render)
    assert native is not None
    native['profile'] = 'menu'
    return ClientGeometry((1440, 1920)), native


def _craft_from_graph():
    ui_nav._graph.cache_clear()
    hops = ui_nav.path_edges('system_menu', 'craft_hub') or []
    return next(edge for edge in hops if edge.get('id') == CRAFT_EDGE_ID)


def _ensure_from_menu(frame, clicks, native_view=None):
    def resolve(_frame):
        if clicks:
            return UiWhere('craft_hub', 1, 0, None, 'direct+mem',
                stack_names=('CraftingHubPopupUIInstance',), stack_ready=True,
                stack_sampled_ts=time.time())
        return UiWhere('system_menu', 1, 0, None, 'direct+mem',
            stack_names=('SideNavigationUIInstance', 'SideNavigationUIState'),
            stack_ready=True, stack_sampled_ts=time.time(), mmml_view=native_view)

    def click(x, y):
        clicks.append((int(x), int(y)))
        return True

    return ui_nav.ensure_node('craft_hub', grab=lambda: frame, click=click,
        sleep_fn=lambda _seconds: None, resolve=resolve)


@pytest.fixture(autouse=True)
def _reset_nav(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('native menu requested image matching')
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    ui_nav.reset_edge_memo_for_tests()
    ui_nav._graph.cache_clear()
    yield
    ui_nav.reset_edge_memo_for_tests()
    ui_nav._graph.cache_clear()


def test_menu_without_native_fact_refuses_input(monkeypatch):
    frame, _ = _native_menu()
    edge = _craft_from_graph()
    assert ui_nav.locate_edge(edge, frame) is None
    monkeypatch.setattr(ui_nav, 'path_edges', lambda *args, **kwargs: [edge])
    clicks = []
    result = _ensure_from_menu(frame, clicks)
    assert not clicks
    assert result.ok is False
    assert '製作' in str(result.message or result.status)


def test_graph_craft_uses_recorded_native_button_and_reaches_hub():
    frame, native = _native_menu()
    edge = _craft_from_graph()
    assert edge['trigger']['label'] == '製作'
    xy = ui_nav.locate_edge(edge, frame, memory_view=native)
    assert xy is not None
    assert abs(xy[0] - EVIDENCE_CLICK[0]) < 1
    assert abs(xy[1] - EVIDENCE_CLICK[1]) < 1
    clicks = []
    result = _ensure_from_menu(frame, clicks, native)
    assert result.ok
    assert clicks == [xy]


def test_offline_menu_ignores_foreign_watch_feed_but_explicit_feed_still_works(tmp_path, monkeypatch):
    from mm_assist import config
    from mm_assist.perception import state_ui
    from mm_assist.life_execute.ui_act import stack_has_common_popup

    foreign_root = tmp_path / 'foreign_watch'
    path = state_ui.state_ui_path(foreign_root)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'ts_unix': time.time(), 'pid': 123,
        'ui_stack_names': ['ButtonCommonPopupInstance'],
        'ui_stack': 'ButtonCommonPopupInstance', 'ui_stack_ready': True}), encoding='utf8')
    monkeypatch.setattr(config, 'ROOT', foreign_root)
    monkeypatch.setattr(state_ui, '_pid_alive', lambda pid: pid == 123)
    explicit = state_ui.read_state_ui(root=foreign_root)
    assert explicit is not None and explicit.fresh and explicit.pid_alive
    assert stack_has_common_popup(names=explicit.raw['ui_stack_names'])
    assert not stack_has_common_popup()
    frame, native = _native_menu()
    clicks = []
    result = _ensure_from_menu(frame, clicks, native)
    assert result.ok and clicks == [EVIDENCE_CLICK]
