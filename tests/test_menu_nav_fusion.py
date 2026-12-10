from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from mm_assist.jobs.state_watch import format_mem_panel
from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.perception.scene import format_ui_params, format_ui_relation


def _blank(h: int = 200, w: int = 320) -> np.ndarray:
    return np.full((h, w, 3), 30, dtype=np.uint8)


def test_dialog_does_not_emit_inv_menu_dlg():
    ms = MemSceneInfo(
        menu_open=False,
        dialog_active=True,
        ui_stack_ready=True,
    )
    text = format_ui_params(ms)
    assert text == "stp=?"
    assert "menu=" not in text
    assert "dlg=" not in text


def test_format_ui_params_never_emits_nav():
    ms = MemSceneInfo(
        menu_open=False,
        dialog_active=False,
        ui_stack_ready=True,
    )
    text = format_ui_params(ms, menu_nav="nav=伐木,角色")
    assert "nav=" not in text
    assert "cbt=" not in text
    assert "stp=?" in text
    assert text.startswith("stp=")
    assert "inv=" not in text
    assert "menu=" not in text
    assert "dlg=" not in text
    assert "stp=0" not in text


def test_format_ui_params_keeps_independent_stop_when_menu_open():
    from mm_assist.perception.ui_fine import HudActionSummary

    ms = MemSceneInfo(
        menu_open=False,
        dialog_active=False,
        ui_stack_ready=True,
    )
    act = HudActionSummary(stop_visible=True)
    text = format_ui_params(ms, action=act)
    assert "stp=1" in text
    assert "cbt=" not in text
    open_menu = MemSceneInfo(
        menu_open=True,
        dialog_active=False,
        ui_stack_ready=True,
    )
    assert "stp=1" in format_ui_params(open_menu, action=act)
    assert "stp=0" not in format_ui_params(open_menu, action=act)


def test_menu_param_is_memory_only():
    hub = MemSceneInfo(
        menu_open=False,
        dialog_active=False,
        map_open=True,
        profile_open=True,
        craft_hub_category=1,
        ui_stack_ready=True,
    )
    assert "stp=?" == format_ui_params(hub)
    open_m = MemSceneInfo(
        menu_open=True,
        dialog_active=False,
        craft_hub_category=None,
        ui_stack_ready=True,
    )
    assert format_ui_params(open_m) == "stp=?"


def test_format_ui_params_needs_stack_before_stp():
    from mm_assist.perception.ui_fine import HudActionSummary

    ms = MemSceneInfo(menu_open=False, ui_stack_ready=False)
    walking = HudActionSummary(stop_visible=True)
    assert format_ui_params(ms) == "—"
    assert format_ui_params(ms, action=walking) == "—"
    left = MemSceneInfo(menu_open=True, ui_stack_ready=False)
    assert format_ui_params(left, action=walking) == "—"
    ready = MemSceneInfo(menu_open=False, dialog_active=False, ui_stack_ready=True)
    assert format_ui_params(ready, action=walking) == "stp=1"


def test_format_ui_relation_still_uses_internal_nav():
    ms = MemSceneInfo(menu_open=True, profile_open=False)
    assert format_ui_relation(ms, "menu", menu_nav="nav=伐木") == "角色-生活技能"
    assert format_ui_relation(ms, "menu", menu_nav="nav=角色") == "角色"


def test_format_ui_relation_stack_beats_hud_menu_bit():
    bag = MemSceneInfo(
        menu_open=True,
        ui_stack_ready=True,
        ui_stack_names=("TutorialTooltipUIState", "EquipmentInventoryUIState", "HudUIStepState"),
    )
    assert format_ui_relation(bag, "menu") == "背包"
    side = MemSceneInfo(
        menu_open=True,
        ui_stack_ready=True,
        ui_stack_names=("TutorialTooltipUIState", "SideNavigationUIState", "HudUIStepState"),
    )
    assert format_ui_relation(side, "menu", menu_nav="nav=伐木") == "菜单"
    main = MemSceneInfo(
        menu_open=False,
        ui_stack_ready=True,
        ui_stack_names=("TutorialTooltipUIState",),
        combat_mode_ui=False,
    )
    assert format_ui_relation(main, "hud") == "主界面非战斗"
    overlay = MemSceneInfo(
        menu_open=True,
        ui_stack_ready=True,
        ui_stack_names=("HudUIStepState",),
    )
    assert format_ui_relation(overlay, "menu") == "离开主界面"
    life = MemSceneInfo(
        menu_open=True,
        ui_stack_ready=True,
        ui_stack_names=("LivingSkillUIState", "HudUIStepState"),
    )
    assert format_ui_relation(life, "menu") == "角色-生活技能"


def test_family_from_stack_names_matches_relation():
    from mm_assist.perception.state_ui import (
        FAMILY_INVENTORY,
        FAMILY_MAIN_HUD,
        FAMILY_MENU,
        FAMILY_UNKNOWN,
        family_from_scene,
    )

    assert (
        family_from_scene(
            "menu",
            ui_stack_ready=True,
            ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        )
        == FAMILY_INVENTORY
    )
    assert (
        family_from_scene(
            "menu",
            ui_stack_ready=True,
            ui_stack_names=["SideNavigationUIState", "HudUIStepState"],
        )
        == FAMILY_MENU
    )
    assert (
        family_from_scene(
            "hud",
            ui_stack_ready=True,
            ui_stack_names=["TutorialTooltipUIState"],
        )
        == FAMILY_MAIN_HUD
    )
    assert (
        family_from_scene(
            "menu",
            ui_stack_ready=True,
            ui_stack_names=["HudUIStepState"],
        )
        == FAMILY_UNKNOWN
    )


def test_format_mem_panel_strips_nav_token():
    snap = SimpleNamespace(
        mem_status_label="正常",
        mem_xy=(1.0, 2.0),
        ui_label="主界面",
        geo="",
        ui_params="inv=0 menu=0 dlg=0 stp=1 nav=伐木,角色",
        ui_relation="",
    )
    text = format_mem_panel(snap, None)
    assert "nav=" not in text
    assert "inv=" not in text
    assert "stp=1" in text
