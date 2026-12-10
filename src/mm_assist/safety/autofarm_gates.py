"""原生采证配对与阶段动作门。"""

from __future__ import annotations

from typing import Any, Callable


def _craft_pair_probe_from_job(job: dict[str, Any]) -> dict[str, Any]:
    res = job.get("result") if isinstance(job.get("result"), dict) else {}
    probe = res.get("panel_probe") if isinstance(res.get("panel_probe"), dict) else None
    if probe is None:
        probe = res.get("combat_probe") if isinstance(res.get("combat_probe"), dict) else {}
    return dict(probe or {})


def assess_craft_pair_captures(
    closed_job: dict[str, Any],
    open_job: dict[str, Any],
) -> dict[str, Any]:
    pa = _craft_pair_probe_from_job(closed_job)
    pb = _craft_pair_probe_from_job(open_job)
    menu_flip = pa.get("menu_open") is False and pb.get("menu_open") is True
    closed, opened = pa.get('craft_open'), pb.get('craft_open')
    fail_tags: list[str] = []
    if not menu_flip:
        fail_tags.append("pair:menu_not_flipped")
    if type(closed) is not bool or type(opened) is not bool:
        fail_tags.append('pair:native_craft_unavailable')
    if closed is True:
        fail_tags.append('pair:closed_craft_still_open')
    if opened is False:
        fail_tags.append('pair:open_craft_closed')
    return {
        "pair_ok": menu_flip and closed is False and opened is True,
        "enough": False,
        "menu_flip": menu_flip,
        "open_signal": {'open':opened,'trusted':type(opened) is bool,'source':'ui_stack'},
        "closed_signal": {'open':closed,'trusted':type(closed) is bool,'source':'ui_stack'},
        "fail_tags": fail_tags,
        "gaps": [],
    }


_stage_counts: dict[str, int] = {}
_stage_need_verify: dict[str, bool] = {}


def allow_stage_action(stage: str) -> bool:
    """同 stage 未验证前最多 2 次动作。"""
    key = str(stage or "").strip() or "切页"
    if _stage_need_verify.get(key):
        return False
    n = int(_stage_counts.get(key, 0) or 0)
    if n >= 2:
        _stage_need_verify[key] = True
        return False
    _stage_counts[key] = n + 1
    if _stage_counts[key] >= 2:
        _stage_need_verify[key] = True
    return True


_BEFORE_DOWN_ERRORS = frozenset({'click_pointer_moved','click_focus_lost',
    'focus_click_timeout','click_ui_blocked','click_ui_not_ready'})


def stage_click(stage: str, click: Callable[[int,int],bool], x: int, y: int) -> bool | None:
    """Reserve an attempt; refund only a proven refusal before mouse down.

    None means the gate is closed. Unknown exceptions retain the reservation,
    since input may already have reached the game. This never retries a click.
    """
    if not allow_stage_action(stage):
        return None
    key = str(stage or '').strip() or '切页'
    def refund() -> None:
        _stage_counts[key] = max(0,_stage_counts.get(key,0)-1)
        _stage_need_verify[key] = _stage_counts[key] >= 2
    try:
        sent = bool(click(x,y))
    except RuntimeError as exc:
        if str(exc).split(':',1)[0] in _BEFORE_DOWN_ERRORS:
            refund()
        raise
    if not sent:
        refund()
    return sent


def apply_stage_verify(stage: str, ok: bool) -> None:
    """验画面后清零或标记需再验。"""
    key = str(stage or "").strip() or "切页"
    if ok:
        _stage_counts[key] = 0
        _stage_need_verify[key] = False
        return
    _stage_need_verify[key] = True


def reset_stage_gates() -> None:
    """脱困/开停泵后清零，避免同一 stage 一直挡点击。"""
    _stage_counts.clear()
    _stage_need_verify.clear()


def reset_stage_gates_for_tests() -> None:
    reset_stage_gates()
