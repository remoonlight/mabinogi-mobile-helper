from pathlib import Path

RECIPE = '柔軟木材'
RECIPE_PAGE = f'facility:wood:{RECIPE}'
OBTAIN_PAGE = 'obtain_method:樹液'


def locate(frame, control: str, *, root: Path | None = None, memory_view=None) -> tuple[int, int] | None:
    if not getattr(frame, 'size', 0) or not memory_view:
        return None
    profile = memory_view.get('profile')
    facility = ''
    if control == 'recipe_choice' and profile is None and memory_view.get('facility') == 'wood':
        label, facility = RECIPE, 'wood'
    elif control == 'ingredient' and profile == 'recipe' and RECIPE in memory_view.get('texts', []):
        label, facility = '材料:樹液', 'wood'
    elif control == 'obtain_link' and profile == 'item_card' and memory_view.get('item_name') == '樹液':
        label = '獲得方法'
    elif control == 'woodcut' and profile == 'obtain' and memory_view.get('item_name') == '樹液':
        label = '伐木'
    else:
        return None
    from mm_assist.perception.process_sense import _memory_facility_button
    hit = _memory_facility_button(frame, memory_view, label, facility)
    return tuple(hit['click_client']) if hit['ok'] else None
