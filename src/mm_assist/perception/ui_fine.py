from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from mm_assist.memory.readers.hud_action import HudActionFrame
from mm_assist.memory.readers.hud_icons import HudMainIconSnap, HudMainIconsFrame
from mm_assist.memory.readers.scene import MemSceneInfo

FineKind = Literal[
    "dialog",
    "map",
    "craft",
    "inventory",
    "menu_other",
    "combat_hud",
    "clear_hud",
    "clear_hud_weak",
    "conflict",
    "unknown",
]

Confidence = Literal["high", "mid", "low"]

_KIND_KEY = {
    "InventoryButtonUIComponent": "inventory",
    "MainMenuButtonUIComponent": "menu_esc",
    "MainHudLeftBottomButtonUIComponent": "left_bottom",
    "MainHudTopRightButtonSetUIComponent": "camera",
}

FINE_LABELS: dict[str, str] = {
    "dialog": "对话",
    "map": "地图",
    "craft": "製作",
    "inventory": "物品",
    "menu_other": "其它菜单",
    "combat_hud": "战斗HUD",
    "clear_hud": "清HUD",
    "clear_hud_weak": "清HUD?",
    "conflict": "冲突",
    "unknown": "未知",
}


@dataclass
class IconBtnView:
    """单钮旁证。"""

    state: str | None = None
    interactable: bool | None = None
    modular_visible: bool | None = None
    rect_w: float | None = None
    rect_h: float | None = None

    @property
    def show_ok(self) -> bool:
        return self.state == "Show" and self.interactable is True

    @property
    def is_combat(self) -> bool:
        return self.state == "Combat"

    @property
    def is_hide(self) -> bool:
        return self.state == "Hide"

    def short(self) -> str:
        st = self.state or "?"
        if self.interactable is True:
            return f"{st[0] if st else '?'}/可"
        if self.interactable is False:
            return f"{st[0] if st else '?'}/禁"
        return st[0] if st else "?"


@dataclass
class HudIconSummary:
    inventory: IconBtnView | None = None
    menu_esc: IconBtnView | None = None
    left_bottom: IconBtnView | None = None
    camera: IconBtnView | None = None
    age_ms: float = 0.0
    errors: list[str] = field(default_factory=list)

    def has_any(self) -> bool:
        return any(
            x is not None
            for x in (self.inventory, self.menu_esc, self.left_bottom, self.camera)
        )


@dataclass
class HudActionSummary:
    """停止钮（HudAction）旁证：可见态 + ROI/local 尺寸。

    ``stop_visible``：True=停止钮在（行进中）；False=消失（已停）；None=无读数。
    """

    stop_visible: bool | None = None
    layer_visible: bool | None = None
    rect_w: float | None = None
    rect_h: float | None = None
    age_ms: float = 0.0
    errors: list[str] = field(default_factory=list)


@dataclass
class FineUiVerdict:
    kind: FineKind
    label: str
    confidence: Confidence
    evidence: str

    def format_line(self) -> str:
        mark = {"high": "✓", "mid": "~", "low": "?"}[self.confidence]
        if self.evidence:
            return f"{self.label}{mark} {self.evidence}"
        return f"{self.label}{mark}"


def _view_from_snap(snap: HudMainIconSnap) -> IconBtnView:
    state = snap.button_state or snap.mhb_state
    if state is None:
        if snap.is_visible is True:
            state = "Show"
        elif snap.is_visible is False:
            state = "Hide"
    if snap.modular_visible is False or snap.active is False:
        state = "Hide"
    rect_w = snap.rect.w if snap.rect is not None else None
    rect_h = snap.rect.h if snap.rect is not None else None
    return IconBtnView(
        state=state,
        interactable=snap.interactable if snap.usable is not False and snap.enabled is not False else False,
        modular_visible=snap.modular_visible,
        rect_w=rect_w,
        rect_h=rect_h,
    )


def summarize_hud_icons(frame: HudMainIconsFrame | None) -> HudIconSummary:
    """从一帧 icon 探针折叠成四钮摘要。"""
    out = HudIconSummary()
    if frame is None:
        return out
    out.age_ms = float(frame.age_ms or 0.0)
    out.errors = list(frame.errors or [])
    best: dict[str, HudMainIconSnap] = {}
    ambiguous: set[str] = set()
    for snap in frame.icons or []:
        key = _KIND_KEY.get(snap.kind)
        if not key:
            continue

        view = _view_from_snap(snap)
        if view.state not in ("Show", "Hide", "Combat"):
            continue
        if key in best:
            ambiguous.add(key)
        best[key] = snap
    for key in sorted(ambiguous):
        best.pop(key)
        out.errors.append(f"duplicate_{key}")
    if "inventory" in best:
        out.inventory = _view_from_snap(best["inventory"])
    if "menu_esc" in best:
        out.menu_esc = _view_from_snap(best["menu_esc"])
    if "left_bottom" in best:
        out.left_bottom = _view_from_snap(best["left_bottom"])
    if "camera" in best:
        out.camera = _view_from_snap(best["camera"])
    return out


def format_ui_combat_from_icons(icons: HudIconSummary | None) -> str:
    """状态栏战斗位：``cbt=1/0`` ← MainHud icon ``Combat``/``Show``。

    2026-08-03 成对：非战斗 inv=Show、战斗 inv=Combat；旧内存 cbt/cs 作废。
    无 Show/Combat 读数则不上栏（避免 ? 充数）。≠够用。
    """
    if icons is None or not icons.has_any():
        return ""
    states: list[str] = []
    for v in (icons.inventory, icons.menu_esc, icons.left_bottom, icons.camera):
        if v is None or v.state not in ("Show", "Hide", "Combat"):
            continue
        states.append(v.state)
    if not states:
        return ""
    if any(s == "Combat" for s in states):
        return "cbt=1"
    if any(s == "Show" for s in states):
        return "cbt=0"
    return ""


def summarize_hud_action(frame: HudActionFrame | None) -> HudActionSummary:
    """从 HudAction 一帧折叠停止钮可见态 + local 尺寸。

    判定（2026-08-03）：
    - **强钮**：``base_visible`` 且（``interactable`` 或有 rect）→ ``stop_visible=True``
    - 幽灵（可见但无 rect 且不可点）不计
    - **层 IsVisible 单独不足以判停**（易假阳）
    - 扫到关态钮且无强钮 → ``False``；钮列表空/未扫到 → ``None``（勿误报已停）
    """
    out = HudActionSummary()
    if frame is None:
        return out
    out.age_ms = float(frame.age_ms or 0.0)
    out.errors = list(frame.errors or [])

    layer_on: bool | None = None
    for c in frame.ui_components or []:
        vis = c.get("IsVisible") if isinstance(c, dict) else None
        if vis is True:
            layer_on = True
            break
        if vis is False and layer_on is None:
            layer_on = False
    out.layer_visible = layer_on

    strong = False
    saw_off = False
    saw_ghost = False
    best_w: float | None = None
    best_h: float | None = None
    for b in frame.buttons or []:
        if b.base_visible is True:
            if b.rect is None and b.interactable is not True:
                saw_ghost = True
                continue
            strong = True
            if b.rect is not None and (best_w is None or (b.rect.w or 0) > (best_w or 0)):
                best_w, best_h = b.rect.w, b.rect.h
        elif b.base_visible is False:
            saw_off = True

    out.rect_w = best_w
    out.rect_h = best_h
    if strong:
        out.stop_visible = True
    elif saw_off or (saw_ghost and layer_on is not True):

        out.stop_visible = False
    else:

        out.stop_visible = None
    return out


def _icon_evidence(icons: HudIconSummary | None) -> str:
    if icons is None or not icons.has_any():
        return "无icon"
    parts: list[str] = []
    if icons.menu_esc:
        parts.append(f"esc={icons.menu_esc.short()}")
    if icons.inventory:
        parts.append(f"inv={icons.inventory.short()}")
    if icons.left_bottom:
        parts.append(f"lb={icons.left_bottom.short()}")
    return " ".join(parts) if parts else "无icon"


def classify_fine_ui(
    ms: MemSceneInfo | None,
    icons: HudIconSummary | None = None,
) -> FineUiVerdict:
    """粗四位为主，icon 交叉验证清 HUD / 战斗。"""
    ev_icon = _icon_evidence(icons)

    if ms is None:
        return FineUiVerdict("unknown", FINE_LABELS["unknown"], "low", ev_icon)

    if ms.dialog_active is True:
        return FineUiVerdict("dialog", FINE_LABELS["dialog"], "high", f"dlg=1 {ev_icon}".strip())

    menu = ms.menu_open
    hub = ms.craft_hub_category
    from mm_assist.memory.readers.ui_stack import stack_inv

    inv = stack_inv(list(getattr(ms, "ui_stack_names", ()) or ()))

    if menu is True and hub == 0:
        return FineUiVerdict("map", FINE_LABELS["map"], "high", f"menu=1 hub=0 {ev_icon}".strip())

    if menu is True and hub is not None and hub in (1, 2, 3):
        return FineUiVerdict(
            "craft", FINE_LABELS["craft"], "high", f"menu=1 hub={hub} {ev_icon}".strip()
        )

    if inv is True and menu is not True:

        return FineUiVerdict(
            "inventory", FINE_LABELS["inventory"], "mid", f"inv=1 {ev_icon}".strip()
        )

    if menu is True:
        hub_s = "-" if hub is None else str(hub)
        return FineUiVerdict(
            "menu_other",
            FINE_LABELS["menu_other"],
            "mid",
            f"menu=1 hub={hub_s} {ev_icon}".strip(),
        )


    combat_ui = ms.combat_mode_ui is True or ms.in_combat is True
    icon_combat = bool(
        icons
        and (
            (icons.inventory and icons.inventory.is_combat)
            or (icons.menu_esc and icons.menu_esc.is_combat)
            or (icons.left_bottom and icons.left_bottom.is_combat)
        )
    )
    if combat_ui or icon_combat:
        return FineUiVerdict(
            "combat_hud",
            FINE_LABELS["combat_hud"],
            "high" if (combat_ui and icon_combat) else "mid",
            ev_icon,
        )

    if menu is False:
        if icons and icons.has_any():
            esc_ok = icons.menu_esc is not None and icons.menu_esc.show_ok
            inv_ok = icons.inventory is not None and icons.inventory.show_ok
            esc_bad = icons.menu_esc is not None and (
                icons.menu_esc.is_hide or icons.menu_esc.interactable is False
            )
            inv_bad = icons.inventory is not None and (
                icons.inventory.is_hide or icons.inventory.interactable is False
            )
            if esc_ok and inv_ok:
                return FineUiVerdict(
                    "clear_hud", FINE_LABELS["clear_hud"], "high", ev_icon
                )

            if esc_bad and inv_bad:
                return FineUiVerdict(
                    "conflict",
                    FINE_LABELS["conflict"],
                    "mid",
                    f"menu=0但icon异常 {ev_icon}",
                )
            if esc_ok or inv_ok:
                return FineUiVerdict(
                    "clear_hud_weak",
                    FINE_LABELS["clear_hud_weak"],
                    "mid",
                    f"menu=0部分icon {ev_icon}",
                )
            if esc_bad or inv_bad:
                return FineUiVerdict(
                    "clear_hud_weak",
                    FINE_LABELS["clear_hud_weak"],
                    "mid",
                    f"menu=0 icon弱 {ev_icon}",
                )
            return FineUiVerdict(
                "clear_hud_weak", FINE_LABELS["clear_hud_weak"], "mid", ev_icon
            )
        return FineUiVerdict(
            "clear_hud_weak",
            FINE_LABELS["clear_hud_weak"],
            "low",
            "menu=0 无icon",
        )


    return FineUiVerdict("unknown", FINE_LABELS["unknown"], "low", ev_icon)


def format_fine_ui(verdict: FineUiVerdict | None) -> str:
    if verdict is None:
        return "—"
    return verdict.format_line()


def verdict_to_dict(verdict: FineUiVerdict) -> dict[str, Any]:
    return {
        "kind": verdict.kind,
        "label": verdict.label,
        "confidence": verdict.confidence,
        "evidence": verdict.evidence,
        "line": verdict.format_line(),
    }
