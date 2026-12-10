from contextlib import contextmanager
from types import SimpleNamespace as NS

import pytest

from mm_assist.benchmarks import live_click


def capture_action(monkeypatch, module, kind, *, outcome=True, release_error=False,
                   ready_error=False, method='sendinput', need_ui='fixture_page',
                   fail_count=0, lease_s=180, auto_arm=False):
    events = []
    win = NS(hwnd=123)
    def ready(**kwargs):
        events.append(('ready', kwargs))
        if ready_error:
            raise module.LiveBenchmarkError('fixture readiness refused')
    monkeypatch.setattr(module, 'assert_live_benchmark_ready', ready)
    monkeypatch.setattr(module, 'prepare_live_view', lambda w:events.append(('prepare',w.hwnd)))
    monkeypatch.setattr(module.uuid, 'uuid4', lambda:NS(hex='1234567890abcdef'))
    monkeypatch.setattr(module, 'enter_test_mode', lambda:events.append(('enter',)))
    monkeypatch.setattr(module, 'begin_authorization', lambda **kwargs:events.append(('authorize',kwargs)))
    monkeypatch.setattr(module, 'wait_for_user_start', lambda **kwargs:events.append(('arm',kwargs)))
    monkeypatch.setattr(module, 'revoke', lambda reason:events.append(('revoke',reason)))
    monkeypatch.setattr(module, 'reset_guard_state', lambda:events.append(('reset',)))
    @contextmanager
    def scope():
        events.append(('scope_enter',))
        try:
            yield
        finally:
            events.append(('scope_exit',))
    monkeypatch.setattr(module, 'live_benchmark_input_scope', scope)
    from mm_assist.safety import input as inputs
    def act(window, *points, **kwargs):
        events.append((kind, window.hwnd, points, kwargs))
        if outcome == 'raise':
            raise RuntimeError('fixture input refused')
        return outcome
    def release():
        events.append(('release',))
        if release_error:
            raise RuntimeError('fixture release failed')
    monkeypatch.setattr(inputs, kind+'_client', act)
    monkeypatch.setattr(inputs, 'release_mouse_buttons', release)
    arguments = ('1','2','3','4') if kind=='drag' else ('1','2')
    options = {'delta':'-240','notches':'2'} if kind=='wheel' else {}
    try:
        value = getattr(module,'run_one_'+kind)(win, *arguments, method=method,
            need_ui=need_ui, stage='fixture', fail_count=fail_count, lease_s=lease_s,
            auto_arm=auto_arm, **options)
    except Exception as exc:
        return {'events':events,'error':(type(exc).__name__,str(exc))}
    elapsed = value.pop('elapsed_ms')
    assert elapsed >= 0
    return {'events':events,'result':value}


@pytest.mark.parametrize('kind',['click','drag','wheel'])
@pytest.mark.parametrize('outcome',[True,False,'raise'])
def test_each_action_owns_one_lease_and_releases_it_on_every_result(monkeypatch,kind,outcome):
    observed = capture_action(monkeypatch,live_click,kind,outcome=outcome)
    events = observed['events']
    assert [item[0] for item in events] == ['ready','prepare','enter','authorize','arm',
        'scope_enter',kind,'scope_exit','release','revoke','reset']
    assert events[3][1] == {'hwnd':123,'intent':'live_benchmark:fixture:fixture_page',
        'actions':[live_click.ACTION_CLICK if kind=='click' else live_click.ACTION_DRAG],'lease_s':60.}
    assert events[4][1] == {'timeout_s':None,'auto_start_on_timeout':False}
    tid = f'benchmark_{kind}:fixture:1234567890ab'
    expected = {'path':'item_list_scroll','delta':-240,'notches':2} if kind=='wheel' else {'transition_id':tid}
    assert events[6] == (kind,123,(1,2,3,4) if kind=='drag' else (1,2),{'method':'sendinput',**expected})
    if outcome=='raise':
        assert observed['error'] == ('RuntimeError','fixture input refused')
    else:
        assert observed['result'] == {'ok':outcome,{'click':'clicked','drag':'dragged','wheel':'wheeled'}[kind]:outcome,
            'method':'sendinput','transition_id':tid,'need_ui':'fixture_page','stage':'fixture','error':None}


@pytest.mark.parametrize('kind',['click','drag','wheel'])
def test_failed_mouse_release_still_revokes_and_resets(monkeypatch,kind):
    observed = capture_action(monkeypatch,live_click,kind,release_error=True)
    assert observed['result']['ok']
    assert observed['events'][-3:] == [('release',),('revoke','live_benchmark_done'),('reset',)]


@pytest.mark.parametrize('kind',['click','drag','wheel'])
@pytest.mark.parametrize('failure',[{'need_ui':''},{'fail_count':2},{'method':'unregistered'}])
def test_invalid_stage_page_or_method_never_arms_or_issues_input(monkeypatch,kind,failure):
    observed = capture_action(monkeypatch,live_click,kind,**failure)
    assert 'error' in observed and observed['events']==[]


@pytest.mark.parametrize('kind',['click','drag','wheel'])
@pytest.mark.parametrize('method',['postmessage','post','background'])
def test_background_aliases_keep_their_action_permissions(monkeypatch,kind,method):
    observed = capture_action(monkeypatch,live_click,kind,method=method)
    if kind=='click':
        assert observed['events']==[] and observed['error'][0]=='GuardError'
    else:
        assert observed['result']['method']==method and observed['events'][6][3]['method']==method


@pytest.mark.parametrize('kind',['click','drag','wheel'])
def test_short_lease_and_automatic_arm_are_forwarded_without_extension(monkeypatch,kind):
    observed = capture_action(monkeypatch,live_click,kind,lease_s=4,auto_arm=True)
    assert observed['events'][3][1]['lease_s']==4
    assert observed['events'][4][1]=={'timeout_s':0.,'auto_start_on_timeout':True}
