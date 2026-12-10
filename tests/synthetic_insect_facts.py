import copy
import json
from pathlib import Path

from mm_assist.memory.readers.item_card_ui import _item_names

FOLDER = Path(__file__).parent / 'fixtures'


def card(mat, xy=(746, 968), size=(1920, 1431)):
    fact = json.loads((FOLDER / 'prefab_controls/sap_item_card_20261206.json').read_text('utf8'))['fact']
    sheet, = [key for key, value in _item_names()[0].items() if value == mat]
    fact.update(item_name=mat, item_sheet_id=sheet, screen_size=list(size))
    fact['buttons'] = {'獲得方法': {'present': True, 'usable': True,
                                   'rect': [xy[0]-20, xy[1]-10, 40, 20]}}
    return fact


def obtain(mat, xy=(1200, 344), size=(1920, 1431)):
    return {'profile': 'obtain', 'item_name': mat, 'screen_size': list(size),
            'identity': [0x10000, 0x20000, 0x30000, 1, 0x40000],
            'item_identity': [0x50000, 0x60000],
            'buttons': {'昆蟲採集': {'present': True, 'usable': True,
                                   'rect': [xy[0]-20, xy[1]-10, 40, 20]}}}


def recipe(mat):
    name = 'craft_recipe' if mat == '獨角仙' else 'firefly_recipe'
    return copy.deepcopy(json.loads((FOLDER / 'mmml_controls' / (name + '.json')).read_text('utf8'))['fact'])


def recipe_material(mat, xy, size):
    fact = recipe(mat)
    width, height = fact['screen_size']
    x, y = xy[0]*width/size[0], xy[1]*height/size[1]
    fact['buttons']['材料:' + mat] = {'present': True, 'usable': True,
                                      'rect': [x-20, y-10, 40, 20]}
    return fact
