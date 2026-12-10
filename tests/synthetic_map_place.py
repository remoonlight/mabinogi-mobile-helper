import copy
import json
from pathlib import Path
from mm_assist.memory.readers.ui_stack import selected_map_view


def declared_place(snap,win):
    path=Path(__file__).parent/'fixtures/prefab_controls/map_place_current_20261208.json'
    fact=copy.deepcopy(json.loads(path.read_text('utf8'))['samples'][0]['fact'])
    sx,sy=win.width/1920,win.height/1440
    def rect(value):return [v*(sx if i%2==0 else sy) for i,v in enumerate(value)]
    fact.update(fixture_adapter='declared_owner_and_client_for_captured_place_geometry',
        process_identity=copy.deepcopy(snap.process_identity),game_pid=snap.process_identity['pid'],
        map_identity=list(snap.map_identity),selected_map_view=selected_map_view(snap.map_view),
        screen_size=[win.width,win.height])
    fact['identity'][1:4]=fact['map_identity']
    fact['rectangles']=[rect(r) for r in fact['rectangles']]
    fact['viewport']=rect(fact['viewport']);fact['pan']['area']=rect(fact['pan']['area'])
    fact['pan']['blockers']=[rect(r) for r in fact['pan']['blockers']]
    fact['buttons']['杜巴頓']['rect']=rect(fact['buttons']['杜巴頓']['rect'])
    return fact
