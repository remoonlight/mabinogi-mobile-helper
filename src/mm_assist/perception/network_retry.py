WAIT_S = 5.0


def observe_network_retry(frame,win):
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader
    from mm_assist.perception.process_sense import _memory_facility_button
    from mm_assist.life_plan.game_stop import FrameUnavailable, native_read_error
    diagnostic={}
    view=shared_ui_stack_reader().read_network_ui(win.width,win.height,diagnostics=diagnostic)
    if view is None:
        raise native_read_error('network dialog native read unavailable: ',diagnostic.get('error','unknown'))
    if not view['present']:return None
    hit=_memory_facility_button(None,view,'重新嘗試','',client_size=(win.width,win.height))
    if not hit['ok']:raise FrameUnavailable('network retry button unavailable: '+hit.get('error','unknown'))
    return tuple(hit['click_client'])
