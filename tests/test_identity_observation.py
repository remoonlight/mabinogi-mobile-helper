import threading

import pytest

from mm_assist.life_execute import ui_logic
from test_memory_contracts import registered_client
from test_frame_free_navigation import grid, SKILLS, POINTS


def counted_client(registered_client, monkeypatch):
    build, process, *rest = registered_client
    identity = build.verify_client(7, 123)
    calls = {'modules': 0, 'files': 0}
    modules, stamps = process.process_modules, build._file_stamps
    def read_modules(pid):
        calls['modules'] += 1
        return modules(pid)
    def read_stamps(paths):
        calls['files'] += 1
        return stamps(paths)
    monkeypatch.setattr(process, 'process_modules', read_modules)
    monkeypatch.setattr(build, '_file_stamps', read_stamps)
    return build, process, rest, identity, calls


def test_one_complete_observation_keeps_two_full_fences_and_live_process_checks(registered_client, monkeypatch):
    build, process, _, identity, calls = counted_client(registered_client, monkeypatch)
    births = []
    monkeypatch.setattr(process, 'process_birth', lambda handle: births.append(handle) or 10)
    with build.identity_observation():
        for index in range(8):
            assert build.bound_identity(7, 123) == identity
        assert calls == {'modules': 1, 'files': 1}
    assert calls == {'modules': 2, 'files': 2} and len(births) == 9
    build.bound_identity(7, 123)
    assert calls == {'modules': 3, 'files': 3}


def test_separate_observations_and_nested_calls_share_no_lifetime_cache(registered_client, monkeypatch):
    build, _, _, identity, calls = counted_client(registered_client, monkeypatch)
    for index in range(3):
        with build.identity_observation():
            assert build.bound_identity(7, 123) == identity
            with build.identity_observation():
                assert build.bound_identity(7, 123) == identity
    assert calls == {'modules': 6, 'files': 6}


@pytest.mark.parametrize('repeat_read,fault', [(repeat,fault) for repeat in (False,True) for fault in ('birth','exit','module','config','config_added','client_deleted','registry','binding_removed','binding_nested') if repeat or fault!='registry'])
def test_changed_process_modules_files_or_binding_never_publish_a_result(registered_client, fault, repeat_read):
    build, _, files, config, registry, modules, lifetime = registered_client
    build.verify_client(7, 123)
    with pytest.raises(build.BuildRejected):
        with build.identity_observation():
            build.bound_identity(7, 123)
            if fault == 'birth': lifetime['birth'] += 1
            elif fault == 'exit': lifetime['alive'] = False
            elif fault == 'module': modules['GameAssembly.dll'] = (0x90000, str(files['GameAssembly.dll']))
            elif fault == 'config': config.write_text('{"changed":true}')
            elif fault == 'config_added': (config.parent/'il2cpp_new.json').write_text('{}')
            elif fault == 'client_deleted': files['UnityPlayer.dll'].unlink()
            elif fault == 'registry': registry.write_text('{"builds":[]}')
            elif fault == 'binding_removed': build._BINDINGS.pop(7)
            else: build._BINDINGS[7]['identity']['files']['GameAssembly.dll'] = 'changed'
            if repeat_read:
                build.bound_identity(7, 123)
    assert not build.build_diagnostic(123)['verified']
    assert getattr(build._OBSERVATION, 'bindings', None) is None


def test_failed_body_keeps_its_exception_and_clears_the_observation(registered_client, monkeypatch):
    build, _, rest, _, calls = counted_client(registered_client, monkeypatch)
    lifetime = rest[-1]
    with pytest.raises(RuntimeError, match='cancelled caller'):
        with build.identity_observation():
            build.bound_identity(7, 123)
            lifetime['alive'] = False
            raise RuntimeError('cancelled caller')
    assert calls == {'modules': 1, 'files': 1}
    with pytest.raises(build.BuildRejected):
        build.bound_identity(7, 123)


def test_other_threads_keep_their_own_full_checks(registered_client, monkeypatch):
    build, _, _, identity, calls = counted_client(registered_client, monkeypatch)
    results = []
    with build.identity_observation():
        build.bound_identity(7, 123)
        thread = threading.Thread(target=lambda: results.extend([build.bound_identity(7, 123) for index in range(2)]))
        thread.start()
        thread.join(timeout=2)
        assert not thread.is_alive() and results == [identity, identity]
        build.bound_identity(7, 123)
    assert calls == {'modules': 4, 'files': 4}


def test_all_used_handles_are_checked_before_scope_exit(registered_client):
    build, _, _, _, _, _, _ = registered_client
    build.verify_client(7, 123)
    build.verify_client(8, 124)
    with pytest.raises(build.BuildRejected):
        with build.identity_observation():
            build.bound_identity(7, 123)
            build.bound_identity(8, 124)
            build._BINDINGS.pop(8)
    assert not build.build_diagnostic(124)['verified']


@pytest.mark.parametrize('changed', [False, True])
def test_navigation_publishes_only_after_the_final_identity_fence(registered_client, monkeypatch, changed):
    build, _, _, config, *_ = registered_client
    build.verify_client(7, 123)
    def recognize(*args, **kwargs):
        build.bound_identity(7, 123)
        if changed: config.write_text('{"changed":true}')
        return ui_logic.UiWhere('life_grid', 1, 0, 0, 'declared_test_result')
    monkeypatch.setattr(ui_logic, '_resolve_navigation', recognize)
    result = ui_logic.resolve_navigation(native_only=True, client_size=(1920, 1440))
    assert result.node == ('unknown' if changed else 'life_grid')
    assert result.mmml_view is None


@pytest.mark.parametrize('changed', [False, True])
def test_complete_eight_button_chain_waits_for_the_final_fence(registered_client, grid, monkeypatch, changed):
    from mm_assist.life_execute import ui_nav
    build, _, _, config, *_ = registered_client
    identity = build.verify_client(7, 123)
    native, reader = grid
    native['process_identity'] = identity
    native['game_pid'] = 123
    read, read_ui = reader.read, reader.read_mmml_ui
    def stack(**kwargs):
        build.bound_identity(7, 123)
        return read(**kwargs)
    def fact(*args):
        build.bound_identity(7, 123)
        value = read_ui(*args)
        if changed and reader.facts == 2:
            config.write_text('{"changed":true}')
        return value
    monkeypatch.setattr(reader, 'read', stack)
    monkeypatch.setattr(reader, 'read_mmml_ui', fact)
    result = ui_logic.resolve_navigation(reader=reader, native_only=True, client_size=(1920, 1440))
    if changed:
        assert result.node == 'unknown' and result.mmml_view is None
    else:
        assert result.node == 'life_grid' and reader.reads == reader.facts == 2
        assert [ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'}, None, skill_id=skill,
            memory_view=result.mmml_view, native_only=True, client_size=(1920,1440)) for skill in SKILLS] == POINTS
