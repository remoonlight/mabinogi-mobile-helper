from mm_assist.life_execute.ui_logic import UiTarget
def _phase_key(fact):
    import json,hashlib
    model=[fact.get(key) for key in ('identity','model_identity','dialogue_text','display_text')]
    model.append((fact.get('process_identity') or {}).get('birth'))
    return hashlib.sha256(json.dumps(model,ensure_ascii=False).encode('utf8')).hexdigest()[:16]


def _preserve_daily_input(win, fact, state, evidence, profile):
    import json,time,os,hashlib
    from mm_assist.config import ROOT,load_config
    from mm_assist.life_plan.controller import _latest_daily_reset
    from mm_assist.life_plan.game_stop import _capture_evidence
    from mm_assist.platform.capture import save_capture
    if not evidence.get('memory_fields'):
        raise RuntimeError('attendance native evidence missing')
    folder=ROOT/'logs/life_attendance'/str(int(_latest_daily_reset(time.time())))
    phase=_phase_key(fact)
    path=folder/f'{fact["game_pid"]}_{profile}_{phase}_native.json'
    attempt=folder/f'{fact["game_pid"]}_{profile}_{phase}_attempt.json'
    if attempt.exists():
        return False
    folder.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        image=save_capture(_capture_evidence(load_config(),win),folder,prefix=profile+'_before')
        path.write_text(json.dumps({**evidence,'at':time.time(),'watch_pid':os.getpid(),
            'run_started_at':state.life_started_at,'fact':fact,'source_image':str(image),
            'source_image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
            'client_size':[win.width,win.height],
            'daily_only':True},ensure_ascii=False,separators=(',',':')),encoding='utf8')
    with attempt.open('x',encoding='utf8') as output:
        json.dump({'at':time.time(),'watch_pid':os.getpid(),'run_started_at':state.life_started_at,
            'profile':profile,'status':'reserved_before_dispatch','native_evidence':str(path)},output)
    return True


def _handle_stella_recommendation(win, state):
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.life_execute.ui_nav import ensure_node
    from mm_assist.life_plan.controller import get_controller, set_current_action
    from mm_assist.life_plan.game_stop import sample_client
    from mm_assist.safety.input import click_client, foreground_input_scope
    from mm_assist.safety.lease import in_production_mode, in_test_mode, production_mode

    where = resolve_navigation(None, native_only=True, client_size=(win.width, win.height))
    native = where.mmml_view or {}
    if native.get('owner_kind') != 'stella_recommend':
        return False
    def active():
        current = get_controller()
        return (current.running and not current.paused and current.current == state.current
                and current.life_started_at == state.life_started_at)
    if not active():
        return True
    own_production = not in_test_mode() and not in_production_mode()
    try:
        if own_production:
            production_mode(True)
        with foreground_input_scope(win.hwnd, win=win):
            result = ensure_node(UiTarget('main_hud'), grab=lambda: sample_client(win), native_only=True,
                click=lambda x,y: active() and click_client(win,x,y,method='sendinput',refocus=True))
        if active():
            set_current_action('StellaPick：已按右上角关闭返回游戏' if result.ok
                               else 'StellaPick：等待原生关闭结果，保留当前计划',
                               run_started_at=state.life_started_at)
        return True
    finally:
        if own_production:
            production_mode(False)


def handle_attendance(win, state):
    from mm_assist.life_execute.repair_dialog import _repair_control_view, _click_repair_control
    from mm_assist.life_plan.controller import get_controller, set_current_action
    from mm_assist.safety.lease import in_production_mode, in_test_mode, production_mode
    from mm_assist.safety.input import foreground_input_scope

    if (win is None or not getattr(win, 'hwnd', 0)
            or min(getattr(win, 'width', 0), getattr(win, 'height', 0)) < 100):
        return False
    if _handle_stella_recommendation(win, state):
        return True
    evidence={}
    profile=None
    for name in ('attendance_confirm','attendance_skip','attendance_intro'):
        fact=_repair_control_view(win,name,evidence=evidence)
        if fact is not None:
            profile=name
            break
    if profile is None:
        return False
    current = get_controller()
    if (not current.running or current.paused or current.current != state.current
            or current.life_started_at != state.life_started_at):
        return True
    from mm_assist.memory.readers.repair_ui import PROFILES
    from mm_assist.perception.process_sense import _memory_facility_button
    hit=_memory_facility_button(None,fact,PROFILES[profile][1],'',client_size=(win.width,win.height))
    if not hit or not hit.get('ok'):
        set_current_action('每日出席：等待原生按钮可用，尚未尝试',run_started_at=state.life_started_at)
        return True
    own_production = not in_test_mode() and not in_production_mode()
    try:
        if not _preserve_daily_input(win,fact,state,evidence,profile):
            set_current_action('每日出席：本次已尝试，保留现场等待变化，不重复点击',run_started_at=state.life_started_at)
            return True
        if own_production:
            production_mode(True)
        with foreground_input_scope(win.hwnd, win=win):
            sent = _click_repair_control(win, profile)
        current = get_controller()
        if (current.running and not current.paused and current.current == state.current
                and current.life_started_at == state.life_started_at):
            message={'attendance_skip':'每日出席：已跳过，等待活动结束',
                     'attendance_confirm':'每日出席：已确认，等待返回游戏',
                     'attendance_intro':'每日出席：对话已推进，等待活动画面'}[profile]
            set_current_action(message
                               if sent else '每日出席：等待画面变化，不重复点击',
                               run_started_at=state.life_started_at)
        return True
    except (RuntimeError,OSError):
        return True
    finally:
        if own_production:
            production_mode(False)
