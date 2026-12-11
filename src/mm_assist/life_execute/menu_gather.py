from mm_assist.memory.readers.ui_stack import native_sample_age_valid
from mm_assist.life_execute.ui_logic import UiTarget
from mm_assist.life_plan.types import ExecuteResult


def execute_menu_gather(cfg=None, win=None, *, mat, skill='', detail='', items=None,
                        grab=None, do_click=None, **kwargs):
    import time
    from mm_assist.life_execute import ui_act, ui_logic
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    from mm_assist.life_plan.controller import get_controller
    from mm_assist.life_plan.node_inspect import LIFE_GRID_GATHER
    from mm_assist.life_plan.recipes import OBTAIN_RESOURCE_NAMES
    from mm_assist.safety.lease import in_production_mode, in_test_mode, production_mode
    owner = get_controller()
    def cancelled():
        current = get_controller()
        return (ui_act.pump_aborted() or current.paused or current.life_started_at != owner.life_started_at
                or current.current != owner.current or current.running != owner.running)
    def frame():
        from mm_assist.life_plan.game_stop import sample_client
        return sample_client(win,grab=grab)
    def click(x, y):
        if cancelled():return False
        if do_click is not None:return do_click(x, y)
        from mm_assist.safety.input import click_client
        return click_client(win, x, y)
    if grab is None and win is None:
        return ExecuteResult(False, 'need_context', '零库存采集菜单需要游戏窗')
    resolve = kwargs.get('resolve') or (lambda image: ui_logic.resolve_navigation(image, native_only=True))
    preferred = ui_act.skill_id_for('採集藥草' if mat == '魔力藥草' else skill)
    skills = [preferred] if preferred else [sid for name, sid in LIFE_GRID_GATHER]
    candidates = [mat] if mat == '魔力藥草' else [OBTAIN_RESOURCE_NAMES.get(mat), detail, mat]
    candidates = list(dict.fromkeys(name for name in candidates if name and name != '獲得方法'))
    own_production = do_click is None and not in_test_mode() and not in_production_mode()
    try:
        if own_production:production_mode(True)
        for sid in skills:
            if cancelled():return ExecuteResult(False, 'cancel', '已停止操作')
            result = ui_act.prepare_to(UiTarget('gather_skill', skill_id=sid), grab=frame, click=click, 
                native_only=True, resolve=resolve, on_progress=kwargs.get('on_progress'),
                root=kwargs.get('root'), sleep_fn=kwargs.get('sleep_fn'), read_stp=kwargs.get('read_stp'))
            if not result.ok:return result
            views = []
            for _ in range(2):
                if cancelled():return ExecuteResult(False, 'cancel', '已停止操作')
                where = resolve(frame())
                native = getattr(where, 'mmml_view', None) or {}
                if (not getattr(where, 'stack_ready', False) or where.node != 'gather_skill:' + sid
                        or native.get('profile') != 'skill' or native.get('skill_id') != sid
                        or not native_sample_age_valid(time.time() - getattr(where, 'stack_sampled_ts', 0), max_age_s=3, future_tolerance_s=0)):
                    return ExecuteResult(False, 'item_list_unknown', '采集菜单尚未读就绪，不查找物品')
                views.append(native)
            if views[0] != views[1]:
                return ExecuteResult(False, 'item_list_moving', '采集菜单事实变化，等待重新识别')
            models = views[1].get('models')
            if not isinstance(models, list) or any(not isinstance(name, str) for name in models):
                return ExecuteResult(False, 'item_list_unknown', '采集菜单缺少完整物品列表')
            matches = [name for name in candidates if name in models]
            if not matches:continue
            options = {**kwargs, 'resolve': resolve, 'native_only': True}
            return execute_skill_nearby(cfg, win, skill_id=sid, item_name=matches[0], output=mat,
                items=items, grab=frame, do_click=do_click, **options)
        if cancelled():return ExecuteResult(False, 'cancel', '已停止操作')
        from mm_assist.life_execute.insect_obtain import INSECT_MATS, execute_insect_obtain
        if mat in INSECT_MATS:
            return execute_insect_obtain(cfg,win,mat=mat,items=items,grab=frame,
                do_click=do_click,**{**kwargs,'native_only':True})
        from mm_assist.life_plan.recipes import PROCESS_GATHER_SOURCES
        if mat in PROCESS_GATHER_SOURCES:
            from mm_assist.life_execute.obtain_gather import execute_obtain_gather
            return execute_obtain_gather(cfg,win,mat=mat,items=items,grab=frame,
                do_click=do_click,**kwargs)
        return ExecuteResult(False, 'gather_source_missing', f'找不到{mat}的采集菜单物品')
    finally:
        if own_production:production_mode(False)
