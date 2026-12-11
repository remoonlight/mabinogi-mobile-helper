"""状态栏生活块文案 + 10h 开始后泵计划。"""

from __future__ import annotations

import threading
import time

from mm_assist.life_plan.controller import LifeController
from mm_assist.life_plan import execution_records
from mm_assist.life_plan.types import FACILITY_ORDER, PLAN_CAP, QueueSlot, facility_slot_cap

_FACILITY_ZH = {
    "metal": "金属",
    "wood": "木材",
    "cloth": "布料",
    "medicine": "藥品",
    "food": "食材加工",
}

IDLE_STALL_S = 300.0
_IDLE_KEY = ""
_IDLE_T0 = -1.0
_INPUT_PAGE_WAIT_KEY = None
_INPUT_PAGE_WAIT_SINCE = 0.0
INPUT_PAGE_WAIT_S = 60.0
_INPUT_YIELD = None
INPUT_YIELD_COOLDOWN_S = 20.0
_UNISSUED_BUSY_KEY = None
_UNISSUED_BUSY_STAMP = 0.0
_RECOVERY_KEY = None
_RECOVERY_COUNT = 0
_RECOVERY_FAILURE = None
_RECOVERY_AFTER = 0.0
_RECOVERY_WAIT_SINCE = None
RECOVERY_PAGE_WAIT_S = 60.0
RECOGNITION_MISS_LIMIT = 3
_RECOGNITION_KEY = None
_RECOGNITION_COUNT = 0
_RECOGNITION_RECOVERED = False


def reset_recovery_for_tests() -> None:
    global _RECOVERY_KEY, _RECOVERY_COUNT, _RECOVERY_FAILURE, _RECOVERY_AFTER
    _RECOVERY_KEY, _RECOVERY_COUNT = None, 0
    _RECOVERY_FAILURE, _RECOVERY_AFTER = None, 0.0
    global _RECOVERY_WAIT_SINCE
    _RECOVERY_WAIT_SINCE = None
    global _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED
    _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED = None, 0, False


def reset_pump_settle() -> None:
    global _IDLE_KEY, _IDLE_T0, _INPUT_YIELD
    _INPUT_YIELD = None
    global _INPUT_PAGE_WAIT_KEY, _INPUT_PAGE_WAIT_SINCE
    global _UNISSUED_BUSY_KEY, _UNISSUED_BUSY_STAMP
    global _RECOVERY_WAIT_SINCE
    _RECOVERY_WAIT_SINCE = None
    _IDLE_KEY = ""
    _IDLE_T0 = -1.0
    _INPUT_PAGE_WAIT_KEY = None
    _INPUT_PAGE_WAIT_SINCE = 0.0
    _UNISSUED_BUSY_KEY = None
    _UNISSUED_BUSY_STAMP = 0.0


def idle_stall_due(
    *,
    plan_id: str,
    param_key: str,
    stp: int | None,
    now: float | None = None,
) -> bool:
    """人没在干活（stp 不是 1）且计划+四参不变满 5 分钟。到期后重新计时，避免连跳。"""
    global _IDLE_KEY, _IDLE_T0
    ts = float(now if now is not None else time.time())
    if stp == 1:
        _IDLE_KEY = ""
        _IDLE_T0 = -1.0
        return False
    key = f"{plan_id}|{param_key}"
    if key != _IDLE_KEY:
        _IDLE_KEY = key
        _IDLE_T0 = ts
        return False
    if _IDLE_T0 < 0:
        _IDLE_T0 = ts
        return False
    if ts - _IDLE_T0 < IDLE_STALL_S:
        return False
    _IDLE_T0 = ts
    return True


def _maybe_idle_stall(win):
    import os

    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    from mm_assist.life_execute.ui_logic import ui_param_key
    from mm_assist.life_plan.controller import get_controller
    from mm_assist.perception.state_ui import parse_ui_param_bit

    st = get_controller()
    if not st.running or st.paused or st.current is None:
        return
    if st.pending_action is not None:
        reset_pump_settle()
        return
    params, node = ui_param_key()
    stp = parse_ui_param_bit(params, "stp")
    if not idle_stall_due(
        plan_id=str(st.current.id),
        param_key=f"{params}|{node}",
        stp=stp,
    ):
        return
    from mm_assist.life_plan.types import ExecuteResult
    return ExecuteResult(False, 'idle_stall', 'stp!=1 五分钟计划与四参未变')


def format_process_status(
    *,
    ok: bool,
    last_scan_at: float,
    slots: dict[str, tuple[QueueSlot, ...]] | None = None,
    slot_caps: dict[str, int] | None = None,
) -> str:
    if not ok:
        if float(last_scan_at) <= 0:
            return "加工状态：未开始"
        return "加工状态：读取失败"
    lines = ["加工状态："]
    data = slots or {}
    for fac in FACILITY_ORDER:
        cap = facility_slot_cap(slot_caps, fac)
        codes = ["1" if s.done else "2" for s in data.get(fac) or ()]
        if cap is None:
            codes.append("？")
        else:
            codes.extend(["—"] * (cap - len(codes)))
        lines.append(f"{_FACILITY_ZH[fac]}：{' '.join(codes)}")
    return "\n".join(lines)


def max_remain_s(slots: dict[str, tuple[QueueSlot, ...]] | None) -> float | None:
    best: float | None = None
    for rows in (slots or {}).values():
        for slot in rows:
            if slot.done:
                continue
            if slot.remain_s is None:
                continue
            val = float(slot.remain_s)
            best = val if best is None else max(best, val)
    return best


def format_need_items(
    *,
    status: bool | None,
    have: dict[str, int] | None = None,
    projected_have: dict[str, int] | None = None,
    storage_have: dict[str, int] | None = None,
    error: str = "",
    taken_at: float = 0.0,
    remain_s: float | None = None,
) -> str:
    """必要物品。status False 不用旧背包。"""
    if status is False:
        why = error or "unknown"
        if why == "mem_pending":
            return "必要物品：读取中"
        return f"必要物品：内存读取失败：{why}"
    if status is None or have is None:
        return "必要物品：未读取"
    from mm_assist.life_plan.planner import necessary_desired
    from mm_assist.life_plan.recipes import display_need_totals

    lines = ["必要物品："]
    if taken_at > 0:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(taken_at)))
        extra = f"；最长剩余：{int(remain_s)}s" if remain_s is not None else ""
        lines.append(f"读数时刻：{stamp}{extra}")
    actual_stock = dict(have)
    for name, amount in (storage_have or {}).items():
        actual_stock[name] = actual_stock.get(name, 0) + amount
    planning_stock = actual_stock if projected_have is None else projected_have
    desired = necessary_desired(planning_stock)
    from mm_assist.life_plan.acquisition import acquisition_plan
    routes = acquisition_plan(planning_stock, desired)
    labels = {row['name']: label for key, label in
              [('manual_materials', '自行准备'), ('manual_processing', '人工加工')]
              for row in routes[key]}
    labels.update({row['name']: {'purchase':'购买待核对','barter':'兑换待核对',
        'drop':'掉落待核对'}.get(row['source']['kind'],'来源待核对')
        for row in routes['manual_materials']})
    for name, _, want in display_need_totals(planning_stock, desired):
        got = int(actual_stock.get(name, 0))
        marker = f'（{labels[name]}）' if name in labels else ''
        lines.append(f"{name} {got}/{want}{marker}")
    return "\n".join(lines)


_PUMP: threading.Thread | None = None
_PUMP_LOCK = threading.Lock()


def pump_thread_alive() -> bool:
    t = _PUMP
    return t is not None and t.is_alive()


def pump_is_current_thread() -> bool:
    t = _PUMP
    return t is not None and threading.current_thread() is t


def request_stop_repair() -> None:
    from mm_assist.tool_repair import request_op_cancel

    request_op_cancel()
    try:
        from mm_assist.safety.input import release_mouse_buttons

        release_mouse_buttons()
    except Exception:
        pass


def format_life_plan_block(state: LifeController) -> str:
    lines = ["测试跟踪：失败时暂停"] if state.pause_on_failure else []
    if state.start_blocked:
        lines.append(f"开始不可用：{state.block_reason}")
    elif state.paused:
        lines.append("状态：暂停")
    elif state.running:
        lines.append("状态：运行")
    else:
        lines.append("状态：未开始")
    cur = state.current
    lines.append(f"当前计划：{cur.id + ' ' + cur.title if cur else '—'}")
    action = (state.current_action or '—').removeprefix('已暂停：')
    if action == '已暂停':
        action = cur.title if cur is not None else '—'
    lines.append(f"当前动作：{action}")
    lines.append(f"计划表（{len(state.queue)}/{PLAN_CAP}）:")
    if not state.queue:
        lines.append("  （空）")
    else:
        for item in state.queue:
            mark = ">" if cur is not None and item.id == cur.id else " "
            lines.append(f" {mark} {item.id} {item.title}")
    return "\n".join(lines)


def format_life_process_block(state: LifeController) -> str:
    from mm_assist.life_plan.facility_sim import peek_facility_sim

    peek = peek_facility_sim()
    if not peek.ok and peek.error == "mem_pending":
        return "加工状态：读取中"
    caps = state.snapshot.facility_slot_caps if state.snapshot is not None else None
    return format_process_status(ok=peek.ok, last_scan_at=peek.last_scan_at, slots=peek.slots,
                                 slot_caps=caps)


def format_life_needs_block(state: LifeController) -> str:
    snap = state.snapshot
    if snap is not None and (snap.ok or snap.items):
        from dataclasses import replace
        from mm_assist.life_plan.planner import _stock_totals, projected_items
        from mm_assist.life_plan.controller import execution_items, pending_feed_counts

        available = replace(snap, items=execution_items(state))
        total = _stock_totals(available)
        return format_need_items(
            status=True,
            have=total,
            projected_have=projected_items(available, pending_feed_counts(state)) if snap.ok else None,
            taken_at=float(snap.taken_at or 0.0),
            remain_s=max_remain_s(snap.facilities),
        )
    if snap is not None and not snap.ok:
        return format_need_items(
            status=False,
            error=str(snap.error or "snapshot_failed"),
            taken_at=float(snap.taken_at or 0.0),
        )
    return format_need_items(status=None)


def format_life_needs_columns(state: LifeController) -> tuple[str, str, str]:
    """Read down the left list, then the right; keep quantities and route labels."""
    lines = format_life_needs_block(state).splitlines()
    if not lines or lines[0] != '必要物品：':
        return '\n'.join(lines), '', ''
    caption = []
    while len(lines) > 1 and lines[1].startswith('读数时刻：'):
        caption.append(lines.pop(1))
    rows = lines[1:]
    split = (len(rows) + 1) // 2
    return '\n'.join(caption), '\n'.join(rows[:split]), '\n'.join(rows[split:])




def _note_fail_and_continue(*, win, item, reason: str, extra: str = "", trigger: str = "",
                            run_started_at: float | None = None) -> None:
    """正常运行留证并跳过；显式错误跟踪暂停保留计划。"""
    from mm_assist.life_plan.controller import get_controller, skip_current, pause_life, set_current_action
    from mm_assist.life_plan.anomalies import cache_fail_shot, log_life_anomaly, backup_recognition_failure
    st = get_controller()
    if (not st.running or st.paused or st.current is None or st.current.id != item.id
            or (run_started_at is not None and st.life_started_at != run_started_at)):
        return
    pending = st.pending_action
    if pending is not None and pending.actions_complete:
        return
    try:
        if reason in {'recognition_exhausted', 'recovery_page_timeout'}:
            shot = backup_recognition_failure(win, item=item, run_started_at=st.life_started_at,
                action=st.current_action, reason=reason, extra=extra)
            extra = f'{extra}；现场备份={shot}'
        else:
            shot = cache_fail_shot(win, tag=str(reason or "fail"))
        if shot:
            log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
                             tag="fail_shot", extra=shot, stage=reason)
    except Exception:
        pass
    latest = get_controller()
    if not latest.running or latest.paused or latest.life_started_at != st.life_started_at or latest.current != item:
        return
    repair_needed = False
    if item.kind == 'gather' and item.gather_mode == 'skill':
        from mm_assist.life_plan.controller import check_failed_training_durability
        repair_needed = check_failed_training_durability(
            run_started_at=st.life_started_at, item_id=item.id)
        if repair_needed is None:
            return
        latest = get_controller()
        if not latest.running or latest.life_started_at != st.life_started_at or latest.current != item:
            return
    if latest.pause_on_failure:
        pause_life(run_started_at=st.life_started_at, item_id=item.id)
        set_current_action(f"已暂停：测试发现失败（{extra or reason}）", run_started_at=st.life_started_at)
        log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
            tag='tracking_failure_paused', extra=extra, stage=reason, run_started_at=st.life_started_at)
        return
    skip_current(reason=reason or "fail", extra=extra, action=st.current_action, stage=reason,
                 run_started_at=st.life_started_at, item_id=item.id, repair_needed=repair_needed)


def _finish_pending_action() -> None:
    from mm_assist.life_plan.game_stop import game_stop_interrupted
    if game_stop_interrupted(force=True,allow_frame_wait=True):
        return
    from mm_assist.life_plan import action_finish
    from mm_assist.life_plan.controller import (get_controller, observe_action_completion,
        acknowledge_done, set_current_action)
    st = get_controller()
    pending = st.pending_action
    if not st.running or pending is None:
        return
    if not pending.actions_complete:
        set_current_action("当前计划动作链未完成", run_started_at=pending.run_started_at)
        return
    item = next((x for x in st.queue if x.id == pending.item_id), None)
    if item is None:
        return
    if item.kind == 'gather':
        execution_records.phase('等待采集结束', kind='stp_wait')
        now = time.monotonic()
        if not observe_action_completion(action_finish.read_completion_stp(), now=now,
                item_id=pending.item_id, run_started_at=pending.run_started_at):
            latest = get_controller().pending_action
            count = latest.idle.completed_segments(now) if latest is not None else 0
            set_current_action(f"等待采集结束：stp=0 连续2秒 {count}/2", run_started_at=pending.run_started_at)
            return
    verified = None
    if st.task is not None:
        from mm_assist.life_plan.task_verify import finish_task_action
        verified = finish_task_action(st, item)
        if verified is None:
            return
    from mm_assist.life_plan.anomalies import log_life_anomaly
    log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
        tag="action_finished", stage="stp_idle_2x2" if item.kind == 'gather' else 'plan_actions_complete',
        extra="连续两个2秒段 stp=0；调度完成" if item.kind == 'gather' else '全部计划动作完成',
        run_started_at=pending.run_started_at)
    acknowledge_done(item.id, run_started_at=pending.run_started_at,
                     claim_received=pending.result.ok and pending.result.status == 'done',
                     **({"snapshot": verified, "now": verified.taken_at} if verified is not None else {}))


def _execution_page_ready(win) -> bool:
    if not int(getattr(win, 'hwnd', 0) or 0):
        return True
    from mm_assist.life_execute.ui_logic import resolve_navigation, graph_node, hud_page_pending
    from mm_assist.life_execute.ui_nav import _hud_xy, _verify_late_edges
    from mm_assist.memory.readers.ui_stack import (
        input_blocking_layers, facility_travel_popup_has_only_own_shield,
    )
    from mm_assist.life_plan.game_stop import sample_client

    frame_started_at = time.time()
    frame = sample_client(win)
    from mm_assist.life_plan.node_inspect import _usable_inspect_frame
    if not _usable_inspect_frame(frame):return False
    from mm_assist.life_plan.controller import get_controller
    item = get_controller().current
    native_only = bool(item and item.kind == 'gather' and item.gather_mode != 'skill')
    where = resolve_navigation(frame, **({'native_only': True} if native_only else {}))
    if (input_blocking_layers(where.stack_names)
            and not facility_travel_popup_has_only_own_shield(where.stack_names)):


        return False
    if native_only and graph_node(where.node) == 'unknown':
        from mm_assist.life_execute.repair_dialog import npc_dialog_visible
        return npc_dialog_visible(frame)
    if hud_page_pending(where):
        return False
    _verify_late_edges(where, frame_started_at=frame_started_at)
    if graph_node(where.node) == 'unknown':
        return False
    if graph_node(where.node) != 'main_hud':
        return True
    if native_only:
        return (where.source == 'direct+mem' and (getattr(where, 'mmml_view', None) or {}).get('profile') == 'hud')
    if _hud_xy(frame, 'menu', root=None) is not None:
        return True


    from mm_assist.life_execute.repair_dialog import npc_end_dialog_visible, npc_goodbye_visible

    return npc_end_dialog_visible(frame) or npc_goodbye_visible(frame)


def _interrupt_gather_for_repair(win, item, run_at, *, evidence='') -> None:
    from mm_assist.life_plan.controller import get_controller, skip_current, pause_life, set_current_action
    from mm_assist.life_plan.anomalies import cache_fail_shot, log_life_anomaly
    from mm_assist.life_plan.gather_repair import REPAIR_REQUIRED

    st = get_controller()
    if not st.running or st.life_started_at != run_at or st.current != item:
        return
    issued = st.pending_action is not None or st.gather_pending_id == item.id
    evidence = f'{evidence}；主要动作已发出={issued}；中断不记采集成功'
    try:
        shot = cache_fail_shot(win, tag=REPAIR_REQUIRED)
    except Exception:
        shot = ''
    st = get_controller()
    if not st.running or st.life_started_at != run_at or st.current != item:
        return
    log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
        tag=REPAIR_REQUIRED, extra=f'{evidence} · 原图={shot}', run_started_at=run_at)
    if st.pause_on_failure:
        pause_life(run_started_at=run_at, item_id=item.id)
        set_current_action('已暂停：采集菜单提示需要一键修理', run_started_at=run_at)
        return
    skip_current(reason=REPAIR_REQUIRED, extra=evidence,
                 run_started_at=run_at, item_id=item.id, repair_needed=True)


from mm_assist.life_plan.game_stop import guard_life_pump


def _watch_game_wait():
    import os
    from mm_assist.jobs.state_watch import load_watch_ready
    from mm_assist.memory.readers.game_phase import PHASE_LABELS
    row = load_watch_ready()
    if row.get('pid') != os.getpid() or not row.get('game_phase'):
        return ''
    phase = row['game_phase']
    return '' if phase == 'in_game' else PHASE_LABELS.get(phase, '页面未就绪')


@execution_records.trace_pump
@guard_life_pump
def pump_life_once(cfg, win, *, initial_result=None) -> None:
    """采集完成等两段2秒；识别失败三次脱困，再三次留证跳过。"""
    from mm_assist.life_plan.controller import (select_ready_current, get_controller, execution_items,
        set_action, set_current_action, wait_action_completion, pending_feed_counts)
    from mm_assist.life_plan.execute import try_execute
    from mm_assist.life_plan.types import ExecuteResult
    from mm_assist.life_execute.ui_act import pump_aborted
    st = select_ready_current()
    if not st.running or st.current is None or pump_aborted():
        return
    game_wait = _watch_game_wait()
    if game_wait:
        set_current_action(game_wait, run_started_at=st.life_started_at)
        return
    if st.current.kind == 'fishing':
        from mm_assist.life_plan.fishing_runtime import pump_fishing_once
        pump_fishing_once(cfg, win)
        return
    global _INPUT_YIELD, _IDLE_KEY, _IDLE_T0
    plan_key = (st.life_started_at, st.current.id)
    if (_INPUT_YIELD is not None and _INPUT_YIELD[0] == plan_key
            and time.monotonic() < _INPUT_YIELD[1]):
        return
    if _INPUT_YIELD is not None:
        if _INPUT_YIELD[0] == plan_key:
            initial_result = None
        _INPUT_YIELD = None
    from mm_assist.life_execute.repair_dialog import handle_life_dialog_skip
    if handle_life_dialog_skip(win, st):
        return
    from mm_assist.life_execute.attendance import handle_attendance
    if handle_attendance(win, st):
        return
    from mm_assist.life_plan.gather_repair import GatherRepairWatch, REPAIR_REQUIRED, watch_gather_repair
    if st.current.kind == 'gather':
        watch = GatherRepairWatch(win)
        if watch.check():
            _interrupt_gather_for_repair(win, st.current, st.life_started_at,
                evidence=f'栈={watch.names}；采样={watch.sampled_ts}')
            return
        latest = get_controller()
        if not latest.running or latest.life_started_at != st.life_started_at or latest.current != st.current:
            return
    if st.pending_action is not None:
        _finish_pending_action()
        return
    if st.refresh_requested:
        set_current_action('等待刷新材料、耐久及加工状态', run_started_at=st.life_started_at)
        return
    if st.snapshot is None or not st.snapshot.ok:
        pending = st.snapshot is not None and st.snapshot.error == "mem_pending"
        set_action(st.current.title, "等待本次扫描完成" if pending else "扫描失败，等待下次读取")
        return
    if st.task is not None:
        from mm_assist.life_plan.task_verify import prepare_task_action
        prepared_for = (st.life_started_at, st.current)
        if not prepare_task_action(st):
            return
        st = get_controller()
        if (not st.running or st.paused or st.current is None
                or (st.life_started_at, st.current) != prepared_for):
            return
    item = st.current
    run_at = st.life_started_at
    recovering = _RECOVERY_KEY == (run_at, item.id) and _RECOVERY_FAILURE is not None
    if recovering:
        initial_result = _RECOVERY_FAILURE
    elif int(getattr(win, 'hwnd', 0) or 0):
        from mm_assist.life_plan.action_finish import read_completion_stp
        sample = read_completion_stp()
        if sample.fresh and sample.stp == 1:
            set_current_action('等待移动或当前游戏动作结束，不发出新动作', run_started_at=run_at)
            return
    global _UNISSUED_BUSY_KEY, _UNISSUED_BUSY_STAMP
    if _UNISSUED_BUSY_KEY == (run_at, item.id):
        from mm_assist.life_plan.action_finish import read_completion_stp
        sample = read_completion_stp()
        if not sample.fresh or sample.stp != 0 or sample.timestamp <= _UNISSUED_BUSY_STAMP:
            set_current_action('等待当前游戏动作结束，不发出新动作', run_started_at=run_at)
            return
        _UNISSUED_BUSY_KEY = None
        _UNISSUED_BUSY_STAMP = 0.0
    global _INPUT_PAGE_WAIT_KEY, _INPUT_PAGE_WAIT_SINCE
    page_failure = initial_result
    if page_failure is None and not _execution_page_ready(win):
        key = (run_at, item.id)
        now = time.monotonic()
        if _INPUT_PAGE_WAIT_KEY != key:
            _INPUT_PAGE_WAIT_KEY, _INPUT_PAGE_WAIT_SINCE = key, now
        set_current_action('等待页面就绪：当前界面尚不可操作', run_started_at=run_at)
        if now - _INPUT_PAGE_WAIT_SINCE < INPUT_PAGE_WAIT_S:
            return
        page_failure = ExecuteResult(False, 'input_page_timeout',
                                     '当前界面60秒仍未就绪；未发出动作')
    _INPUT_PAGE_WAIT_KEY, _INPUT_PAGE_WAIT_SINCE = None, 0.0


    set_action(item.title)
    def issued():
        wait_action_completion(item.id, run_at, ExecuteResult(False,'action_pending',action_issued=True))
    def progress(msg):
        set_current_action(str(msg or ''), run_started_at=run_at)
    started = time.monotonic()
    from mm_assist.safety.input import foreground_input_scope, pointer_trace_scope
    with pointer_trace_scope(bool(getattr(getattr(cfg, 'window', None), 'input_trace', False))), \
            foreground_input_scope(int(getattr(win, 'hwnd', 0) or 0), win=win), watch_gather_repair(
            win if item.kind == 'gather' else None) as watch:
        r = _execute_with_recovery(try_execute, item, initial_result=page_failure,
                        cfg=cfg, win=win, items=execution_items(st),
                        facilities=st.snapshot.facilities, on_progress=progress,
                        facility_slot_caps=st.snapshot.facility_slot_caps,
                        planning_snapshot=st.snapshot,
                        reserved_feeds=pending_feed_counts(st),
                        defer_completion=True, on_action_issued=issued)
        if watch.check():
            r = ExecuteResult(False, REPAIR_REQUIRED,
                f'栈={watch.names}；采样={watch.sampled_ts}；主要动作已发出={r.action_issued}',
                action_issued=r.action_issued)
    from mm_assist.life_plan.anomalies import log_life_anomaly
    from mm_assist.life_plan.game_stop import game_stop_interrupted
    if game_stop_interrupted(force=True):
        return
    now_st = get_controller()
    was_issued = bool(r.action_issued or r.action_started or now_st.pending_action is not None or (r.ok and r.status=='done'))
    temporary_yield = (
        not was_issued and not now_st.pause_on_failure and now_st.running
        and now_st.current == item and now_st.life_started_at == run_at
        and _human_input_yield(r)
    )
    waiting = temporary_yield or (
        r.status in {'stp_busy', 'recovery_wait', 'recognition_wait', 'stock_read_wait', 'input_layer_wait'} and not was_issued
    )
    log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
        action=now_st.current_action, tag='action_waiting' if waiting else 'execute_result', stage=r.status,
        extra=r.message, ok=r.ok, elapsed_s=round(time.monotonic()-started,3), run_started_at=run_at)
    if now_st.life_started_at != run_at:
        return
    if r.status == 'material_satisfied' and not was_issued:
        from mm_assist.life_plan.controller import acknowledge_done
        acknowledge_done(item.id, run_started_at=run_at, gather_satisfied=True,
                         result_message=r.message)
        return
    if r.status == REPAIR_REQUIRED:
        _interrupt_gather_for_repair(win, item, run_at, evidence=r.message)
        return
    if temporary_yield:
        _INPUT_YIELD = (plan_key, time.monotonic() + INPUT_YIELD_COOLDOWN_S)
        _IDLE_KEY, _IDLE_T0 = "", -1.0
        return
    if r.status in {'recovery_wait', 'recognition_wait'}:
        return
    if r.status == 'input_layer_wait' and waiting:
        if now_st.running:
            set_current_action('等待系统弹层退出：未发出本次输入，重新认页后定位', run_started_at=run_at)
        return
    if r.status == 'stock_read_wait' and waiting:
        if now_st.running:
            set_current_action('等待库存读取：共享读锁忙，未发出动作', run_started_at=run_at)
        return
    if waiting and now_st.running:
        from mm_assist.life_plan.action_finish import read_completion_stp
        sample = read_completion_stp()
        _UNISSUED_BUSY_KEY = (run_at, item.id)
        _UNISSUED_BUSY_STAMP = sample.timestamp if sample.fresh else time.time()
        set_current_action('等待当前游戏动作结束，不发出新动作', run_started_at=run_at)
        return
    if was_issued:
        wait_action_completion(item.id, run_at, r,
            actions_complete=r.status in {'done', 'action_pending', 'gather_pending'})
    if r.status == 'cancel' or not now_st.running:
        return
    if was_issued:
        if get_controller().pending_action is not None and not get_controller().pending_action.actions_complete:
            _note_fail_and_continue(win=win, item=item, reason=r.status, extra=r.message)
            return
        _finish_pending_action()
        return
    _note_fail_and_continue(win=win, item=item, reason=r.status, extra=r.message)


def _human_input_yield(result) -> bool:
    """Only known transient refusals before the business action was dispatched."""
    if result.ok or result.action_issued or result.action_started:
        return False
    if result.status not in {"error", "recovery_yield", "human_busy", "click_focus_lost", "click_pointer_moved", "not_foreground"}:
        return False
    if result.status == "recovery_yield" and _RECOVERY_AFTER:
        return False
    parts = f"{result.status} {result.message}".lower()
    return any(token in parts for token in (
        "click_focus_lost", "click_pointer_moved", "human_busy", "not_foreground"
    ))


def _known_input_layer_refusal(message: str) -> bool:
    from mm_assist.memory.readers.ui_stack import INPUT_BLOCKING_NAMES
    text = str(message or '')
    if text.startswith('{') and len(text) <= 512:
        import ast
        try:
            wrapped = ast.literal_eval(text)
            text = str(wrapped.get('error') or '') if isinstance(wrapped, dict) else ''
        except (SyntaxError, ValueError):
            return False
    prefix = 'click_ui_blocked: '
    if text == 'click_ui_not_ready: 网络等待后页面或目标已变化，须重新认页定位':
        return True
    if not text.startswith(prefix):
        return False
    names = text[len(prefix):].split(',')
    return bool(names) and all(name in INPUT_BLOCKING_NAMES for name in names)


def _execute_with_recovery(execute, item, *, initial_result=None, **kwargs):
    """Retry recognition in two groups of three, preserving input and recovery budgets."""
    from mm_assist.life_plan.controller import get_controller, set_current_action
    from mm_assist.life_plan.anomalies import cache_fail_shot, log_life_anomaly
    from mm_assist.life_execute.ui_recover import MAX_RECOVERIES, recover_once
    from mm_assist.life_execute.ui_act import pump_aborted
    from mm_assist.life_plan.types import ExecuteResult

    initial = get_controller()
    run_at = initial.life_started_at
    global _RECOVERY_KEY, _RECOVERY_COUNT, _RECOVERY_FAILURE, _RECOVERY_AFTER
    global _RECOVERY_WAIT_SINCE
    global _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED

    def active():
        st = get_controller()
        return (st.running and not st.paused and st.life_started_at == run_at
                and st.current == item and not pump_aborted())

    def call():
        try:
            result = execute(item, **kwargs)
        except Exception as exc:
            result = ExecuteResult(False, 'exec_exception', str(exc))


        if (not result.ok and not result.action_issued
                and get_controller().pending_action is None
                and _known_input_layer_refusal(result.message)):
            return ExecuteResult(False, 'input_layer_wait', result.message)
        return result

    def eligible(result):
        st = get_controller()
        safety = ('click_', 'human_busy', 'focus_lost', 'pointer_moved',
                  'may_click=false', 'lease', 'request_stop')
        text = f'{result.status} {result.message}'.lower()
        return (active() and not st.pause_on_failure and not result.ok
                and not result.action_issued and not result.action_started and st.pending_action is None
                and result.status not in {'cancel', 'stp_busy', 'stock_read_wait', 'input_layer_wait', 'no_mats', 'not_ready', 'gather_repair_required'}
                and not any(token in text for token in safety))

    result = initial_result if initial_result is not None else call()
    if not eligible(result):
        if active() and (result.ok or result.action_issued or result.action_started):
            _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED = None, 0, False
        return result
    key = (run_at, item.id)
    if _RECOVERY_KEY != key:
        _RECOVERY_KEY, _RECOVERY_COUNT = key, 0
        _RECOVERY_FAILURE, _RECOVERY_AFTER = None, 0.0
        _RECOVERY_WAIT_SINCE = None
    from mm_assist.life_plan.execute import is_sense_result
    recognition = (is_sense_result(result) or result.status in {
        'no_process_btn', 'no_claim_ui', 'no_confirm_ui', 'no_facility_page', 'wrong_gather_detail',
        'item_not_visible', 'item_list_unknown', 'item_list_moving', 'gather_source_missing'
    } or str(result.status).endswith(('_miss', '_not_found')))
    if recognition and _RECOVERY_FAILURE is None:
        miss_key = (*key, result.status)
        if _RECOGNITION_KEY != miss_key:
            _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED = miss_key, 0, False
        _RECOGNITION_COUNT += 1
        if _RECOGNITION_COUNT < RECOGNITION_MISS_LIMIT:
            set_current_action(f'{item.title}：连续识别失败 {_RECOGNITION_COUNT}/{RECOGNITION_MISS_LIMIT}，'
                + ('脱困后重试当前动作' if _RECOGNITION_RECOVERED else '重新识别当前动作'),
                run_started_at=run_at)
            return ExecuteResult(False, 'recognition_wait', result.message)
        if _RECOGNITION_RECOVERED:
            return ExecuteResult(False, 'recognition_exhausted',
                f'同动作脱困前后各连续{RECOGNITION_MISS_LIMIT}次识别失败；{result.status} {result.message}')
        _RECOGNITION_RECOVERED, _RECOGNITION_COUNT = True, 0
    elif not recognition:
        _RECOGNITION_KEY, _RECOGNITION_COUNT, _RECOGNITION_RECOVERED = None, 0, False
    recovery_capture = {}
    if (item.kind == 'repair' and kwargs.get('cfg') is not None
            and int(getattr(kwargs.get('win'), 'hwnd', 0) or 0)):
        from mm_assist.nav.map_atlas import _grab_navigation_client


        recovery_capture['grab'] = lambda: _grab_navigation_client(kwargs['cfg'], kwargs['win'])


    if _RECOVERY_FAILURE is None:
        try:
            shot = cache_fail_shot(kwargs.get('win'), tag=str(result.status or 'fail'))
        except Exception:
            shot = ''
        log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
            tag='recovery_origin', stage=result.status, extra=f'{result.message} · 原图={shot}',
            run_started_at=run_at)
    while _RECOVERY_COUNT < MAX_RECOVERIES or _RECOVERY_AFTER:
        if not eligible(result):
            break
        attempt = _RECOVERY_COUNT + (0 if _RECOVERY_AFTER else 1)
        set_current_action('重新识别当前界面，保留当前计划', run_started_at=run_at)
        _RECOVERY_FAILURE = result
        count_before = _RECOVERY_COUNT
        def dispatched(stamp):
            global _RECOVERY_COUNT, _RECOVERY_AFTER
            _RECOVERY_COUNT += 1
            _RECOVERY_AFTER = stamp
            set_current_action(f'脱困 {_RECOVERY_COUNT}/{MAX_RECOVERIES}：Esc已发出，等待刷新后验页',
                               run_started_at=run_at)
        try:
            repair_ready = ''
            if (not _RECOVERY_AFTER and item.kind == 'repair'
                    and result.status in {'entry', 'equipped', 'confirm'} and kwargs.get('win') is not None):
                from mm_assist.life_execute.repair_dialog import _repair_control_view
                for profile in ('repair_all', 'repair_intro'):
                    if _repair_control_view(kwargs['win'], profile) is not None:
                        repair_ready = profile
                        break
            if repair_ready:
                recovered = {'ok': True, 'action': f'resume_{repair_ready}', 'where_node': 'dialog'}
            else:
                recovered = recover_once(result.status, win=kwargs.get('win'),
                                         cancelled=lambda: not active(),
                                         after_input_at=_RECOVERY_AFTER, on_dispatch=dispatched,
                                         **({'native_only': True} if item.kind == 'gather' and item.gather_mode != 'skill' else {}),
                                         **recovery_capture) or {}
        except Exception as exc:
            recovered = {'ok': False, 'error': str(exc), 'waiting': bool(_RECOVERY_AFTER)}


        if 'esc_sent' not in recovered and _RECOVERY_COUNT == count_before and not _RECOVERY_AFTER:
            _RECOVERY_COUNT += 1
        if recovered.get('esc_sent') and _RECOVERY_COUNT == count_before:
            _RECOVERY_COUNT += 1
            _RECOVERY_AFTER = float(recovered.get('sent_at') or 0)
        if not active():
            return ExecuteResult(False, 'cancel', '脱困期间暂停或开始新一轮')
        log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
            tag=f'recovery_result_{attempt}', stage=result.status, ok=bool(recovered.get('ok')),
            extra=str(recovered), run_started_at=run_at)
        if any(token in str(recovered).lower() for token in
               ('click_', 'human_busy', 'focus_lost', 'pointer_moved', 'lease')):
            _RECOVERY_FAILURE = None
            return ExecuteResult(False, 'recovery_yield', str(recovered))
        if recovered.get('waiting'):
            if recovered.get('status') == 'stp_busy':

                _RECOVERY_WAIT_SINCE = None
            else:
                now = time.monotonic()
                if _RECOVERY_WAIT_SINCE is None:
                    _RECOVERY_WAIT_SINCE = now
                if now - _RECOVERY_WAIT_SINCE >= RECOVERY_PAGE_WAIT_S:
                    message = f'界面{RECOVERY_PAGE_WAIT_S:g}秒仍未就绪；原始失败：{result.status} {result.message}'
                    log_life_anomaly(plan_title=item.title, plan_id=item.id, kind=item.kind,
                        tag='recovery_page_timeout', stage=result.status, extra=message,
                        run_started_at=run_at)
                    if _RECOVERY_AFTER:
                        message += '；已发脱困输入未核验，不重发或重试业务动作'
                    _RECOVERY_FAILURE = None
                    _RECOVERY_WAIT_SINCE = None
                    return ExecuteResult(False, 'recovery_page_timeout', message)
            message = ('等待移动或当前游戏动作结束，不发出新动作'
                       if recovered.get('status') == 'stp_busy' else
                       '等待界面刷新并重新识别，保留当前计划')
            set_current_action(message, run_started_at=run_at)
            return ExecuteResult(False, 'recovery_wait', message)
        _RECOVERY_WAIT_SINCE = None
        _RECOVERY_AFTER = 0.0
        if recovered.get('ok'):
            set_current_action(f'脱困已确认：继续{item.title}', run_started_at=run_at)
            result = call()
            if recognition:
                _RECOVERY_FAILURE = None
                return _execute_with_recovery(execute, item, initial_result=result, **kwargs)
            if recovered.get('esc_sent') is False:


                break
        elif recovered.get('esc_sent') is False and not recovered.get('sent_at'):
            break
    _RECOVERY_FAILURE = None
    return result


def _resolve_life_win(cfg, get_win):
    win = None
    if get_win is not None:
        try:
            win = get_win()
        except Exception:
            win = None
    hwnd = int(getattr(win, "hwnd", 0) or 0) if win is not None else 0
    alive = False
    if hwnd > 0:
        try:
            import win32gui

            alive = bool(win32gui.IsWindow(hwnd))
        except Exception:
            alive = True
    if win is not None and alive:
        return win
    title = str(getattr(getattr(cfg, "window", None), "title_substr", "") or "")
    try:
        from mm_assist.platform.window import find_window

        return find_window(title) or find_window("Mobile") or find_window("瑪奇")
    except Exception:
        return win


def _pump_loop(cfg, get_win) -> None:
    from mm_assist.life_plan.controller import get_controller, tick_facility_progress

    try:
        while get_controller().running:
            if _watch_game_wait():
                time.sleep(.2)
                continue
            if get_controller().fishing is None:
                tick_facility_progress()
            st = get_controller()
            if st.current is None:
                time.sleep(0.2)
                continue
            win = _resolve_life_win(cfg, get_win)
            try:
                initial_result = _maybe_idle_stall(win) if st.fishing is None else None
                pump_life_once(cfg, win, initial_result=initial_result)
            except Exception as exc:
                failed = get_controller()
                cur = failed.current
                if (cur is not None and failed.life_started_at == st.life_started_at
                        and cur == st.current):
                    if failed.pending_action is None:
                        from mm_assist.life_plan.types import ExecuteResult
                        try:
                            pump_life_once(cfg, win, initial_result=ExecuteResult(
                                False, 'exec_exception', str(exc)))
                        except Exception:
                            _note_fail_and_continue(win=win, item=cur,
                                reason='exec_exception', extra=str(exc))
                    else:
                        _note_fail_and_continue(win=win, item=cur,
                            reason='exec_exception', extra=str(exc))
                from mm_assist.life_plan.anomalies import log_life_anomaly

                log_life_anomaly(
                    tag="exec_exception",
                    extra=str(exc),
                    action=get_controller().current_action,
                )
            time.sleep(0.05)
    except Exception as exc:
        from mm_assist.life_plan.anomalies import log_life_anomaly

        log_life_anomaly(tag="pump_died", extra=str(exc))


def start_life_pump(cfg, get_win) -> None:
    global _PUMP
    with _PUMP_LOCK:
        if _PUMP is not None and _PUMP.is_alive():
            return
        t = threading.Thread(target=_pump_loop, args=(cfg, get_win), daemon=True, name="life-repair-pump")
        _PUMP = t
        t.start()


def start_scenario_test(cfg, get_win, scenario: str, on_hint) -> bool:
    """与生产调度共用输入线程位置，不能并发测试、修理、备料。"""
    from mm_assist.life_plan.controller import get_controller
    from mm_assist.life_plan.live_test import run_scenario, scenarios
    if scenario not in scenarios():
        raise ValueError("未知测试场景")
    global _PUMP
    with _PUMP_LOCK:
        if pump_thread_alive() or get_controller().running or get_controller().preparing:
            on_hint("已有任务运行，不能同时测试")
            return False
        def run():
            try:
                run_scenario(cfg, _resolve_life_win(cfg, get_win), scenario, on_hint)
            except Exception as exc:
                on_hint(f"测试启动失败：{exc}")
        _PUMP = threading.Thread(target=run, daemon=True, name="life-scenario-test")
        _PUMP.start()
        return True


def start_escape_recovery(cfg, get_win, on_hint) -> bool:
    """手动脱困占用唯一输入线程；暂停中的计划与发出事实不变。"""
    from mm_assist.life_plan.controller import get_controller
    from mm_assist.life_execute.ui_recover import MAX_RECOVERIES, recover_once
    from mm_assist.tool_repair import clear_op_cancel, op_cancelled

    global _PUMP
    with _PUMP_LOCK:
        if pump_thread_alive() or get_controller().running or get_controller().preparing:
            on_hint('正在停止操作，结束后再脱困')
            return False
        run_at = get_controller().life_started_at
        clear_op_cancel()
        def stopped():
            st = get_controller()
            return op_cancelled() or st.running or st.life_started_at != run_at
        def run():
            try:
                win = _resolve_life_win(cfg, get_win)
                count, after = 0, 0.0
                wait_started = time.monotonic()
                def dispatched(stamp):
                    nonlocal count, after
                    count += 1
                    after = stamp
                    on_hint(f'脱困 {count}/{MAX_RECOVERIES}：Esc已发出，等待刷新后验页')
                while count < MAX_RECOVERIES or after:
                    if stopped():
                        return
                    on_hint('重新识别当前界面')
                    before = count
                    result = recover_once('manual_escape', win=win, cancelled=stopped,
                                          after_input_at=after, on_dispatch=dispatched)
                    if 'esc_sent' not in result and count == before:
                        count += 1
                    if stopped():
                        return
                    if any(token in str(result).lower() for token in
                           ('click_', 'human_busy', 'focus_lost', 'pointer_moved', 'lease')):
                        on_hint(f'脱困停止：{result}')
                        return
                    if result.get('waiting'):
                        on_hint('等待移动结束或界面刷新，不发出新动作')
                        if time.monotonic() - wait_started >= INPUT_PAGE_WAIT_S:
                            on_hint('界面未就绪，停止本次脱困')
                            return
                        time.sleep(0.1)
                        continue
                    after = 0.0
                    if result.get('ok'):
                        on_hint('脱困已确认：主界面')
                        return
                    if result.get('esc_sent') is False and not result.get('sent_at'):
                        on_hint(f'脱困停止：{result}')
                        return
                on_hint('两次脱困未确认主界面')
            except Exception as exc:
                on_hint(f'脱困停止：{exc}')
            finally:
                _clear_pump_if_self()
        _PUMP = threading.Thread(target=run, daemon=True, name='life-escape-recovery')
        _PUMP.start()
        return True


def start_life_prepare(cfg, get_win, *, snapshot_fn=None, on_hint=None,
                       pause_on_failure: bool = False, task=None) -> bool:
    """与测试/修理互斥。快照在泵位线程；暂停后即使扫完也不能置 running。"""
    from mm_assist.life_plan.controller import (
        apply_prepared_snapshot,
        get_controller,
        mark_life_preparing,
    )
    from mm_assist.life_plan.snapshot import take_snapshot

    global _PUMP
    with _PUMP_LOCK:
        if pump_thread_alive() or get_controller().running or get_controller().preparing:
            return False
        token, _ = mark_life_preparing(pause_on_failure=pause_on_failure, task=task)

        def run():
            hint = on_hint or (lambda _m: None)
            start_pump = False
            try:
                while game_wait := _watch_game_wait():
                    state = get_controller()
                    if not state.preparing or state.paused or state.prepare_token != token:
                        return
                    hint(game_wait)
                    time.sleep(.2)
                hint("准备中")
                if task is not None and task.mode == 'fishing':
                    from mm_assist.life_plan.fishing_runtime import take_fishing_snapshot
                    snap_fn = snapshot_fn or take_fishing_snapshot
                else:
                    snap_fn = snapshot_fn or take_snapshot
                snap = snap_fn(budget_s=0, include_skills=True)
                view = apply_prepared_snapshot(snap, token)
                if not view.running:
                    hint(view.current_action or "准备已取消")
                    return
                start_pump = cfg is not None and get_win is not None
            except Exception as exc:
                from mm_assist.life_plan.snapshot import failed_snapshot

                apply_prepared_snapshot(failed_snapshot(f"prepare_error:{exc}"), token)
                hint(f"开始失败:{exc}")
            finally:
                _clear_pump_if_self()
            if start_pump:
                start_life_pump(cfg, get_win)

        _PUMP = threading.Thread(target=run, daemon=True, name="life-start-prepare")
        _PUMP.start()
        return True


def _clear_pump_if_self() -> None:
    global _PUMP
    with _PUMP_LOCK:
        if _PUMP is threading.current_thread():
            _PUMP = None


def attach_life_plan_controls(parent, *, tk_mod, cfg=None, get_win=None):
    import tkinter as tk
    from tkinter import ttk

    from mm_assist.life_plan.controller import get_controller, pause_life, resume_life

    _ = tk_mod
    from mm_assist.platform.tk_layout import FONT_FAMILY
    font = (FONT_FAMILY, 8)
    box = tk.LabelFrame(parent, text="生活技能", font=font)
    box.pack(fill="x", padx=8, pady=(0, 8))
    btns = tk.Frame(box)
    btns.pack(anchor="w", padx=6, pady=(4, 2))
    hint = tk.StringVar(value="")
    tk.Label(box, textvariable=hint, font=font, justify="left", wraplength=640).pack(
        anchor="w", padx=6, pady=(0, 4)
    )

    tabs = ttk.Notebook(box)
    tabs.pack(fill="both", expand=True, padx=6, pady=(0, 4))
    life_page, tools_page = ttk.Frame(tabs), ttk.Frame(tabs)
    tabs.add(life_page, text="生活备料")
    tabs.add(tools_page, text="生活工具")
    life_start = tk.Frame(life_page)
    life_start.pack(anchor="w", padx=4, pady=4)
    tools = None

    plan_var = tk.StringVar()
    proc_var = tk.StringVar()
    need_caption = tk.StringVar()
    need_left = tk.StringVar()
    need_right = tk.StringVar()
    overview_fr = tk.Frame(life_page)
    overview_fr.pack(fill="x", padx=6, pady=(0, 4))
    overview_fr.columnconfigure(0, weight=1, uniform='overview_columns')
    overview_fr.columnconfigure(1, weight=1, uniform='overview_columns')
    plan_fr = tk.LabelFrame(overview_fr, text="计划表", font=font)
    plan_fr.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
    tk.Label(
        plan_fr, textvariable=plan_var, font=font, justify="left", wraplength=300, anchor="nw"
    ).pack(anchor="w", padx=4, pady=2)
    proc_fr = tk.LabelFrame(overview_fr, text="加工状态", font=font)
    proc_fr.grid(row=0, column=1, sticky="nsew", padx=(3, 0))
    tk.Label(
        proc_fr, textvariable=proc_var, font=font, justify="left", wraplength=300, anchor="nw"
    ).pack(anchor="w", padx=4, pady=2)
    need_fr = tk.LabelFrame(life_page, text="必要物品", font=font)
    need_fr.pack(fill="x", padx=6, pady=(0, 4))
    need_fr.columnconfigure(0, weight=1, uniform='need_columns')
    need_fr.columnconfigure(1, weight=1, uniform='need_columns')
    tk.Label(need_fr, textvariable=need_caption, font=font, justify='left',
             wraplength=620, anchor='nw').grid(row=0, column=0, columnspan=2, sticky='nw', padx=4, pady=2)
    for column, variable in enumerate((need_left, need_right)):
        tk.Label(need_fr, textvariable=variable, font=font, justify='left',
                 wraplength=300, anchor='nw').grid(row=1, column=column, sticky='nw', padx=4, pady=2)

    def _refresh() -> None:
        st = get_controller()
        plan_var.set(format_life_plan_block(st))
        proc_var.set(format_life_process_block(st))
        caption, left, right = format_life_needs_columns(st)
        need_caption.set(caption)
        need_left.set(left)
        need_right.set(right)
        if tools is not None:
            tools.refresh(st)

    _refresh()

    def _start(*, pause_on_failure: bool = False, task=None) -> bool:
        if pump_thread_alive():
            _hint("已有任务运行，先停止再开始")
            return False
        _hint("准备中")
        try:
            if not start_life_prepare(cfg, get_win, on_hint=_hint, pause_on_failure=pause_on_failure, task=task):
                _hint("已有任务运行，先停止再开始")
                return False
        except Exception as exc:
            _hint(f"开始失败:{exc}")
            return False
        _refresh()
        return True

    def _pause() -> None:
        pause_life()
        _refresh()

    def _resume(*, pause_on_failure: bool | None = None) -> None:
        if pump_thread_alive():
            _hint("已有任务仍在结束，请稍后恢复")
            return
        try:
            if pause_on_failure is None:
                pause_on_failure = get_controller().pause_on_failure
            st = resume_life(pause_on_failure=pause_on_failure)
            if st.running and cfg is not None and get_win is not None:
                start_life_pump(cfg, get_win)
            elif not st.running:
                _hint(st.current_action or "无法恢复")
        except Exception as exc:
            _hint(f"恢复失败:{exc}")
        _refresh()

    def _hint(msg: str) -> None:
        def _apply() -> None:
            hint.set(str(msg)[:160])

        try:
            parent.after(0, _apply)
        except Exception:
            _apply()

    def _stop_ops() -> None:
        try:
            from mm_assist.config import ROOT
            import json as _json

            p = ROOT / "logs" / "stop_ops_click.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                _json.dumps({"ts": time.time(), "via": "statusbar_stop_ops"}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
        _pause()
        request_stop_repair()
        _hint("已停止操作")

    tk.Button(life_start, text="生活备料", command=_start, font=font).pack(side="left", padx=4)
    tk.Button(btns, text="暂停", command=_pause, font=font).pack(side="left", padx=4)
    tk.Button(btns, text="恢复", command=_resume, font=font).pack(side="left", padx=4)
    tk.Button(btns, text="执行记录", command=lambda: execution_records.show_records(parent), font=font).pack(side="left", padx=4)
    tk.Button(btns, text="停止操作", command=_stop_ops, font=font).pack(side="left", padx=4)

    from mm_assist.life_plan.task_ui import LifeTaskPanels
    tools = LifeTaskPanels(tools_page, start=lambda task: _start(task=task))
    tools.main_notebook = tabs
    _refresh()

    def _test(scenario: str) -> None:
        start_scenario_test(cfg, get_win, scenario, _hint)

    def _escape_via_cmd() -> None:
        start_escape_recovery(cfg, get_win, _hint)

    def _poll() -> None:
        execution_records.checkpoint()
        try:
            from mm_assist.life_plan.cmd_file import consume_life_cmd

            applied = consume_life_cmd(
                start_fn=_start,
                resume_fn=_resume,
                escape_fn=_escape_via_cmd,
                test_fn=_test,
            )
            if applied == "start":
                _hint("已按文件指令开始")
            elif applied == "resume":
                _hint("已按文件指令恢复")
        except Exception:
            pass
        _refresh()
        try:
            parent.after(500, _poll)
        except Exception:
            pass

    try:
        parent.after(500, _poll)
    except Exception:
        pass
    return tools
