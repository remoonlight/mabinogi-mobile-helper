"""活动 MMML 窗口与控件读取。"""
from __future__ import annotations

import json
import math
import struct
import time
from functools import lru_cache
from mm_assist.knowledge_paths import ui_config
from mm_assist.memory.il2cpp import parse_int, resolve_klass
from mm_assist.memory.process import MemorySnapshot, read_mem

FACILITIES = {0: ('metal','金屬加工'), 1: ('wood','木材加工'), 2: ('cloth','布料加工'),
              3: ('leather','皮革加工'), 4: ('medicine','藥品加工'), 5: ('food','食材加工')}
LABELS = {'go_equip':'前往設備', 'claim_all':'全部領取'}


def _element_tree(render):
    elements=render['elements']; by={e['ptr']:e for e in elements}
    if not elements or len(by)!=len(elements):return None
    roots=[]; controls=set()
    for e in elements:
        if (type(e['ptr']) is not int or e['ptr']<=0
                or type(e['parent']) is not int or e['parent']<0
                or e['window']!=render['window']):return None
        if not e['parent']:roots.append(e['ptr'])
        elif e['parent'] not in by:return None
        if e['class']=='MMMLButtonElement':
            control=e['control']
            if type(control) is not int or control<=0 or control in controls:return None
            controls.add(control)
    if not roots or (len(roots)!=1 and not render.get('multiple_roots')):return None
    connected=set(roots)
    for e in elements:
        current=e['ptr']; path=set()
        while current not in connected:
            if current in path:return None
            path.add(current);current=by[current]['parent']
        connected.update(path)
    return by,roots[0]


def _stable_ancestors(element, by, window):
    chain=[];seen=set()
    for _ in range(24):
        if (element['ptr'] in seen or element['window']!=window
                or element['disposed']!=0 or element['layout_dirty']!=0):return None
        seen.add(element['ptr']);chain.append(element)
        if not element['parent']:return chain
        element=by.get(element['parent'])
        if element is None:return None
    return None


def _model_flags(items):
    spec=_config()['semantic_model']
    schema=sorted(tuple(p) for p in spec['schema'])
    if sorted((e.get('name',''),e['type']) for e in items)!=schema:return None
    flags={}
    for kind,key in (('claim_all','isGetAll'),('go_equip','isMoveToFacilityVisible')):
        value=next(e for e in items if e['name']==key)
        if value['aux_high']!=0 or value['aux_low']!=0 or value['i32'] not in (1,2):return None
        flags[kind]=value['i32']==1
    return flags


def _recipe_scrolls(render, named):
    if not named:return {}
    by,_=_element_tree(render);result={};ambiguous=set()
    def rect(element):
        x,w,y,h=element['layout']
        for parent in _stable_ancestors(element,by,render['window'])[1:]:
            if parent['class']=='MMMLScrollElement':
                dx,dy=parent.get('scroll_offset',(0,0));x+=dx;y+=dy
        return x,y,w,h
    for text in by.values():
        label=text.get('text')
        if label not in named['positions'] or label!=text.get('raw_text'):continue
        chain=_stable_ancestors(text,by,render['window'])
        if chain is None:continue
        scrolls=[e for e in chain if e['class']=='MMMLScrollElement']
        button=next((e for e in chain if e['class']=='MMMLButtonElement'),None)
        if not scrolls or button is None:continue
        clip=[0,0,*named['screen_size']]
        for scroll in scrolls:
            x,y,w,h=rect(scroll)
            clip=[max(clip[0],x),max(clip[1],y),min(clip[2],x+w),min(clip[3],y+h)]
        x,y,right,bottom=clip
        if right-x<8 or bottom-y<8:continue
        row={'element':scrolls[0]['ptr'],'target_element':button['ptr'],
             'viewport':[x,y,right-x,bottom-y],'position':named['positions'][label],
             'offset':scrolls[0].get('scroll_offset',[0,0])}
        if label in result and result[label]!=row:ambiguous.add(label)
        result[label]=row
    return {k:v for k,v in result.items() if k not in ambiguous}


def select_facility_view(render: dict, facility_type: int) -> dict | None:
    """Resolve unique text descendants to their actual active button ancestors."""
    try:
        facility,title=FACILITIES[facility_type]
        flags=_model_flags(render['root_attributes'])
        if flags is None:return None
        if (render['window_class']!='UnityMMMLWindow' or render['closing']!=0
                or render['resource_class']!='UIResourceScope' or render['resource_destroyed']!=0):
            return None
        screen=struct.unpack('<ff',bytes.fromhex(render['screen_size']))
        if any(not math.isfinite(v) or v<100 or v>16384 for v in screen):return None
        elements=render['elements'];tree=_element_tree(render)
        if tree is None:return None
        by,root_ptr=tree
        titles=[e for e in elements if e.get('text')==title and e.get('raw_text')==title]
        if len(titles)!=1:return None
        if _stable_ancestors(titles[0],by,render['window']) is None:return None
        buttons={}
        for kind,label in LABELS.items():
            texts=[e for e in elements if e.get('text')==label]
            if len(texts)>1:return None
            if not texts:
                if flags[kind]:return None
                buttons[kind]={'present':False,'usable':False};continue
            if texts[0].get('raw_text')!=label:return None
            chain=_stable_ancestors(texts[0],by,render['window'])
            if chain is None or chain[-1]['ptr']!=root_ptr:return None
            button=next((e for e in chain if e['class']=='MMMLButtonElement'),None)
            root=chain[-1]['layout']
            if (len(root)!=4 or abs(root[0])>1 or abs(root[2])>1
                    or abs(root[1]-screen[0])>1 or abs(root[3]-screen[1])>1):return None
            if button is None or button['control_class']!='ButtonControl':return None
            x,w,y,h=button['layout']
            if (any(not math.isfinite(v) for v in (x,y,w,h)) or min(w,h)<4
                    or min(x,y)<0 or x+w>screen[0]+1 or y+h>screen[1]+1):return None
            usable=button['enabled']==1 and button['control_enabled']==1 and button['interactable']==1
            if kind=='go_equip' and not flags[kind]:return None
            if kind=='claim_all':usable=usable and button['can_execute']=='0101' and flags[kind]
            buttons[kind]={'present':True,'usable':usable,'rect':[x,y,w,h],
                           'element':button['ptr'],'control':button['control']}
        from mm_assist.memory.readers.mmml_ui import select_buttons
        named=select_buttons(render)
        return {'facility':facility,'screen_size':list(screen),'buttons':buttons,
                'named_buttons':named['buttons'] if named else {},'recipe_scrolls':_recipe_scrolls(render,named),
                'window':render['window'],'view_root':list(render['view_root'])}
    except (KeyError,TypeError,ValueError,struct.error,IndexError):return None


@lru_cache(maxsize=1)
def _config():
    return json.loads(ui_config('il2cpp_facility_ui.json').read_text('utf-8'))


def read_active_craft_render(handle, ga: int, uiapi_rva: int, *, budget_s: float=0.18, diagnostics=None) -> dict | None:
    """CraftingFacilityPopupUIInstance.handle@0x50: dump.cs
    537979-537982; VM and component fields share 0x58/0x60 with Altering.
    Selector links/struct: 687755, 689494, 687957-60, 3492409-13.
    """
    return read_active_facility(handle, ga, uiapi_rva, budget_s=budget_s,
        diagnostics=diagnostics, _craft_render=True)


def read_owned_mmml_render(snapshot,ga,ui,vm,*,diagnostics=None,root_controls_only=False,controls=None,_validate=True):
    return read_active_facility(snapshot.handle,ga,0,diagnostics=diagnostics,
        _owned_model=(ui,vm),_snapshot=snapshot,_root_controls_only=root_controls_only,_validate=_validate,
        **({'_controls':controls} if controls is not None else {}))


def _parent_return(snapshot,ga,parent,child_ui,craft):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    config=_config();o=_Objects(snapshot)
    try:
        o.typed(parent,'CraftingFacilityPopupUIInstance' if craft else 'AlteringFacilityPopupUIInstance')
        fields=config['profiles']['craft']['fields'] if craft else {
            key:config['offsets']['Facility.'+key] for key in ('handle','vm')}
        ui=o.typed(o.ptr(parent+parse_int(fields['handle'])),'MMMLUIHandle')
        vm=o.typed(o.ptr(parent+parse_int(fields['vm'])),'MMMLUIViewModel`2')
        service=parse_int(config['offsets']['Handle.service'])
        if o.ptr(ui+service)!=o.ptr(child_ui+service):return None
        view=read_owned_mmml_render(snapshot,ga,ui,vm,root_controls_only=True,_validate=False,
            controls={'roots':None,'events':{'返回':['backButtonClick']}})
        if not view:return None
        schema=config['profiles']['craft']['schema'] if craft else config['semantic_model']['schema']
        if sorted((a['name'],a['type']) for a in view['render']['root_attributes'])!=sorted(map(tuple,schema)):return None
        return view if '返回' in view['buttons'] else None
    except (OSError,ValueError,KeyError,TypeError,struct.error):return None


def read_active_facility(handle, ga: int, uiapi_rva: int, *, budget_s: float=0.18, diagnostics=None,
        _craft_render: bool=False, _profile: str | None=None, _owned_model=None, _snapshot=None,_root_controls_only=False,_controls=None,_validate=True) -> dict | None:
    """Read and recheck all sampled links/content within one bounded serial call."""
    off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    profiles=_config().get('profiles', {})
    profile=profiles.get(_profile) if _profile else None
    if _profile and _profile!='auto' and profile is None:return None
    started=time.perf_counter();deadline=started+budget_s; checked={}; class_names={}
    stage='players';valid=False
    if diagnostics is not None:diagnostics.clear()
    snapshot=_snapshot if _snapshot is not None else MemorySnapshot(handle,deadline=deadline,reader=read_mem)
    raw=snapshot.read;checked=snapshot.checked
    def p(obj,field):return struct.unpack('<Q',raw(obj+off[field],8))[0] if obj else 0
    def u(obj,field):return struct.unpack('<I',raw(obj+off[field],4))[0] if obj else None
    def b(obj,field):return raw(obj+off[field],1)[0] if obj else None
    def name(obj):
        if not obj:return ''
        klass=struct.unpack('<Q',raw(obj,8))[0]
        if klass not in class_names:
            address=p(klass,'klass.name')
            class_names[klass]=raw(address,128).split(b'\0',1)[0].decode('ascii',errors='strict')
        return class_names[klass]
    def text(obj):
        if not obj:return None
        length=u(obj,'String.length')
        if length is None or not 0<=length<=150:raise ValueError('string bound')
        if length==0:return ''
        return raw(obj+off['String.data'],length*2).decode('utf-16-le')
    def model_names(attributes):
        spec=_config()['semantic_model']
        klass=resolve_klass(handle,ga,parse_int(spec['typeinfo_rva']))
        if not klass:raise ValueError('name table class')
        label=raw(p(klass,'klass.name'),128).split(b'\0',1)[0]
        if label!=b'UniqueStringErinn':raise ValueError('name table class')
        static=p(klass,'klass.static_fields')
        table=p(static,'NameTable.strings');count=u(static,'NameTable.next_index')
        length=u(table,'Array.length')
        if not count or length is None or not 0<count<=length<=1000000:raise ValueError('name table bounds')
        for item in attributes:
            index=item['name_id']
            if not 0<index<count:raise ValueError('name index')
            pointer=struct.unpack('<Q',raw(table+off['Array.data']+index*8,8))[0]
            value=text(pointer)
            if not value:raise ValueError('name missing')
            item['name']=value
    def craft_category(inst,vmc):
        hub=p(inst,'Crafting.hub')
        if name(hub)!='CraftingHubUIComponent' or p(vmc,'CraftingVMC.hub')!=hub:return None
        selector=p(hub,'CraftingHub.selector')
        if name(selector)!='CraftingHubCategorySelector':return None
        main=p(selector,'CraftingSelector.main')
        has_sub=b(selector,'CraftingSelector.has_sub')
        if name(main)!='String' or has_sub not in (0,1):return None
        return {'main_name':text(main),
            'sub_display_group':struct.unpack('<i',raw(selector+off['CraftingSelector.group'],4))[0],
            'has_sub_selection':bool(has_sub),
            'dropdown_index':struct.unpack('<i',raw(selector+off['CraftingSelector.dropdown'],4))[0],
            'identity':[hub,selector]}
    def pairs(d,limit):
        count=u(d,'Dict.count');keys=p(d,'Dict.keys');values=p(d,'Dict.values')
        if count is None or not 0<=count<=limit:raise ValueError('dict bound')
        if count==0:return []
        if min(u(keys,'Array.length') or 0,u(values,'Array.length') or 0)<count:raise ValueError('dict arrays')
        ks=struct.unpack('<'+'I'*count,raw(keys+off['Array.data'],count*4))
        vs=struct.unpack('<'+'Q'*count,raw(values+off['Array.data'],count*8))
        if len(set(ks))!=count:raise ValueError('dict keys')
        return list(zip(ks,vs))
    try:
        if _owned_model is None:
            api=resolve_klass(handle,ga,uiapi_rva); sf=p(api,'klass.static_fields')
            stacking=p(sf,'UIAPI.Stacking')
            if name(stacking)!='UIStackingService':return None
            players=p(stacking,'Stacking.players');arr=p(players,'MMList.items');size=u(players,'MMList.size')
            u(players,'MMList.version')
            if size is None or not 0<size<=8 or (u(arr,'Array.length') or 0)<size:return None
            ps=struct.unpack('<'+'Q'*size,raw(arr+off['Array.data'],size*8))
            active=[];senders=0
            for player in ps:
                kind=name(player)
                if kind=='SizeAdjustmentSender':senders+=1
                elif kind=='UIStackingPlayer':active.append(player)
                else:return None
            if senders>1:return None
            ps=active
            names=[name(p(player,'Player.instance')) for player in ps]
            def matching_parents(spec):
                return [parents for parents in spec.get('parent_sets',[spec['parents']])
                        if sorted(names)==sorted([*parents,spec['class']])]
            if _profile=='auto':
                matches=[(key,spec) for key,spec in profiles.items()
                         if matching_parents(spec)]
                if len(matches)!=1:return None
                _profile,profile=matches[0]
            if profile:
                off.update({f'Facility.{k}':parse_int(v) for k,v in profile['fields'].items()})
                off.update({f'VMC.{k}':parse_int(v) for k,v in profile.get('vmc_fields',{}).items()})
            instances=[];parent_instances=[];observed=[];return_parent=0
            target_class=profile['class'] if profile else ('CraftingFacilityPopupUIInstance' if _craft_render else 'AlteringFacilityPopupUIInstance')
            if profile:
                matches=matching_parents(profile)
                if len(matches)!=1:return None
                parents=matches[0]
            else:parents=['CraftingHubPopupUIInstance']
            for player in ps:
                if name(player)!='UIStackingPlayer':return None
                inst=p(player,'Player.instance');nm=name(inst)
                observed.append(nm)
                if nm not in (*parents,target_class):return None
                if nm==target_class:instances.append(inst)
                if nm=='AlteringFacilityPopupUIInstance':parent_instances.append(inst)
                if nm==('CraftingFacilityPopupUIInstance' if _profile=='craft_recipe' else 'AlteringFacilityPopupUIInstance'):
                    return_parent=inst
            if len(instances)!=1:return None
            if profile and sorted(observed)!=sorted([*parents,target_class]):return None
            stage='instance'
            inst=instances[0];ft=None if _craft_render or profile else u(inst,'Facility.type')
            ui=p(inst,'Crafting.handle' if _craft_render else 'Facility.handle')
            vmc=p(inst,'Facility.vmc')
            vm=p(ui,'Handle.vm') if profile and profile.get('vm_from_handle') else p(inst,'Facility.vm')
            vmc_class=profile['vmc_class'] if profile else ('CraftingFacilityPopupUIViewModelComponent' if _craft_render else 'AlteringFacilityPopupUIViewModelComponent')
            if (name(ui)!='MMMLUIHandle' or name(vmc)!=vmc_class
                    or name(vm)!='MMMLUIViewModel`2'
                    or ((not profile or profile.get('vmc_handle',True)) and p(vmc,'VMC.handle')!=ui)
                    or (profile and ('vmc_fields' in profile or not profile.get('vmc_handle',True))
                        and p(vmc,'VMC.vm')!=vm)
                    or p(inst,'Facility.base_handle')!=ui or p(ui,'Handle.vm')!=vm or b(ui,'Handle.active')!=1):return None
        else:
            ui,vm=_owned_model;inst=vm;parent_instances=[]
            from mm_assist.memory.readers.living_skill_ui import _Objects
            objects=_Objects(snapshot)
            if (snapshot.handle!=handle or name(ui)!='MMMLUIHandle' or name(vm)!='MMMLUIViewModel`2'
                    or p(ui,'Handle.vm')!=vm or b(ui,'Handle.active')!=1
                    or raw(objects.field(vm,'<ViewModelRoot>k__BackingField'),16)
                        !=raw(objects.field(ui,'<ViewModelRoot>k__BackingField'),16)):return None
        root=p(ui,'Handle.root');root_id=u(ui,'Handle.root_id');service=p(ui,'Handle.service')
        if name(root)!='XForest' or name(service)!='MMMLService':return None
        stage='attributes'
        attrs=p(root,'Forest.attributes');u(attrs,'Attrs.version')
        table=pairs(p(attrs,'Attrs.table'),4096);array=p(attrs,'Attrs.array')
        def attributes_for(element_id):
            lists=[v for k,v in table if k==element_id]
            if len(lists)!=1:raise ValueError('attribute list')
            offset,capacity,count=struct.unpack('<iHH',struct.pack('<Q',lists[0]))
            if offset<0 or not 0<count<=capacity<=256 or offset+count>(u(array,'Array.length') or 0):
                raise ValueError('attribute bounds')
            return [{'name_id':key,'type':typ,'aux_high':high,'aux_low':low,'i32':value}
                    for key,typ,high,low,value in struct.iter_unpack('<iBBHi',
                        raw(array+off['Array.data']+12*offset,12*count))]
        attributes=attributes_for(root_id)
        def material_events():
            from mm_assist.memory.readers.living_skill_ui import _Objects
            objects_view=_Objects(snapshot)
            def attrs(key):
                row=attributes_for(key);model_names(row)
                if len({a['name'] for a in row})!=len(row):raise ValueError('material attribute names')
                return {a['name']:a for a in row}
            def ref(row,key):
                a=row[key]
                if a['type']!=7 or a['aux_high'] or a['aux_low'] or a['i32']<1:raise ValueError('material reference')
                return a['i32']
            data_id=ref(attrs(root_id),'uiData');data=attrs(data_id)
            children=objects_view.link(root,'childrenInfo');u(children,'Attrs.version')
            lists=pairs(p(children,'Attrs.table'),4096)
            packed=[value for key,value in lists if key==ref(data,'requiredIngredients')]
            if len(packed)!=1:raise ValueError('material list')
            offset,capacity,count=struct.unpack('<iHH',struct.pack('<Q',packed[0]));array=p(children,'Attrs.array')
            if offset<0 or not 1<=count<=capacity<=16 or offset+count>(u(array,'Array.length') or 0):raise ValueError('material bounds')
            ids=struct.unpack('<'+'I'*count,raw(array+off['Array.data']+offset*4,count*4))
            if len(set(ids))!=count:raise ValueError('material duplicates')
            objects=objects_view.link(root,'xvalueObjects');n=u(objects,'Dict.count')
            keys=p(objects,'Dict.keys');values=p(objects,'Dict.values')
            if n is None or not 0<n<=4096 or min(u(keys,'Array.length') or 0,u(values,'Array.length') or 0)<n:raise ValueError('material strings')
            ks=list(struct.iter_unpack('<II',raw(keys+off['Array.data'],n*8)))
            vs=struct.unpack('<'+'Q'*n,raw(values+off['Array.data'],n*8))
            if len(set(ks))!=n:raise ValueError('material string keys')
            strings=dict(zip(ks,vs));events={};materials={};recipe_facility=None
            if _profile=='recipe':
                field=data['facilityText'];item=strings.get((data_id,field['name_id']),0)
                if field['type']!=6 or field['aux_high'] or field['aux_low'] or name(item)!='String':raise ValueError('recipe facility field')
                facility_text=text(item);title,separator,level=facility_text.rpartition('設備 Lv. ')
                if not separator or not level.isascii() or not level.isdecimal():raise ValueError('recipe facility text')
                facility,=[fid for fid,label in FACILITIES.values() if label==title]
                recipe_facility=facility,facility_text
            for key in ids:
                row=attrs(key)
                if sorted((k,a['type']) for k,a in row.items())!=[('inventoryCount',4),('itemData',7),('onclick',8),('requiredCount',3)]:raise ValueError('material schema')
                icon=ref(row,'itemData');display=attrs(icon)['displayName']
                item=strings.get((icon,display['name_id']),0)
                label=text(item) if display['type']==6 and name(item)=='String' else None
                event=row['onclick'];event=[event['i32'],((event['aux_high']<<16)|event['aux_low'])-1]
                if (not label or label!=label.strip() or '材料:'+label in events or event[0]<1 or event[1]<1
                        or event in events.values()):raise ValueError('material binding')
                events['材料:'+label]=event
                if row['requiredCount']['i32']<1:raise ValueError('material quantity')
                materials[label]=row['requiredCount']['i32']
            return events,materials,recipe_facility
        nullable=raw(ui+off['Handle.window_id'],8)
        stage='window'
        if nullable[0]!=1:return None
        wid=struct.unpack_from('<I',nullable,4)[0]
        windows=pairs(p(service,'Service.windows'),128)
        window=next((v for k,v in windows if k==wid),0)
        if (name(window)!='UnityMMMLWindow' or u(window,'Window.id')!=wid
                or p(window,'Window.root')!=root or u(window,'Window.root_id')!=root_id):return None
        scope=p(window,'Window.scope')
        render={'window':window,'window_class':name(window),'closing':b(window,'Window.closing'),
                'resource_class':name(scope),'resource_destroyed':b(scope,'Scope.destroyed'),
                'screen_size':raw(service+off['Service.screen'],8).hex(),
                'view_root':[root,root_id],'elements':[],'root_attributes':attributes}
        stage='elements'
        elements=pairs(p(window,'Window.elements'),1024)
        if _controls is not None:
            if (not isinstance(_controls,dict) or not {'roots','events'}<=set(_controls)
                    or not set(_controls)<={'roots','events','texts','bounds','content'}):raise ValueError('root controls')
            if 'content' in _controls:
                if _controls['content']!=['MMMLFlowElement','MMMLButtonElement']:raise ValueError('root content classes')
                render['element_classes']=sorted({name(e) for key,e in elements})
            if _controls['roots'] is not None:render['fullscreen_roots']=list(_controls['roots'])
            if 'bounds' in _controls:render['root_control_bounds']=_controls['bounds']
            render['root_control_events']={}
            for label,path in _controls['events'].items():
                if not 1<=len(path)<=4:raise ValueError('root event path')
                rows=attributes
                for index,key in enumerate(path):
                    model_names(rows)
                    matches=[a for a in rows if a['name']==key]
                    if len(matches)!=1:raise ValueError('root event binding')
                    item=matches[0]
                    if index+1<len(path):
                        if item['type']!=7 or item['aux_high'] or item['aux_low'] or item['i32']<1:raise ValueError('root event reference')
                        rows=attributes_for(item['i32'])
                    else:
                        event=[item['i32'],((item['aux_high']<<16)|item['aux_low'])-1]
                        if item['type']!=8 or event[0]<0 or event[1]<1:raise ValueError('root event value')
                        render['root_control_events'][label]=event
            parents={e:p(e,'Element.parent') for key,e in elements}
            if len(parents)!=len(elements):raise ValueError('duplicate root element')
            needed={e for e,parent in parents.items() if not parent}
            events=list(render['root_control_events'].values())
            for key,e in elements:
                cls=name(e)
                selected=(cls=='MMMLButtonElement' and list(struct.unpack('<iI',raw(e+off['Button.click_event'],8))) in events)
                selected|=cls in _controls.get('content',())
                if cls=='MMMLUITextElement' and _controls.get('texts'):
                    selected=text(p(e,'Text.text')) in _controls['texts']
                if not selected:continue
                current=e
                while current and current not in needed:
                    if current not in parents:raise ValueError('root ancestor binding')
                    needed.add(current)
                    current=parents[current]
            elements=[(key,e) for key,e in elements if e in needed]
        for key,e in elements:
            cls=name(e)
            if not cls.startswith('MMML') and cls not in (profile or {}).get('elements',[]):
                raise ValueError(f'element type:{cls}')
            if u(e,'Element.id')!=key:raise ValueError('element key')
            row={'ptr':e,'class':cls,'window':p(e,'Element.window'),'parent':p(e,'Element.parent'),
                 'disposed':b(e,'Element.disposed'),'layout_dirty':b(e,'Element.dirty'),
                 'layout':list(struct.unpack('<ffff',raw(e+off['Element.layout'],16)))}
            if cls=='MMMLUITextElement' and (_controls is None or _controls.get('texts')):
                t=p(e,'Text.raw')
                if name(t)!='UIText':raise ValueError('text type')
                row.update(text=text(p(e,'Text.text')),raw_text=text(p(t,'UIText.text')))
            if cls=='MMMLButtonElement':
                ctrl=p(e,'Button.control')
                ctrl_class=name(ctrl)
                if ctrl_class!='ButtonControl':raise ValueError('control type')
                row.update(control=ctrl,control_class=ctrl_class,enabled=b(e,'Button.enabled'),
                           control_enabled=b(ctrl,'Control.enabled'),interactable=b(ctrl,'Control.interactable'),
                           can_execute=raw(ctrl+off['Control.can_execute'],2).hex())
                if 'Button.click_event' in off:
                    row['click_event']=list(struct.unpack('<iI',raw(e+off['Button.click_event'],8)))
            if cls=='MMMLScrollElement':
                left=struct.unpack('<f',raw(e+off['Scroll.left'],4))[0]
                top=struct.unpack('<f',raw(e+off['Scroll.top'],4))[0]
                virtual=b(e,'Scroll.virtual')
                if not all(math.isfinite(v) for v in (left,top)) or virtual not in (0,1):return None
                row.update(scroll_offset=[left,-top],virtual=bool(virtual))
            render['elements'].append(row)
        stage='selector'
        if profile:
            from mm_assist.memory.readers.mmml_ui import select_buttons
            model_names(attributes)
            if sorted((a['name'],a['type']) for a in attributes)!=sorted(map(tuple,profile['schema'])):return None
            render['multiple_roots']=profile.get('multiple_roots',False)
            if 'fullscreen_roots' in profile:render['fullscreen_roots']=profile['fullscreen_roots']
            materials=recipe_facility=None
            if _profile in {'recipe', 'craft_recipe'}:
                try:render['material_events'],materials,recipe_facility=material_events()
                except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
                    if _profile=='recipe':raise ValueError('recipe context') from exc
                    render['material_events']={}
            if schema:=profile.get('button_model_schema'):
                from mm_assist.memory.readers.mmml_ui import model_button_permissions
                rows=[attributes_for(key) for key,value in table]
                for row in rows:model_names(row)
                permissions=model_button_permissions(rows,schema)
                if permissions is None:return None
                render['button_permissions']=permissions
            fact=select_buttons(render)
            if fact is None:return None
            fact.update(profile=_profile, texts=[e['text'] for e in render['elements'] if e.get('text')])
            if _profile=='obtain':
                from mm_assist.memory.readers.living_skill_ui import _Objects
                from mm_assist.memory.readers.mmml_ui import read_obtain_close
                try:fact['buttons']['關閉'],fact['outside_close_identity']=read_obtain_close(_Objects(snapshot),render,inst)
                except (OSError,ValueError,KeyError,TypeError,struct.error):pass
            if materials is not None:fact['materials']=materials
            if model_spec:=profile.get('item_model'):
                model=p(inst,'Facility.model')
                item=struct.unpack('<Q',raw(model+parse_int(model_spec['name']),8))[0] if model else 0
                if name(model)!=model_spec['class'] or name(item)!='String':return None
                item_name=text(item)
                if not item_name or item_name!=item_name.strip():return None
                fact.update(item_name=item_name,item_identity=[model,item])
            if _profile=='recipe':
                if recipe_facility is None or recipe_facility[1] not in fact['texts']:return None
                fact['facility']=recipe_facility[0]
            elif parent_instances:
                ft=struct.unpack('<I',raw(parent_instances[0]+parse_int(_config()['offsets']['Facility.type']),4))[0]
                if ft not in FACILITIES:return None
                fact['facility']=FACILITIES[ft][0]
            if _profile in {'recipe','craft_recipe'} and return_parent:
                parent_view=_parent_return(snapshot,ga,return_parent,ui,_profile=='craft_recipe')
                if parent_view and parent_view['screen_size']==fact['screen_size']:
                    fact['buttons']['返回']=parent_view['buttons']['返回']
                    fact['return_parent_identity']=[return_parent,*parent_view['identity'][1:]]
        elif _root_controls_only and _owned_model is not None:
            from mm_assist.memory.readers.mmml_ui import select_buttons
            render['multiple_roots']=True
            model_names(attributes)
            selected=select_buttons(render,root_controls_only=True)
            if selected is None:return None
            fact={**selected,'render':render,'diagnostic_only':True}
        elif _craft_render or _owned_model is not None:
            if _owned_model is not None:render['multiple_roots']=True
            if (render['closing']!=0 or render['resource_class']!='UIResourceScope'
                    or render['resource_destroyed']!=0):return None
            screen=struct.unpack('<ff',bytes.fromhex(render['screen_size']))
            if any(not math.isfinite(v) or v<100 or v>16384 for v in screen):return None
            if any(e['window']!=window or e['disposed']!=0 or e['layout_dirty']!=0
                    for e in render['elements']):return None
            if _element_tree(render) is None:return None
            if _owned_model is not None:
                model_names(attributes)
                fact={'render':render,'diagnostic_only':True}
            else:fact={'render':render,'category_state':craft_category(inst,vmc)}
        else:
            model_names(attributes)
            if not any(e.get('text')==e.get('raw_text')==FACILITIES[ft][1] for e in render['elements']):
                from mm_assist.memory.readers.living_skill_ui import _Objects
                field,=[a for a in attributes if a['name']=='uiTitle']
                if field['type']!=6 or field['aux_high'] or field['aux_low']:return None
                objects=_Objects(snapshot).link(root,'xvalueObjects');count=u(objects,'Dict.count')
                keys=p(objects,'Dict.keys');values=p(objects,'Dict.values')
                if count is None or not 0<count<=4096 or min(u(keys,'Array.length') or 0,u(values,'Array.length') or 0)<count:return None
                ks=list(struct.iter_unpack('<II',raw(keys+off['Array.data'],count*8)))
                vs=struct.unpack('<'+'Q'*count,raw(values+off['Array.data'],count*8))
                if len(set(ks))!=count:return None
                item=dict(zip(ks,vs)).get((root_id,field['name_id']),0)
                if name(item)!='String':return None
                title=text(item)
                ft,=[kind for kind,(_,label) in FACILITIES.items() if label==title]
            fact=select_facility_view(render,ft)
        if fact is None:return None
        stage='recheck'
        if _validate and not snapshot.validate(diagnostics):return None
        valid=True
        return {**fact,'identity':[inst,ui,root,root_id,window]}
    except (OSError,ValueError,TypeError,struct.error,UnicodeError) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None
    finally:
        if diagnostics is not None:
            diagnostics.update(stage=stage,checked=len(checked),elapsed_ms=round((time.perf_counter()-started)*1000,1))
            diagnostics.setdefault('error','' if valid else stage)
