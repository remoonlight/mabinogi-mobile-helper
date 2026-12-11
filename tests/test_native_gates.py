import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.ui_stack import native_sample_age_valid, sample_in_window, stack_pair_current
from test_frame_free_navigation import grid

pytestmark = pytest.mark.no_images


@pytest.mark.parametrize('fault', [
    '', 'dead', 'not_fresh', 'stale', 'bad_time', 'error',
    'unready', 'missing_identity', 'short_identity', 'small_pointer', 'boolean_pointer',
])
@pytest.mark.independent_dimensions('单一故障表覆盖共享 _active_stack 的独立拒绝条件，无正交乘积')
def test_active_stack_common_faults(fault):
    view = NS(ui_stack_names=['NewProfileUIInstance'], ui_stack_ready=True,
              ui_stack_ts=time.time(), ui_stack_error='')
    identity = [0x10000, 0x20000]
    if fault == 'dead':
        view.pid_alive = False
    elif fault == 'not_fresh':
        view.fresh = False
    elif fault in ('stale', 'bad_time'):
        view.ui_stack_ts = {'stale': time.time()-2, 'bad_time': 'invalid'}[fault]
    elif fault == 'error':
        view.ui_stack_error = 'reader_busy'
    elif fault == 'unready':
        view.ui_stack_ready = False
    elif fault == 'missing_identity':
        identity = None
    elif fault == 'short_identity':
        identity.pop()
    elif fault == 'small_pointer':
        identity[0] = 1
    elif fault == 'boolean_pointer':
        identity[0] = True
    assert node_inspect._active_stack(view, identity, 2) == (None if fault else view.ui_stack_names)


@pytest.mark.parametrize('fault,index', [
    (fault,index) for fault in ('', 'process_missing', 'process_changed', 'stale', 'future', 'nan',
        'error', 'unready', 'covered', 'changed', 'stack_changed', 'native_process_missing', 'native_process_changed') for index in (0,1)
    if index == 0 or fault in ('process_missing', 'process_changed', 'changed', 'stack_changed', 'stale', 'future', 'nan', 'error', 'unready')
])
@pytest.mark.independent_dimensions('共享成对门禁直接断言与导航接线；进程、事实、栈、时间、错误及就绪分别覆盖前后拍，另核原生事实的进程身份')
def test_navigation_common_faults(grid, fault, index):
    native, base = grid
    snaps = [base.read(), base.read()]
    snap = snaps[index]
    if fault == 'process_missing':
        snap.process_identity = {}
    elif fault == 'process_changed':
        snap.process_identity = {**snap.process_identity, 'birth': 'changed'}
    elif fault in ('stale', 'future', 'nan'):
        snap.sampled_ts = {'stale': time.time()-2, 'future': time.time()+2, 'nan': float('nan')}[fault]
    elif fault == 'error':
        snap.error = 'reader_busy'
    elif fault == 'unready':
        snap.ready = False
    elif fault == 'covered':
        snap.names.append('UnknownPopupUIState')
    elif fault == 'stack_changed':
        snap.names.append('SizeAdjustmentSender')
    facts = [copy.deepcopy(native), copy.deepcopy(native)]
    if fault == 'changed':
        facts[index]['buttons']['採礦']['usable'] = False
    if fault in ('native_process_missing', 'native_process_changed'):
        for fact in facts:
            fact['process_identity'] = None if fault == 'native_process_missing' else {'pid': -1}
    assert stack_pair_current(snaps[0], snaps[1], facts[0].get('process_identity')) is (fault not in {
        'process_missing', 'process_changed', 'error', 'unready', 'covered', 'stack_changed',
        'native_process_missing', 'native_process_changed'})
    reads, controls = iter(snaps), iter(facts)
    reader = NS(_h=1, read=lambda **kw: next(reads), read_mmml_ui=lambda *a: next(controls))
    actual = ui_logic.resolve_navigation(None, reader=reader, native_only=True, client_size=(1920,1440))
    assert actual.node == ('unknown' if fault else 'life_grid')
    assert (actual.mmml_view is None) is bool(fault)


def test_no_images_marker_blocks_the_retired_matcher():
    from mm_assist.platform.match import match_template

    with pytest.raises(pytest.fail.Exception, match='原生路径调用'):
        match_template(None)


@pytest.mark.parametrize('age,expected,options', [
    (-.050001, False, {}), (-.05, True, {}), (0., True, {}), (1.5, True, {}), (1.500001, False, {}),
    (float('nan'), False, {}), (float('inf'), False, {}), (-float('inf'), False, {}),
    (2., True, {'max_age_s':3, 'future_tolerance_s':0}),
    (-.01, False, {'max_age_s':3, 'future_tolerance_s':0}),
    (16., True, {'max_age_s':16, 'future_tolerance_s':0}),
    (-.5, True, {'max_age_s':3, 'future_tolerance_s':.5}),
])
@pytest.mark.independent_dimensions('默认窗口完整边界与非有限数；其它登记窗口只核覆盖默认值的参数转发，不重复展开通用故障')
def test_native_sample_age_boundaries(age, expected, options):
    assert native_sample_age_valid(age, **options) is expected


@pytest.mark.parametrize('sampled,after,times,options,expected,reads', [
    (100.,100.,(),{},False,0),
    (100.,100.,(100.,),{'inclusive_after':True},True,1),
    (101.,99.,(100.,),{},False,1),
    (100.05,99.,(100.,),{'future_tolerance_s':.05},True,1),
    (100.050001,99.,(100.,),{'future_tolerance_s':.05},False,1),
    (100.,99.,(100.,116.),{'max_age_s':16},True,2),
    (100.,99.,(100.,116.000001),{'max_age_s':16},False,2),
    (100.,99.,(100.,99.9),{'max_age_s':16},True,2),
    (float('nan'),99.,(),{},False,0),
    (98.,99.,(),{},False,0),
])
def test_sample_window_boundaries_and_clock_order(sampled, after, times, options, expected, reads):
    values=iter(times)
    calls=[]
    def clock():
        calls.append(True)
        return next(values)
    assert sample_in_window(sampled,after,clock=clock,**options) is expected
    assert len(calls)==reads
