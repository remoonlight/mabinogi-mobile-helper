"""transition-accept：dry-run、v2 验收、promote 门闩。不跑 LIVE。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mm_assist.benchmarks.transition_accept import (
    EDGE_STEP_ZH,
    TransitionAcceptError,
    apply_inspect_arrival,
    format_dry_run,
    format_progress_done,
    format_progress_fail_stop,
    format_progress_locator_stop,
    format_progress_running,
    load_manifest,
    node_from_inspect,
    plan_suite,
    promote_edge,
    require_inspect_readable,
    run_suite,
    write_report,
    zh_step_label,
)
from mm_assist.cli import ALLOWED_CMDS, main
from mm_assist.jobs.transitions import (
    assess_transition_captures_v2,
    load_ui_transition_graph,
    require_allowed_edge,
)


def test_cli_allows_transition_accept():
    assert "transition-accept" in ALLOWED_CMDS
    assert "gather" not in ALLOWED_CMDS


def test_plan_suite_eleven_allowed_edges():
    plan = plan_suite(suite="gather_plus_menu", skill="woodcut")
    assert plan["enough"] is False
    assert len(plan["steps"]) == 11
    assert plan["steps"][0]["edge_id"] == "main_hud_menu_system_menu"
    assert plan["steps"][3]["locator"]["kind"] == "native_edge"
    assert plan["steps"][3]["locator"]["skill_id"] == "woodcut"
    assert all(step["locator"]["resolved"] for step in plan["steps"])
    close_life = next(s for s in plan["steps"] if s["edge_id"] == "life_grid_close_main_hud")
    assert close_life["locator"] == {"edge_id":"life_grid_close_main_hud","skill_id":"woodcut","kind":"native_edge","resolved":True}
    menu_close = next(s for s in plan["steps"] if s["edge_id"] == "system_menu_x_main_hud")
    assert menu_close["locator"] == {"edge_id":"system_menu_x_main_hud","skill_id":"woodcut","kind":"native_edge","resolved":True}
    text = format_dry_run(plan)
    assert "enough=False" in text
    assert "life_grid_skill_gather_detail" in text

    ids = [s["edge_id"] for s in plan["steps"]]
    assert ids.index('main_hud_menu_system_menu') < ids.index('system_menu_role_profile')
    assert ids.index('system_menu_role_profile') < ids.index('life_grid_close_main_hud')
    assert ids.index('life_grid_close_main_hud') < ids.index('system_menu_bag_inventory')
    assert ids.index('system_menu_bag_inventory') < ids.index('inventory_close_main_hud')


def test_dry_run_cli(capsys):
    rc = main(["transition-accept", "run", "--dry-run", "--suite", "gather_plus_menu"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "main_hud_menu_system_menu" in out


def test_all_skills_cli_dry_run_keeps_sorted_independent_plans(monkeypatch, capsys):
    from mm_assist.benchmarks.transition_accept import ALLOWED_SKILLS

    def forbidden(*args, **kwargs):
        pytest.fail("dry-run requested a game operation")

    for name in (
        "mm_assist.jobs.bar.require_state_watch_running",
        "mm_assist.benchmarks.transition_accept.recover_to_main_hud",
        "mm_assist.benchmarks.live_click.run_one_click",
        "mm_assist.platform.capture.grab_client",
        "mm_assist.platform.window.find_window",
    ):
        monkeypatch.setattr(name, forbidden)
    assert main(["transition-accept", "run", "--dry-run", "--all-skills"]) == 0
    plans = capsys.readouterr().out.split("# transition-accept dry-run\n")[1:]
    assert len(plans) == len(ALLOWED_SKILLS) == 9
    for skill, plan in zip(sorted(ALLOWED_SKILLS), plans):
        lines = plan.splitlines()
        assert lines[0] == f"suite=gather_plus_menu skill={skill} enough=False"
        assert len(lines[1:]) == 11
        assert all("locator=native_edge:" in line and "resolved=True" in line for line in lines[1:])


def test_forbidden_edge_not_in_suite():
    plan = plan_suite()
    ids = {s["edge_id"] for s in plan["steps"]}
    assert "facility_avatar_profile_forbidden" not in ids
    g = load_ui_transition_graph()
    with pytest.raises(ValueError, match="禁止边"):
        require_allowed_edge(g, "facility_avatar_profile_forbidden")


def test_unknown_skill_rejected():
    with pytest.raises(TransitionAcceptError, match="skill"):
        plan_suite(skill="alchemy")


def _pair_jobs(*, capture_id: str = "cap1") -> tuple[dict, dict]:
    src = {
        "method": "A",
        "action": "transition_accept",
        "args": {"capture_id": capture_id, "pair_role": "source"},
        "result": {
            "icons": [{"name": "menu"}],
            "icon_errors": [],
            "panel_probe": {
                "menu_open": False,
                "inventory_open": False,
                "dialog_active": False,
                "map_open": False,
                "profile_open": False,
            },
            "template_hits": {},
            "raw_sha256": "a" * 64,
        },
    }
    dst = {
        "method": "A",
        "action": "transition_accept",
        "args": {"capture_id": capture_id, "pair_role": "target"},
        "result": {
            "icons": [{"name": "x"}],
            "icon_errors": [],
            "panel_probe": {
                "menu_open": True,
                "inventory_open": False,
                "dialog_active": False,
            },
            "template_hits": {
                "knowledge/templates/menu/icon_close_x.png": True,
            },
            "raw_sha256": "b" * 64,
        },
    }
    return src, dst


def test_assess_v2_pair_ok_enough_false():
    g = load_ui_transition_graph()
    edge = require_allowed_edge(g, "main_hud_menu_system_menu")
    src, dst = _pair_jobs()
    out = assess_transition_captures_v2(
        edge,
        src,
        dst,
        graph=g,
        required_templates=["knowledge/templates/menu/icon_close_x.png"],
    )
    assert out["pair_ok"] is True
    assert out["enough"] is False
    assert out["params_ok"] is True
    assert out["icon_ok"] is True
    assert out["provenance_ok"] is True
    assert out["pre_post_delta"] is True


def test_assess_v2_missing_template_fails():
    g = load_ui_transition_graph()
    edge = require_allowed_edge(g, "main_hud_menu_system_menu")
    src, dst = _pair_jobs()
    dst["result"]["template_hits"] = {}
    out = assess_transition_captures_v2(
        edge,
        src,
        dst,
        graph=g,
        required_templates=["knowledge/templates/menu/icon_close_x.png"],
    )
    assert out["pair_ok"] is False
    assert out["enough"] is False
    assert "transition:required_template_miss" in out["fail_tags"]


def test_user_abort_before_live_loop(monkeypatch):
    import threading

    ev = threading.Event()
    ev.set()
    monkeypatch.setenv("MM_TRANSITION_ACCEPT", "1")
    monkeypatch.setenv("MM_LIVE_BENCHMARK", "1")

    def boom(*_a, **_k):
        raise AssertionError("abort 后不应碰到 watch")

    monkeypatch.setattr("mm_assist.jobs.bar.require_state_watch_running", boom)
    out = run_suite(live=True, stop_event=ev)
    assert out["stopped_on"] == "user_abort"
    assert out["enough"] is False
    assert out["pair_ok_count"] == 0

    monkeypatch.delenv("MM_TRANSITION_ACCEPT", raising=False)
    monkeypatch.delenv("MM_LIVE_BENCHMARK", raising=False)
    with pytest.raises(TransitionAcceptError, match="FAIL-CLOSED"):
        run_suite(live=True, dry_run=False)


def test_promote_requires_confirmation(tmp_path: Path):
    with pytest.raises(TransitionAcceptError, match="i-confirmed"):
        promote_edge("nope", "main_hud_menu_system_menu", i_confirmed=False, root=tmp_path)


def test_promote_writes_verified(tmp_path: Path):
    logs = tmp_path / "logs"
    logs.mkdir()
    run_id = "unit1"
    (logs / f"transition_accept_{run_id}.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "edges": [
                    {
                        "edge_id": "main_hud_menu_system_menu",
                        "pair_ok": True,
                        "evidence_dir": "knowledge/captures/transitions/unit1/main_hud_menu_system_menu",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    contracts = tmp_path / "knowledge" / "ui" / "contracts"
    contracts.mkdir(parents=True)
    from mm_assist.knowledge_paths import TRANSITION_GRAPH_JSON

    graph = json.loads(TRANSITION_GRAPH_JSON.read_text(encoding="utf-8"))
    (contracts / "ui_transition_graph.json").write_text(
        json.dumps(graph, ensure_ascii=False), encoding="utf-8"
    )
    out = promote_edge(
        run_id, "main_hud_menu_system_menu", i_confirmed=True, root=tmp_path
    )
    assert out["status"] == "verified"
    assert out["enough"] is False
    saved = json.loads((contracts / "ui_transition_graph.json").read_text(encoding="utf-8"))
    edge = next(e for e in saved["edges"] if e["id"] == "main_hud_menu_system_menu")
    assert edge["evidence"]["status"] == "verified"




def test_suite_starts_from_system_menu_when_already_open(monkeypatch):
    import time
    from types import SimpleNamespace
    from mm_assist.benchmarks.transition_accept import resolve_node_id, suite_start_index
    from mm_assist.life_execute import ui_logic

    current = SimpleNamespace(node="system_menu", stack_ready=True, stack_sampled_ts=time.time())
    def resolve(frame, *, native_only):
        assert native_only
        return current
    monkeypatch.setattr(ui_logic, "resolve_navigation", resolve)
    g = load_ui_transition_graph()
    node = resolve_node_id({"inventory_open": True}, object(), g, prefer="inventory")
    assert node == "system_menu"
    plan = plan_suite()
    assert suite_start_index(node, plan["steps"], g) == 1
    assert suite_start_index("main_hud", plan["steps"], g) == 0


def test_write_report_uses_chinese_step_labels(tmp_path: Path):
    run_id = "report_zh"
    payload = {
        "run_id": run_id,
        "suite": "gather_plus_menu",
        "skill": "woodcut",
        "pair_ok_count": 1,
        "total": 2,
        "edges": [
            {
                "edge_id": "main_hud_menu_system_menu",
                "pair_ok": True,
                "fail_tags": [],
                "node_zh_bar": "菜单",
                "evidence_dir": "knowledge/captures/transitions/report_zh/main_hud_menu_system_menu",
            },
            {
                "edge_id": "main_hud_bag_inventory",
                "pair_ok": False,
                "fail_tags": ["transition:locator_reject"],
                "evidence_dir": "knowledge/captures/transitions/report_zh/main_hud_bag_inventory",
            },
        ],
        "stopped_on": "main_hud_bag_inventory",
    }
    path = write_report(payload, root=tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "| 步骤 | 结果 | 说明 | 栏上界面： | 证据 |" in text
    assert "| 打开菜单 | 通过 | - | 菜单 |" in text
    assert "| 打开背包 | 未通过 | 未能找到背包入口 | - |" in text
    assert "已停止：未能找到背包入口" in text
    for line in text.splitlines():
        if line.startswith("| ") and not line.startswith("| ---"):
            assert "pair_ok" not in line
            step_col = line.split("|")[1].strip()
            assert "main_hud" not in step_col
            assert "system_menu" not in step_col
    assert "stopped_on=" not in text


def test_write_report_user_abort_stopped_on(tmp_path: Path):
    payload = {
        "run_id": "abort_zh",
        "suite": "gather_plus_menu",
        "skill": None,
        "pair_ok_count": 0,
        "total": 11,
        "edges": [],
        "stopped_on": "user_abort",
    }
    path = write_report(payload, root=tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "已强制结束" in text
    assert "user_abort" not in text


def test_progress_copy_is_plain_chinese_without_edge_ids():
    plan = plan_suite(suite="gather_plus_menu", skill="woodcut")
    ids = [s["edge_id"] for s in plan["steps"]]
    assert len(ids) == 11
    assert set(ids) <= set(EDGE_STEP_ZH)
    assert [s["zh"] for s in plan["steps"]] == [zh_step_label(i) for i in ids]
    bag = "main_hud_bag_inventory"
    assert format_progress_running(10, 11, bag) == "运行中 10/11：打开背包"
    assert format_progress_done(10, 11, bag) == "已完成 10/11：打开背包"
    assert format_progress_locator_stop(bag) == "已停止：未能找到背包入口"
    leaked = format_progress_fail_stop(bag, ["transition:locator_reject"])
    assert leaked == "已停止：未能找到背包入口"
    assert "edge" not in leaked.lower()
    assert "locator" not in leaked.lower()
    assert "main_hud" not in leaked
    for eid in ids:
        zh = zh_step_label(eid)
        assert zh and eid not in zh
        run = format_progress_running(1, 11, eid)
        assert eid not in run
        assert "locator" not in run


def test_retained_close_evidence_preserves_profile_asset_and_menu_roi():
    man = load_manifest()
    spec = man['edges']['life_grid_close_main_hud']
    assert spec['locator']['template'].endswith('profile/close.png')
    assert spec['required_templates'] == ['knowledge/templates/hud_entries/menu.png']
    assert man['edges']['system_menu_x_main_hud']['locator']['roi'] == [0.88,0.0,0.12,0.14]


def test_retained_gather_detail_evidence_names_skill_asset():
    spec = load_manifest()['edges']['gather_detail_close_life_grid']
    assert spec['required_templates'] == ['knowledge/templates/life_grid/{skill}.png']


def test_retained_skill_list_evidence_has_no_required_template():
    spec = load_manifest()['edges']['life_grid_skill_gather_detail']
    assert spec['required_templates'] == []


def test_profile_shell_edge_exempts_signal_delta():
    from mm_assist.jobs.transitions import assess_transition_captures_v2, load_ui_transition_graph

    g = load_ui_transition_graph()
    edge = next(e for e in g["edges"] if e["id"] == "profile_life_tab_life_grid")
    probe = {"menu_open": True, "profile_open": True}
    src = {"probe": probe, "method": "A", "action": "transition_accept", "args": {"capture_id": "x"}, "result": {"raw_sha256": "a"}}
    dst = {**src, "result": {"raw_sha256": "b", "template_hits": {
        "knowledge/templates/profile/life_tab.png": True,
        "knowledge/templates/life_grid/woodcut.png": True,
    }}}
    out = assess_transition_captures_v2(
        edge,
        src,
        dst,
        graph=g,
        required_templates=[
            "knowledge/templates/life_grid/woodcut.png",
        ],
    )
    assert out["pre_post_delta"] is True
    assert "transition:no_signal_delta" not in (out.get("fail_tags") or [])


def test_plan_suite_all_skills_resolved():
    from mm_assist.benchmarks.transition_accept import ALLOWED_SKILLS, plan_suite

    for sk in sorted(ALLOWED_SKILLS):
        plan = plan_suite(skill=sk)
        assert plan["skill"] == sk
        step = next(s for s in plan["steps"] if s["edge_id"] == "life_grid_skill_gather_detail")
        assert step["locator"]["resolved"] is True
        assert step["locator"]["skill_id"] == sk


def _write_inspect(
    tmp_path: Path,
    node: str,
    *,
    stack_ready: bool = True,
    zh: str = "",
    pid: int | None = None,
) -> None:
    import os
    import time

    from mm_assist.life_execute.ui_logic import inspect_page_path

    path = inspect_page_path(root=tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts_unix": time.time(),
        "pid": int(os.getpid() if pid is None else pid),
        "node": node,
        "zh": zh,
        "stack_ready": stack_ready,
        "stack_names": ["HudUIStepState"] if stack_ready else [],
        "source": "test",
    }
    path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_state_ui(tmp_path: Path, *, stp: int = 0) -> None:
    import time

    path = tmp_path / "logs" / "state_watch_ui.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts_unix": time.time(),
        "ui_params": f"stp={stp}",
        "stp": stp,
        "ui_stack_ready": True,
        "ui_stack_names": ["HudUIStepState"],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")


def test_target_node_from_inspect_graph_node(tmp_path: Path):
    _write_inspect(tmp_path, "gather_skill:woodcut", zh="技能详情")
    graph, fine, _zh, why = node_from_inspect(root=tmp_path)
    assert why == ""
    assert graph == "gather_skill"
    assert fine == "gather_skill:woodcut"
    judged = apply_inspect_arrival(
        want_to="gather_detail",
        key_before=("stp=0|", "life_grid"),
        root=tmp_path,
    )
    assert judged["pair_ok"] is False
    assert "transition:wrong_node:gather_skill:woodcut" in judged["fail_tags"]


def test_inspect_empty_node_is_not_main_hud(tmp_path: Path):
    _write_inspect(tmp_path, "", stack_ready=False, zh="—")
    graph, fine, _zh, why = node_from_inspect(root=tmp_path)
    assert graph is None
    assert why == "inspect_not_ready"
    assert graph != "main_hud"
    judged = apply_inspect_arrival(
        want_to="main_hud",
        key_before=("stp=0|", ""),
        root=tmp_path,
    )
    assert judged["pair_ok"] is False
    assert "transition:inspect_not_ready" in judged["fail_tags"]
    _write_inspect(tmp_path, "", stack_ready=True, zh="—")
    graph2, _fine2, _zh2, why2 = node_from_inspect(root=tmp_path)
    assert graph2 is None
    assert why2 == "inspect_not_ready"


def test_inspect_overlay_not_registered(tmp_path: Path):
    _write_inspect(tmp_path, "overlay", zh="离开主界面")
    graph, fine, _zh, why = node_from_inspect(root=tmp_path)
    assert graph is None
    assert fine == "overlay"
    assert why == "node_unregistered"
    judged = apply_inspect_arrival(
        want_to="main_hud",
        key_before=("stp=0|", "overlay"),
        root=tmp_path,
    )
    assert judged["pair_ok"] is False
    assert "transition:node_unregistered:overlay" in judged["fail_tags"]


def test_inspect_foreign_pid_fails_closed(tmp_path: Path):
    import os

    _write_inspect(tmp_path, "main_hud", pid=os.getpid() + 1)
    with pytest.raises(TransitionAcceptError, match="状态栏") as ei:
        require_inspect_readable(root=tmp_path)
    assert "界面：" in str(ei.value)


def test_accept_requires_change_from_before_key(tmp_path: Path):
    from mm_assist.life_execute.ui_logic import ui_param_key

    _write_inspect(tmp_path, "system_menu", zh="菜单")
    _write_state_ui(tmp_path, stp=0)
    before = ui_param_key(root=tmp_path)
    judged = apply_inspect_arrival(
        want_to="system_menu",
        key_before=before,
        root=tmp_path,
    )
    assert judged["pair_ok"] is False
    assert "transition:no_change" in judged["fail_tags"]


def test_main_hud_stp_change_is_not_node_change(tmp_path: Path):
    from mm_assist.life_execute.ui_logic import ui_param_key

    _write_inspect(tmp_path, "main_hud", zh="主界面-待机")
    _write_state_ui(tmp_path, stp=0)
    g0, fine0, _zh0, why0 = node_from_inspect(root=tmp_path)
    k0 = ui_param_key(root=tmp_path)
    _write_state_ui(tmp_path, stp=1)
    _write_inspect(tmp_path, "main_hud", zh="主界面-动作中")
    g1, fine1, _zh1, why1 = node_from_inspect(root=tmp_path)
    k1 = ui_param_key(root=tmp_path)
    assert why0 == why1 == ""
    assert g0 == g1 == "main_hud"
    assert fine0 == fine1 == "main_hud"
    assert k0 != k1
    judged = apply_inspect_arrival(
        want_to="main_hud",
        key_before=k0,
        root=tmp_path,
    )
    assert judged["node_id"] == "main_hud"
    assert "transition:wrong_node" not in "".join(judged["fail_tags"])
