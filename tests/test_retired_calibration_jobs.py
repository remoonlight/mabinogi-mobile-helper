from mm_assist.jobs.bar import _action_readonly_ui_fine


def test_old_hud_calibration_job_rejected_before_sampler_or_capture():
    args={'entry_id':'menu','sense':'vision'}
    assert _action_readonly_ui_fine(None,args)=={'ok':False,'error':'hud_entry_calibration_retired'}
