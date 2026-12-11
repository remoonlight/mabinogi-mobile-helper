
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import node_inspect as inspect


def view(names,ready=True):
    return NS(ui_stack_names=names,ui_stack_ready=ready,ui_stack_ts=time.time(),
              ui_stack_error='',fresh=True,pid_alive=True)


def test_untyped_overlay_cannot_become_hud_from_menu_pixels(monkeypatch):
    calls=[]
    state=view(['HudUIStepState','UnknownModalUIState'])
    out=inspect.compute_inspect(object(),view=state)
    assert out['node']=='overlay' and not calls
    assert out['cost']['tpl_n']==out['cost']['ocr_n']==0


@pytest.mark.parametrize('kind',['CurrencyUIState','CurrencyUIInstance'])
def test_wallet_stack_without_current_fact_stays_pending(monkeypatch,kind):
    out=inspect.compute_inspect(None,view=view(['HudUIStepState',kind]))
    assert out['node']=='' and out['native_pending'] is True and out['source']=='pending'
    assert out['cost']['tpl_n']==out['cost']['ocr_n']==0
    out=inspect.compute_inspect(None,view=view([kind],ready=False))
    assert out['node']==''

pytestmark = pytest.mark.no_images
