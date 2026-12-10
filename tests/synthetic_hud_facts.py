import copy
import json
import time
from pathlib import Path

from mm_assist.memory.readers import ui_stack


def install_hud(monkeypatch,visible=lambda:True,*,base=False):
    raw=json.loads((Path(__file__).parent/'fixtures/prefab_controls/hud_owner_20261207.json').read_text('utf8'))
    frame=raw['frame'];native={'profile':'hud','src':'unity_prefab','screen_size':[raw['width'],raw['height']],
        'fixture_adapter':'recorded_owner_with_declared_state_and_size','buttons':{},'identity':[]}
    for label,row in zip(('背包','選單','快捷鈕','鏡頭'),frame['icons']):
        native['buttons'][label]={'present':row['rect'] is not None,'usable':row['usable'],
            'rect':row['rect']['xywh'] if row['rect'] else None,'control':int(row['button'],16)}
        native['identity']+=[int(row['address'],16),int(row['button'],16)]
    factory=ui_stack.shared_ui_stack_reader
    class Reader:
        def __init__(self):self.base=factory() if base else None;self.identity=raw['identity']
        @property
        def _h(self):return 1 if visible() else getattr(self.base,'_h',0)
        def __getattr__(self,key):return getattr(self.base,key)
        def read(self,**kwargs):
            snap=copy.deepcopy(self.base.read(**kwargs)) if self.base else ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],ready=True)
            if visible():
                self.identity=snap.process_identity or raw['identity']
                snap.process_identity=self.identity;snap.sampled_ts=time.time()
            return snap
        def read_hud_ui(self,width,height):
            if not visible():return None
            data=copy.deepcopy(native);sx,sy=width/raw['width'],height/raw['height']
            for hit in data['buttons'].values():
                if hit['rect'] is not None:
                    x,y,w,h=hit['rect'];hit['rect']=[x*sx,y*sy,w*sx,h*sy]
            return {**data,'screen_size':[width,height],'process_identity':self.identity,'game_pid':self.identity['pid']}
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    return native
