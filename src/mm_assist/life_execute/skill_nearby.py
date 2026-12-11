"""生活技能格 → 详情物 → 寻找附近。流程结束=曾 stp=1 后新鲜主界面明确待机。"""

from __future__ import annotations

from mm_assist.memory.readers.ui_stack import sample_in_window
from mm_assist.life_execute.ui_logic import UiTarget

from mm_assist.life_plan.game_stop import operation_wall_time

import time
from pathlib import Path
from typing import Any, Callable

from mm_assist.life_execute.gather_wait import HOLD_IDLE_S, WAIT_GATHER_S, wait_gather_idle
from mm_assist.life_plan.types import ExecuteResult


def _client_of(hit: Any) -> tuple[int, int] | None:
    from mm_assist.life_execute.ui_logic import recognized_click_xy

    return recognized_click_xy(hit)


def gather_resume_layer(zh: str, node: str) -> str:
    """栏上已在采集链哪一层。detail/grid/profile 禁止先清回主界面。"""
    from mm_assist.life_execute.ui_logic import graph_node

    text = str(zh or "")
    g = graph_node(str(node or ""))
    if "技能详情" in text or g == "gather_detail":
        return "detail"
    if "生活技能" in text or g in {"life_grid", "gather_skill"}:
        return "grid"
    if "角色" in text or g == "profile":
        return "profile"
    if "主界面-待机" in text or g == "main_hud":
        return "hud"
    return ""


def execute_skill_nearby(
    cfg: Any = None,
    win: Any = None,
    *,
    skill_id: str,
    item_name: str,
    output: str,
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
    root: Path | None = None,
    **kwargs: Any,
) -> ExecuteResult:
    """已在技能详情则直接寻找附近；已在角色/生活技能则接着开，不先点退出。"""
    _ = (cfg, kwargs)
    sid = str(skill_id or "").strip()
    detail = str(item_name or "").strip()
    out_name = str(output or "").strip()
    action_stage = '前往钓鱼场' if sid == 'fish' else '寻找附近位置'
    from mm_assist.life_plan.node_inspect import LIFE_GRID_GATHER
    if not detail or not out_name or sid not in {key for name,key in LIFE_GRID_GATHER}:
        return ExecuteResult(ok=False, status="bad_skill", message="未知采集技能")

    def _prog(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def _click(x: int, y: int) -> bool:
        if do_click is not None:
            return bool(do_click(x, y))
        if win is None:
            return False
        from mm_assist.safety.input import click_client

        return bool(click_client(win, x, y))

    def _frame() -> Any:
        from mm_assist.life_plan.game_stop import sample_client
        return sample_client(win,grab=grab,native_only=kwargs.get('native_only'))

    if grab is None and win is None:
        return ExecuteResult(ok=False, status="need_context", message="采集需要游戏窗")

    armed = do_click is None
    from mm_assist.safety.lease import production_input_scope
    with production_input_scope(armed):
        try:
            from mm_assist.life_execute.ui_act import click_spot, prepare_to
            from mm_assist.life_execute.ui_logic import graph_node, read_inspect_record
            from mm_assist.perception.item_sense import (
                locate_find_nearby,
            )
            from mm_assist.platform.window import is_foreground
            from mm_assist.safety.input import foreground_input_enabled

            if armed and win is not None and not foreground_input_enabled(win.hwnd) and not is_foreground(win.hwnd):
                return ExecuteResult(
                    ok=False,
                    status="not_foreground",
                    message="游戏窗口未前台：请手动切到游戏后再测",
                )

            def _stp() -> int | None:
                if read_stp is not None:
                    return read_stp()
                from mm_assist.perception.state_ui import read_state_ui

                view = read_state_ui()
                if view is None:
                    return None
                raw = getattr(view, "raw", None)
                payload = raw if isinstance(raw, dict) else {}
                if payload.get("stp") is None:
                    return None
                try:
                    return int(payload.get("stp"))
                except (TypeError, ValueError):
                    return None

            def _wait_end() -> ExecuteResult:
                from mm_assist.life_execute.ui_act import pump_aborted

                if kwargs.get("defer_completion"):
                    return ExecuteResult(False, "action_pending", "动作已发出，等待连续两段2秒 stp=0", action_issued=True)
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
                    message_ok=f"{out_name} 主界面待机",
                    already_started=bool(already_started) if observe_only else False,
                    issued=True,
                    root=root,
                    grab=_frame if observe is None and read_stp is None and read_page is None else None,
                )

            if observe_only:
                return _wait_end()

            def _one(stage: str, pt: tuple[int, int] | None) -> ExecuteResult | None:
                err = click_spot(_click, pt, stage, on_progress=_prog,
                    wait_refresh=not (sid == 'fish' and kwargs.get('defer_completion') and stage == action_stage),
                    on_dispatch=kwargs.get("on_action_issued") if stage == action_stage else None)
                if err is not None:
                    return err
                return None

            rec = read_inspect_record(root=root)
            node_s = str((rec or {}).get("node") or "")
            insp = graph_node(node_s)
            zh = str((rec or {}).get("zh") or "").strip()
            layer = gather_resume_layer(zh, node_s or insp)

            def _wanted_skill_list() -> bool:
                if insp != "gather_skill":
                    return False
                suffix = node_s.split(":", 1)[1] if ":" in node_s else ""
                return suffix == sid
            if "动作中" in zh and layer in {"", "hud"}:
                return ExecuteResult(
                    ok=False,
                    status="stp_busy",
                    message="主界面动作中，不点、不换条",
                )
            if not layer:
                if insp == "main_hud" and _stp() == 1:
                    return ExecuteResult(
                        ok=False,
                        status="stp_busy",
                        message="主界面动作中，不点、不换条",
                    )
                if insp in {"", "unknown"}:
                    return ExecuteResult(
                        ok=False,
                        status="unknown_ui",
                        message="认不出界面，不点、不换条",
                    )
                layer = "resume"

            if layer != "detail" and not _wanted_skill_list():
                nav = prepare_to(
                    UiTarget("gather_skill", skill_id=sid),
                    grab=_frame,
                    click=_click,
                    on_progress=_prog,
                    root=root,
                    title=f"采集 {out_name}",
                    read_stp=_stp,
                    **({'native_only': True} if kwargs.get('native_only') else {}),
                )
                if not nav.ok:
                    return nav

            resolver = kwargs.get('resolve')
            if resolver is None:
                from mm_assist.life_execute.ui_logic import resolve_navigation
                resolver = (lambda image: resolve_navigation(image, native_only=True)) if kwargs.get('native_only') else resolve_navigation
            captured_at = time.time()
            frame = _frame()
            from mm_assist.perception.item_sense import fold_zh
            def detail_hit(image,started):
                where=resolver(image)
                fact=getattr(where,'mmml_view',None) or {}
                if (not getattr(where,'stack_ready',False) or fact.get('profile')!='skill_detail'
                        or fact.get('skill_id')!=sid
                        or not sample_in_window(float(getattr(where,'stack_sampled_ts',0) or 0), started, clock=time.time, future_tolerance_s=.05)):
                    return '',{'ok':False,'error':'invalid_native_detail'}
                return str(where.node),locate_find_nearby(image,root=root,memory_view=fact)
            detail_node,nearby=detail_hit(frame,captured_at) if layer=='detail' else ('',None)
            if layer == 'detail' and fold_zh(detail_node) != fold_zh(f'gather_detail:{detail}'):
                return ExecuteResult(False, 'wrong_gather_detail',
                                     f'当前详情不是{detail}，不点被遮挡的列表或尋找附近')
            need_item = layer != "detail"
            item: dict[str, Any] | None = {"ok": False}
            if need_item:
                _prog(f"定位 {detail}")
                item = None
                from mm_assist.life_execute import skill_list
                from mm_assist.life_execute.ui_act import pump_aborted
                from mm_assist.life_plan.controller import get_controller
                owner = get_controller()
                def list_cancelled():
                    if pump_aborted():
                        return True
                    current = get_controller()
                    return bool(armed and owner.running and (not current.running
                        or current.life_started_at != owner.life_started_at or current.current != owner.current))
                def drag(x,y0,xx,y1):
                    if kwargs.get('do_drag') is not None:
                        return kwargs['do_drag'](x,y0,xx,y1,end_hold_s=.4)
                    from mm_assist.safety.input import drag_client
                    return drag_client(win,x,y0,xx,y1,end_hold_s=.4)
                def validate(image, captured_at):
                    where = resolver(image)
                    fact=getattr(where,'mmml_view',None) or {}
                    return where if (getattr(where,'stack_ready',False)
                        and str(where.node) == 'gather_skill:'+sid
                        and fact.get('profile')=='skill' and fact.get('skill_id')==sid
                        and sample_in_window(float(getattr(where,'stack_sampled_ts',0) or 0), captured_at, clock=time.time, future_tolerance_s=.05)) else False
                frame, item, error = skill_list.seek_item(frame,item,skill_id=sid,name=detail,
                    grab=_frame,drag=drag if kwargs.get('do_drag') is not None or (armed and win is not None) else None,
                    validate=validate,cancelled=list_cancelled,
                    captured_at=captured_at,sleep=time.sleep,on_scroll=lambda:_prog('下翻详情物'),root=root)
                if error is not None:
                    return error
                err = _one(f"点{detail}", _client_of(item))
                if err:
                    return err
                captured_at=time.time()
                frame = _frame()
                detail_node,nearby=detail_hit(frame,captured_at)
            if not nearby.get("ok"):
                from mm_assist.life_execute.ui_logic import skip_wait_ui_params

                if not skip_wait_ui_params():
                    until = operation_wall_time() + 2.0
                    while operation_wall_time() < until:
                        time.sleep(0.25)
                        captured_at=time.time()
                        frame = _frame()
                        detail_node,nearby=detail_hit(frame,captured_at)
                        if nearby.get("ok"):
                            break
            actual = detail_node
            expected = f'gather_detail:{detail}'
            if fold_zh(actual) != fold_zh(expected):
                return ExecuteResult(False, 'wrong_gather_detail',
                                     f'详情目标不符或未认出：{actual or "未知"}；需要{detail}')
            err = _one(action_stage, _client_of(nearby))
            if err:
                return err
            return _wait_end()
        except Exception as exc:
            return ExecuteResult(ok=False, status="error", message=str(exc))
