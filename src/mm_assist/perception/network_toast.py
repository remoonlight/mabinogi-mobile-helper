POLL_INTERVAL_S = 2.0
TAG = 'SystemAlert.NetworkJitterAlertUI'


def read_alert_windows(win=None,*,stop=False):
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader
    from mm_assist.memory.process import pid_from_hwnd
    from mm_assist.life_plan.game_stop import FrameUnavailable, native_read_error
    diagnostic={}
    reader=shared_ui_stack_reader()
    fact=(reader.read_stop_ui if stop else reader.read_mmml_windows)(diagnostics=diagnostic)
    if fact is None:
        raise native_read_error('network warning native read unavailable: ',diagnostic.get('error','unknown'))
    if (fact.get('profile')!=('system_alerts' if stop else 'mmml_windows') or fact.get('error') or fact.get('diagnostic_only')
            or not fact.get('process_identity',{}).get('verified')
            or fact.get('game_pid')!=fact['process_identity'].get('pid')
            or win is not None and pid_from_hwnd(win.hwnd)!=fact.get('game_pid')):
        raise FrameUnavailable('network warning process binding')
    rows=fact.get('windows')
    if not isinstance(rows,list) or any(type(r.get('visible')) is not bool for r in rows):
        raise FrameUnavailable('network warning visibility unavailable')
    return fact


def network_unstable(frame=None, *, win=None) -> bool:
    return any(row.get('root_tag')==TAG and row['visible'] for row in read_alert_windows(win)['windows'])
