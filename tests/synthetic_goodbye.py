from types import SimpleNamespace as NS

from mm_assist.life_execute import repair_dialog
from mm_assist.perception import game_frame
from mm_assist.platform.window import WindowInfo


def install_goodbye(monkeypatch, shown=lambda: True, *, size=(1920, 1440)):
    win = WindowInfo(123, 'declared-goodbye', 0, 0, *size)
    view = {'profile': 'npc_goodbye', 'src': 'unity_prefab', 'present': True,
            'screen_size': list(size), 'owner_kind': 'current_npc_goodbye_dialogue',
            'buttons': {'關閉告別對話': {'present': True, 'usable': True, 'rect': [0, 0, *size]}}}
    original = repair_dialog._repair_control_view
    def read(window, *args, **kwargs):
        profile = args[0] if args else kwargs.get('profile')
        return (view if shown() else None) if profile == 'npc_goodbye' else original(window, *args, **kwargs)
    monkeypatch.setattr(repair_dialog, '_repair_control_view', read)
    monkeypatch.setattr(game_frame, 'get_frame', lambda: NS(to_window=lambda: win))
    monkeypatch.setattr(repair_dialog, 'refresh_window', lambda window: window)
    return view
