from types import SimpleNamespace
import argparse
import json

import pytest

from mm_assist import cli


def test_parser_is_available_without_config_logs_window_or_dispatch(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('constructing a parser must not execute the application')
    for name in ('load_config', '_setup_log', '_require_window', 'cmd_watch', 'cmd_mouse_unlock'):
        monkeypatch.setattr(cli, name, forbidden)
    parser = cli.build_parser()
    args = parser.parse_args(['transition-accept', 'run', '--dry-run'])
    assert args.dry_run and not args.live
    sub = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    assert set(sub.choices) == set(cli.ALLOWED_CMDS)


def test_retired_commands_and_options_are_rejected():
    parser = cli.build_parser()
    for argv in (['gather'], ['transition-accept', 'ui'], ['capture', 'ui-button', '--unknown']):
        with pytest.raises(SystemExit):
            parser.parse_args(argv)


def test_doctor_reports_code_contract_without_removed_markdown_rule(monkeypatch, capsys):
    monkeypatch.setattr('mm_assist.platform.window.find_window', lambda *a: None)
    cli.cmd_doctor(SimpleNamespace(window=SimpleNamespace(title_substr='offline')), as_json=True)
    result = json.loads(capsys.readouterr().out)
    assert result['protocol_ok'] is True
    assert result['protocol_source'] == 'code_contract'
    assert 'rule' not in result


def test_programmatic_error_uses_same_typed_actions_as_parser(capsys):
    assert cli.cmd_transition_accept(SimpleNamespace(action='invalid')) == 2
    assert capsys.readouterr().err.strip() == 'transition-accept 须 run|report|promote'


def test_cli_has_benchmark():
    from mm_assist.cli import ALLOWED_CMDS

    assert "benchmark" in ALLOWED_CMDS
    assert "watch" in ALLOWED_CMDS


@pytest.mark.parametrize('argv',[
    ['benchmark','perception'],
    ['benchmark','memory','--mode','items'],
])
def test_retired_image_benchmark_cannot_fall_through_to_memory_or_touch_game(monkeypatch,argv):
    def forbidden(*a,**kw):pytest.fail('retired benchmark loaded config or touched game')
    for name in ('load_config','_setup_log','_require_window','cmd_benchmark_memory'):
        monkeypatch.setattr(cli,name,forbidden)
    with pytest.raises(SystemExit) as error:cli.main(argv)
    assert error.value.code==2


def test_memory_benchmark_dispatch_and_options_remain_available(monkeypatch):
    cfg=SimpleNamespace(paths=SimpleNamespace(logs='unused'),resolve=lambda value:value);calls=[]
    monkeypatch.setattr(cli,'load_config',lambda:cfg)
    monkeypatch.setattr(cli,'_setup_log',lambda *a:None)
    def memory(config,args):calls.append((config,args));return 17
    monkeypatch.setattr(cli,'cmd_benchmark_memory',memory)
    assert cli.main(['benchmark','memory','--warmup','2','--repeats','5','--json'])==17
    assert calls[0][0] is cfg
    assert (calls[0][1].warmup,calls[0][1].repeats,calls[0][1].json)==(2,5,True)


@pytest.mark.parametrize('argv',[
    ['capture','menu-button'],
    ['capture','ui-button'],
    ['capture','hud-entry'],
    ['validate','hud-entry'],
    ['capture','transition','--queue','process'],
    ['validate','transition','--entry','menu'],
])
def test_retired_calibration_commands_and_options_exit_before_config(monkeypatch,argv):
    def forbidden(*a,**kw):pytest.fail('retired calibration touched application state')
    for name in ('load_config','_setup_log','_require_window','cmd_capture_transition','cmd_validate_transition'):
        monkeypatch.setattr(cli,name,forbidden)
    with pytest.raises(SystemExit) as error:cli.main(argv)
    assert error.value.code==2
