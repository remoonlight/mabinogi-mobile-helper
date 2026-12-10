from mm_assist.life_execute.ui_logic import UiTarget
from native_geometry import synthetic_frame
import time
from types import SimpleNamespace as NS

from mm_assist.config import ROOT
from mm_assist.life_plan import node_inspect as ni
from mm_assist.life_execute import ui_nav
from mm_assist.life_execute.ui_logic import UiWhere
from mm_assist.perception import process_sense as ps
from mm_assist.memory.readers.facility_ui import select_facility_view


def _sample(facility):
    from test_facility_memory import sample
    row=sample(facility+'_away')
    native=select_facility_view(row['render'],row['facility_type'])
    native['identity']=[row['instance'],row['handle'],row['forest'],row['element_id'],native['window']]
    frame=synthetic_frame(ROOT/f'tests/fixtures/process_stance/{facility}_standalone.png')
    assert frame is not None
    return frame,native


def _view(native=None):
    return NS(ui_stack_names=['CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance'],
              ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='',mmml_view=native)


def test_standalone_wood_title_is_identified_without_ocr():
    frame,native=_sample('wood')
    assert ni.compute_inspect(frame,view=_view(native))['node']=='facility:wood'
    page=ps.detect_facility_page(frame,expected='wood',memory_view=native)
    assert page['ok'] and page['facility']=='wood' and page['src']=='memory'


def test_standalone_wood_is_rejected_for_metal_without_ocr():
    frame,native=_sample('wood')
    page=ps.detect_facility_page(frame,expected='metal',memory_view=native)
    assert not page['ok']
    assert page['error']=='wrong_facility' and page['facility']=='wood'


def test_standalone_wood_continues_without_back_navigation():
    frame,native=_sample('wood');clicks=[]
    def resolve(frame):
        node=ni.compute_inspect(frame,view=_view(native))['node']
        return UiWhere(node,1,0,0,'direct+mem',stack_ready=True,stack_sampled_ts=time.time())
    result=ui_nav.ensure_node(UiTarget('facility', facility='wood'),grab=lambda:frame,
        click=lambda x,y:clicks.append((x,y)) or True,sleep_fn=lambda _:None,resolve=resolve,
        already_ok=lambda img:ps.detect_facility_page(img,expected='wood',memory_view=native)['ok'])
    assert result.ok and result.status=='at_node'
    assert clicks==[]


def test_named_destination_does_not_make_unknown_facility_wrong(monkeypatch):
    monkeypatch.setattr(ui_nav,'locate_edge',lambda *a,**k:(7,8))
    clicks=[]
    result=ui_nav.ensure_node(UiTarget('facility', facility='wood'),grab=lambda:object(),
        click=lambda x,y:clicks.append((x,y)) or True,sleep_fn=lambda _:None,
        resolve=lambda _:UiWhere('facility',1,0,0,'mem'),already_ok=lambda _:False,
        leave_wrong_page=lambda _:False)
    assert result.status=='need_verify'
    assert clicks==[]



def test_facility_identity_changes_without_stack_change():
    wood,w=_sample('wood');metal,m=_sample('metal')
    assert ni.compute_inspect(wood,view=_view(w))['node']=='facility:wood'
    assert ni.compute_inspect(metal,view=_view(m))['node']=='facility:metal'
    assert ps.detect_facility_page(metal,expected='metal',memory_view=m)['ok']
    assert not ps.detect_facility_page(metal,expected='wood',memory_view=m)['ok']


def test_cached_identity_cannot_replace_fresh_facility_image():
    wood,native=_sample('wood')
    assert ni.compute_inspect(wood,view=_view(native))['node']=='facility:wood'
    view=_view()
    assert ni.inspect_needs_grab('fine:facility',view=view)
    assert ni.compute_inspect(wood,view=view)['node']==''
