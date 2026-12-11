import json

import pytest

from mm_assist.life_plan.cmd_file import consume_life_cmd, request_life_cmd
from mm_assist.life_plan.tasks import LifeTask


def test_fishing_file_start_uses_validated_task_through_original_start_callback(tmp_path):
    task=LifeTask('fishing',rounds=3,foreground=True)
    path=request_life_cmd('start',root=tmp_path,now=100,task=task,pause_on_failure=True)
    called=[]
    assert consume_life_cmd(root=tmp_path,now=101,start_fn=lambda **k:called.append(k))=='start'
    assert called==[{'task':task,'pause_on_failure':True}] and not path.exists()


def test_default_file_start_keeps_original_callback_signature(tmp_path):
    request_life_cmd('start',root=tmp_path,now=100)
    calls=[]
    assert consume_life_cmd(root=tmp_path,now=101,start_fn=lambda:calls.append(True))=='start'
    assert calls==[True]


@pytest.mark.parametrize('change',['mode','rounds','foreground','extra','missing','resume','stale'])
def test_invalid_or_stale_task_never_starts_game_input(tmp_path,change):
    path=request_life_cmd('start',root=tmp_path,now=100,task=LifeTask('fishing'))
    row=json.loads(path.read_text(encoding='utf8'))
    if change=='mode':row['task']['mode']='workbench'
    elif change=='rounds':row['task']['rounds']=True
    elif change=='foreground':row['task']['foreground']='yes'
    elif change=='extra':row['task']['script']='anything'
    elif change=='missing':del row['task']['foreground']
    elif change=='resume':row['cmd']='resume'
    else:row['ts']=1
    path.write_text(json.dumps(row),encoding='utf8')
    def forbidden(**k):pytest.fail('invalid command reached start')
    assert consume_life_cmd(root=tmp_path,now=101,start_fn=forbidden,resume_fn=forbidden)==''


def test_task_is_not_accepted_for_resume_or_as_a_new_file_pause(tmp_path):
    with pytest.raises(ValueError):request_life_cmd('resume',root=tmp_path,task=LifeTask('fishing'))
    with pytest.raises(ValueError):request_life_cmd('pause',root=tmp_path)
