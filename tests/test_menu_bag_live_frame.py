from mm_assist.life_execute import ui_nav
from test_menu_claim_live_frame import _native_menu


def test_recorded_menu_inventory_button_uses_native_position():
    frame, native = _native_menu()
    edge = ui_nav.path_edges('system_menu','inventory')[0]
    xy = ui_nav.locate_edge(edge,frame,memory_view=native)
    assert xy == (1453,266)


def test_unusable_native_inventory_button_does_not_fall_back():
    frame, native = _native_menu()
    native['buttons']['背包']['usable'] = False
    edge = ui_nav.path_edges('system_menu','inventory')[0]
    assert ui_nav.locate_edge(edge,frame,memory_view=native) is None
