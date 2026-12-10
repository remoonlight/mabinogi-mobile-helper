import copy
import dataclasses
import json
import time
from pathlib import Path

import numpy as np
import pytest

from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory.readers.ui_stack import UiStackSnap


SKILLS=('daily','woodcut','mine','herb','shear','harvest','hoe','insect')
POINTS=[(324,286),(530,286),(737,286),(943,286),(1150,286),(1356,286),(1562,286),(1769,286)]


@pytest.fixture
def grid(monkeypatch):
    native=json.loads((Path(__file__).parent/'fixtures/mmml_controls/profile_life.json').read_text('utf8'))['fact']
    class Reader:
        _h=1
        reads=0
        facts=0
        fault=''
        def read(self,**kw):
            self.reads+=1;identity=copy.deepcopy(native['process_identity'])
            if self.fault=='process' and self.reads%2==0:identity['birth']+=1
            names=['HudUIStepState','NewProfileUIState','NewProfileUIInstance']
            if self.fault=='covered':names.append('UnknownPopup')
            if self.fault=='transition' and self.reads%2==0:names=['HudUIStepState']
            return UiStackSnap(names=names,ready=self.fault!='unready',
                sampled_ts=time.time()-(10 if self.fault=='stale' else 0),
                profile_category=2,profile_identity=tuple(native['identity'][:2]),process_identity=identity)
        def read_mmml_ui(self,*a):
            self.facts+=1
            if self.fault=='missing':return None
            result=copy.deepcopy(native)
            if self.fault=='changed_fact' and self.facts%2==0:result['buttons']['採礦']['usable']=False
            return result
        def read_facility_ui(self):return None
    def forbidden(*a,**k):pytest.fail('frame-free navigation requested pixels')
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    return native,Reader()


@pytest.mark.parametrize('size',[(1920,1440),(1280,960),(960,720)])
def test_complete_eight_cell_chain_needs_no_frame_and_matches_frame_path(grid,size):
    native,reader=grid;width,height=size
    expected=ui_logic.resolve_navigation(np.zeros((height,width,3),np.uint8),reader=reader,native_only=True)
    reader.reads=reader.facts=0
    actual=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=size)
    assert actual.node==expected.node=='life_grid'
    left,right=dataclasses.asdict(actual),dataclasses.asdict(expected)
    for key in ('cost_ms','stack_sampled_ts'):left.pop(key);right.pop(key)
    assert left==right and reader.reads==reader.facts==2
    points=[ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},None,skill_id=skill,
        memory_view=actual.mmml_view,native_only=True,client_size=size) for skill in SKILLS]
    scaled=POINTS if size==(1920,1440) else (
        [(x,190) for x in (216,354,491,629,766,904,1042,1179)] if size==(1280,960)
        else [(x,143) for x in (162,265,368,472,575,678,781,884)])
    assert points==scaled


@pytest.mark.parametrize('fault',['unready','covered','transition','process','stale','missing','changed_fact'])
def test_frame_free_recognition_keeps_existing_freshness_and_transition_checks(grid,fault):
    native,reader=grid;reader.fault=fault
    where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
    assert where.node=='unknown'


@pytest.mark.parametrize('size',[None,1,(),(1920,),(1920,1440,1),(0,1440),(1920,True),
                                 (1920.,1440),(1920,20000),('1920',1440)])
def test_missing_or_invalid_client_size_never_reads_widgets(grid,size):
    native,reader=grid
    assert ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=size).node=='unknown'
    assert reader.facts==0


def test_client_size_cannot_replace_pixels_in_legacy_mode_or_override_real_dimensions(grid):
    native,reader=grid
    assert ui_logic.resolve_navigation(None,reader=reader,client_size=(1920,1440)).node=='unknown'
    assert ui_logic.resolve_navigation(np.zeros((720,960,3),np.uint8),reader=reader,
        native_only=True,client_size=(1920,1440)).node=='unknown'
    assert reader.facts==0
    assert ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},np.zeros((720,960,3),np.uint8),
        skill_id='mine',memory_view=native,native_only=True,client_size=(1920,1440)) is None


@pytest.mark.parametrize('pixels',[False,True])
@pytest.mark.parametrize('fault',['disabled','missing','wrong_aspect','error','diagnostic','bad_size'])
def test_frame_free_points_require_current_usable_native_data(grid,fault,pixels):
    native,_=grid;size=(1920,1440)
    if fault=='disabled':native['buttons']['採礦']['usable']=False
    elif fault=='missing':native['buttons'].pop('採礦')
    elif fault=='wrong_aspect':size=(1920,1080)
    elif fault=='error':native['error']='changed'
    elif fault=='diagnostic':native['diagnostic_only']=True
    elif fault=='bad_size':size=1
    image=np.zeros((1440,1920,3),np.uint8) if pixels else None
    assert ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},image,skill_id='mine',
        memory_view=native,native_only=True,client_size=size) is None
