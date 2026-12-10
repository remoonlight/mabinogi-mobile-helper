"""Finished reserves from the observed recipe catalogs; no game IO."""
from collections import Counter
from functools import lru_cache
import json

from mm_assist.config import ROOT

MOUNTAIN_COUNT = 40
MOUNTAIN_NAME = '高級混合強化秘藥(山崩)'
FOOD_GOALS={'南瓜湯':8,'綠茶可麗餅蛋糕':6,'咖哩飯':4}
FOOD_PROCESSING=('飯','乾燥茶葉','鮮奶油','麵粉','泡水的米')
CRYSTAL_VARIANTS={'光輝結晶':'幽靈螢火蟲','火苗結晶':'夕陽蝴蝶','冰霜結晶':'白霜金龜子',
                  '電氣結晶':'落葉蛾','封印結晶':'黃昏蜻蜓'}
RESERVE_GOALS = {MOUNTAIN_NAME: MOUNTAIN_COUNT, '卓越繃帶': 100,**FOOD_GOALS}


@lru_cache(maxsize=1)
def observed_recipes() -> dict[str, dict]:
    data = json.loads((ROOT / 'knowledge/items/mountain_elixir_materials.json').read_text('utf-8'))
    recipes = {row['name']: row for row in data['steps']}
    if len(recipes) != len(data['steps']):
        raise ValueError('ambiguous mountain recipe')
    crafting = json.loads((ROOT / 'knowledge/items/craft_recipes.json').read_text('utf-8'))
    for name in ('卓越繃帶',*FOOD_GOALS):
        recipe, = (row for row in crafting['recipes'] if row['display_name'] == name)
        output, = (row for row in recipe['consumable_results'] if row['name'] == name)
        recipes[name] = {'name': name, 'kind': 'CraftingRecipe',
            'output_n': output['amount'], 'ingredients': recipe['ingredients']}
    processing = json.loads((ROOT / 'knowledge/items/altering_process_catalog.json').read_text('utf-8'))
    for name, facility in (('高級布料+', 'cloth'), ('傷痕花粉末', 'medicine'),
            *((name,'medicine') for name in CRYSTAL_VARIANTS),
            *((name,'food') for name in FOOD_PROCESSING)):
        row, = (row for row in processing['recipes'] if row['result_name'] == name
                and (name not in CRYSTAL_VARIANTS or row['variant_hint']==CRYSTAL_VARIANTS[name]))
        recipes[name] = {'name': name, 'kind': 'Altering', 'facility': facility,
            'output_n': row['result_amount'], 'ingredients': row['ingredients']}
    for row in recipes.values():
        if row['output_n'] <= 0 or any(i['amount'] <= 0 for i in row['ingredients']):
            raise ValueError('invalid mountain recipe quantity')
    return recipes


def _crafting_targets(goals: dict[str, int], have: dict[str, int] | None) -> dict[str, int]:
    """Deduct crafted stock, aggregate shared demand, and stop at processing."""
    recipes = observed_recipes()
    order = []
    visited = set()
    active = set()

    def visit(name):
        row = recipes.get(name)
        if row is None or row['kind'] != 'CraftingRecipe' or name in visited:
            return
        if name in active:
            raise ValueError('mountain recipe cycle')
        active.add(name)
        for ingredient in row['ingredients']:
            visit(ingredient['name'])
        active.remove(name)
        visited.add(name)
        order.append(name)

    for name in goals:
        visit(name)
    demand = Counter(goals)
    stock = {name: max(0, int(qty)) for name, qty in (have or {}).items()}
    for name in reversed(order):
        row = recipes[name]
        short = max(0, demand[name] - stock.get(name, 0))
        batches = (short + row['output_n'] - 1) // row['output_n']
        for ingredient in row['ingredients']:
            demand[ingredient['name']] += batches * ingredient['amount']
    targets = {}
    for name, amount in demand.items():
        if name in visited or amount <= 0:
            continue
        row = recipes.get(name)
        if row is not None and stock.get(name, 0) < amount:
            got = stock.get(name, 0)
            amount = got + ((amount - got + row['output_n'] - 1) // row['output_n']) * row['output_n']
        targets[name] = amount
    return targets


def mountain_targets(count: int = MOUNTAIN_COUNT, *, have: dict[str, int] | None = None) -> dict[str, int]:
    if count < 0:
        raise ValueError('negative mountain count')
    return _crafting_targets({MOUNTAIN_NAME: int(count)}, have)


def reserve_targets(*, have: dict[str, int] | None = None) -> dict[str, int]:
    return _crafting_targets(RESERVE_GOALS, have)
