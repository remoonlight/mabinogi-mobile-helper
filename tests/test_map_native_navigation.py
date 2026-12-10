import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute.ui_logic import resolve_navigation
from mm_assist.memory.readers.ui_stack import UiStackSnap,selected_map_view
from test_cloud_header_native import current_map


@pytest.fixture(autouse=True)
def no_visual_or_implicit_reader(monkeypatch):
    def forbidden(*a,**k):pytest.fail('native navigation used visual recognition or an implicit reader')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',forbidden)


def observe(label='cloud',fault='',index=0):
    fact,identity=current_map(label)
    snaps=[UiStackSnap(names=['MapUIInstance'],ready=True,sampled_ts=time.time(),map_identity=tuple(identity),
        map_view=copy.deepcopy(fact.map_view),process_identity={'pid':123,'generation':'declared'}) for _ in range(2)]
    snap=snaps[index]
    if fault=='process_missing':snap.process_identity={}
    elif fault=='process_changed':snap.process_identity={'pid':456,'generation':'declared'}
    elif fault=='stale':snap.sampled_ts-=2
    elif fault=='future':snap.sampled_ts+=2
    elif fault=='nan':snap.sampled_ts=float('nan')
    elif fault=='error':snap.error='reader_busy'
    elif fault=='missing_view':snap.map_view=None
    elif fault=='resource':snap.map_view['resource_name']='other'
    elif fault=='identity':snap.map_identity=(7,8,9)
    elif fault=='missing_identity':snap.map_identity=None
    elif fault=='unready':snap.ready=False
    elif fault=='covered':snap.names+=['UnknownPopupUIState']
    reads=[]
    def read(**k):
        reads.append(True)
        return snaps[min(len(reads)-1,1)]
    result=resolve_navigation(NS(shape=(1440,1920,3)),reader=NS(read=read),native_only=True)
    return result,reads,fact


@pytest.mark.parametrize('label',['cloud','current','continent','laert'])
def test_native_only_navigation_accepts_paired_map_without_mmml_or_pixels(label):
    result,reads,fact=observe(label)
    assert result.node==fact.node and result.source=='direct+mem'
    assert result.map_view==selected_map_view(fact.map_view) and result.map_resource==fact.map_resource
    assert result.mmml_view is None and len(reads)==2


@pytest.mark.parametrize('index',[0,1])
@pytest.mark.parametrize('fault',['process_missing','process_changed','stale','future','nan','error','missing_view',
    'resource','identity','missing_identity','unready','covered'])
def test_native_only_navigation_rejects_incomplete_or_changing_map(fault,index):
    result,_,_=observe(fault=fault,index=index)
    assert result.node=='unknown' and result.map_view is None and not result.map_resource
