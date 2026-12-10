import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog
from mm_assist.memory.readers import repair_ui,ui_stack
from test_memory_contracts import registered_client


def observation(registered_client,monkeypatch,profile,*,fault=''):
    build,process,files,config,registry,modules,lifetime=registered_client
    identity=build.verify_client(7,123);counts={'modules':0,'files':0,'stacks':0,'facts':0}
    read_modules,stamps=process.process_modules,build._file_stamps
    def module_list(pid):counts['modules']+=1;return read_modules(pid)
    def file_list(paths):counts['files']+=1;return stamps(paths)
    monkeypatch.setattr(process,'process_modules',module_list)
    monkeypatch.setattr(build,'_file_stamps',file_list)
    kind,label=repair_ui.PROFILES[profile]
    def stack(**kwargs):
        counts['stacks']+=1;current=build.bound_identity(7,123)
        snap=ui_stack.UiStackSnap(names=[kind]+(['SkipButtonUIState'] if profile=='repair_skip' else []),
            ready=True,sampled_ts=time.time(),process_identity=current)
        if counts['stacks']==2:
            if fault=='config':config.write_text('{"fixture":2}')
            elif fault=='birth':lifetime['birth']+=1
            elif fault=='binding':build._BINDINGS[7]['identity']['files']['GameAssembly.dll']='changed'
        return snap
    fact={'profile':profile,'src':'unity_prefab','present':True,'screen_size':[1920,1440],
        'identity':[0x10000+i*0x100 for i in range(7)],'game_pid':123,'process_identity':identity,
        'buttons':{label:{'present':True,'usable':True,'rect':[100,200,120,48]}}}
    def native(*args,**kwargs):
        counts['facts']+=1;assert build.bound_identity(7,123)==identity
        return copy.deepcopy(fact)
    reader=NS(read=stack,read_repair_all_ui=native,read_repair_ui=native)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda hwnd:123)
    return build,counts,NS(hwnd=99,width=1920,height=1440),fact


@pytest.mark.parametrize('profile',['repair_all','repair_skip'])
def test_complete_repair_observation_keeps_two_full_fences(registered_client,monkeypatch,profile):
    build,counts,win,fact=observation(registered_client,monkeypatch,profile)
    assert repair_dialog._repair_control_view(win,profile)==fact
    assert counts=={'modules':2,'files':2,'stacks':2,'facts':2}
    assert getattr(build._OBSERVATION,'bindings',None) is None


@pytest.mark.parametrize('fault',['config','birth','binding'])
def test_repair_view_waits_for_final_identity_fence(registered_client,monkeypatch,fault):
    build,counts,win,fact=observation(registered_client,monkeypatch,'repair_all',fault=fault)
    assert repair_dialog._repair_control_view(win) is None
    assert counts['stacks']==counts['facts']==2
    assert not build.build_diagnostic(123)['verified']
    assert getattr(build._OBSERVATION,'bindings',None) is None
