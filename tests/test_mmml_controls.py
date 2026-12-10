import copy
import json
from pathlib import Path

from types import SimpleNamespace
import pytest

from mm_assist.memory.readers.mmml_ui import select_buttons
from mm_assist.perception import process_sense as sense

FRAME = SimpleNamespace(shape=(1440,1920,3),size=1920*1440*3)


@pytest.fixture(autouse=True)
def no_image_recognition(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail("MMML controls used image recognition")
    monkeypatch.setattr("mm_assist.life_execute.ui_nav._match",forbidden)
    monkeypatch.setattr("mm_assist.platform.match.match_template",forbidden)


def sample(name):
    return json.loads((Path(__file__).parent/'fixtures/mmml_controls'/f'{name}.json').read_text(encoding='utf-8'))['fact']


def test_current_hub_cards_and_tabs_are_native_buttons():
    view=select_buttons(sample('hub')['render'])
    assert all(view['buttons'][name]['usable'] for name in
               ('金屬加工','木材加工','布料加工','藥品加工','快速製作','加工','製作','鍊金術'))


def test_obtain_sheet_has_registered_fullscreen_roots_and_clipped_source_buttons():
    render=sample('obtain')['render']
    assert select_buttons(render) is None
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    view=select_buttons(render)
    assert view['buttons']['伐木']['usable']
    assert view['buttons']['伐木']['rect']==pytest.approx([887.999,244,640,86],abs=.01)
    assert '關閉' not in view['buttons']
    assert '雲海曠野任務戰利品' not in view['buttons']
    assert '女神庭園任務戰利品' not in view['buttons']
    scroll=next(e for e in render['elements'] if e['class']=='MMMLScrollElement')
    scroll['virtual']=True
    assert select_buttons(render) is None


@pytest.mark.parametrize('change',['root_type','root_size','window','cycle','dirty'])
def test_obtain_sheet_rejects_unregistered_or_changing_geometry(change):
    render=sample('obtain')['render']
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    root=next(e for e in render['elements'] if not e['parent'])
    if change=='root_type':root['class']='MMMLFlowElement'
    elif change=='root_size':root['layout'][1]-=100
    elif change=='window':root['window']+=1
    elif change=='cycle':root['parent']=root['ptr']
    else:root['layout_dirty']=1
    assert select_buttons(render) is None


def test_sap_source_uses_current_native_button_and_does_not_fall_back_when_disabled(monkeypatch):
    from mm_assist.perception import sap_sense
    render=sample('obtain')['render']
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    view=select_buttons(render);view['profile']='obtain';view['item_name']='樹液'
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('source image ran'))
    frame=FRAME
    assert sap_sense.locate(frame,'woodcut',memory_view=view)==(1450,344)
    view['buttons']['伐木']['usable']=False
    assert sap_sense.locate(frame,'woodcut',memory_view=view) is None


def test_sap_executor_dispatches_the_verified_native_source(monkeypatch):
    import time
    from mm_assist.life_execute import ui_act,ui_logic
    from mm_assist.life_execute.obtain_gather import execute_obtain_gather
    from mm_assist.life_plan.types import ExecuteResult
    from mm_assist.perception import sap_sense
    render=sample('obtain')['render']
    render['fullscreen_roots']=['MMMLTemplateElement','MMMLNonDrawingGraphicElement']
    view=select_buttons(render);view['profile']='obtain';view['item_name']='樹液';clicks=[]
    monkeypatch.setattr(ui_act,'prepare_to',lambda *a,**k:ExecuteResult(True,'at_node'))
    monkeypatch.setattr(ui_logic,'resolve_navigation',lambda frame:
        ui_logic.UiWhere(sap_sense.OBTAIN_PAGE,1,0,0,'fixture',stack_ready=True,
                        stack_sampled_ts=time.time(),mmml_view=view))
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('source image ran'))
    result=execute_obtain_gather(mat='樹液',grab=lambda:FRAME,
        do_click=lambda x,y:clicks.append((x,y)) or True,defer_completion=True)
    assert result.status=='action_pending' and result.action_issued
    assert clicks==[(1450,344)]


def test_menu_forest_matches_native_events_and_client_positions(monkeypatch):
    from mm_assist.life_execute import ui_nav
    render=sample('menu')['render'];render['multiple_roots']=True
    view=select_buttons(render)
    assert view is not None
    view['profile']='menu'
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('menu image ran'))
    frame=FRAME
    for edge,point in [('role_profile',(1333,266)),('bag_inventory',(1453,266)),
                       ('craft_craft_hub',(1573,266)),('x_main_hud',(1862,89))]:
        xy=ui_nav.locate_edge({'id':'system_menu_'+edge},frame,memory_view=view)
        assert xy==pytest.approx(point,abs=1)
    craft=next(e for e in render['elements'] if e.get('click_event')==[19,141971])
    craft['click_event'][1]=141972
    view=select_buttons(render)
    assert not view['buttons']['製作']['usable']
    craft['layout_dirty']=1
    assert '製作' not in select_buttons(render)['buttons']


def test_menu_forest_does_not_relax_other_pages_or_broken_tree():
    render=sample('menu')['render']
    assert select_buttons(render) is None
    render['multiple_roots']=True
    button=next(e for e in render['elements'] if e.get('click_event')==[19,141971])
    button['parent']=button['ptr']
    assert select_buttons(render) is None


def test_menu_navigation_keeps_native_source_during_stability_recheck(monkeypatch):
    import time
    from mm_assist.life_execute import ui_nav
    from mm_assist.life_execute.ui_logic import UiWhere
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    reset_stage_gates_for_tests();ui_nav.reset_edge_memo_for_tests()
    render=sample('menu')['render'];render['multiple_roots']=True
    view=select_buttons(render);view['profile']='menu';clicks=[]
    def resolve(frame):
        node='profile:info' if clicks else 'system_menu'
        return UiWhere(node,1,0,None,'direct',stack_ready=True,stack_sampled_ts=time.time(),
                       mmml_view=None if clicks else view)
    monkeypatch.setattr(ui_nav,'resolve_navigation',resolve)
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('menu stability used pixels'))
    def click(*xy):clicks.append(xy);return True
    result=ui_nav.ensure_node('profile',grab=lambda:FRAME,
                              click=click,sleep_fn=lambda s:None)
    assert result.ok and clicks==[(1333,266)]


def test_profile_forest_uses_fullscreen_root_and_life_tab(monkeypatch):
    from mm_assist.life_execute import ui_nav
    render=sample('profile_info')['render'];view=select_buttons(render)
    assert view['buttons']['生活技能']['usable']
    view['profile']='profile'
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('profile image ran'))
    frame=FRAME
    assert ui_nav.locate_edge({'id':'profile_life_tab_life_grid'},frame,memory_view=view)==(96,720)
    assert ui_nav.locate_edge({'id':'profile_close_main_hud'},frame,memory_view=view)==(1862,58)
    render['elements'].reverse()
    assert select_buttons(render)==select_buttons(sample('profile_info')['render'])


@pytest.mark.parametrize('skill,point',[('daily',(324,286)),('woodcut',(530,286)),
    ('mine',(737,286)),('herb',(943,286)),('shear',(1150,286)),
    ('harvest',(1356,286)),('hoe',(1562,286)),('insect',(1769,286))])
def test_life_skill_cells_use_native_buttons(monkeypatch,skill,point):
    from mm_assist.life_execute import ui_nav
    view=sample('profile_life')
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('skill image ran'))
    frame=FRAME
    assert ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},frame,
                             skill_id=skill,memory_view=view)==point


@pytest.mark.parametrize('edge',['craft_hub_x_main_hud','craft_shell_x_main_hud','overlay_x_main_hud'])
def test_craft_hub_close_uses_native_event(monkeypatch,edge):
    from mm_assist.life_execute import ui_nav
    view=sample('hub_current')
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('hub close used pixels'))
    assert ui_nav.locate_edge({'id':edge},FRAME,memory_view=view)==(1862,58)


def test_current_recipe_keeps_disabled_action_and_its_exact_label():
    view=select_buttons(sample('recipe')['render'])
    assert view['buttons']['前往加工']['usable'] is False
    assert view['buttons']['前往加工']['rect'][0]==pytest.approx(968,abs=.01)
    assert '加工' not in view['buttons']


def test_facility_recipe_location_uses_native_card_without_ocr(monkeypatch):
    from mm_assist.memory.readers.facility_ui import select_facility_view
    raw=sample('facility')
    view=select_facility_view(raw['render'],0)
    view.update(identity=raw['identity'])
    def forbidden(*a,**k):pytest.fail('native recipe must not use pixels or OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    hit=sense.locate_process_recipe(FRAME,facility='metal',name='合金鋼錠',memory_view=view)
    assert hit['ok'] and hit['src']=='memory'
    assert hit['click_client']==[1483,358]


@pytest.mark.parametrize('change',['dirty','disposed','wrong_window','duplicate','cycle','clipped','disabled'])
def test_named_button_rejects_changed_or_inaccessible_target(change):
    render=sample('hub')['render']
    text=next(e for e in render['elements'] if e.get('text')=='金屬加工')
    by={e['ptr']:e for e in render['elements']}
    button=by[by[text['parent']]['parent']]
    if change=='dirty':text['layout_dirty']=1
    if change=='disposed':text['disposed']=1
    if change=='wrong_window':text['window']+=8
    if change=='duplicate':render['elements'].append(copy.deepcopy(text))
    if change=='cycle':text['parent']=text['ptr']
    if change=='clipped':button['layout'][2]=1199
    if change=='disabled':button['enabled']=0
    view=select_buttons(render)
    assert view is None or not view['buttons'].get('金屬加工',{}).get('usable')


def test_explicit_unavailable_recipe_memory_does_not_fall_back(monkeypatch):
    def forbidden(*a,**k):pytest.fail('invalid native view must stop')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    hit=sense.locate_process_recipe(FRAME,facility='metal',name='合金鋼錠',memory_view={'error':'memory_changed'})
    assert not hit['ok']


@pytest.mark.parametrize('enabled',[False,True])
def test_process_button_uses_exact_current_native_label_and_availability(monkeypatch,enabled):
    view=select_buttons(sample('recipe')['render'])
    view.update(profile='recipe',facility='metal',texts=['合金鋼錠','前往加工'])
    view['buttons']['前往加工']['usable']=enabled
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('image ran'))
    hit=sense.locate_process_button(FRAME,memory_view=view,facility='metal',recipe='合金鋼錠')
    assert hit['ok'] is enabled and hit['materials_ok'] is enabled
    assert hit['src']=='memory' and hit['at_facility'] is False and hit['recipe']=='合金鋼錠'
    view['texts']=['鋼錠','前往加工']
    assert sense.locate_process_button(FRAME,memory_view=view,facility='metal',recipe='合金鋼錠')['error']=='wrong_recipe'


def test_hub_navigation_uses_native_card_and_tab_without_images(monkeypatch):
    from mm_assist.life_execute import ui_nav
    view=select_buttons(sample('hub')['render']);view['profile']='hub'
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('navigation image ran'))
    frame=FRAME
    tab=ui_nav.locate_edge({'id':'craft_hub_tab_make','from':'craft_hub','to':'craft_make','trigger':{'label':'制作'}},frame,memory_view=view)
    assert tab==(96,847)
    card=ui_nav.locate_edge({'id':'craft_hub_card_facility','from':'craft_hub','to':'facility'},frame,facility='metal',memory_view=view)
    assert card is not None and 200<card[0]<620 and card[1]>100


def test_native_items_landmark_supports_scroll_without_recovery_heading(monkeypatch):
    from mm_assist.perception import insect_obtain_sense as sense
    raw=sample('craft');view=select_buttons(raw['render'])
    view.update(profile='craft',texts=['道具'])
    frame=FRAME
    monkeypatch.setattr(sense,'locate',lambda *a,**k:pytest.fail('landmark image ran'))
    assert sense.items_down_anchor(frame,memory_view=view)[0]=='items_high_bandage'
    assert sense.items_down_points(frame,memory_view=view,first=True)
    view['positions']['高級繃帶'][1]=-500
    view['buttons'].pop('高級繃帶')
    assert sense.items_down_anchor(frame,memory_view=view) is None
    assert sense.items_down_anchor(frame,memory_view=view,key='items_high_bandage')[1][1]<0
    view['profile']='hub'
    assert sense.items_down_anchor(frame,memory_view=view,key='items_high_bandage') is None


def test_scrolled_items_coordinates_match_current_client_image():
    render=sample('craft_scrolled')['render']
    view=select_buttons(render)
    rect=view['buttons']['高級繃帶']['rect']
    assert rect==pytest.approx([790,185.78265,164,232],abs=.01)
    assert [(rect[0]+rect[2]/2)*1.2,(rect[1]+rect[3]/2)*1.2]==pytest.approx([1046.4,362.139],abs=.01)
    assert '普通繃帶' not in view['buttons']
    scroll=next(e for e in render['elements'] if e.get('scroll_offset',[0,0])[1]<-1)
    scroll['scroll_offset'][1]-=200
    shifted=select_buttons(render)
    assert shifted['positions']['高級繃帶'][1]==pytest.approx(rect[1]-200)
    assert '高級繃帶' not in shifted['buttons']
    scroll['virtual']=True
    assert select_buttons(render) is None


def test_current_potion_recipe_uses_fresh_native_title_without_images(monkeypatch):
    import time
    from types import SimpleNamespace
    from mm_assist.life_plan import node_inspect,live_test
    from mm_assist.perception import insect_obtain_sense
    fact=sample('craft_recipe')
    frame=FRAME
    view=SimpleNamespace(ui_stack_names=['CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance',
        'CraftingPanelPopupUIInstance'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=fact)
    monkeypatch.setattr(insect_obtain_sense,'phase',lambda *a,**k:pytest.fail('recipe image ran'))
    assert node_inspect._craft_insect_overlay_from_view(frame,view)=='craft_item_recipe'
    where=SimpleNamespace(node='craft_item_recipe',stack_ready=True,stack_sampled_ts=101,mmml_view=fact)
    assert live_test.insect_items_navigation_node(frame,where,captured_at=100,recipe='獨角仙')=='insect_recipe:獨角仙'
    assert live_test.insect_items_navigation_node(frame,where,captured_at=102,recipe='獨角仙')==''
    assert live_test.insect_items_navigation_node(frame,where,captured_at=100,recipe='滴答螢火蟲')==''
    view.ui_stack_names.append('DetailCardUIInstance')
    monkeypatch.setattr(insect_obtain_sense,'phase',lambda *a,**k:'')
    assert node_inspect._craft_insect_overlay_from_view(frame,view)==''


@pytest.mark.parametrize('profile',['result','result_hud','recipe'])
def test_result_confirm_requires_its_own_native_page_and_usable_control(monkeypatch,profile):
    frame=FRAME
    view=select_buttons(sample('recipe')['render'])
    button=view['buttons'].pop('前往加工');button['usable']=True
    view.update(profile=profile,buttons={'確認':button})
    assert sense.locate_result_confirm(frame,memory_view=view)['ok'] is (profile!='recipe')
    button['usable']=False
    assert not sense.locate_result_confirm(frame,memory_view=view)['ok']
    assert not sense.locate_result_confirm(frame,memory_view={'error':'memory_changed'})['ok']


def test_current_result_confirm_matches_captured_button_without_ocr(monkeypatch):
    frame=FRAME
    view=sample('result')
    hit=sense.locate_result_confirm(frame,memory_view=view)
    assert hit['ok'] and hit['src']=='memory'
    assert hit['click_client']==[960,1354]


@pytest.mark.parametrize('post_change', ['valid', 'identity', 'view_root', 'screen'])
def test_feed_native_recipe_chain_rechecks_action_and_returns_to_facility(monkeypatch, post_change):
    from mm_assist.life_execute import medicine_process as process,ui_act
    from mm_assist.memory.readers.facility_ui import select_facility_view
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    reset_stage_gates_for_tests()
    frame=FRAME
    facility=select_facility_view(sample('facility')['render'],0)
    facility['identity']=sample('facility')['identity']
    facility['buttons']['go_equip']={'present':False,'usable':False}
    returned=copy.deepcopy(facility)
    if post_change=='identity':returned['identity'][0]=True
    elif post_change=='view_root':returned['view_root'][0]+=8
    elif post_change=='screen':returned['screen_size']=[1280,720]
    recipe=sample('arrived_recipe')
    recipe['buttons']['加工']['usable']=True
    clicks=[]
    def forbidden(*a,**k):pytest.fail('native feed used image or OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'stack_has_facility_result',lambda **k:False)
    monkeypatch.setattr(ui_act,'stack_has_facility_recipe',lambda **k:len(clicks)==1)
    detect=sense.detect_facility_page
    post=[]
    def verify(frame,**kw):
        if len(clicks)==2:post.append(kw.get('memory_view'))
        return detect(frame,**kw)
    monkeypatch.setattr(sense,'detect_facility_page',verify)
    result=process._run_process(None,facility='metal',recipe='鋼錠',mode='feed',
        items={'鐵錠':30,'煤炭':40},facilities={'metal':()},read_items=None,
        do_click=lambda x,y:clicks.append((x,y)) or True,
        memory_reader=lambda:copy.deepcopy(recipe if len(clicks)==1 else returned if len(clicks)==2 else facility),
        grab=lambda:copy.copy(frame),read_stp=lambda:0,
        on_progress=None,root=None,sleep_fn=lambda s:None,defer_completion=True)
    assert result.ok is (post_change=='valid')
    assert result.action_issued and len(clicks)==2 and post==[returned]
    if post_change!='valid':assert result.status=='feed_page_unverified'
    assert clicks[1]==(1493,1354)


def test_profile_reader_rechecks_actual_bytes_and_exact_parent_alternatives(monkeypatch):
    from test_facility_memory import arena,sample as raw_sample
    mod,read,put,field,off,roots,calls=arena(raw_sample(),monkeypatch)
    cfg=copy.deepcopy(mod._config())
    spec={'class':'AlteringFacilityPopupUIInstance','vmc_class':'AlteringFacilityPopupUIViewModelComponent',
        'parents':['CraftingHubPopupUIInstance'],'parent_sets':[['CraftingHubPopupUIInstance'],[]],
        'fields':{'handle':'0x68','vm':'0x58','vmc':'0x60'},'schema':cfg['semantic_model']['schema']}
    cfg['profiles']={'test':spec}
    monkeypatch.setattr(mod,'_config',lambda:cfg)
    assert mod.read_active_facility(1,1,1,_profile='auto',budget_s=2)['profile']=='test'
    spec['parent_sets']=[spec['parents']]
    assert mod.read_active_facility(1,1,1,_profile='auto',budget_s=2) is None
    spec['parent_sets'].append([])
    field(roots['ui'],'Handle.active',0,'B')
    assert mod.read_active_facility(1,1,1,_profile='auto',budget_s=2) is None


def test_disabled_native_recipe_is_open_and_never_locates_covered_list(monkeypatch):
    from mm_assist.life_execute.medicine_process import _recipe_detail_open
    view=sample('arrived_recipe')
    frame=FRAME
    hit=sense.locate_process_button(frame,memory_view=view,facility='metal',recipe='鋼錠')
    assert not hit['ok']
    assert _recipe_detail_open('鋼錠',hit)
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('covered list image ran'))
    assert sense.locate_process_recipe(frame,facility='metal',name='合金鋼錠',memory_view=view)['error']=='recipe_open'


def test_profile_links_vm_through_handle_and_component_layout(monkeypatch):
    import struct
    from test_facility_memory import arena,sample as raw_sample
    mod,read,put,field,off,roots,calls=arena(raw_sample(),monkeypatch)
    cfg=copy.deepcopy(mod._config())
    vm=struct.unpack('<Q',read(1,roots['ui']+off['Handle.vm'],8))[0]
    vmc=struct.unpack('<Q',read(1,roots['inst']+off['Facility.vmc'],8))[0]
    field(roots['inst'],'Facility.vm',0)
    put(vmc+0x10,struct.pack('<QQ',roots['ui'],vm))
    cfg['profiles']={'test':{'class':'AlteringFacilityPopupUIInstance',
        'vmc_class':'AlteringFacilityPopupUIViewModelComponent','parents':[],
        'fields':{'handle':'0x68','vmc':'0x60'},'vm_from_handle':True,
        'vmc_fields':{'handle':'0x10','vm':'0x18'},'schema':cfg['semantic_model']['schema']}}
    monkeypatch.setattr(mod,'_config',lambda:cfg)
    assert mod.read_active_facility(1,1,1,_profile='test',budget_s=2) is not None
    put(vmc+0x18,struct.pack('<Q',0))
    assert mod.read_active_facility(1,1,1,_profile='test',budget_s=2) is None


@pytest.mark.parametrize('profile,names,node',[
    ('profile',['NewProfileUIInstance','NewProfileUIState','UILayerHideState'],'life_grid'),
    ('menu',['SideNavigationUIInstance','SideNavigationUIState'],'system_menu'),
    ('hub',['CraftingHubPopupUIInstance','CraftingHubUIState','CraftingHubAlteringState'],'craft_hub')])
@pytest.mark.parametrize('covered',[False,True])
def test_navigation_reads_native_controls_with_known_state_companions(monkeypatch,profile,names,node,covered):
    import time
    from types import SimpleNamespace as NS
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    from mm_assist.life_plan import node_inspect
    names=names+['HudUIStepState','TutorialTooltipUIState']+(['UnknownPopupUIState'] if covered else [])
    snap=UiStackSnap(names=names,ready=True,sampled_ts=time.time())
    fact={'profile':profile,'buttons':{}};reads=[]
    def read_native(*a,**k):reads.append(profile);return fact
    reader=NS(_h=1,read=lambda **k:snap,read_mmml_ui=read_native)
    monkeypatch.setattr(node_inspect,'compute_inspect',lambda *a,**k:{'node':node})
    where=resolve_navigation(FRAME,reader=reader)
    assert where.mmml_view==(None if covered else fact)
    assert len(reads)==(0 if covered else 2)
