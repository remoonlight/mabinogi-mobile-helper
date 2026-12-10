from __future__ import annotations

import numpy as np

from mm_assist.platform.capture import Grabber
from mm_assist.platform.window import WindowInfo


def _win() -> WindowInfo:
    return WindowInfo(hwnd=1, title="x", left=0, top=0, width=64, height=48)


def test_auto_uses_rendered_frame_instead_of_foreground_client_surface(monkeypatch):
    monkeypatch.setattr('mm_assist.platform.window.is_foreground',lambda _:True)
    g = Grabber("auto")
    calls: list[str] = []
    good = np.full((48, 64, 3), 80, dtype=np.uint8)

    def bitblt(_win):
        calls.append("bitblt")
        return good

    def pw(_win):
        calls.append("pw")
        return good

    monkeypatch.setattr(g, "_bitblt_client", bitblt)
    monkeypatch.setattr(g, "_printwindow_client", pw)
    out = g.grab_client(_win())
    assert out is good
    assert calls == ["pw"]
    assert g._last_source == "printwindow"
