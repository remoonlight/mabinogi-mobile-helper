import importlib.util
from mm_assist.perception.scene import SceneMonitor


def test_retired_menu_image_api_has_no_production_entry():
    assert importlib.util.find_spec('mm_assist.perception.menu_icons') is None
    assert not hasattr(SceneMonitor,'_maybe_refresh_menu_nav')


