from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers.facility_ui import select_facility_view
from mm_assist.perception.process_sense import detect_facility_page, locate_claim_all
from test_facility_memory import sample


def test_current_facility_geometry_locates_native_widgets_without_pixels():
    raw=sample();fact=select_facility_view(raw['render'],raw['facility_type'])
    fact['identity']=[raw['instance'],raw['handle'],raw['forest'],raw['element_id'],raw['render']['window']]
    area=ClientGeometry((1440,1920))
    assert area.size==1440*1920
    assert detect_facility_page(area,expected='metal',memory_view=fact)['ok']
    hit=locate_claim_all(area,memory_view=fact,facility='metal')
    assert hit['ok'] and hit['src']=='memory' and hit['click_client']==[187,1087]
