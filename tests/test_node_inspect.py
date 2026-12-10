from __future__ import annotations

from mm_assist.platform import match as _image_match

from types import SimpleNamespace

import pytest

from mm_assist.life_plan.node_inspect import compute_inspect, format_node_zh, inspect_needs_grab, inspect_page_zh, locate_spot, mem_inspect_node


from native_geometry import recorded_geometry
from mm_assist.life_plan.game_stop import ClientGeometry


@pytest.fixture(autouse=True)
def forbid_business_pixels(monkeypatch, request):
    if request.node.name == 'test_template_match_reuses_gray_cache':
        return
    def forbidden(*args, **kwargs):
        pytest.fail('native page inspection used pixels')
    monkeypatch.setattr(_image_match, 'match_template', forbidden)


def _native_profile_view(category):
    from test_profile_native_required import TABS, view
    return view(next(row for row in TABS.values() if row['category']==category))


def _native_skill_view(sid, *, detail=False):
    import json
    from test_skill_native_required import CARDS,FOLDER,view
    fact=CARDS[sid]['fact'] if detail else json.loads((FOLDER/(sid+'.json')).read_text('utf8'))['fact']
    return view(fact,detail=detail)


def test_format_node_zh_known_and_skip():
    assert format_node_zh("main_hud") == "主界面"
    assert format_node_zh("main_hud", stp=0) == "主界面-待机"
    assert format_node_zh("main_hud", stp=1) == "主界面-动作中"
    assert format_node_zh("system_menu", stp=1) == "菜单"
    assert inspect_page_zh("main_hud", stack_ready=False, stp=1) == "—"
    assert inspect_page_zh("main_hud", stack_ready=True, stp=0) == "主界面-待机"
    assert inspect_page_zh("main_hud", stack_ready=True, stp=1) == "主界面-动作中"
    assert inspect_page_zh("system_menu", stack_ready=True, stp=1) == "菜单"
    assert format_node_zh("craft_hub") == "制作-加工"
    assert format_node_zh("craft_quick") == "制作-快速制作"
    assert format_node_zh("craft_make") == "制作-制作"
    assert format_node_zh("craft_alchemy") == "制作-炼金术"
    assert format_node_zh("facility") == "制作-加工-设施"
    assert format_node_zh("facility:metal") == "制作-加工-金属加工"
    assert format_node_zh("facility:wood") == "制作-加工-木材加工"
    assert format_node_zh("facility:leather") == "制作-加工-皮革加工"
    assert format_node_zh("facility:cloth") == "制作-加工-布料加工"
    assert format_node_zh("facility:medicine") == "制作-加工-药品加工"
    assert format_node_zh("facility:food") == "制作-加工-食材加工"
    assert format_node_zh("facility:metal:鐵錠") == "制作-加工-金属加工-铁锭"
    assert format_node_zh("facility:wood:高級木材") == "制作-加工-木材加工-高级木材"
    assert format_node_zh("facility:medicine:淨淨蘑菇汁液") == "制作-加工-药品加工-净净蘑菇汁液"
    assert format_node_zh("currency_wallet") == "持有的货币"
    assert format_node_zh("dialog") == "对话"
    assert format_node_zh("dialog_skip") == "对话-跳过对话"
    assert format_node_zh("item_info") == "物品详情"
    assert format_node_zh("obtain_method") == "获得方法"
    assert format_node_zh("gather_detail") == "角色-生活技能-技能详情"
    assert format_node_zh("gather_detail:蜘蛛網") == "角色-生活技能-技能详情-蜘蛛網"
    assert format_node_zh("craft_shell") == "制作"
    assert format_node_zh("fine:craft_hub") == "—"
    assert inspect_page_zh("craft_shell", stack_ready=True) == "—"
    assert inspect_page_zh("fine:craft_hub", stack_ready=True) == "—"
    assert inspect_page_zh("craft_hub", stack_ready=True) == "制作-加工"
    assert format_node_zh("map_continent") == "地图-欧拉大陆"
    assert format_node_zh("map_kuhan") == "地图-库汉"
    assert format_node_zh("map_dunbarton") == "地图-杜巴顿"
    assert format_node_zh("stack:CashShopUIState") == "商城"
    assert format_node_zh("unknown") == "未知界面"
    assert format_node_zh("overlay") == "离开主界面"
    assert format_node_zh("stack:NoSuchUIState") == "未知界面"
    assert format_node_zh("not_a_page") == "未知界面"
    assert format_node_zh("") == "—"


def test_main_hud_stp_zh_from_stack():
    from mm_assist.life_plan import node_inspect as ni

    idle = ni.compute_inspect(
        None,
        view=SimpleNamespace(
            ui_stack_names=["TutorialTooltipUIState"],
            ui_stack_ready=True,
            stp=0,
        ),
    )
    assert idle["node"] == "main_hud"
    assert idle["stp"] == 0
    assert format_node_zh(idle["node"], stp=idle["stp"]) == "主界面-待机"
    busy = ni.compute_inspect(
        None,
        view=SimpleNamespace(
            ui_stack_names=["TutorialTooltipUIState"],
            ui_stack_ready=True,
            stp=1,
        ),
    )
    assert busy["node"] == "main_hud"
    assert busy["stp"] == 1
    assert format_node_zh(busy["node"], stp=busy["stp"]) == "主界面-动作中"
    hud_only = ni.compute_inspect(
        None,
        view=SimpleNamespace(
            ui_stack_names=["TutorialTooltipUIState", "HudUIStepState"],
            ui_stack_ready=True,
            stp=0,
        ),
    )
    assert hud_only["node"] == "overlay"
    assert hud_only["stp"] is None
    assert format_node_zh(hud_only["node"]) == "离开主界面"
    left = ni.compute_inspect(
        None,
        view=SimpleNamespace(
            ui_stack_names=["SideNavigationUIState", "HudUIStepState"],
            ui_stack_ready=True,
            stp=1,
        ),
    )
    assert left["node"] == "system_menu"
    assert left["stp"] is None
    assert format_node_zh(left["node"], stp=1) == "菜单"
    pending = ni.compute_inspect(
        None,
        view=SimpleNamespace(
            ui_stack_names=[],
            ui_stack_ready=False,
            stp=1,
        ),
    )
    assert pending["node"] == ""
    assert pending["stp"] is None


def test_hold_inspect_freezes_until_stack_confirms():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    hud = {
        "node": "main_hud",
        "stack_ready": True,
        "stp": 0,
        "stack_names": ["TutorialTooltipUIState"],
        "source": "stack",
    }
    pending = {
        "node": "",
        "stack_ready": False,
        "stp": None,
        "stack_names": [],
        "source": "pending",
    }
    frozen, streak = hold_inspect_payload(hud, pending)
    assert frozen["node"] == "main_hud"
    assert frozen["stp"] == 0
    assert streak == 0
    menu = {
        "node": "system_menu",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["SideNavigationUIState", "HudUIStepState"],
        "source": "stack",
    }
    shown, _st = hold_inspect_payload(frozen, menu)
    assert shown["node"] == "system_menu"
    fake_hud = {
        "node": "main_hud",
        "stack_ready": True,
        "stp": 0,
        "stack_names": ["TutorialTooltipUIState"],
        "source": "stack",
    }
    still_menu, st1 = hold_inspect_payload(shown, fake_hud, hud_streak=0)
    assert still_menu["node"] == "system_menu"
    assert st1 == 1
    now_hud, st2 = hold_inspect_payload(still_menu, fake_hud, hud_streak=st1)
    assert now_hud["node"] == "main_hud"
    assert st2 == 0
    overlay = {
        "node": "",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["TutorialTooltipUIState", "HudUIStepState"],
        "source": "pending",
    }
    left, _st = hold_inspect_payload(hud, overlay)
    assert left["node"] == "overlay"
    skew = dict(overlay)
    skew["skew"] = True
    frozen2, _ = hold_inspect_payload(hud, skew)
    assert frozen2["node"] == "main_hud"


def test_hold_empty_stack_main_hud_needs_menu_icon():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    menu = {
        "node": "system_menu",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["SideNavigationUIState", "HudUIStepState"],
        "source": "stack",
    }
    no_icon = {
        "node": "main_hud",
        "stack_ready": True,
        "stp": None,
        "stack_names": [],
        "source": "pending",
        "hud_menu_icon": False,
    }
    frozen, st = hold_inspect_payload(menu, no_icon, hud_streak=0)
    assert frozen["node"] == "system_menu"
    assert st == 0
    no_icon_stp = dict(no_icon)
    no_icon_stp["stp"] = 0
    still_empty, st_a = hold_inspect_payload(menu, no_icon_stp, hud_streak=0)
    assert still_empty["node"] == "system_menu"
    assert st_a == 1
    now_empty, st_b = hold_inspect_payload(still_empty, no_icon_stp, hud_streak=st_a)
    assert now_empty["node"] == "main_hud"
    assert st_b == 0
    with_icon = {
        "node": "main_hud",
        "stack_ready": True,
        "stp": 0,
        "stack_names": [],
        "source": "stack+tpl",
        "hud_menu_icon": True,
    }
    still, st1 = hold_inspect_payload(menu, with_icon, hud_streak=0)
    assert still["node"] == "system_menu"
    assert st1 == 1
    now_hud, st2 = hold_inspect_payload(still, with_icon, hud_streak=st1)
    assert now_hud["node"] == "main_hud"
    assert st2 == 0


def test_stack_sn_from_mem_empty_ok():
    from mm_assist.life_plan.node_inspect import _stack_sn_from_mem

    hud = SimpleNamespace(
        ui_stack_names=[],
        ui_stack_ready=True,
        ui_stack_empty_ok=True,
    )
    assert _stack_sn_from_mem(hud) == "main_hud"
    pending = SimpleNamespace(
        ui_stack_names=[],
        ui_stack_ready=True,
        ui_stack_empty_ok=False,
    )
    assert _stack_sn_from_mem(pending) == ""


def test_compute_inspect_empty_ok_no_frame():
    view = SimpleNamespace(
        ui_stack_names=[],
        ui_stack_ready=True,
        ui_stack_empty_ok=True,
        stp=1,
    )
    payload = compute_inspect(None, view=view)
    assert payload["node"] == "main_hud"
    assert payload["empty_ok"] is True
    assert payload["stp"] == 1


def test_compute_inspect_empty_stack_menu_icon(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    view = SimpleNamespace(
        ui_stack_names=[],
        ui_stack_ready=True,
        ui_stack_empty_ok=True,
        stp=0,
    )
    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: None)
    miss = ni.compute_inspect(object(), view=view)
    assert miss["node"] == "main_hud"
    assert miss["empty_ok"] is True
    assert miss["hud_menu_icon"] is False
    assert miss["stp"] == 0
    menu = {
        "node": "system_menu",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["SideNavigationUIInstance"],
        "source": "stack",
    }
    held, st_m = ni.hold_inspect_payload(menu, miss, hud_streak=0)
    assert held["node"] == "system_menu"
    assert st_m == 1
    released, st_r = ni.hold_inspect_payload(held, miss, hud_streak=st_m)
    assert released["node"] == "main_hud"
    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: (10, 20))
    hit = ni.compute_inspect(object(), view=view)
    assert hit["node"] == "main_hud"
    assert hit["hud_menu_icon"] is True
    assert hit["stp"] == 0


def test_hold_inspect_keeps_life_tab_on_coarse_profile():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    life = {
        "node": "life_grid",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["HudUIStepState", "NewProfileUIState"],
        "source": "stack+tpl",
    }
    coarse = {
        "node": "profile",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["HudUIStepState", "NewProfileUIState", "TutorialTooltipUIState"],
        "source": "stack",
    }
    kept, _st = hold_inspect_payload(life, coarse)
    assert kept["node"] == "life_grid"
    looked = dict(coarse)
    looked["profile_looked"] = True
    left, _ = hold_inspect_payload(life, looked)
    assert left["node"] == "profile"
    combat = dict(coarse)
    combat["node"] = "profile:combat"
    combat["profile_looked"] = True
    switched, _ = hold_inspect_payload(life, combat)
    assert switched["node"] == "profile:combat"


def test_hold_inspect_keeps_gather_skill_on_coarse_profile():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    skill = {
        "node": "gather_skill:daily",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["HudUIStepState", "NewProfileUIState"],
        "source": "stack+tpl",
    }
    coarse = {
        "node": "profile",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["HudUIStepState", "NewProfileUIState"],
        "source": "stack",
        "profile_looked": True,
    }
    kept, _ = hold_inspect_payload(skill, coarse)
    assert kept["node"] == "gather_skill:daily"
    info = dict(coarse)
    info["node"] = "profile:info"
    left, _ = hold_inspect_payload(skill, info)
    assert left["node"] == "profile:info"
    grid = {
        "node": "life_grid",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["HudUIStepState", "NewProfileUIState"],
        "source": "stack+tpl",
        "life_looked": True,
        "profile_looked": True,
    }
    backed, _ = hold_inspect_payload(skill, grid)
    assert backed["node"] == "life_grid"


def test_hold_inspect_keeps_gather_detail_on_coarse_life_grid():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    detail = {
        "node": "gather_detail",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["LivingSkillUIState", "HudUIStepState"],
        "source": "stack+tpl",
    }
    skill = {
        "node": "gather_skill:daily",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["LivingSkillUIState", "HudUIStepState"],
        "source": "stack+tpl",
    }
    coarse = {
        "node": "life_grid",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["LivingSkillUIState", "HudUIStepState"],
        "source": "stack",
    }
    kept_d, _st = hold_inspect_payload(detail, coarse)
    assert kept_d["node"] == "gather_detail"
    kept_s, _ = hold_inspect_payload(skill, coarse)
    assert kept_s["node"] == "gather_skill:daily"
    looked = dict(coarse)
    looked["life_looked"] = True
    left, _ = hold_inspect_payload(detail, looked)
    assert left["node"] == "life_grid"


def test_hold_inspect_keeps_craft_fine_on_shell():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    make = {
        "node": "craft_make",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
        "craft_how": "tpl",
    }
    shell = {
        "node": "craft_shell",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack",
    }
    kept, _ = hold_inspect_payload(make, shell)
    assert kept["node"] == "craft_make"
    fine_sn = dict(shell)
    fine_sn["node"] = "fine:craft_hub"
    kept2, _ = hold_inspect_payload(make, fine_sn)
    assert kept2["node"] == "craft_make"


def test_hold_inspect_craft_weak_needs_three():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    process = {
        "node": "craft_hub",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
        "craft_how": "tpl",
    }
    weak = {
        "node": "craft_alchemy",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+mem",
        "craft_how": "mem",
    }
    a, _ = hold_inspect_payload(process, weak)
    assert a["node"] == "craft_hub"
    assert a["craft_weak"] == ("craft_alchemy", 1)
    b, _ = hold_inspect_payload(a, weak)
    assert b["node"] == "craft_hub"
    assert b["craft_weak"] == ("craft_alchemy", 2)
    c, _ = hold_inspect_payload(b, weak)
    assert c["node"] == "craft_alchemy"
    assert "craft_weak" not in c


def test_hold_inspect_craft_tpl_switches_now():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    process = {
        "node": "craft_hub",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
        "craft_how": "tpl",
    }
    alchemy = {
        "node": "craft_alchemy",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
        "craft_how": "tpl",
    }
    shown, _ = hold_inspect_payload(process, alchemy)
    assert shown["node"] == "craft_alchemy"


def test_hold_inspect_keeps_facility_fid_off_craft_hub():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    metal = {
        "node": "facility:metal",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
    }
    fac_stack = [
        "AlteringFacilityPopupUIInstance",
        "CraftingHubPopupUIInstance",
        "HudUIStepState",
    ]
    weak_hub = {
        "node": "craft_hub",
        "stack_ready": True,
        "stp": None,
        "stack_names": fac_stack,
        "source": "stack+tpl",
        "hub_cards": False,
    }
    kept, _ = hold_inspect_payload(metal, weak_hub)
    assert kept["node"] == "facility:metal"
    shell = {
        "node": "craft_shell",
        "stack_ready": True,
        "stp": None,
        "stack_names": fac_stack,
        "source": "stack",
        "hub_cards": False,
    }
    kept_shell, _ = hold_inspect_payload(metal, shell)
    assert kept_shell["node"] == "facility:metal"
    fine_hub = dict(shell)
    fine_hub["node"] = "fine:craft_hub"
    kept_fine, _ = hold_inspect_payload(metal, fine_hub)
    assert kept_fine["node"] == "facility:metal"
    cards = dict(weak_hub)
    cards["hub_cards"] = True
    shown, _ = hold_inspect_payload(metal, cards)
    assert shown["node"] == "craft_hub"
    alchemy = {
        "node": "craft_alchemy",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubUIState", "HudUIStepState"],
        "source": "stack+tpl",
        "hub_cards": False,
    }
    shown_alchemy, _ = hold_inspect_payload(metal, alchemy)
    assert shown_alchemy["node"] == "craft_alchemy"


def test_hold_inspect_releases_facility_when_stack_back_to_shell():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    wood = {
        "node": "facility:wood",
        "stack_ready": True,
        "stp": None,
        "stack_names": [
            "AlteringFacilityPopupUIInstance",
            "CraftingHubPopupUIInstance",
            "HudUIStepState",
        ],
        "source": "stack+tpl",
    }
    hub = {
        "node": "fine:craft_hub",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["CraftingHubPopupUIInstance", "HudUIStepState"],
        "source": "stack",
        "hub_cards": False,
    }
    shown, _ = hold_inspect_payload(wood, hub)
    assert shown["node"] == "fine:craft_hub"
    coarse = dict(hub)
    coarse["node"] = "craft_hub"
    shown_coarse, _ = hold_inspect_payload(wood, coarse)
    assert shown_coarse["node"] == "craft_hub"
    recipe = dict(wood)
    recipe["node"] = "facility_recipe"
    shown_recipe, _ = hold_inspect_payload(recipe, hub)
    assert shown_recipe["node"] == "fine:craft_hub"
    named = dict(wood)
    named["node"] = "facility:wood:高級木材"
    shown_named, _ = hold_inspect_payload(named, hub)
    assert shown_named["node"] == "fine:craft_hub"


def test_hold_inspect_keeps_facility_when_stack_not_ready():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    wood = {
        "node": "facility:wood",
        "stack_ready": True,
        "stp": None,
        "stack_names": [
            "AlteringFacilityPopupUIInstance",
            "CraftingHubPopupUIInstance",
            "HudUIStepState",
        ],
        "source": "stack+tpl",
    }
    pending = {
        "node": "fine:craft_hub",
        "stack_ready": False,
        "stp": None,
        "stack_names": ["CraftingHubPopupUIInstance", "HudUIStepState"],
        "source": "stack",
        "hub_cards": False,
    }
    kept, _ = hold_inspect_payload(wood, pending)
    assert kept["node"] == "facility:wood"


def test_generic_map_context_waits_for_native_detail():
    from mm_assist.life_plan import node_inspect as ni

    view = SimpleNamespace(
        ui_stack_names=["MapUIState", "HudUIStepState"],
        ui_stack_ready=True,
        map_type=2,
        geo="庫漢",
    )
    out = compute_inspect(None, view=view)
    assert out["node"] == "map"
    assert out["node"] != "map_kuhan"
    assert ni.inspect_needs_grab("map", view=view) is False
    assert ni.inspect_needs_grab("map", view=SimpleNamespace(map_type=1)) is False
    view_no_type = SimpleNamespace(
        ui_stack_names=["MapUIState", "HudUIStepState"],
        ui_stack_ready=True,
        geo="庫漢",
    )
    assert compute_inspect(None, view=view_no_type)["node"] == "map"
    assert ni.inspect_needs_grab("map") is False
    assert ni.inspect_needs_grab("map", view=view_no_type) is False
    coarse_type = SimpleNamespace(
        ui_stack_names=["MapUIState", "HudUIStepState"],
        ui_stack_ready=True,
        map_type=4,
        geo="庫漢",
    )
    assert compute_inspect(None, view=coarse_type)["node"] == "map"


def test_locate_spot_none_on_empty():
    assert locate_spot("main_hud", "菜单", None) is None
    assert locate_spot("main_hud", "", object()) is None


def test_compute_inspect_no_frame_has_node_key():
    view = SimpleNamespace(ui_stack_names=[], ui_stack_ready=False)
    out = compute_inspect(None, spot="", view=view)
    assert "node" in out
    assert out["xy"] is None
    out2 = compute_inspect(None, spot="菜单", view=view)
    assert out2["xy"] is None
    assert out["node"] == ""


def test_mem_inspect_node_hard_family_only():
    assert mem_inspect_node(
        SimpleNamespace(
            family="menu",
            ui_stack_ready=True,
            ui_stack_names=["SideNavigationUIState", "HudUIStepState"],
        )
    ) == "system_menu"
    assert mem_inspect_node(
        SimpleNamespace(
            family="craft_hub",
            ui_stack_ready=True,
            ui_stack_names=["CraftingHubUIState", "HudUIStepState"],
            craft_hub_category=1,
        )
    ) == ""
    assert mem_inspect_node(
        SimpleNamespace(
            family="craft_hub",
            ui_stack_ready=True,
            ui_stack_names=["HudUIStepState"],
        )
    ) == "overlay"
    assert mem_inspect_node(
        SimpleNamespace(
            family="prf",
            ui_stack_ready=True,
            ui_stack_names=["NewProfileUIState", "HudUIStepState"],
        )
    ) == ""
    assert mem_inspect_node(
        SimpleNamespace(
            family="main_hud",
            ui_stack_ready=True,
            ui_stack_names=["TutorialTooltipUIState"],
        )
    ) == "main_hud"
    assert format_node_zh("system_menu") == "菜单"


def test_compute_inspect_inv_menu_before_ocr(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: (1, 1))
    bag = SimpleNamespace(
        ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=bag)["node"] == "inventory"
    main = SimpleNamespace(
        ui_stack_names=["TutorialTooltipUIState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=main)["node"] == "main_hud"
    hub = SimpleNamespace(
        ui_stack_names=["CraftingHubUIState", "HudUIStepState"],
        ui_stack_ready=True,
        craft_hub_category=1,
    )
    assert ni.compute_inspect(None, spot="", view=hub)["node"] == ""
    hub_quick = SimpleNamespace(
        ui_stack_names=["CraftingHubUIState", "HudUIStepState"],
        ui_stack_ready=True,
        craft_hub_category=0,
    )
    assert ni.compute_inspect(None, spot="", view=hub_quick)["node"] == ""


def test_inventory_bag_mats_and_obtain_overlay(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni


    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: None)
    bag = SimpleNamespace(
        ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=bag)["node"] == "inventory"
    detail = SimpleNamespace(
        ui_stack_names=["DetailCardUIState", "EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=detail)["node"] == "item_info"
    howto = SimpleNamespace(
        ui_stack_names=["HowToGetSelectUIState", "EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=howto)["node"] == "obtain_method"


def test_compute_inspect_life_grid_needs_spot(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: (325, 245))
    view = _native_profile_view(2)
    no_frame = ni.compute_inspect(None, spot="", view=view)
    assert no_frame["node"] == "life_grid"
    empty = ni.compute_inspect(object(), spot="", view=view)
    assert empty["node"] == "life_grid"
    assert empty["xy"] is None
    picked = ni.compute_inspect(object(), spot="日常採集", view=view)
    assert picked["xy"] == (325, 245)


def test_compute_inspect_life_grid_refines_from_frame(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    view = _native_skill_view("daily", detail=True)
    assert ni.compute_inspect(object(), spot="", view=view)["node"] == "gather_detail:巢穴"
    frame = ClientGeometry((200, 200))
    assert ni.compute_inspect(frame, spot="", view=view)["node"] == "gather_detail:巢穴"
    assert ni.compute_inspect(frame, spot="", view=view)["node"] == "gather_detail:巢穴"
    prev = {"node": "gather_detail:蜘蛛網", "stack_ready": True, "stack_names": []}
    kept, _ = hold_inspect_payload(
        prev,
        {"node": "gather_detail", "stack_ready": True, "stack_names": ["LivingSkillUIState"]},
    )
    assert kept["node"] == "gather_detail:蜘蛛網"
    assert ni.mem_should_apply_stack("gather_detail", "gather_detail:蜘蛛網", inflight=False) is False
    view = _native_skill_view("daily")
    assert ni.compute_inspect(object(), spot="", view=view)["node"] == "gather_skill:daily"
    view = _native_profile_view(2)
    assert ni.compute_inspect(object(), spot="", view=view)["node"] == "life_grid"
    assert ni.inspect_needs_grab("life_grid") is False


def test_refine_facility_kind(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni


    from test_native_recipe_page import current_view
    assert ni.compute_inspect(ClientGeometry((1440, 1920)),view=current_view("facility"))["node"] == "facility:metal"


def test_coal_obtain_chain_inspect():
    from mm_assist.life_plan import node_inspect as ni

    assert ni.format_node_zh("item_info:煤炭") == "物品详情-煤炭"
    assert ni.format_node_zh("obtain_method:煤炭") == "获得方法-煤炭"


def test_inspect_skips_popup_ocr_on_recipe_page(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni
    from test_native_recipe_page import current_view

    view = current_view()
    view.mmml_view = None
    out = ni.compute_inspect(ClientGeometry((720, 1280)), view=view)
    assert out['node'] == '' and out['native_pending'] is True
    assert out['cost']['tpl_n'] == out['cost']['ocr_n'] == 0


def test_sap_obtain_chain_inspect():
    from mm_assist.life_plan import node_inspect as ni

    assert ni.format_node_zh("facility:wood:高級木材") == "制作-加工-木材加工-高级木材"
    assert ni.format_node_zh("item_info:樹液") == "物品详情-树液"
    assert ni.format_node_zh("obtain_method:樹液") == "获得方法-树液"


def test_compute_inspect_facility_needs_spot(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    monkeypatch.setattr(ni, "locate_spot", lambda *_a, **_k: (900, 400))
    from test_native_recipe_page import current_view
    view=current_view("facility");frame=ClientGeometry((1440, 1920))
    empty = ni.compute_inspect(frame, spot="", view=view)
    assert empty["node"] == "facility:metal"
    assert empty["xy"] is None
    picked = ni.compute_inspect(frame, spot="合金鋼錠", view=view)
    assert picked["xy"] == (900, 400)




def test_compute_inspect_not_ready_skips_refine(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    calls = {"n": 0}

    def boom(*args,**kwargs):
        calls["n"] += 1
        return "main_hud"

    monkeypatch.setattr(_image_match, 'match_template', boom)
    view = SimpleNamespace(ui_stack_names=[], ui_stack_ready=False)
    out = ni.compute_inspect(object(), spot="", view=view)
    assert out["node"] == ""
    assert out["node"] != "main_hud"
    assert calls["n"] == 0


def test_compute_inspect_grab_nodes_call_refine(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    calls = {"n": 0}

    def count(*args,**kwargs):
        calls["n"] += 1
        return ""

    monkeypatch.setattr(_image_match, 'match_template', count)
    bag = SimpleNamespace(
        ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=bag)["node"] == "inventory"
    assert calls["n"] == 0
    calls["n"] = 0
    main = SimpleNamespace(
        ui_stack_names=["TutorialTooltipUIState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=main)["node"] == "main_hud"
    assert calls["n"] == 0
    assert ni.inspect_needs_grab("main_hud") is False
    assert ni.inspect_needs_grab("overlay") is False
    assert ni.inspect_needs_grab("item_info") is False
    assert ni.inspect_needs_grab("obtain_method") is False
    assert ni.inspect_needs_grab("profile") is False
    assert ni.inspect_needs_grab("profile:info") is False
    assert ni.inspect_needs_grab("inventory") is True
    assert ni.inspect_needs_grab("fine:facility") is True
    assert ni.inspect_needs_grab("fine:craft_hub") is True
    assert ni.inspect_needs_grab("craft_shell") is True
    assert ni.inspect_needs_grab("life_grid") is False
    assert ni.inspect_needs_grab("map") is False
    assert ni.inspect_needs_grab("craft_hub") is False
    assert ni.mem_should_apply_stack("profile", "", inflight=True) is True
    assert ni.mem_should_apply_stack("profile", "profile", inflight=True) is False
    assert ni.mem_should_apply_stack("profile", "life_grid", inflight=False) is False
    assert ni.mem_should_apply_stack("profile", "profile:info", inflight=False) is False
    assert ni.mem_should_apply_stack("profile", "gather_skill:daily", inflight=False) is False
    assert ni.mem_should_apply_stack("profile", "gather_detail", inflight=False) is False
    assert ni.mem_should_apply_stack("system_menu", "", inflight=False) is True
    assert ni.mem_should_apply_stack("life_grid", "", inflight=True) is True
    assert ni.mem_should_apply_stack("life_grid", "gather_detail", inflight=True) is False
    assert ni.mem_should_apply_stack(
        "life_grid", "gather_skill:daily", inflight=True
    ) is False
    assert ni.mem_should_apply_stack("life_grid", "gather_detail", inflight=False) is False
    assert ni.mem_should_apply_stack("fine:craft_hub", "craft_make", inflight=False) is False
    assert ni.mem_should_apply_stack("fine:craft_hub", "", inflight=False) is True
    assert ni.mem_should_apply_stack("fine:craft_hub", "facility:metal", inflight=False) is True
    assert ni.mem_should_apply_stack("fine:craft_hub", "facility", inflight=False) is True
    calls["n"] = 0
    dlg = SimpleNamespace(
        ui_stack_names=["DialogueInteractionUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=dlg)["node"] == "dialog"
    assert calls["n"] == 0
    calls["n"] = 0
    menu = SimpleNamespace(
        ui_stack_names=["SideNavigationUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(object(), spot="", view=menu)["node"] == "system_menu"
    assert calls["n"] == 0


def test_gather_skill_catalog_is_complete():
    from mm_assist.perception.item_sense import items_for_skill
    herb = items_for_skill('herb')
    assert len(herb) == 13
    assert {'傷痕花', '增幅蘑菇', '柔柔蘑菇'} <= set(herb)
    assert '淨淨蘑菇' in herb
    insect = items_for_skill('insect')
    assert {'冰冷的光群', '荒蕪的昆蟲群', '荒涼的昆蟲群'} <= set(insect)


def test_compute_inspect_stack_after_skew_pending():
    from mm_assist.life_plan import node_inspect as ni

    bag = SimpleNamespace(
        ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    out = ni.compute_inspect(
        object(),
        spot="",
        view=bag,
        stack_after=["MapUIState", "HudUIStepState"],
    )
    assert out["node"] == ""
    assert out["source"] == "pending"
    assert out["xy"] is None
    assert out.get("skew") is True


def test_compute_inspect_stack_after_same_keeps_grab_nodes(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    bag = SimpleNamespace(
        ui_stack_names=["EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    inv = ni.compute_inspect(
        object(),
        spot="",
        view=bag,
        stack_after=["HudUIStepState", "EquipmentInventoryUIState"],
    )
    assert inv["node"] == "inventory"
    assert inv["source"] != "pending"
    assert inv.get("skew") is not True
    from test_native_recipe_page import current_view
    fac=current_view('facility')
    fine=ni.compute_inspect(ClientGeometry((1440, 1920)),spot='',view=fac,stack_after=list(reversed(fac.ui_stack_names)))
    assert fine["node"] == "facility:metal"
    assert fine["source"] != "pending"


def test_compute_inspect_direct_no_stack_after_unchanged():
    from mm_assist.life_plan import node_inspect as ni

    dlg = SimpleNamespace(
        ui_stack_names=["DialogueInteractionUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    out = ni.compute_inspect(None, spot="", view=dlg)
    assert out["node"] == "dialog"
    assert out["source"] == "stack"
    assert "skew" not in out
    menu = SimpleNamespace(
        ui_stack_names=["SideNavigationUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(None, spot="", view=menu)["node"] == "system_menu"
    main = SimpleNamespace(
        ui_stack_names=["TutorialTooltipUIState"],
        ui_stack_ready=True,
    )
    assert ni.compute_inspect(None, spot="", view=main)["node"] == "main_hud"


def test_format_node_zh_profile_tabs():
    assert format_node_zh("profile") == "角色"
    assert format_node_zh("profile:info") == "角色-我的资讯"
    assert format_node_zh("profile:combat") == "角色-战斗技能"
    assert format_node_zh("life_grid") == "角色-生活技能"
    assert format_node_zh("profile:career") == "角色-职业"
    assert inspect_needs_grab("profile") is False
    assert inspect_needs_grab("profile:info") is False
    assert inspect_needs_grab("life_grid") is False


def test_compute_inspect_profile_tabs_from_current_category():
    from mm_assist.life_plan import node_inspect as ni
    view = _native_profile_view(0)
    assert ni.compute_inspect(None, view=view)["node"] == "profile:info"
    info = ni.compute_inspect(object(), view=view)
    assert info["node"] == "profile:info" and info["source"] == "stack+mem"
    view.profile_category = 1
    combat = ni.compute_inspect(object(), view=view)
    assert combat["node"] == "profile:combat"
    view.profile_category = 2
    life = ni.compute_inspect(object(), view=view)
    assert life["node"] == "life_grid" and life["source"] == "stack+mem"
    daily = ni.compute_inspect(object(), view=_native_skill_view("daily"))
    assert daily["node"] == "gather_skill:daily"
    assert format_node_zh(daily["node"]) == "角色-生活技能-日常採集"
    view.profile_category = 3
    career = ni.compute_inspect(object(), view=view)
    assert career["node"] == "profile:career"


def test_compute_inspect_profile_life_from_skill_grid(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    view = _native_profile_view(2)
    hit = ni.compute_inspect(object(), spot="", view=view)
    assert hit["node"] == "life_grid"
    assert format_node_zh(hit["node"]) == "角色-生活技能"


def test_profile_grid_fast_path_skips_all_skill_searches(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    view = _native_profile_view(2)
    assert ni.compute_inspect(object(), spot="", view=view)["node"] == "life_grid"
    view = _native_skill_view("herb", detail=True)
    assert ni.compute_inspect(object(), spot="", view=view)["node"] == "gather_detail:藥草"


def test_real_life_grid_reaches_navigation_without_exhaustive_search(monkeypatch):
    from pathlib import Path
    from mm_assist.life_plan import node_inspect as ni
    from mm_assist.life_execute import ui_logic

    frame = recorded_geometry(Path(__file__).parent / "fixtures/ui_benchmark/life_grid_real.png")
    assert frame is not None
    view = _native_profile_view(2)
    record = ni.compute_inspect(frame, spot="", view=view)
    assert record["node"] == "life_grid"
    assert record["cost"]["tpl_n"] <= 4
    monkeypatch.setattr(ui_logic, "read_inspect_page", lambda **k: record["node"])
    monkeypatch.setattr(ui_logic, "read_inspect_record", lambda **k: record)
    monkeypatch.setattr(ui_logic, "read_state_ui", lambda **k: view)
    assert ui_logic.resolve_ui_node().node == "life_grid"


def test_inspect_needs_grab_hud_only_overlay():
    from mm_assist.life_plan.node_inspect import inspect_needs_grab

    hud = SimpleNamespace(ui_stack_names=["HudUIStepState"], ui_stack_ready=True)
    assert inspect_needs_grab("overlay", view=hud) is True
    mixed = SimpleNamespace(
        ui_stack_names=["HudUIStepState", "CraftingHubUIState"],
        ui_stack_ready=True,
    )
    assert inspect_needs_grab("overlay", view=mixed) is False
    assert inspect_needs_grab("overlay") is False


def test_hold_not_ready_keeps_hud_streak():
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    menu = {
        "node": "system_menu",
        "stack_ready": True,
        "stp": None,
        "stack_names": ["SideNavigationUIState", "HudUIStepState"],
        "source": "stack",
    }
    hud = {
        "node": "main_hud",
        "stack_ready": True,
        "stp": 0,
        "stack_names": ["TutorialTooltipUIState"],
        "source": "stack",
    }
    frozen, st1 = hold_inspect_payload(menu, hud, hud_streak=0)
    assert frozen["node"] == "system_menu"
    assert st1 == 1
    pending = {
        "node": "",
        "stack_ready": False,
        "stp": None,
        "stack_names": [],
        "source": "pending",
    }
    still, st2 = hold_inspect_payload(frozen, pending, hud_streak=st1)
    assert still["node"] == "system_menu"
    assert st2 == 1
    skew = dict(hud)
    skew["skew"] = True
    still2, st3 = hold_inspect_payload(still, skew, hud_streak=st2)
    assert still2["node"] == "system_menu"
    assert st3 == 1
    now, st4 = hold_inspect_payload(still2, hud, hud_streak=st3)
    assert now["node"] == "main_hud"
    assert st4 == 0


def test_item_info_named_grab_spots_and_hold(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni
    from mm_assist.life_plan.node_inspect import hold_inspect_payload

    assert ni.inspect_needs_grab("item_info") is False
    assert ni.inspect_needs_grab("obtain_method") is False
    assert ni.inspect_needs_grab("item_info:樹液") is False
    assert ni.inspect_needs_grab("obtain_method:煤炭") is False
    assert ni.format_node_zh("item_info") == "物品详情"
    assert ni.format_node_zh("item_info") != "物品详情-材料"

    detail = SimpleNamespace(
        ui_stack_names=["DetailCardUIState", "EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    howto = SimpleNamespace(
        ui_stack_names=["HowToGetSelectUIState", "EquipmentInventoryUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    refine_n = {"n": 0}

    def count_refine(*_a, **_k):
        refine_n["n"] += 1
        return "gather_detail"

    monkeypatch.setattr(_image_match, 'match_template', count_refine)
    dummy = ni.compute_inspect(object(), spot="", view=detail)
    assert dummy["node"] == "item_info"
    assert refine_n["n"] == 0
    assert ni.compute_inspect(object(), spot="", view=howto)["node"] == "obtain_method"
    assert refine_n["n"] == 0

    frame = ClientGeometry((200, 200))
    import json
    import time
    from mm_assist.config import ROOT
    from test_mmml_item_model import item_view
    raw=json.loads((ROOT/'tests/fixtures/prefab_controls/sap_item_card_20261206.json').read_text('utf8'))
    detail=SimpleNamespace(ui_stack_names=raw['stack'],ui_stack_ready=True,
        ui_stack_ts=time.time(),mmml_view=raw['fact'])
    howto=item_view()
    named = ni.compute_inspect(frame, spot="", view=detail)
    assert named["node"] == "item_info:樹液"
    assert refine_n["n"] == 0
    om = ni.compute_inspect(frame, spot="", view=howto)
    assert om["node"] == "obtain_method:樹液"
    assert refine_n["n"] == 0

    assert ni.mem_should_apply_stack("item_info", "item_info:樹液", inflight=False) is False
    assert ni.mem_should_apply_stack("obtain_method", "obtain_method:樹液", inflight=False) is False
    assert ni.mem_should_apply_stack("item_info", "", inflight=False) is True

    prev = {"node": "item_info:樹液", "stack_ready": True, "stack_names": []}
    coarse = {"node": "item_info", "stack_ready": True, "stack_names": ["DetailCardUIState"]}
    kept, _ = hold_inspect_payload(prev, coarse)
    assert kept["node"] == "item_info:樹液"
    coal = {"node": "item_info:煤炭", "stack_ready": True, "stack_names": ["DetailCardUIState"]}
    updated, _ = hold_inspect_payload(kept, coal)
    assert updated["node"] == "item_info:煤炭"
    howto = {
        "node": "obtain_method",
        "stack_ready": True,
        "stack_names": ["HowToGetSelectUIState"],
    }
    carried, _ = hold_inspect_payload(prev, howto)
    assert carried["node"] == "obtain_method:樹液"
    assert carried["stack_names"] == ["HowToGetSelectUIState"]
    back, _ = hold_inspect_payload(
        carried,
        {"node": "item_info", "stack_ready": True, "stack_names": ["DetailCardUIState"]},
    )
    assert back["node"] == "item_info:樹液"


def test_craft_stack_layers_refine_route():
    from mm_assist.life_plan import node_inspect as ni

    assert ni._fine_fallback("fine:facility_recipe") == "facility_recipe"
    assert ni.format_node_zh("fine:facility_recipe") == "制作-加工-加工详情"
    assert ni.inspect_page_zh("fine:facility_recipe", stack_ready=True) == "制作-加工-加工详情"
    assert ni.inspect_page_zh("fine:facility_recipe", stack_ready=True) != "制作"
    assert ni.format_node_zh("fine:facility_detail") == "制作-加工-加工详情"
    assert ni.mem_should_apply_stack("fine:facility", "facility:metal", inflight=False) is False
    view = SimpleNamespace(
        ui_stack_names=["AlteringFacilityPopupUIInstance", "HudUIStepState"],
        ui_stack_ready=True,
    )
    out = ni.compute_inspect(None, spot="", view=view)
    assert out["node"] == ""
    assert out["source"] == "pending"


def test_refine_facility_detail_sap(monkeypatch):
    from mm_assist.life_plan import node_inspect as ni

    assert ni.inspect_needs_grab("fine:facility_detail") is False
    assert ni.mem_should_apply_stack(
        "fine:facility_detail", "item_info:樹液", inflight=False
    ) is False


def test_transition_frame_is_not_life_grid():
    from pathlib import Path

    from mm_assist.life_plan import node_inspect as ni

    frame = recorded_geometry(Path(__file__).parent / "fixtures/ui_benchmark/system_menu_transition.png")
    assert frame is not None
    view = SimpleNamespace(
        ui_stack_names=["NewProfileUIState", "HudUIStepState"],
        ui_stack_ready=True,
    )
    out = ni.compute_inspect(frame, spot="", view=view)
    assert out["node"] != "life_grid"
    assert out["node"] == ""


def test_profile_info_fixture_short_circuits_gather_scan(monkeypatch):
    from pathlib import Path

    from mm_assist.life_plan import node_inspect as ni

    frame = recorded_geometry(Path(__file__).parent / "fixtures/ui_benchmark/profile_info_real.png")
    assert frame is not None
    view = _native_profile_view(0)
    out = ni.compute_inspect(frame, spot="", view=view)
    assert out["node"] == "profile:info"
    assert out["source"] == "stack+mem"
    assert out["cost"]["tpl_n"] <= 8


def test_processing_native_nodes_preserve_display_labels():
    from mm_assist.life_plan import node_inspect as ni
    for node,label in [('craft_hub','制作-加工'),('facility:metal','制作-加工-金属加工'),
                       ('facility:metal:鐵錠','制作-加工-金属加工-铁锭'),('craft_quick','制作-快速制作')]:
        assert ni.format_node_zh(node)==label
        assert ni.inspect_page_zh(node,stack_ready=True)==label
    assert ni.inspect_page_zh('fine:facility_recipe',stack_ready=True)!='制作'
