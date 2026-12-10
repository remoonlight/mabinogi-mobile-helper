from types import SimpleNamespace as NS
import time
from native_geometry import recorded_geometry
import pytest
from synthetic_mmml_returns import with_return

from mm_assist.config import ROOT
from mm_assist.life_plan import node_inspect as inspect
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

NAMES=['CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance']


def frame_geometry():
    return recorded_geometry(ROOT/'tests/fixtures/process_stance/craft_process_tab_failed_20261014.png')


def view(**extra):
    from test_insect_native import fact
    values=dict(ui_stack_names=NAMES,ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='',
                mmml_view=with_return(fact('craft_scrolled')))
    values.update(extra)
    return NS(**values)


def test_retained_failure_is_items_layer_not_a_shell_with_clickable_process_tab(monkeypatch):
    row=inspect.compute_inspect(frame_geometry(),view=view())
    assert row['node']=='craft_items'
    assert '道具' in inspect.format_node_zh(row['node'])
    def snap():return UiStackSnap(names=NAMES,ready=True,sampled_ts=time.time())
    where=ui_logic.resolve_navigation(frame_geometry(),reader=NS(_h=1,read=lambda **kw:snap(),
        read_mmml_ui=lambda _:view().mmml_view))
    assert where.node=='craft_items' and where.stack_ready
    assert inspect.locate_spot('craft_items','返回',frame_geometry(),memory_view=view().mmml_view)==(58,58)


@pytest.mark.parametrize('extra',[{'ui_stack_ready':False},{'ui_stack_ts':0},
    {'ui_stack_ts':time.time()-10},{'ui_stack_error':'stack_read_reused'},
    {'ui_stack_names':['CraftingHubPopupUIInstance']},
    {'ui_stack_names':NAMES+['DetailCardUIInstance']},
    {'ui_stack_names':NAMES+['UnknownPopup']}])
def test_items_native_facts_require_current_uncovered_stack(extra):
    assert inspect.compute_inspect(frame_geometry(),view=view(**extra))['node']!='craft_items'


def test_items_exit_path_verifies_make_then_clicks_process(monkeypatch):
    from mm_assist.life_execute.ui_act import prepare_to
    from test_insect_native import fact
    reset_stage_gates_for_tests();ui_nav._EDGE_MEMO.clear();ui_nav._PENDING_EDGES.clear()
    items=frame_geometry()
    make=recorded_geometry(ROOT/'tests/fixtures/process_stance/craft_make_20261014.png')
    process=recorded_geometry(ROOT/'tests/fixtures/process_stance/craft_process_gate_20261005.png')
    assert make is not None
    current=[0];clicks=[]
    def resolve(frame):
        if current[0]==0:
            snap=lambda:UiStackSnap(names=NAMES,ready=True,sampled_ts=time.time())
            return ui_logic.resolve_navigation(frame,reader=NS(_h=1,read=lambda **kw:snap(),
                read_mmml_ui=lambda _:view().mmml_view))
        return ui_logic.UiWhere('craft_make' if current[0]==1 else 'craft_hub',1,0,0,
            'direct+mem',stack_names=('CraftingHubPopupUIInstance',),stack_ready=True,
            stack_sampled_ts=time.time(),mmml_view=fact('hub_make'))
    def click(x,y):
        clicks.append((x,y));current[0]+=1;return True
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted',lambda:False)
    try:
        result=prepare_to('craft_hub',grab=lambda:[items,make,process][min(2,current[0])],
            resolve=resolve,click=click,sleep_fn=lambda _:None)
        assert result.ok and len(clicks)==2
        assert clicks[0][0]<100 and clicks[0][1]<100
        assert 580<clicks[1][1]<740
    finally:
        reset_stage_gates_for_tests();ui_nav._EDGE_MEMO.clear();ui_nav._PENDING_EDGES.clear()


def test_stack_change_during_items_read_is_rejected():
    snaps=iter([UiStackSnap(names=NAMES,ready=True,sampled_ts=time.time()),
        UiStackSnap(names=['CraftingHubPopupUIInstance'],ready=True,sampled_ts=time.time())])
    where=ui_logic.resolve_navigation(frame_geometry(),reader=NS(read=lambda **kw:next(snaps)))
    assert where.node=='unknown' and where.source=='direct_transition'
