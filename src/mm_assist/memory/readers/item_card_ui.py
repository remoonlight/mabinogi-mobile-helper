import json
import hashlib
import struct
import time
from functools import lru_cache

from mm_assist.knowledge_paths import ROOT
from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects,_ui_instances,_card_layout,_nearby_button,_card_close_button


@lru_cache(maxsize=1)
def _item_names():
    names={};files={}
    for file in ('altering_process_catalog.json','craft_recipes.json'):
        content=(ROOT/'knowledge/items'/file).read_bytes()
        files[file]=hashlib.sha256(content).hexdigest();data=json.loads(content)
        recipes=data.get('recipes',[]) or [row for rows in data['by_facility'].values() for row in rows]
        for recipe in recipes:
            for item in recipe.get('ingredients',[]):
                if item.get('kind','consumable')=='consumable' and item.get('sheet_id') and item.get('name'):
                    names.setdefault(item['sheet_id'],set()).add(item['name'])
    return {key:next(iter(values)) for key,values in names.items() if len(values)==1},files


def read_item_card(handle,ga,uiapi_rva,width,height,*,budget_s=.18,diagnostics=None):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        stacking,instances=_ui_instances(o,resolve_klass(handle,ga,uiapi_rva))
        parents=set(instances)-{'DetailCardUIInstance'}
        if parents not in ({'CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance','AlteringPanelPopupUIInstance'},
                {'AlteringFacilityPopupUIInstance','AlteringPanelPopupUIInstance'},
                {'CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance','CraftingPanelPopupUIInstance'},
                {'CraftingFacilityPopupUIInstance','CraftingPanelPopupUIInstance'},
                {'EquipmentInventoryUIInstance'}):raise ValueError('item card parents')
        detail=instances['DetailCardUIInstance']
        info,control,layout,text,title=_card_layout(o,detail)
        kind=o.name(info)
        if kind in ('ConsumableCardUIInfo','ConsumableBundleCardUIInfo') and parents=={'EquipmentInventoryUIInstance'}:
            sheet=o.integer(o.field(info,'<Key>k__BackingField'))
        else:
            o.typed(info,'ConsumableShortCutCountPreviewCardUIInfo')
            blueprint=o.link(info,'<Blueprint>k__BackingField','ConsumablePreviewBlueprint')
            sheet=o.integer(o.field(blueprint,'<SheetId>k__BackingField'))
        names,catalogs=_item_names()
        if names.get(sheet)!=title:raise ValueError('item card model/title')
        context=o.link(detail,'cardContext')
        checker=o.link(context,'UpdateChecker','DetailCardUIComponentUpdateChecker')
        if o.flag(o.field(checker,'isDirty')):raise ValueError('item card dirty')
        buttons=_nearby_button(o,layout,width,height,caption='獲得方法')
        buttons.update(_card_close_button(o,detail,width,height))
        if not snapshot.validate(diagnostics):return None
        return {'profile':'item_card','src':'unity_prefab','item_name':title,'item_sheet_id':sheet,
                'screen_size':[width,height],'buttons':buttons,'catalog_files':catalogs,
                'identity':[stacking,detail,control,info,text]}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None
