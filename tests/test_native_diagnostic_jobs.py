import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.jobs import bar,pairs
from mm_assist.memory.readers import hud_icons,hud_action
from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception import ui_fine


def test_queued_menu_image_probe_retires_before_accessing_context():
    assert bar._action_readonly_ui_fine(None,{'probe_menu':True,'pair_id':'old'})=={'ok':False,'error':'menu_image_probe_retired'}


def test_ocr_job_and_menu_image_pair_are_no_longer_offered(tmp_path):
    assert 'readonly_snap_ocr' not in bar.KNOWN_ACTIONS
    assert 'menu_icons' not in pairs.PAIR_KINDS
    assert not bar.run_action('readonly_snap_ocr',None,method='B')['ok']
    with pytest.raises(ValueError):bar.open_test_job('readonly_snap_ocr',path=tmp_path/'job.json')
    with pytest.raises(ValueError):pairs.perceive_pair_job_specs('menu_icons')
    with pytest.raises(ValueError):pairs.open_perceive_sample(pair_id='old',pair_role='esc_root',need_ui='menu',probe_menu=True,path=tmp_path/'job.json')
    assert not (tmp_path/'job.json').exists()


@pytest.mark.parametrize('case',['craft_open','craft_closed','craft_unknown','craft_stale','craft_unready',
                                 'stop_unknown','stop_true','stop_false','cached_fresh','cached_stale'])
def test_readonly_sample_uses_native_page_and_stop_facts_without_capturing(monkeypatch,case):
    calls=[];category=2 if case=='craft_open' else None
    names=['CraftingHubUIState'] if case in ('craft_open','craft_unknown') else ['TutorialTooltipUIState']
    ms=MemSceneInfo(menu_open=case.startswith('craft_') and case!='craft_closed',craft_hub_category=category,
                    dialog_active=False,map_open=False,profile_open=False)
    stack=UiStackSnap(names=names,ready=True,sampled_ts=time.time(),craft_category=category)
    if case=='craft_stale':stack.sampled_ts-=10
    if case=='craft_unready':stack.ready=False
    scene=NS(read=lambda **kw:ms,_sync_rescan_types=lambda *a,**kw:None,_flag_or=lambda *a:None,
             dump_ui_state_live_tops=lambda *a,**kw:[],craft_hub_diag=lambda:{},_objs={})
    def bind(value):
        calls.append('bind');value.ui_stack_names=tuple(stack.names);value.ui_stack_ready=True
        return stack
    def capture(*a,**kw):calls.append('pixels');raise AssertionError('image capture')
    mon=NS(_scene_mem=scene,_bind_stack=bind,_icon_summary=None,_icon_busy=False,_icon_reader=None,
           _action_summary=None,frame=NS(grab=capture))
    icons=hud_icons.HudMainIconsFrame(1,1,1920,1440,0,icons=[
        hud_icons.HudMainIconSnap('MainMenuButtonUIComponent',0x10000,'menu',is_visible=True,modular_visible=True,enabled=True,interactable=True,active=True,usable=True)])
    monkeypatch.setattr(hud_icons,'Il2CppHudMainIconsReader',lambda **kw:NS(capture=lambda **kw:icons))
    mem_stop=True if case=='stop_true' else False if case=='stop_false' else None
    cached=case.startswith('cached_')
    if cached:
        mon._action_summary=ui_fine.HudActionSummary(stop_visible=True)
        mon._action_last_ts=time.time()-(10 if case=='cached_stale' else 0)
        if case=='cached_fresh':mem_stop=True
    monkeypatch.setattr(hud_action,'Il2CppHudActionReader',lambda **kw:NS(capture=lambda **kw:None if cached else NS(age_ms=0),close=lambda:None))
    monkeypatch.setattr(ui_fine,'summarize_hud_action',lambda frame:ui_fine.HudActionSummary(stop_visible=mem_stop))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',capture)
    monkeypatch.setattr('mm_assist.safety.autofarm_gates.probe_craft_visual_open',capture,raising=False)
    role='craft_closed' if case in ('craft_stale','craft_unready') else case if case.startswith('craft_') else 'moving' if mem_stop else 'stopped'
    out=bar._action_readonly_ui_fine(bar.JobContext(cfg=NS(),win=NS(width=1920,height=1440,hwnd=1),mon=mon),{'pair_role':role})
    assert out['ok'] and calls==['bind']
    detail=out['detail'];probe=detail['panel_probe']
    assert detail['stop_visible'] is mem_stop and detail['travel_pixel'] is None
    assert detail['stop_src']==('memory' if mem_stop is not None else 'none')
    assert not {'craft_icon_hits','craft_panel','panel_has_image_cue'} & probe.keys()
    if case=='craft_open':assert probe['craft_open'] is True and detail['confidence']=='high'
    elif case=='craft_closed':assert probe['craft_open'] is False and detail['confidence']=='high'
    elif case=='craft_unknown':assert probe['craft_open'] is None
    elif case in ('craft_stale','craft_unready'):assert probe['craft_open'] is None and detail['confidence']=='low'
    elif case=='stop_unknown':assert detail['confidence']=='low'
    elif case=='cached_stale':assert detail['confidence']=='low' and detail['action_src']=='none'


def test_retired_menu_image_cli_exits_before_config_or_game(monkeypatch):
    from mm_assist import cli
    def forbidden(*a,**kw):pytest.fail('retired tool touched application')
    for name in ('load_config','_setup_log','_require_window'):monkeypatch.setattr(cli,name,forbidden)
    with pytest.raises(SystemExit) as error:cli.main(['capture','pair','menu_icons'])
    assert error.value.code==2
