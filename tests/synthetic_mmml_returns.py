import copy
import json
from pathlib import Path


def with_return(view):
    view=copy.deepcopy(view)
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/parent_return_20261208.json').read_text('utf8'))
    button={'present':True,'usable':True,'rect':source['fact']['buttons']['返回']['rect']}
    view.setdefault('buttons',{})['返回']=button
    if 'named_buttons' in view:view['named_buttons']['返回']=button
    view['fixture_adapter']='declared_enabled_parent_return_for_navigation_and_dispatch_accounting'
    return view
