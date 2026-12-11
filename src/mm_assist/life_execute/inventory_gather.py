from mm_assist.memory.readers.ui_stack import sample_in_window
from mm_assist.life_execute.ui_logic import UiTarget
import time

from mm_assist.life_plan.types import ExecuteResult

_scroll_pending = {}


def execute_inventory_gather(cfg=None, win=None, *, mat, items=None, grab=None, do_click=None,
                             do_drag=None, resolve=None, sleep_fn=None, on_progress=None,
                             root=None, **kwargs):
    from mm_assist.life_execute.ui_act import click_spot, pump_aborted
    from mm_assist.life_execute.ui_logic import resolve_navigation, recognized_click_xy
    from mm_assist.life_execute.ui_nav import ensure_node
    from mm_assist.perception.process_sense import _memory_facility_button
    from mm_assist.safety.autofarm_gates import apply_stage_verify, stage_click
    from mm_assist.life_plan.controller import get_controller

    if grab is None and win is None:
        return ExecuteResult(False, 'need_context', '物品栏采集需要游戏窗')
    sleeper = sleep_fn or time.sleep
    resolver = resolve or (lambda frame: resolve_navigation(frame, native_only=True))
    owner = get_controller()
    ownership = (owner.life_started_at, owner.current, owner.running, owner.preparing)
    key = (owner.life_started_at, getattr(owner.current, 'id', None), getattr(win, 'hwnd', None), mat)
    stage = f'物品栏查找:{mat}:{key[:3]}'
    kwargs.pop('native_only', None)
    armed = do_click is None

    def cancelled():
        current = get_controller()
        return (pump_aborted() or current.paused
                or (current.life_started_at, current.current, current.running, current.preparing) != ownership)

    def frame():
        from mm_assist.life_plan.game_stop import sample_client
        return sample_client(win,grab=grab)

    def click(x, y):
        if do_click is not None:
            return do_click(x, y)
        from mm_assist.safety.input import click_client
        return click_client(win, x, y)

    def drag(x0, y0, x1, y1):
        if do_drag is not None:
            return do_drag(x0, y0, x1, y1)
        from mm_assist.safety.input import drag_client
        return drag_client(win, x0, y0, x1, y1, end_hold_s=.4)

    def read():
        for attempt in range(20):
            if cancelled():
                return None
            started = time.time()
            image = frame()
            where = resolver(image)
            stamp = getattr(where, 'stack_sampled_ts', 0) or 0
            native = getattr(where, 'mmml_view', None) or {}
            if cancelled():
                return None
            if (getattr(where, 'stack_ready', False) and sample_in_window(stamp, started, clock=time.time, inclusive_after=True)
                    and image is not None and native):
                return image, where, native
            if attempt < 19:
                sleeper(.1)
        return None

    def hit(sample, label):
        return recognized_click_xy(_memory_facility_button(sample[0], sample[2], label, ''))

    from mm_assist.safety.lease import production_input_scope
    with production_input_scope(armed):
        try:
            initial = read()
            if initial is None or initial[1].node not in {f'item_info:{mat}', f'obtain_method:{mat}'}:
                nav = ensure_node(UiTarget('inventory'), grab=frame, click=click, resolve=resolver,
                                  native_only=True, on_progress=on_progress, root=root, sleep_fn=sleep_fn)
                if not nav.ok:
                    return nav
            tab_attempted = False
            scroll_rechecks = 0
            for step in range(66):
                sample = read()
                if sample is None:
                    return ExecuteResult(False, 'cancel' if cancelled() else 'need_verify', '等待新鲜物品栏事实')
                image, where, native = sample
                if where.node == f'obtain_method:{mat}' and native.get('profile') == 'obtain' and native.get('item_name') == mat:
                    from mm_assist.life_execute.obtain_gather import execute_obtain_gather
                    apply_stage_verify(stage + ':獲得方法', True)
                    return execute_obtain_gather(cfg, win, mat=mat, items=items, grab=frame,
                        do_click=click, sleep_fn=sleep_fn, on_progress=on_progress, root=root,
                        obtain_open=True, resolve=resolver, **kwargs)
                if where.node == f'item_info:{mat}' and native.get('profile') == 'item_card' and native.get('item_name') == mat:
                    _scroll_pending.pop(key, None)
                    apply_stage_verify(stage + ':滚动', True)
                    apply_stage_verify(stage + ':物品', True)
                    label = '獲得方法'
                elif where.node == 'inventory' and native.get('profile') == 'inventory':
                    indices = [i for i, name in enumerate(native.get('models', [])) if name == mat]
                    if native.get('category') != 3:
                        if tab_attempted:
                            return ExecuteResult(False, 'need_verify', '道具分页尚未确认，不重发')
                        label = '分页:道具'
                    elif hit(sample, mat) is not None:
                        label = mat
                    else:
                        if not indices or not native.get('visible_indices') or not native.get('scroll_enabled'):
                            return ExecuteResult(False, 'item_not_visible', f'物品栏中未确认{mat}的可见位置或滚动依据')
                        pending = _scroll_pending.get(key)
                        if pending:
                            before, direction, sent_at = pending['positions'], pending['direction'], pending['sent_at']
                            after = native.get('positions', {})
                            common = before.keys() & after.keys()
                            if any(native.get(k) != pending[k] for k in ('identity', 'screen_size', 'category', 'models')):
                                if scroll_rechecks < 4:
                                    scroll_rechecks += 1
                                    sleeper(.25)
                                    continue
                                return ExecuteResult(False, 'item_scroll_unverified', '物品栏归属、尺寸或清单已变化，保留待验记录')
                            old, new = pending['visible_indices'], native['visible_indices']
                            advanced = (bool(old and new) and
                                        (min(new) > max(old) if direction == -1 else max(new) < min(old)))
                            moved = (getattr(where, 'stack_sampled_ts', 0) > sent_at
                                     and (any((after[n][1] - before[n][1]) * direction > 20 for n in common) or advanced))
                            if not moved:
                                if scroll_rechecks < 4:
                                    scroll_rechecks += 1
                                    sleeper(.25)
                                    continue
                                return ExecuteResult(False, 'item_scroll_unverified', '物品栏滚动尚未确认，不重发')
                            scroll_rechecks = 0
                            _scroll_pending.pop(key, None)
                            apply_stage_verify(stage + ':滚动', True)
                        direction = 1 if max(indices) < min(native['visible_indices']) else -1
                        if not (max(indices) < min(native['visible_indices']) or min(indices) > max(native['visible_indices'])):
                            return ExecuteResult(False, 'item_not_visible', '目标被裁切或未绑定，不猜测滚动方向')
                        sleeper(.25)
                        fresh = read()
                        if fresh is None or fresh[2] != native:
                            return ExecuteResult(False, 'item_list_moving', '物品栏未停稳，不滚动')
                        vx, vy, vw, vh = native['viewport']
                        x = round(vx + vw / 2)
                        y0, y1 = (round(vy + vh * f) for f in ((.25, .75) if direction == 1 else (.75, .25)))
                        if not native.get('positions') or vh < 80 or vw < 40:
                            return ExecuteResult(False, 'need_verify', '缺少物品栏可见控件依据')
                        def send_drag(*_):
                            _scroll_pending[key] = {k: native[k] for k in
                                ('positions', 'identity', 'screen_size', 'category', 'models', 'visible_indices')}
                            _scroll_pending[key].update(direction=direction, sent_at=time.time())
                            return drag(x, y0, x, y1)
                        if not stage_click(stage + ':滚动', send_drag, x, y0):
                            return ExecuteResult(False, 'drag_rejected', '物品栏滚动未完成，保留待验记录')
                        sleeper(.6)
                        continue
                else:
                    return ExecuteResult(False, 'need_verify', f'当前页不是{mat}的物品栏或明细')
                xy = hit(sample, label)
                sleeper(.25)
                fresh = read()
                fresh_xy = hit(fresh, label) if fresh else None
                if (xy is None or fresh_xy is None or fresh[1].node != where.node
                        or fresh[2].get('identity') != native.get('identity')
                        or fresh[2].get('category') != native.get('category')
                        or max(abs(a-b) for a, b in zip(xy, fresh_xy)) > 4):
                    return ExecuteResult(False, 'btn_unstable', f'{label}的原生控件未稳定')
                error = click_spot(click, fresh_xy, label, stage=stage + (':物品' if label == mat else ':' + label),
                                   on_progress=on_progress, wait_refresh=False, root=root)
                if error is not None:
                    return error
                tab_attempted |= label == '分页:道具'
                sleeper(.25)
            return ExecuteResult(False, 'item_not_visible', '达到物品栏查找上限')
        except Exception as exc:
            return ExecuteResult(False, 'error', str(exc))
