from __future__ import annotations

import time

from mm_assist.life_plan.fishing import FishingFrame
from mm_assist.life_plan.types import LifeSnapshot
from mm_assist.memory.readers.fishing import METADATA_SHA256, PHASES

FISHING_SEEK_DRAG = (.5, .35, .5, .2)


class FishingPromptExpired(ValueError):
    pass


class FishingReadNotReady(ValueError):
    pass


def _owner(fact):
    process = fact.get('process_identity', {})
    if (process.get('verified') is not True or (process.get('files') or {}).get('global-metadata.dat') != METADATA_SHA256
            or fact.get('game_pid') != process.get('pid') or not process.get('birth')
            or not process.get('module_base') or not process.get('config_sha256')
            or not isinstance(fact.get('identity'), (tuple, list)) or len(fact['identity']) < 6
            or not all(type(value) is int and value > 0 for value in fact['identity'][:6])
            or type(fact.get('channel_id')) is not int or fact['channel_id'] in (0, -1)):
        raise ValueError('钓鱼进程、版本或角色归属未确认')
    return (process['pid'], process['birth'], process['module_base'], process['config_sha256'],
            fact['channel_id'], *fact['identity'][:6])


def frame_from_fact(fact, *, now):
    if fact is None:
        raise FishingReadNotReady('等待当前钓鱼读数')
    if not isinstance(fact, dict) or fact.get('profile') != 'fishing':
        raise ValueError('等待当前钓鱼读数')
    owner = _owner(fact)
    stamp = fact.get('sampled_ts', 0)
    if type(stamp) not in (float, int) or not 0 <= now-stamp <= .5:
        raise FishingReadNotReady('钓鱼读数已过期')
    data = fact['data']
    phase = PHASES.get(data['phase_raw'])
    if phase is None:
        raise ValueError('钓鱼阶段未登记')
    inventory = fact.get('inventory')
    ready = isinstance(inventory, dict)
    bait = 1 if data['selected_bait'] == 0 else fact.get('bait_count') if ready else 0
    serial = str(data['phase_serial'])
    buttons = fact.get('buttons', {})
    cast = serial if data['button_state_raw'] == 6 and buttons.get('cast', {}).get('usable') is True else ''
    pull = serial+':'+str(data['chance_at']) if data['button_state_raw'] == 7 and buttons.get('pull', {}).get('usable') is True else ''
    return FishingFrame(owner, int(stamp*1_000_000), stamp, phase, data['available'], data['builtin_auto'],
        bait, data['gauge'] if phase in {'wait', 'bite'} else 0,
        data['max_gauge'] if phase in {'wait', 'bite'} else 0, data['cooldown'],
        cast_prompt=cast, pull_prompt=pull, inventory=tuple(sorted((inventory or {}).items())),
        reward_names=tuple(inventory or ()), inventory_ready=ready)


def take_fishing_snapshot(**_):
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader
    from mm_assist.life_plan.snapshot import failed_snapshot
    diagnostics = {}
    fact = shared_ui_stack_reader().read_fishing_state(inventory=True, diagnostics=diagnostics)
    try:
        _owner(fact or {})
        if not isinstance(fact.get('inventory'), dict) or not 0 <= time.time()-fact['sampled_ts'] <= 1:
            raise ValueError('钓鱼背包未读取')
    except (ValueError, KeyError, TypeError) as exc:
        return failed_snapshot('fishing:'+str(diagnostics.get('error') or exc))
    return LifeSnapshot(True, items=fact['inventory'], taken_at=fact['sampled_ts'], evidence={'fishing': fact})


def _same_hit(first, second):
    if (not first or not second or first.get('usable') is not True or second.get('usable') is not True
            or not first.get('identity') or first['identity'] != second.get('identity')):
        return False
    return (len(first.get('rect', ())) == len(second.get('rect', ())) == 4
            and max(abs(a-b) for a, b in zip(first['rect'], second['rect'])) <= 2)


def _dispatch(reader, win, fact, action, *, cancelled):
    from mm_assist.safety.input import click_client, AbortRequested
    from mm_assist.life_plan.game_stop import native_input_checkpoint, unissued_native_read_error
    checkpoint = native_input_checkpoint()
    if action not in {'cast', 'pull'}:
        raise ValueError('钓鱼仅允许抛竿与抬杆')
    before = frame_from_fact(fact, now=time.time())
    def current_hit():
        diagnostics = {}
        fresh = reader.read_fishing_state(win.width, win.height, diagnostics=diagnostics)
        if fresh is None:
            raise FishingReadNotReady('点击前读取未就绪：'+str(diagnostics.get('error') or '读者未提供原因'))
        after = frame_from_fact(fresh, now=time.time())
        if before.owner != after.owner:
            raise ValueError('钓鱼任务或游戏归属已变化，未点击')
        if cancelled():
            error = unissued_native_read_error(checkpoint)
            if error:raise FishingReadNotReady('点击前弹窗核验未就绪：'+error)
            raise ValueError('钓鱼任务或游戏归属已变化，未点击')
        if fresh.get('popup') is not None:
            raise ValueError('钓鱼按钮已被弹窗遮挡，未点击')
        if after.builtin_auto:
            raise ValueError('钓鱼模式已变化，未点击')
        if action == 'cast' and (not after.cast_prompt or before.cast_prompt != after.cast_prompt):
            raise FishingPromptExpired('抛竿按钮已退出，等待待机后上移')
        if action == 'pull' and (not after.pull_prompt or before.pull_prompt != after.pull_prompt or after.cooldown > 0):
            raise FishingPromptExpired('本次上钩或拉竿提示已退出，未点击')
        a, b = fact.get('buttons', {}).get(action), fresh.get('buttons', {}).get(action)
        if not _same_hit(a, b) or fresh.get('screen_size') != [win.width, win.height]:
            error = FishingPromptExpired if action in {'cast', 'pull'} else ValueError
            raise error('钓鱼控件位置或身份已变化，未点击')
        return b
    hit = current_hit()
    x, y, width, height = hit['rect']
    if cancelled():
        error = unissued_native_read_error(checkpoint)
        if error:raise FishingReadNotReady('点击前弹窗核验未就绪：'+error)
        return False
    try:
        return bool(click_client(win, round(x+width/2), round(y+height/2), method='sendinput',
                                 before_down=lambda: current_hit() is not None))
    except AbortRequested:
        error = unissued_native_read_error(checkpoint)
        if error:
            raise FishingReadNotReady('点击前弹窗核验未就绪：'+error) from None
        raise


def _seek_drag_points(win):
    if not 100 <= min(win.width, win.height) <= max(win.width, win.height) <= 16384 or abs(win.width/win.height-4/3) > .01:
        raise ValueError('当前客户区不符合已采证的钓鱼拖动区域')
    x0,y0,x1,y1 = FISHING_SEEK_DRAG
    return round(win.width*x0),round(win.height*y0),round(win.width*x1),round(win.height*y1)


def _seek_cast_with_drag(reader, win, owner, *, cancelled):
    from mm_assist.life_plan.action_finish import read_completion_stp
    from mm_assist.safety.input import drag_client
    ready = None
    def until():
        nonlocal ready
        if cancelled():
            return True
        current = reader.read_fishing_state(win.width, win.height)
        if current is None:
            return True
        frame = frame_from_fact(current, now=time.time())
        if frame.owner != owner:
            raise ValueError('拖动期间角色或游戏归属变化，已松开鼠标')
        if current.get('popup') is not None or current.get('hud_idle_page') is not True or frame.builtin_auto:
            return True
        if frame.cast_prompt or current['data']['button_state_raw'] == 6:
            ready = current
            return True
        sample = read_completion_stp()
        return not sample.fresh or sample.stp != 0 or current['data']['button_state_raw'] in (1, 7)
    drag_client(win, *_seek_drag_points(win), method='sendinput', until=until, cancelled=cancelled)
    return ready


def pump_fishing_once(cfg, win):
    from mm_assist.life_plan.controller import get_controller, update_fishing
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader
    from mm_assist.platform.window import is_foreground
    from mm_assist.safety.input import ClickPointerMoved, foreground_input_scope
    from mm_assist.safety.lease import production_input_scope
    from mm_assist.life_execute.ui_act import pump_aborted
    state = get_controller()
    loop, run = state.fishing, state.life_started_at
    if loop is None or state.task is None or not state.running or state.paused:
        return
    if time.time() < loop.input_yield_until:
        return
    decision = None
    def task_current():
        from mm_assist.safety.lease import cancel_requested
        from mm_assist.tool_repair import op_cancelled
        current = get_controller()
        return (current.running and not current.paused and current.life_started_at == run
                and current.current == state.current and not cancel_requested() and not op_cancelled())
    def cancelled():
        return not task_current() or pump_aborted()
    def commit(message, *, finished=False):
        return update_fishing(loop, message, run_started_at=run, finished=finished)
    def stop(message):
        loop.stop(message)
        commit(message, finished=True)
    def release_unsent():
        if decision is not None and loop.pending == decision.action:
            loop.used_prompts.discard(decision.token)
            loop.pending = ''
            if decision.action == 'pull':
                loop.phase = ''
    reader = shared_ui_stack_reader()
    try:
        diagnostics = {}
        fact = reader.read_fishing_state(win.width, win.height, diagnostics=diagnostics)
        if not fact:
            now = time.time()
            loop.missing_at = loop.missing_at or now
            if now-loop.missing_at > 10:
                stop('钓鱼读数持续未就绪：'+str(diagnostics.get('error', '未知')))
            else:
                commit('等待当前钓鱼控件与读数：'+str(diagnostics.get('error') or '读者未提供原因'))
            return
        frame = frame_from_fact(fact, now=time.time())
        cast_observed = bool(frame.cast_prompt or fact['data']['button_state_raw'] == 6)
        if loop.owner and loop.owner != frame.owner:
            stop('角色、进程或场景已变化，钓鱼已停止')
            return
        loop.owner, loop.missing_at = frame.owner, 0
        if not state.task.foreground and not is_foreground(win.hwnd):
            commit('等待游戏处于前台')
            return
        if fact.get('popup') is not None:
            commit('等待关闭钓鱼弹窗')
            return
        if frame.builtin_auto:
            commit('游戏内建自动钓鱼中，等待手动结束')
            return
        if fact.get('hud_idle_page') is not True:
            commit('等待当前主界面')
            return
        if frame.phase in {'wait', 'bite'} and fact['data']['button_state_raw'] != 6:
            if not loop.active_round and not loop.pending:
                fact = reader.read_fishing_state(win.width, win.height, inventory=True)
                if fact is None:
                    commit('等待当前钓鱼背包，不重复抛竿')
                    return
                frame = frame_from_fact(fact, now=time.time())
                if loop.owner != frame.owner:
                    stop('钓鱼背包归属已变化')
                    return
                loop.baseline = dict(frame.inventory)
                loop.active_round = True
            if loop.skip_round:
                commit('本轮提示已退出且未点击，等待游戏结束本轮')
                return
        if frame.phase not in {'wait', 'bite'} or loop.outcome or loop.awaiting_loot or frame.cast_prompt:
            fact = reader.read_fishing_state(win.width, win.height, inventory=True)
            if fact is None:
                commit('等待当前钓鱼背包，不重复抛竿')
                return
            frame = frame_from_fact(fact, now=time.time())
            if loop.owner != frame.owner:
                stop('钓鱼背包归属已变化')
                return
        if fact.get('popup') is not None or fact.get('hud_idle_page') is not True or frame.builtin_auto:
            commit('等待当前钓鱼主界面')
            return
        if frame.cast_prompt or fact['data']['button_state_raw'] == 6:
            cast_observed = True
        if (not frame.cast_prompt and fact['data']['button_state_raw'] not in (1, 7)
                and cast_observed):
            commit('已识别钓鱼，等待当前可点击鱼竿控件，不再向上拖动')
            return
        if (loop.pending == 'cast' and time.time()-loop.pending_at > 8
                and not frame.cast_prompt and fact['data']['button_state_raw'] not in (1, 6, 7)
                and frame.phase in {'idle', 'success', 'failed', 'aborted'}):
            from mm_assist.life_plan.action_finish import read_completion_stp
            sample = read_completion_stp()
            if sample.fresh and sample.stp == 0 and getattr(sample, 'timestamp', 0) > max(loop.pending_at, run):
                loop.pending = ''
                loop.used_prompts.clear()
        reserved = loop.completed+len(loop.awaiting_loot)+int(loop.active_round and frame.phase not in {'failed', 'aborted'})
        can_seek = not loop.rounds or reserved < loop.rounds
        if (can_seek and not frame.cast_prompt and loop.pending != 'cast'
                and fact['data']['button_state_raw'] not in (1, 6, 7)):
            from mm_assist.life_plan.action_finish import read_completion_stp
            sample = read_completion_stp()
            if sample.fresh and sample.stp == 0 and getattr(sample, 'timestamp', 0) > max(loop.pending_at, run):
                if loop.pending == 'pull':
                    loop.pending = ''
                    loop.pull_confirmed = True
                if not commit('待机：中上部向上拖动寻找鱼竿，出现后松开再钓鱼'):
                    return
                with production_input_scope(True), foreground_input_scope(win.hwnd if state.task.foreground else 0, win=win if state.task.foreground else None):
                    found = _seek_cast_with_drag(reader, win, loop.owner, cancelled=cancelled)
                if cancelled():
                    return
                if found is None:
                    commit('已松开鼠标，等待当前钓鱼提示与待机读数')
                    return
                fact = reader.read_fishing_state(win.width, win.height, inventory=True)
                if fact is None:
                    commit('已松开鼠标，等待当前钓鱼背包')
                    return
                frame = frame_from_fact(fact, now=time.time())
                if frame.owner != loop.owner:
                    stop('拖动结束后角色归属变化，未点击')
                    return
        decision = loop.decide(frame, now=time.time())
        if not loop.active_round:
            loop.skip_round = False
        if decision.action == 'stop':
            commit(decision.message, finished=True)
            return
        if decision.action in {'cast', 'pull'}:
            if not commit(decision.message):
                return
            with production_input_scope(True), foreground_input_scope(win.hwnd if state.task.foreground else 0, win=win if state.task.foreground else None):
                sent = _dispatch(reader, win, fact, decision.action, cancelled=cancelled)
            if not sent and not cancelled():
                stop('输入已让行，钓鱼停止；本次提示不重发')
            return
        commit(decision.message)
    except FishingReadNotReady as exc:
        if task_current():
            release_unsent()
            loop.input_yield_until = time.time()+.1
            commit('钓鱼读数未就绪，重新读取：'+str(exc))
    except ClickPointerMoved:
        if not cancelled():
            release_unsent()
            loop.input_yield_until = time.time()+.75
            commit('鼠标移动，暂时让行后重新识别继续钓鱼')
    except FishingPromptExpired as exc:
        if not cancelled():
            previous = loop.pending
            loop.used_prompts.discard(decision.token)
            loop.pending = ''
            loop.skip_round = previous == 'pull'
            commit(str(exc))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        if not cancelled():
            stop('钓鱼停止：'+str(exc))
