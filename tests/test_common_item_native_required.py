import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan import node_inspect as inspect

FRAME = np.zeros((1440, 1920, 3), np.uint8)


def forbidden(*args, **kwargs):
    pytest.fail('common item page used image/OCR')


def test_missing_native_item_model_never_scans_visible_text(monkeypatch):
    for node, layer in [('item_info', 'DetailCardUIState'), ('obtain_method', 'HowToGetSelectUIState')]:
        view = NS(ui_stack_ready=True, ui_stack_names=['HudUIStepState', layer], ui_stack_ts=time.time())
        result = inspect.compute_inspect(FRAME, view=view)
        assert result['node'] == node
        assert result['cost']['ocr_n'] == result['cost']['tpl_n'] == 0


def test_item_buttons_and_obtain_sources_require_native_coordinates(monkeypatch):
    for node, spot in [('gather_detail:樹液', '获得方法'), ('item_info', '获得方法'),
                       ('item_info:煤炭', '附近位置'), ('obtain_method:煤炭', '煤炭礦脈'),
                       ('obtain_method:煤炭', '煤炭矿脉'), ('obtain_method:樹液', '伐木')]:
        assert inspect.locate_spot(node, spot, FRAME) is None


