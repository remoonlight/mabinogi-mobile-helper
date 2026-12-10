import json
import time
from pathlib import Path

from mm_assist.memory.readers import ui_stack


def add_end_keyword(native):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/keyword_active_20261207.json').read_text('utf8'))['fact']
    x,y,w,h=source['buttons']['結束對話']['rect'];vw,vh=source['screen_size'];sw,sh=native['screen_size']
    native['models'].append('結束對話')
    native['buttons']['結束對話']={'present':True,'usable':True,'rect':[x*sw/vw,y*sh/vh,w*sw/vw,h*sh/vh]}
    native['fixture_adapter']='declared_owner_and_availability_with_historical_MMML_end_geometry'
    return native


def install_keywords(monkeypatch, shown=lambda: True, names=lambda: ['HudUIStepState'], *, end=False):
    identity = {'pid': 77, 'birth': 'synthetic-npc-keywords'}
    native = {'profile': 'npc_keywords', 'present': True, 'game_pid': 77,
              'process_identity': identity,
              'identity': [0x10000, 0x20000, 0x30000, 0x40000, 0x50000, 1, 0x60000],
              'models': ['修理', '特化'], 'screen_size': [1920, 1440],
              'buttons': {'修理': {'present': True, 'usable': True, 'rect': [1000, 600, 100, 40]}}}
    if end:add_end_keyword(native)
    class Reader:
        def read(self, **kwargs):
            current = list(names())
            return ui_stack.UiStackSnap(names=current, ready=True, empty_confirmed=not current,
                sampled_ts=time.time(), process_identity=identity)
        def read_dialogue_ui(self):
            return native if shown() else None
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', Reader)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda _: 77)
    return native
