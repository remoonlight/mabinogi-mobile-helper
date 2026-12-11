"""从已登记加工配方的材料卡打开獲得方法。"""

from __future__ import annotations

from mm_assist.memory.readers.ui_stack import native_sample_age_valid
from mm_assist.life_execute.ui_logic import UiTarget

import time
from typing import Any, Callable

from mm_assist.life_execute.gather_wait import HOLD_IDLE_S, WAIT_GATHER_S, wait_gather_idle
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.life_plan.recipes import OBTAIN_RESOURCE_NAMES, PROCESS_GATHER_SOURCES
from mm_assist.perception import sap_sense

OBTAIN_MATS = frozenset({'樹液', *PROCESS_GATHER_SOURCES})


def execute_obtain_gather(
    cfg: Any = None,
    win: Any = None,
    *,
    mat: str,
    items: dict[str, int] | None = None,
    do_click: Callable[[int, int], bool] | None = None,
    read_items: Callable[[], dict[str, int] | None] | None = None,
    grab: Callable[[], Any] | None = None,
    on_progress: Callable[[str], None] | None = None,
    read_stp: Callable[[], int | None] | None = None,
    read_page: Callable[[], Any] | None = None,
    observe: Callable[[], Any] | None = None,
    now_fn: Callable[[], float] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    hold_s: float | None = None,
    wait_s: float | None = None,
    observe_only: bool = False,
    already_started: bool = False,
    root: Any = None,
    obtain_open: bool = False,
    **kwargs: Any,
) -> ExecuteResult:
    from mm_assist.life_execute.ui_act import click_spot, prepare_to, pump_aborted
    from mm_assist.life_execute.ui_logic import resolve_navigation

    name = str(mat or '').strip()
    if name not in OBTAIN_MATS and not obtain_open:
        return ExecuteResult(False, 'bad_mat', '不是獲得方法采集材料')
    if grab is None and win is None:
        return ExecuteResult(False, 'need_context', '獲得方法采集需要游戏窗')
    facility, recipe = PROCESS_GATHER_SOURCES.get(name, ('wood', sap_sense.RECIPE))

    def click(x: int, y: int) -> bool:
        if do_click is not None:
            return bool(do_click(x, y))
        from mm_assist.safety.input import click_client

        return bool(click_client(win, x, y)) if win is not None else False

    def frame_now() -> Any:
        from mm_assist.life_plan.game_stop import sample_client
        return sample_client(win,grab=grab,native_only=kwargs.get('native_only'))

    def wait_end() -> ExecuteResult:
        if kwargs.get('defer_completion'):
            return ExecuteResult(False, 'action_pending', f'{name}采集已发出，等待主界面待机', action_issued=True)
        return wait_gather_idle(
            observe=observe,
            read_stp=read_stp if observe is None else None,
            read_page=read_page if observe is None else None,
            now_fn=now_fn,
            sleep_fn=sleep_fn,
            cancelled=pump_aborted,
            wait_s=WAIT_GATHER_S if wait_s is None else wait_s,
            hold_s=HOLD_IDLE_S if hold_s is None else hold_s,
            read_items=read_items,
            message_ok=f'{name} 主界面待机',
            already_started=bool(already_started) if observe_only else False,
            issued=True,
            root=root,
            grab=frame_now if observe is None and read_stp is None and read_page is None else None,
        )

    issued = bool(observe_only)

    def action_issued() -> None:
        nonlocal issued
        issued = True
        callback = kwargs.get('on_action_issued')
        if callback is not None:
            callback()

    armed = do_click is None
    from mm_assist.safety.lease import production_input_scope
    with production_input_scope(armed):
        try:
            if observe_only:
                return wait_end()
            resolver = kwargs.get('resolve')
            if resolver is None:
                resolver = (lambda image: resolve_navigation(image, native_only=True)) if kwargs.get('native_only') else resolve_navigation
            if not obtain_open and (kwargs.get('resolve') is not None or armed and win is not None):
                current = resolver(frame_now())
                current_native = getattr(current, 'mmml_view', None) or {}
                obtain_open = (current.stack_ready and current.node == f'obtain_method:{name}'
                    and native_sample_age_valid(time.time() - current.stack_sampled_ts, max_age_s=3, future_tolerance_s=0)
                    and current_native.get('profile') == 'obtain' and current_native.get('item_name') == name)
            for target, item_name in (() if obtain_open else (('facility_recipe', recipe), ('obtain_method', name))):
                nav = prepare_to(UiTarget(target, facility=facility, item_name=item_name), grab=frame_now, click=click, on_progress=on_progress,
                                 root=root, 
                                 read_stp=read_stp or ((lambda: 0) if not armed else None),
                                 sleep_fn=sleep_fn, **({'native_only': True} if kwargs.get('native_only') else {}))
                if not nav.ok:
                    return nav
            deadline = time.monotonic() + 2.
            for observation in range(20):
                if pump_aborted():
                    return ExecuteResult(False, 'cancel', '获得页复核已取消')
                frame = frame_now()
                where = resolver(frame)
                sampled = where.stack_sampled_ts
                if (where.stack_ready and sampled and native_sample_age_valid(time.time() - sampled, max_age_s=3, future_tolerance_s=0)
                        and where.node == f'obtain_method:{name}'):
                    break
                if observation == 19 or time.monotonic() >= deadline:
                    import logging
                    logging.getLogger(__name__).warning('obtain_page item=%s node=%s source=%s native=%r',
                        name, where.node, getattr(where, 'source', ''), getattr(where, 'mmml_view', None))
                    return ExecuteResult(False, 'need_verify', f'未确认{name}的獲得方法页，暂不采集')
                (sleep_fn or time.sleep)(min(.1, max(0., deadline - time.monotonic())))
            native = getattr(where, 'mmml_view', None) or {}
            label = '伐木'
            if name == '樹液':
                xy = sap_sense.locate(frame, 'woodcut', root=root, memory_view=native)
            else:
                from mm_assist.memory.readers.living_skill_ui import SKILL_NAMES
                from mm_assist.perception.process_sense import _memory_facility_button
                labels = set(native.get('buttons', {})) & set(SKILL_NAMES.values())
                if obtain_open:
                    from mm_assist.life_plan.recipes import GATHER_NODE
                    expected = GATHER_NODE.get(name, ('', ''))[0]
                    if expected in SKILL_NAMES.values():
                        labels &= {expected}
                    if name in {'滴答螢火蟲', '獨角仙'}:
                        labels &= {'昆蟲採集'}
                from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS
                if name in CRYSTAL_VARIANTS.values():
                    labels &= {'昆蟲採集'}
                if native.get('profile') != 'obtain' or native.get('item_name') != name:
                    return ExecuteResult(False, 'gather_source_missing', f'未确认{name}唯一采集来源')
                if len(labels) == 1:
                    label, = labels
                    source_view = native
                elif (obtain_open or name in OBTAIN_RESOURCE_NAMES) and not labels:
                    from mm_assist.life_plan.recipes import GATHER_NODE
                    label = OBTAIN_RESOURCE_NAMES.get(name, GATHER_NODE.get(name, ('', ''))[1])
                    rows = [row for row in native.get('button_rows', [])
                            if label and label in row.get('labels', []) and row.get('usable') is True]
                    recommended = [row for row in rows if '推薦' in row['labels']]
                    if len(recommended) == 1:
                        rows = recommended
                    if len(rows) != 1:
                        return ExecuteResult(False, 'gather_source_missing', f'未确认{name}唯一采集地点')
                    deadline = time.monotonic() + 2.
                    paired = False
                    for attempt in range(20):
                        if pump_aborted():
                            return ExecuteResult(False, 'cancel', '采集地点复核已取消')
                        fresh = resolver(frame_now())
                        paired = (fresh.stack_ready and fresh.node == where.node
                            and native_sample_age_valid(time.time() - fresh.stack_sampled_ts, max_age_s=3, future_tolerance_s=0)
                            and getattr(fresh, 'mmml_view', None) == native)
                        if paired or attempt == 19 or time.monotonic() >= deadline:
                            break
                        (sleep_fn or time.sleep)(min(.1, max(0., deadline - time.monotonic())))
                    if not paired:
                        import logging
                        logging.getLogger(__name__).warning('obtain_pair item=%s source=%s node=%s initial=%r fresh=%r',
                            name, label, fresh.node, native, getattr(fresh, 'mmml_view', None))
                        return ExecuteResult(False, 'need_verify', '采集地点事实变化，暂不点击')
                    source_view = {**native, 'buttons': {label: rows[0]}}
                else:
                    return ExecuteResult(False, 'gather_source_missing', f'未确认{name}唯一采集来源')
                hit = _memory_facility_button(frame, source_view, label, '')
                xy = tuple(hit['click_client']) if hit.get('ok') else None
            if xy is None:
                return ExecuteResult(False, 'sap_woodcut_missing' if name == '樹液' else 'gather_source_missing',
                                     f'找不到{name}獲得方法的{label}')
            err = click_spot(click, xy, label, on_progress=on_progress, wait_refresh=False,
                             root=root, on_dispatch=action_issued)
            return err if err is not None else wait_end()
        except Exception as exc:
            return ExecuteResult(False, 'error', str(exc), action_issued=issued)
