"""生活加工配方与材料数量。"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json

from mm_assist.config import ROOT

from mm_assist.life_plan.types import FacilityId

OUTPUT_PER_BATCH = 3
RETIRED_ITEMS = frozenset({'魔力起爆劑', '蘊含魔力的石頭', '閃閃發亮的苔蘚'})
LEGACY_QUEUE_OUTPUTS: dict[str, tuple[FacilityId, int]] = {'魔力起爆劑': ('medicine', 10)}


@dataclass(frozen=True)
class Recipe:
    facility: FacilityId
    output: str
    output_n: int
    inputs: dict[str, int]


RECIPES: dict[str, Recipe] = {
    "鐵錠": Recipe("metal", "鐵錠", 3, {"鐵礦石": 10}),
    "鋼錠": Recipe("metal", "鋼錠", 3, {"鐵錠": 3, "煤炭": 4}),
    "合金鋼錠": Recipe("metal", "合金鋼錠", 3, {"鋼錠": 3, "銅礦石": 15, "煤炭": 8}),
    "木材": Recipe("wood", "木材", 3, {"原木": 10}),
    "木材+": Recipe("wood", "木材+", 3, {"木材": 3, "樹液": 4}),
    "高級木材": Recipe("wood", "高級木材", 3, {"木材+": 3, "高級原木": 15, "樹液": 8}),
    "布料": Recipe("cloth", "布料", 3, {"羊毛": 10}),
    "布料+": Recipe("cloth", "布料+", 3, {"布料": 3, "羊毛": 4}),
    "高級布料": Recipe("cloth", "高級布料", 3, {"布料+": 3, "高級羊毛": 15, "羊毛": 8}),
}

from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS, FOOD_PROCESSING, observed_recipes

for _name in ('高級布料+', '傷痕花粉末', '淨淨蘑菇孢子', '淨淨蘑菇汁液',
              '增幅蘑菇孢子', '咻咻蘑菇孢子', '咻咻蘑菇汁液', '增幅蘑菇汁液',
              *CRYSTAL_VARIANTS, *FOOD_PROCESSING):
    _row=observed_recipes()[_name]
    RECIPES[_name]=Recipe(_row.get('facility','medicine'),_name,_row['output_n'],{i['name']:i['amount'] for i in _row['ingredients']})

FEED_ORDER: dict[FacilityId, tuple[str, ...]] = {
    "metal": ("合金鋼錠", "鋼錠", "鐵錠"),
    "wood": ("高級木材", "木材+", "木材"),
    "cloth": ("高級布料+", "高級布料", "布料+", "布料"),
    "medicine": ("淨淨蘑菇汁液", "增幅蘑菇汁液", "咻咻蘑菇汁液",
                 "傷痕花粉末", "淨淨蘑菇孢子", "增幅蘑菇孢子", "咻咻蘑菇孢子",*CRYSTAL_VARIANTS),
    "food": FOOD_PROCESSING,
}
GATHER_NODE: dict[str, tuple[str, str]] = {
    "鐵礦石": ("採礦", "鐵礦脈"),
    "銅礦石": ("採礦", "銅礦脈"),
    "煤炭": ("採礦", "煤炭礦脈"),
    "原木": ("伐木", "樹木"),
    "樹液": ("加工详情", "樹液"),
    "高級原木": ("伐木", "成材樹"),
    "羊毛": ("剪羊毛", "羊"),
    "高級羊毛": ("剪羊毛", "捲毛羊"),
    "高級羊毛+": ("加工详情", "高級羊毛+"),
    "黏土": ("加工详情", "黏土"),
    "魔力藥草": ("採集藥草", "魔力藥草"),
    "淨淨蘑菇": ("採集藥草", "淨淨蘑菇"),
    "增幅蘑菇": ("採集藥草", "增幅蘑菇"),
    "咻咻蘑菇": ("採集藥草", "咻咻蘑菇"),
    "箭花": ("採集藥草", "箭花"),
    "血紅藥草": ("採集藥草", "血紅藥草"),
    "傷痕花": ("採集藥草", "傷痕花"),
    "滴答螢火蟲": ("昆蟲採集", "獲得方法"),
    "獨角仙": ("昆蟲採集", "獲得方法"),
    "裝水的瓶子": ("日常採集", "水井"),
    "小麥": ("收割", "小麥"),
    "稻米": ("收割", "稻米"),
    "馬鈴薯": ("鋤地", "馬鈴薯"),
    "洋蔥": ("鋤地", "洋蔥"),
    "南瓜": ("鋤地", "南瓜"),
    **{name: ("加工详情", name) for name in ("茶葉", "雞蛋", "牛奶")},
    **{name: ("昆蟲採集", "獲得方法") for name in CRYSTAL_VARIANTS.values()},
}

OBTAIN_RESOURCE_NAMES = {'樹液': '樹木', '茶葉': '茶樹', '雞蛋': '巢穴', '牛奶': '乳牛', '白霜金龜子': '冰冷的光群',
                         '幽靈螢火蟲': '寧靜的光群', '夕陽蝴蝶': '溫暖的光群', '落葉蛾': '荒蕪的昆蟲群'}

PROCESS_GATHER_SOURCES = {
    "高級羊毛+": ("cloth", "高級布料+"),
    "黏土": ("medicine", "光輝結晶"),
    "茶葉": ("food", "乾燥茶葉"),
    "雞蛋": ("food", "鮮奶油"),
    "牛奶": ("food", "鮮奶油"),
    **{mat: ("medicine", recipe) for recipe, mat in CRYSTAL_VARIANTS.items()},
}

CHAIN_RAWS: dict[FacilityId, frozenset[str]] = {
    "metal": frozenset({"鐵礦石", "銅礦石", "煤炭"}),
    "wood": frozenset({"原木", "樹液", "高級原木"}),
    "cloth": frozenset({"羊毛", "高級羊毛"}),
    "medicine": frozenset({"淨淨蘑菇", "增幅蘑菇", "咻咻蘑菇", "傷痕花", "裝水的瓶子"}),
    "food": frozenset({'裝水的瓶子', '茶葉', '雞蛋', '牛奶', '小麥', '稻米'}),
}
FILL_FROM: dict[str, tuple[str, int]] = {"裝水的瓶子": ("空瓶", 1)}
GATHER_CLICK_YIELD: dict[str, int] = {"裝水的瓶子": 2, "魔力藥草": 8}


def gather_click_yield(mat: str) -> int | None:
    return GATHER_CLICK_YIELD.get(mat)


WIRED_GATHER_DETAILS: frozenset[str] = frozenset(d for _m, (_s, d) in GATHER_NODE.items())

SKILL_GATHER: tuple[tuple[str, str], ...] = (
    ("收割", "黃豆"),
    ("鋤地", "防風草"),
    ("日常採集", "蜘蛛網"),
    ("伐木", "甲胄樹"),
    ("採礦", "白銅礦脈"),
    ("採集藥草", "淨淨蘑菇"),
    ("剪羊毛", "捲毛羊"),
    ("昆蟲採集", "冰冷的光群"),
)

TRAINING_UPGRADES: dict[str, tuple[tuple[int, str], ...]] = {
    '日常採集': ((20, '蜘蛛絲團'),),
    '伐木': ((25, '幽暮樹'), (30, '雷擊樹')),
    '採礦': ((25, '銀礦脈'), (30, '隕鐵礦脈')),
    '採集藥草': ((20, '傷痕花'), (25, '增幅蘑菇'), (30, '柔柔蘑菇')),
    '剪羊毛': ((25, '烏雲羊'), (30, '雲絮羊')),
    '昆蟲採集': ((20, '荒蕪的昆蟲群'), (25, '荒涼的昆蟲群')),
    '收割': ((20, '稻米'),),
    '鋤地': ((20, '南瓜'),),
}

LIFE_TRAINING_GATHER = tuple(
    (skill, max(TRAINING_UPGRADES.get(skill, ()), default=(0, detail))[1])
    for skill, detail in SKILL_GATHER
)
LIFE_TRAINING_LEVEL_CAPS = {
    skill: 30 if skill == '日常採集' else 35 for skill, _ in LIFE_TRAINING_GATHER
}


def fishing_plan(item) -> bool:
    return item.kind == 'gather' and str(item.skill or '') in {'釣魚', '钓鱼', 'fish', 'fishing'}


SKILL_BAG_ITEM: dict[str, str] = {
    "甲胄樹": "原木",
}


def batches_for(need: int, per: int = OUTPUT_PER_BATCH) -> int:
    if need <= 0:
        return 0
    return (int(need) + per - 1) // per


def feed_registered(name: str) -> bool:
    """Only current processing recipes may enter the input pipeline."""
    return name in RECIPES


@lru_cache(maxsize=1)
def material_recipes() -> dict[str, Recipe]:
    """Known processing BOM for reserves, distinct from enabled feed recipes."""
    from mm_assist.life_plan.elixir_reserve import observed_recipes

    recipes = dict(RECIPES)
    for name, row in observed_recipes().items():
        if row['kind'] == 'Altering' and name not in recipes:
            recipes[name] = Recipe(row.get('facility', 'medicine'), name, row['output_n'],
                                   {i['name']: i['amount'] for i in row['ingredients']})
    return recipes


@lru_cache(maxsize=1)
def _queue_recipe_outputs():
    data=json.loads((ROOT/'knowledge/items/altering_process_catalog.json').read_text('utf8'))
    rows={}
    for row in data['recipes']:
        sid=row['altering_sheet_id']
        if (type(sid) is not int or sid<=0 or sid in rows or not row['display_name']
                or not row['result_name'] or type(row['result_amount']) is not int or row['result_amount']<=0):
            raise ValueError('invalid queue output catalog')
        rows[sid]=(row['display_name'],row['result_name'],row['result_amount'],row['facility_type'])
    return rows


def queue_output(recipe: str, *, sheet_id: int = 0, facility: str | None = None) -> tuple[str, int] | None:
    rows=_queue_recipe_outputs()
    if type(sheet_id) is not int or sheet_id<0:return None
    candidates=[rows[sheet_id]] if sheet_id in rows else [] if sheet_id else rows.values()
    facility_type={'metal':0,'wood':1,'cloth':2,'medicine':4,'food':5}.get(facility)
    matches={(name,amount) for display,name,amount,kind in candidates
             if recipe in (display,name) and (facility is None or kind==facility_type)}
    return next(iter(matches)) if len(matches)==1 else None


def _material_demand(have: dict[str, int], desired: dict[str, int]):
    recipes = material_recipes()
    order, visited, active = [], set(), set()

    def visit(name):
        if name in active:
            raise ValueError('material recipe cycle: ' + name)
        if name in visited:
            return
        active.add(name)
        rec = recipes.get(name)
        children = rec.inputs if rec is not None else {FILL_FROM[name][0]: FILL_FROM[name][1]} if name in FILL_FROM else {}
        for child in children:
            visit(child)
        active.remove(name)
        visited.add(name)
        order.append(name)

    for name in desired:
        visit(name)
    required = {name: max(0, int(amount)) for name, amount in desired.items()}
    missing = {}
    for name in reversed(order):
        amount = required.get(name, 0)
        if amount <= 0:
            continue
        short = max(0, amount - max(0, int(have.get(name, 0))))
        missing[name] = short
        rec = recipes.get(name)
        if rec is not None:
            batches = batches_for(short, rec.output_n)
            inputs = {mat: batches * qty for mat, qty in rec.inputs.items()}
        elif name in FILL_FROM:
            source, qty = FILL_FROM[name]
            inputs = {source: short * qty}
        else:
            inputs = {}
        for mat, qty in inputs.items():
            if qty:
                required[mat] = required.get(mat, 0) + qty
    return required, missing


def display_need_rows(
    have: dict[str, int], desired: dict[str, int]
) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    required, missing = _material_demand(have, desired)
    targets = [(name, int(have.get(name, 0)), int(want)) for name, want in desired.items()]
    gaps = [(name, int(have.get(name, 0)), missing.get(name, 0))
            for name in required if name not in desired and missing.get(name, 0) > 0]
    return targets, gaps


def display_need_totals(have: dict[str, int], desired: dict[str, int]) -> list[tuple[str, int, int]]:
    required, _ = _material_demand(have, desired)
    return [(name, int(have.get(name, 0)), amount) for name, amount in required.items()]


def explode_needs(have: dict[str, int], desired: dict[str, int]) -> dict[str, int]:
    _, missing = _material_demand(have, desired)
    recipes = material_recipes()
    return {name: short for name, short in missing.items() if short > 0 and name not in recipes}


def can_afford(recipe_name: str, have: dict[str, int]) -> bool:
    rec = RECIPES[recipe_name]
    return all(int(have.get(mat, 0) or 0) >= qty for mat, qty in rec.inputs.items())
