"""原生采证配对校验。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mm_assist.jobs.pairs import (
    format_validate_pair_report,
    load_craft_pair_jobs,
    validate_craft_pair_jobs,
    validate_sample_pair,
)


def test_validate_craft_pair_r33_fixture_paths():
    root = Path(__file__).resolve().parent / "fixtures" / "craft_pair_r33"
    closed = root / "craft_closed.json"
    open_ = root / "craft_open.json"
    out = validate_sample_pair(
        "craft",
        closed_path=closed,
        open_path=open_,
    )
    assert out["ok"] is True
    assert out["pair_ok"] is False
    assert out["enough"] is False
    assert "pair:native_craft_unavailable" in out["fail_tags"]
    assert out['assess']['open_signal']['trusted'] is False
    report = format_validate_pair_report(out)
    assert "pair_ok=False" in report
    assert "enough=False" in report


def test_validate_sample_pair_missing_dir():
    out = validate_sample_pair("craft", pair_id="craft_nonexistent_unit_xyz")
    assert out["ok"] is False
    assert out["error"]
    assert "FileNotFoundError" in out["error"]


def test_load_craft_pair_jobs_and_assess():
    root = Path(__file__).resolve().parent / "fixtures" / "craft_pair_r33"
    closed_job, open_job = load_craft_pair_jobs(
        "",
        closed_path=root / "craft_closed.json",
        open_path=root / "craft_open.json",
    )
    assess = validate_craft_pair_jobs(closed_job, open_job)
    assert assess["menu_flip"] is True
    assert assess['open_signal']['open'] is None
    assert assess["enough"] is False


def test_validate_sample_pair_unknown_kind():
    with pytest.raises(ValueError, match="未知 pair_kind"):
        validate_sample_pair("stop")


def native_jobs(closed=False,opened=True):
    return tuple({'id':role,'args':{'pair_id':'native_craft_unit'},'result':{'panel_probe':{
        'menu_open':menu,'craft_open':state,'craft_hub_category':None},
        'icon_errors':['wall_timeout'],'icons':[]}}
        for role,menu,state in [('closed',False,closed),('open',True,opened)])


def test_native_craft_pair_validates_saved_states_without_legacy_image_signals(tmp_path):
    jobs=native_jobs();paths=[tmp_path/'closed.json',tmp_path/'open.json']
    for path,job in zip(paths,jobs):path.write_text(json.dumps(job),'utf8')
    out=validate_sample_pair('craft',closed_path=paths[0],open_path=paths[1])
    assert out['ok'] and out['pair_ok'] and out['enough'] is False
    assert out['pair_id']=='native_craft_unit' and out['fail_tags']==[]
    assert out['assess']['closed_signal']=={'open':False,'trusted':True,'source':'ui_stack'}
    assert out['assess']['open_signal']=={'open':True,'trusted':True,'source':'ui_stack'}
    assert 'source=ui_stack' in format_validate_pair_report(out)


@pytest.mark.parametrize('closed,opened',[(False,None),(None,True),(0,1),(False,'true'),(True,True),(False,False)])
def test_legacy_visual_flags_cannot_replace_missing_or_invalid_native_pair(closed,opened):
    jobs=native_jobs(closed,opened)
    jobs[1]['result']['panel_probe']['craft_open_signal']={'open':True,'trusted':True,'source':'legacy_pixels'}
    jobs[1]['result']['panel_probe']['obj_n']={'CraftingHubUIState':100}
    out=validate_craft_pair_jobs(*jobs)
    assert out['pair_ok'] is False and out['enough'] is False
    assert out['fail_tags'] and out['open_signal']['source']=='ui_stack'


@pytest.mark.parametrize('role,state,old_hub',[('craft_open',True,None),('craft_closed',False,1)])
def test_craft_sample_confidence_uses_current_native_state_over_old_category(role,state,old_hub):
    from mm_assist.jobs.bar import ui_fine_sample_confidence
    out=ui_fine_sample_confidence(ui_params='menu=1' if state else 'menu=0',pair_role=role,
        panel_probe={'craft_open':state,'craft_hub_category':old_hub})
    assert out=='high'


@pytest.mark.parametrize('role',['craft_open','craft_closed'])
def test_legacy_visual_signal_alone_cannot_raise_craft_sample_confidence(role):
    from mm_assist.jobs.bar import ui_fine_sample_confidence
    out=ui_fine_sample_confidence(ui_params='menu=1',pair_role=role,panel_probe={
        'craft_open_signal':{'open':role=='craft_open','trusted':True,'source':'legacy_pixels'}})
    assert out=='low'
