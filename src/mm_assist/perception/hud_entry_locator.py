from __future__ import annotations

from pathlib import Path
from typing import Any


def _point_payload(
    cx: int,
    cy: int,
    *,
    frame_w: int,
    frame_h: int,
    screen_origin: tuple[int, int],
) -> dict[str, list[float] | list[int]]:
    sx0, sy0 = int(screen_origin[0]), int(screen_origin[1])
    return {
        "client": [int(cx), int(cy)],
        "norm": [float(cx) / max(frame_w, 1), float(cy) / max(frame_h, 1)],
        "screen": [sx0 + int(cx), sy0 + int(cy)],
    }


def _native_entry(entry_id,frame,where,screen_origin):
    from types import SimpleNamespace
    from mm_assist.life_plan.node_inspect import _hud_node_from_view
    from mm_assist.perception.process_sense import _memory_facility_button
    result={'entry_id':entry_id,'status':'native_pending','detector':'memory','maturity':'native',
            'feature_ok':False,'position_ok':False,'provisional':False,'accepted':False,
            'feature_rect_client':None,'click':None}
    if where is None or getattr(where,'node','')!='main_hud':return result
    native=getattr(where,'mmml_view',None)
    if not isinstance(native,dict) or not native.get('process_identity'):return result
    if native.get('profile')!=('hud_map' if entry_id=='map' else 'hud'):return result
    names=getattr(where,'stack_names',())
    view=SimpleNamespace(ui_stack_names=names,ui_stack_ready=getattr(where,'stack_ready',False),
        ui_stack_ts=getattr(where,'stack_sampled_ts',0),ui_stack_empty_ok=not names,mmml_view=native)
    if _hud_node_from_view(view)!='main_hud':return result
    size=tuple(reversed(frame.shape[:2])) if hasattr(frame,'shape') else native.get('screen_size')
    hit=_memory_facility_button(None,native,{'menu':'選單','bag':'背包','map':'地圖'}[entry_id],'',client_size=size)
    if not hit or not hit.get('ok'):return result
    x,y=hit['click_client'];width,height=size
    result.update(status='native',feature_ok=True,position_ok=True,accepted=True,score=1.,margin=1.,
        feature_rect_client=[hit['bbox'][key] for key in ('x','y','w','h')],
        click=_point_payload(x,y,frame_w=width,frame_h=height,screen_origin=screen_origin))
    return result


def locate_hud_entry(entry: dict[str, Any], frame: Any, *, root: Path | None = None,
                     screen_origin: tuple[int, int] = (0, 0), prefer_roi_center: bool = False,
                     native_where: Any = None) -> dict[str, Any]:
    entry_id=str(entry.get('id') or '').strip()
    if entry_id in {'menu','bag','map'}:return _native_entry(entry_id,frame,native_where,screen_origin)
    return {'entry_id':entry_id,'status':'retired','feature_ok':False,'position_ok':False,
            'provisional':False,'accepted':False,'feature_rect_client':None,'click':None}
