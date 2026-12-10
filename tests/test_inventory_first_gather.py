import copy
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_execute import inventory_gather, obtain_gather, ui_act, ui_logic, ui_nav
from mm_assist.life_plan import execute, snapshot, controller
from mm_assist.life_plan.types import ExecuteResult, PlanItem

FRAME = np.zeros((1440, 1920, 3), np.uint8)


@pytest.fixture(autouse=True)
def reset_scroll():
    controller.reset_controller_for_tests()
    inventory_gather._scroll_pending.clear()
    yield
    inventory_gather._scroll_pending.clear()
    controller.reset_controller_for_tests()


def button(x=100, y=200, usable=True):
    return {'present': True, 'usable': usable, 'rect': [x, y, 80, 40]}


@pytest.mark.parametrize('mat,detail', [('樹液', '樹木'), ('煤炭', '煤炭礦脈'),
    ('滴答螢火蟲', '獲得方法'), ('獨角仙', '獲得方法'), ('茶葉', ''),
    ('牛奶', ''), ('幽靈螢火蟲', ''), ('小麥', ''), ('原木', '甲胄樹')])
def test_specific_item_uses_actual_stock_even_on_first_visit(monkeypatch, mat, detail):
    seen = []
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', lambda *a, **k:
        seen.append(k) or ExecuteResult(True, 'inventory'))
    item = PlanItem('p1', 'gather', '采集', recipe=mat, detail=detail, gather_mode='process_mat')
    result = execute.try_execute(item, items={mat: 0}, read_items=lambda: {mat: 2})
    assert result.status == 'inventory' and seen[0]['mat'] == mat
    assert seen[0]['items'] == {mat: 2}


def test_inventory_unknown_blocks_route_but_training_never_queries_stock(monkeypatch):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(snapshot, 'refresh_items', lambda: None)
    item = PlanItem('p1', 'gather', '煤炭', recipe='煤炭', skill='採礦', detail='煤炭礦脈', gather_mode='process_mat')
    assert execute.try_execute(item).status == 'stock_read_wait'
    from mm_assist.life_execute import skill_nearby
    monkeypatch.setattr(skill_nearby, 'execute_skill_nearby', lambda *a, **k: ExecuteResult(True, 'skill'))
    item = PlanItem('p1', 'gather', '练采集', recipe='煤炭礦脈', skill='採礦', detail='煤炭礦脈', gather_mode='skill')
    def forbidden():
        pytest.fail('training read inventory')
    assert execute.try_execute(item, read_items=forbidden).status == 'skill'


@pytest.mark.parametrize('stock', [None, {'煤炭': -1}, {'煤炭': True}, {'煤炭': 1.2}])
def test_unreadable_or_invalid_stock_never_becomes_zero(monkeypatch, stock):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(snapshot, 'refresh_items', lambda: stock)
    item = PlanItem('p1', 'gather', '煤炭', recipe='煤炭', gather_mode='process_mat')
    assert execute.try_execute(item, items=stock).status == 'stock_read_wait'


def test_zero_stock_searches_gather_menu_and_ignores_old_insect_visits(monkeypatch):
    from mm_assist.life_execute import menu_gather
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    seen = []
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', lambda *a, **k:
        seen.append(k['items']) or ExecuteResult(True, 'menu'))
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', lambda *a, **k: pytest.fail('zero stock used inventory'))
    item = PlanItem('p1', 'gather', '虫料', recipe='滴答螢火蟲', gather_mode='process_mat')
    assert execute.try_execute(item, items={'滴答螢火蟲': 0}).status == 'menu'
    assert seen == [{'滴答螢火蟲': 0}]


def flow(monkeypatch, *, fault='', mat='煤炭', inventory_identity=None):
    state = {'page': 0, 'reads': 0, 'scrolled': False}
    clicks = []; drags = []; issued = []
    def native():
        state['reads'] += 1
        if state['page'] == 0:
            fact = {'profile': 'inventory', 'identity': inventory_identity or [65536, 65537, 65538, 65539],
                    'screen_size': [1920, 1440], 'category': 3,
                    'buttons': {mat: button()}, 'models': [mat], 'visible_indices': [0],
                    'positions': {'one': [100, 200, 80, 40]}, 'viewport': [80, 100, 500, 800], 'scroll_enabled': True}
            if fault == 'disabled':
                fact['buttons'][mat]['usable'] = False
            if fault == 'moving' and state['reads'] % 2 == 0:
                fact['buttons'][mat]['rect'][0] += 40
            if fault.startswith('scroll') and not state['scrolled']:
                fact['buttons'].clear(); fact['models'] = ['原木', mat]; fact['visible_indices'] = [0]
                if fault == 'scroll_up':
                    fact['models'] = [mat, '原木']; fact['visible_indices'] = [1]
                if fault == 'scroll_transient' and state.get('dragged'):
                    fact['models'] = ['原木', mat, '新入包物品']
                    state['post_drag_reads'] = state.get('post_drag_reads', 0) + 1
                    if state['post_drag_reads'] == 2:
                        state['scrolled'] = True
            return 'inventory', fact
        if state['page'] == 1:
            name = '錯誤物品' if fault == 'wrong_card' else mat
            return 'item_info:' + name, {'profile': 'item_card', 'item_name': name,
                    'identity': [65536, 65537, 65538, 65539, 65540],
                    'screen_size': [1920, 1440], 'buttons': {'獲得方法': button(200)}}
        return 'obtain_method:' + mat, {'profile': 'obtain', 'item_name': mat,
                'screen_size': [1920, 1440], 'buttons': {'採礦': button(300)}}
    def resolve(frame):
        node, fact = native()
        if fault == 'transient_card' and state['page'] == 1 and state.get('pending', 0) < 3:
            state['pending'] = state.get('pending', 0) + 1
            return NS(node='unknown', mmml_view=None, stack_ready=False, stack_sampled_ts=time.time())
        return NS(node=node, mmml_view=copy.deepcopy(fact), stack_ready=True,
                  stack_sampled_ts=time.time() - (10 if fault == 'stale' else 0))
    def click(x, y):
        clicks.append((x, y)); state['page'] += 1
        return True
    def nav(target, **k):
        assert target.page == 'inventory' and k['native_only'] is True
        return ExecuteResult(True, 'at_node')
    monkeypatch.setattr(ui_nav, 'ensure_node', nav)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    def forbidden(*a, **k):
        pytest.fail('inventory flow requested pixels or OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    def drag(*xy):
        drags.append(xy)
        state['dragged'] = True
        state['scrolled'] = fault in {'scroll_progress', 'scroll_up'}
        return True
    def run():
        return inventory_gather.execute_inventory_gather(mat=mat, items={mat: 2}, grab=lambda: FRAME,
            do_click=click, do_drag=drag, resolve=resolve,
            sleep_fn=lambda s: None, defer_completion=True, on_action_issued=lambda: issued.append(True))
    return run, clicks, drags, issued


def test_native_inventory_card_obtain_and_source_issue_once(monkeypatch):
    run, clicks, drags, issued = flow(monkeypatch)
    result = run()
    assert clicks == [(140, 220), (240, 220), (340, 220)] and drags == []
    assert issued == [True] and result.action_issued and result.status == 'action_pending'


def test_card_transition_readonly_retries_do_not_replay_item_or_source(monkeypatch):
    run, clicks, drags, issued = flow(monkeypatch, fault='transient_card')
    result = run()
    assert clicks == [(140, 220), (240, 220), (340, 220)] and not drags
    assert issued == [True] and result.status == 'action_pending'


@pytest.mark.parametrize('fault,count', [('disabled', 0), ('moving', 0), ('stale', 0), ('wrong_card', 1)])
def test_missing_stable_current_identity_never_clicks_source(monkeypatch, fault, count):
    run, clicks, drags, issued = flow(monkeypatch, fault=fault)
    result = run()
    assert not result.ok and not result.action_issued and len(clicks) == count and issued == []


def test_unverified_native_scroll_is_not_repeated_across_reentry(monkeypatch):
    run, clicks, drags, issued = flow(monkeypatch, fault='scroll')
    assert run().status == 'item_scroll_unverified'
    assert run().status == 'item_scroll_unverified'
    assert len(drags) == 1 and not clicks and not issued
    x0, y0, x1, y1 = drags[0]
    assert x0 == x1 and 100 < y1 < y0 < 900


@pytest.mark.parametrize('next_plan', [False, True])
def test_changed_inventory_preserves_same_plan_pending_but_does_not_poison_next_plan(monkeypatch, next_plan):
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    reset_stage_gates_for_tests()
    owner = controller.get_controller()
    monkeypatch.setattr(controller, 'get_controller', lambda: owner)
    owner.current = PlanItem('p1', 'gather', '采集茶葉', recipe='茶葉')
    run, clicks, drags, issued = flow(monkeypatch, fault='scroll', mat='茶葉')
    assert run().status == 'item_scroll_unverified'
    assert len(drags) == 1 and not clicks and not issued
    if next_plan:
        owner.current = PlanItem('p2', 'gather', '采集茶葉', recipe='茶葉')
    run, clicks, drags, issued = flow(monkeypatch, fault='scroll_progress', mat='茶葉',
                                     inventory_identity=[75536, 75537, 75538, 75539])
    result = run()
    if next_plan:
        assert result.status == 'action_pending'
        assert len(drags) == 1 and len(clicks) == 3 and issued == [True]
    else:
        assert result.status == 'item_scroll_unverified'
        assert not drags and not clicks and not issued


@pytest.mark.parametrize('mat',['淨淨蘑菇','裝水的瓶子'])
@pytest.mark.parametrize('new_context',['plan','run'])
def test_two_unverified_old_plan_drags_preserve_budgets_without_blocking_fresh_plan(monkeypatch,mat,new_context):
    from mm_assist.safety import autofarm_gates as gates
    gates.reset_stage_gates_for_tests()
    owner=controller.get_controller()
    owner.life_started_at=1234.5
    monkeypatch.setattr(controller,'get_controller',lambda:owner)
    handoffs=[]
    def source(*a,**k):
        assert k['obtain_open'] and k['mat']==mat
        handoffs.append(k['mat'])
        return ExecuteResult(True,'source_ready')
    monkeypatch.setattr(obtain_gather,'execute_obtain_gather',source)
    for plan_id in ('p1','p2'):
        owner.current=PlanItem(plan_id,'gather','采集'+mat,recipe=mat)
        run,clicks,drags,issued=flow(monkeypatch,fault='scroll',mat=mat)
        assert run().status=='item_scroll_unverified'
        assert len(drags)==1 and not clicks and not issued
    old_counts=dict(gates._stage_counts)
    old_verify=dict(gates._stage_need_verify)
    run,clicks,drags,issued=flow(monkeypatch,fault='scroll_progress',mat=mat)
    assert run().status=='item_scroll_unverified'
    assert not drags and not clicks and not issued
    assert gates._stage_counts==old_counts and gates._stage_need_verify==old_verify
    if new_context=='plan':
        owner.current=PlanItem('p3','gather','采集'+mat,recipe=mat)
    else:
        owner.life_started_at=1235.5
        owner.current=PlanItem('p1','gather','采集'+mat,recipe=mat)
    run,clicks,drags,issued=flow(monkeypatch,fault='scroll_progress',mat=mat)
    result=run()
    assert result.status=='source_ready'
    assert len(drags)==1 and len(clicks)==2 and not issued and handoffs==[mat]
    assert all(gates._stage_counts[k]==v for k,v in old_counts.items())
    assert all(gates._stage_need_verify[k]==v for k,v in old_verify.items())


def test_post_scroll_transient_model_change_rechecks_without_repeating_drag(monkeypatch):
    run, clicks, drags, issued = flow(monkeypatch, fault='scroll_transient')
    assert run().status == 'action_pending'
    assert len(drags) == 1 and len(clicks) == 3 and issued == [True]


def test_native_only_navigation_never_falls_back_to_images(monkeypatch):
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('native navigation used images'))
    edge = {'id': 'main_hud_bag_inventory', 'from': 'main_hud', 'to': 'inventory'}
    assert ui_nav.locate_edge(edge, FRAME, native_only=True) is None
    native = {'profile': 'hud', 'screen_size': [1920, 1440], 'buttons': {'背包': button()}}
    assert ui_nav.locate_edge(edge, FRAME, native_only=True, memory_view=native) == (140, 220)


@pytest.mark.parametrize('fault', ['scroll_progress', 'scroll_up'])
def test_inventory_search_uses_native_order_in_both_directions(monkeypatch, fault):
    run, clicks, drags, issued = flow(monkeypatch, fault=fault)
    assert run().status == 'action_pending'
    assert len(drags) == 1 and len(clicks) == 3 and issued == [True]
    assert (drags[0][3] > drags[0][1]) == (fault == 'scroll_up')


def test_production_dispatch_refreshes_actual_stock_instead_of_projected_items(monkeypatch):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(snapshot, 'refresh_items', lambda: {'煤炭': 2})
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', lambda *a, **k:
                        ExecuteResult(True, 'inventory' if k['items'] == {'煤炭': 2} else 'wrong'))
    item = PlanItem('p1','gather','煤炭',recipe='煤炭',gather_mode='process_mat')
    assert execute.try_execute(item, win=object(), items={'煤炭': 0}).status == 'inventory'


def test_native_skill_navigation_preserves_busy_and_unknown_stop_gate(monkeypatch):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    seen = []
    monkeypatch.setattr(ui_nav,'ensure_node',lambda *a,**k: seen.append(k) or ExecuteResult(True,'at_node'))
    resolve = lambda frame: NS(node='main_hud')
    for stop, status in ((1,'stp_busy'),(None,'stp_unknown'),(0,'at_node')):
        result=ui_act.prepare_to('gather_skill',grab=lambda:FRAME,click=lambda *a:True,
                                resolve=resolve,read_stp=lambda:stop,native_only=True)
        assert result.status == status
    assert len(seen)==1 and seen[0]['native_only'] is True


def test_inventory_water_source_still_requires_empty_bottles(monkeypatch):
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    item=PlanItem('p1','gather','裝水',recipe='裝水的瓶子',gather_mode='process_mat')
    assert execute.try_execute(item,items={'裝水的瓶子':2}).status=='no_empty_bottle'


def test_native_insect_recipe_material_has_no_icon_fallback(monkeypatch):
    from mm_assist.perception import insect_obtain_sense as sense
    native={'profile':'craft_recipe','texts':[sense.POTIONS['滴答螢火蟲']],
            'screen_size':[1920,1440],'buttons':{'材料:滴答螢火蟲':button()}}
    monkeypatch.setattr(sense,'locate',lambda *a,**k:pytest.fail('native insect material used pixels'))
    assert sense.material_xy(FRAME,'滴答螢火蟲',inventory=False,memory_view=native)==(140,220)
    native['buttons'].clear()
    assert sense.material_xy(FRAME,'滴答螢火蟲',inventory=False,memory_view=native) is None


def test_native_inventory_resolution_pairs_identity_without_images(monkeypatch):
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    identity={'pid':77,'birth':'synthetic'}
    native={'profile':'inventory','screen_size':[1920,1440],'process_identity':identity}
    stack=UiStackSnap(names=['EquipmentInventoryUIInstance'],ready=True,sampled_ts=time.time(),process_identity=identity)
    reader=NS(_h=1,read=lambda **k:stack,read_inventory_ui=lambda *a:native)
    monkeypatch.setattr('mm_assist.life_plan.node_inspect.compute_inspect',lambda *a,**k:pytest.fail('inventory requested image recognition'))
    assert ui_logic.resolve_navigation(FRAME,reader=reader,native_only=True).node=='inventory'
    reader.read_inventory_ui=lambda *a:{**native,'process_identity':{'pid':88}}
    assert ui_logic.resolve_navigation(FRAME,reader=reader,native_only=True).node=='unknown'


def test_specific_item_preflight_uses_native_hud_without_image_probe(monkeypatch):
    from mm_assist.life_plan import bar_ui, controller
    item=PlanItem('p1','gather','煤炭',recipe='煤炭',gather_mode='process_mat')
    monkeypatch.setattr(controller,'get_controller',lambda:NS(current=item))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda win:FRAME)
    monkeypatch.setattr('mm_assist.life_plan.game_stop.sample_client',lambda win:ClientGeometry(FRAME.shape[:2]))
    def resolve(frame, **kwargs):
        assert kwargs=={'native_only':True}
        return ui_logic.UiWhere('main_hud',0,0,0,'direct+mem',stack_ready=True,
            stack_sampled_ts=time.time(),mmml_view={'profile':'hud'})
    monkeypatch.setattr(ui_logic,'resolve_navigation',resolve)
    monkeypatch.setattr(ui_nav,'_hud_xy',lambda *a,**k:pytest.fail('preflight used HUD pixels'))
    assert bar_ui._execution_page_ready(NS(hwnd=1))


def test_native_recovery_verifies_hud_without_pixel_probe(monkeypatch):
    from mm_assist.life_execute.ui_recover import recover_once
    monkeypatch.setattr('mm_assist.safety.input.check_abort',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    monkeypatch.setattr('mm_assist.tool_repair.op_cancelled',lambda:False)
    monkeypatch.setattr(ui_nav,'_hud_xy',lambda *a,**k:pytest.fail('recovery used HUD pixels'))
    def resolve(frame, **kwargs):
        assert kwargs=={'native_only':True}
        return ui_logic.UiWhere('main_hud',0,0,0,'direct+mem',stack_ready=True,
            stack_sampled_ts=time.time(),mmml_view={'profile':'hud'})
    monkeypatch.setattr(ui_logic,'resolve_navigation',resolve)
    result=recover_once('need_verify',grab=lambda:FRAME,native_only=True,
                        press_esc=lambda:pytest.fail('already HUD sent Esc'))
    assert result['ok'] and not result['esc_sent']
