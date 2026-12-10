from mm_assist.perception.process_sense import _memory_facility_button


def locate_props_tab(frame, *, root=None, memory_view=None):
    if not memory_view or memory_view.get('profile') != 'inventory':
        return None
    hit = _memory_facility_button(frame, memory_view, '分页:道具', '')
    return tuple(hit['click_client']) if hit and hit.get('ok') else None


def props_tab_selected(frame, *, root=None, memory_view=None):
    return (locate_props_tab(frame, memory_view=memory_view) is not None
            and type(memory_view.get('category')) is int and memory_view['category'] == 3)
