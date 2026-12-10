import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception.scene import SceneMonitor, apply_stack_bits
from mm_assist.perception.state_ui import build_state_ui_payload, read_state_ui


def fact():
    return json.loads((Path(__file__).parent/'fixtures/living_skill/mine.json').read_text(encoding='utf8'))['fact']


def monitor(change=''):
    native=fact()
    identity={'pid':123, 'build_id':'test'}
    before=UiStackSnap(names=['NewProfileUIInstance','LivingSkillUIInstance'], ready=True,
                       sampled_ts=time.time(), process_identity=identity)
    after=copy.deepcopy(before)
    if change=='stack':after.names.append('UnknownPopupUIState')
    if change=='process':after.process_identity={'pid':456}
    if change=='stale':before.sampled_ts=after.sampled_ts=time.time()-5
    if change=='error':after.error='stack_read_reused'
    native['process_identity']=identity
    calls=[]
    def read_native(width,height):
        calls.append((width,height))
        if change=='exception':raise OSError('native read failed')
        result=copy.deepcopy(native)
        if change=='controls' and len(calls)==2:result['buttons'].clear()
        if change=='window':mon._last_win.width+=1
        return result
    mon=object.__new__(SceneMonitor)
    mon._last_win=NS(width=1920,height=1440)
    mon._stack_reader=NS(read=lambda **k:after if k.get('force') else before,
                         read_skill_ui=read_native)
    mon._stack_reuse_started=None
    mon._stack_reuse_n=0
    mon.last_ms=None
    mon.last=None
    return mon,calls


def test_current_native_list_survives_memory_state_worker_roundtrip(tmp_path,monkeypatch):
    mon,calls=monitor()
    ms=MemSceneInfo()
    mon._bind_stack(ms)
    payload=build_state_ui_payload(NS(),ms,pid=123)
    (tmp_path/'logs').mkdir()
    (tmp_path/'logs/state_watch_ui.json').write_text(json.dumps(payload),encoding='utf8')
    monkeypatch.setattr('mm_assist.perception.state_ui._pid_alive',lambda pid:True)
    view=read_state_ui(root=tmp_path)
    assert calls==[(1920,1440)]*2
    assert node_inspect._stack_sn_from_mem(ms)=='gather_skill:mine'
    assert not node_inspect.inspect_needs_grab('fine:gather_skill',view)
    result=node_inspect.compute_inspect(None,view=view)
    assert result['node']=='gather_skill:mine' and result['skill_mem']
    assert result['cost']['ocr_n']==result['cost']['tpl_n']==0


@pytest.mark.parametrize('change',['stack','process','stale','error','controls','exception','window'])
def test_changed_native_snapshot_is_not_published(change):
    mon,_=monitor(change)
    ms=MemSceneInfo()
    ms.mmml_view=fact()
    mon._bind_stack(ms)
    assert ms.mmml_view is None
    assert node_inspect._skill_node_from_view(ms)==''


def test_reused_or_not_ready_stack_drops_previous_native_controls():
    ms=MemSceneInfo()
    ms.mmml_view=fact()
    apply_stack_bits(ms,UiStackSnap(ready=True,error='stack_read_reused',sampled_ts=time.time()))
    assert ms.mmml_view is None
    ms.mmml_view=fact()
    apply_stack_bits(ms,UiStackSnap(ready=False))
    assert ms.mmml_view is None


def test_other_pages_do_not_start_native_skill_reads():
    mon,calls=monitor()
    mon._stack_reader.read=lambda **k:UiStackSnap(names=['HudUIStepState'],ready=True,sampled_ts=time.time())
    assert getattr(mon._stack_snap(),'mmml_view',None) is None
    assert not calls


@pytest.mark.parametrize('finish',['newer_skill','same_skill_controls','pending_profile','pending_skill','closed'])
def test_queued_old_inspection_cannot_replace_native_memory_publication(monkeypatch,finish):
    import threading

    callbacks,queued,written=[],[],[]
    stop=threading.Event()
    class Worker:
        def __init__(self,*,target,args,**k):self.run=lambda:target(*args)
        def start(self):self.run()
    mon,_=monitor()
    old=MemSceneInfo()
    mon._bind_stack(old)
    monkeypatch.setattr(node_inspect,'_view_or_state',lambda *a:old)
    monkeypatch.setattr(node_inspect.threading,'Thread',Worker)
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.write_inspect_page',lambda node,**k:written.append(node))
    apply=node_inspect.attach_node_inspect(NS(after=lambda ms,fn:callbacks.append((ms,fn))),
        get_win=lambda:None,
        grab=lambda:pytest.fail('native list unexpectedly captured'),stop=stop,
        post_ui=lambda key,fn,*args:queued.append((fn,args)))
    apply(old,NS(ui_params=''))
    written.clear()
    next(fn for ms,fn in callbacks if ms==200)()
    assert len(queued)==1
    if finish!='closed':
        new=copy.deepcopy(old)
        if finish in {'pending_profile','pending_skill'}:
            new.mmml_view=None
            if finish=='pending_profile':new.ui_stack_names=['NewProfileUIInstance']
        elif finish=='newer_skill':new.mmml_view['skill_id']='woodcut'
        else:next(iter(new.mmml_view['buttons'].values()))['rect'][1]+=40
        new.ui_stack_ts=time.time()
        apply(new,NS(ui_params=''))
    else:stop.set()
    for fn,args in queued:fn(*args)
    expected=[] if finish=='closed' else [''] if finish.startswith('pending_') else ['gather_skill:'+('woodcut' if finish=='newer_skill' else 'mine')]
    assert written==expected
