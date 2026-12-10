from native_geometry import fixture_sha256
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.config import AppConfig
from mm_assist.life_execute import ui_logic
from mm_assist.memory.readers.ui_stack import UiStackSnap,selected_map_view
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine
from mm_assist.platform.window import WindowInfo


def current_map(label='cloud'):
    if label=='cloud':
        row=json.loads((Path(__file__).parent/'fixtures/map_memory/cloud_current_20261207.json').read_text('utf-8'))['before']
        data=row['map_view']
    else:
        row=json.loads((Path(__file__).parent/'fixtures/map_memory'/f'{label}_20261013.json').read_text('utf-8'))['before']
        data={**row['viewing'],'resource_name':row['resource_name'],'titles':{k:v['raw'] for k,v in row['titles'].items()}}
    data=selected_map_view(data)
    return NS(node=data['node'],source='direct+mem',stack_ready=True,stack_names=('MapUIInstance',),
        stack_sampled_ts=time.time(),map_resource=data['resource_name'],map_view=data),row['map_identity']


@pytest.fixture(autouse=True)
def forbid_pixels_and_live_reads(monkeypatch):
    def forbidden(*a,**k):pytest.fail('cloud caption requested pixels/OCR or implicit live read')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',forbidden)








@pytest.mark.parametrize('label',['cloud','current','continent','laert'])
def test_formal_navigation_publishes_paired_map_caption_for_consumer(label):
    expected,identity=current_map(label)
    snap=UiStackSnap(names=['MapUIInstance'],ready=True,sampled_ts=time.time(),map_identity=identity,map_view=expected.map_view)
    reader=NS(read=lambda *a, **k:snap)
    where=ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=reader)
    assert where.map_view==selected_map_view(expected.map_view)
    assert where.node==expected.node and where.map_resource==expected.map_resource
    assert where.source=='direct+mem' and where.stack_ready is True
    assert tuple(where.stack_names)==('MapUIInstance',)
    assert -.05<=time.time()-where.stack_sampled_ts<=1.5


def test_changed_map_pair_publishes_no_caption():
    expected,identity=current_map();reads=[]
    def read(**k):
        data=copy.deepcopy(expected.map_view);reads.append(True)
        if len(reads)>1:data['resource_name']='other'
        return UiStackSnap(names=['MapUIInstance'],ready=True,sampled_ts=time.time(),map_identity=identity,map_view=data)
    where=ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=NS(read=read))
    assert where.node=='unknown' and where.map_view is None


@pytest.mark.parametrize('known_caption',[True,False])
def test_current_cloud_caption_overrules_legacy_text_and_never_authorizes_atlas(monkeypatch,known_caption):
    where,_=current_map();image=ClientGeometry((1440,1920))
    if not known_caption:where.map_view=None
    win=WindowInfo(0,'offline',0,0,1920,1440)
    lines=[OcrLine('歐拉大陸',1.,[[80,35],[220,35],[220,65],[80,65]])]
    actions=[]
    monkeypatch.setattr(maps,'_current_map_observation',lambda *a,**k:where)
    monkeypatch.setattr(maps,'_grab_map_frame',lambda *a,**k:(win,image))
    def ascend(*a,**k):actions.append('ascend');return win,lines,'continent'
    monkeypatch.setattr(maps,'click_ulara_and_read_map',ascend)
    monkeypatch.setattr('mm_assist.nav.map_atlas._map_target_view',lambda *a,**k:pytest.fail('cloud detail reached atlas'))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    result=maps.continent_pixel_enter_dubarton(AppConfig(),win,lines=lines,img=image)
    assert actions==(['ascend'] if known_caption else [])
    assert not result['ok'] and result['stage']==('continent_region_stuck' if known_caption else 'continent_open')


def test_current_cloud_capture_preserves_original_and_independent_binding():
    from mm_assist.config import ROOT
    row=json.loads((Path(__file__).parent/'fixtures/map_memory/cloud_current_20261207.json').read_text('utf-8'))
    assert fixture_sha256(ROOT/row['original_frame'])==row['original_sha256']
    assert row['before']['process_identity']==row['after']['process_identity']
    assert row['game_pid']==row['before']['process_identity']['pid']
    assert row['before']['map_identity']==row['after']['map_identity']
    assert row['before']['map_view']==row['after']['map_view']==row['active_map_view']
    assert row['active_map_view']['map_type']==2 and row['active_map_view']['resource_name']=='CloudWilderness'
    assert row['active_map_view']['titles']['town']=='雲海曠野'
    assert row['caption_confirmed'] and row['memory_fields'] and row['game_input_sent']==0
