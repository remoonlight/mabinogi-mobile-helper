import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui
from test_repair_ui_memory import synthetic_repair


def synthetic_controls(monkeypatch,mode):
    s=synthetic_repair(monkeypatch);o=s.o;obj=s.obj
    button=s.identity[-1];raw_slot=o.link(button,'uiSlot');raw=o.ptr(raw_slot+0x28)
    elements=o.link(raw,'Elements');text=o.link(o.ptr(elements+0x20),'Target')
    def string(value):
        raw=value.encode('utf-16-le');ptr=obj('String',{});s.put(ptr+0x10,'<i',len(value));s.put(ptr+0x14,'<'+str(len(raw))+'s',raw);return ptr
    label=repair_ui.SKIP if mode=='skip' else repair_ui.CONFIRM
    caption=string(label);s.put(text+0xe0,'<Q',caption)
    s.put(elements+0x18,'<i',0)
    if mode=='skip':
        text_data=obj('SkipButtonUITextData',{'Text':('Q',caption)})
        enabled_data=obj('SkipButtonInteractableData',{'Interatable':('?',True)})
        def source(data):return obj('DataSource`1',{'data':('Q',data),'<IsValid>k__BackingField':('?',True),'<HasAnyActualData>k__BackingField':('?',True),'<Version>k__BackingField':('q',1)})
        text_source=source(text_data);enabled_source=source(enabled_data)
        group=obj('SourceGroup',{'<TextDataSource>k__BackingField':('Q',text_source),'<InteractableDataSource>k__BackingField':('Q',enabled_source)})
        inbox=obj('InboxGroup',{});action=obj('Action`1',{})
        slot=obj('SkipButtonUISlot',{'<Text>k__BackingField':('Q',text),'<ButtonSkipSlot>k__BackingField':('Q',raw_slot),'<Sources>k__BackingField':('Q',group),'<Inboxes>k__BackingField':('Q',inbox)})
        ui=obj('SkipButtonUI',{'uiSlot':('Q',slot),'buttonControl':('Q',button)})
        component=obj('SkipButtonUIComponent',{'ui':('Q',ui),'sourceGroup':('Q',group),'inboxGroup':('Q',inbox),'eventType':('i',1),'onSkipped':('Q',action),'isHiding':('?',False)})
        instance=obj('SkipButtonUIInstance',{'ui':('Q',ui),'component':('Q',component)})
        s.group=group;s.text_source=text_source;s.enabled_source=enabled_source;s.text_data=text_data;s.enabled_data=enabled_data
        identity=[s.identity[0],instance,component,ui,slot,button,group]
    else:
        slot=obj('TitledScrollUIRepairListButtonPartsSlot',{'<ConfirmButton>k__BackingField':('Q',raw_slot),'<ConfirmButtonName>k__BackingField':('Q',text)})
        control=obj('TitledScrollUIRepairListButtonPartsControl',{'uiSlot':('Q',slot),'confirmButton':('Q',button),'isShowState':('?',True)})
        array=obj('SyntheticPartsArray',{});s.put(array+0x18,'<i',2);s.put(array+0x20,'<QQ',control,control)
        parts=obj('MMList`1',{});s.put(parts+0x10,'<Q',array);s.put(parts+0x18,'<ii',1,1)
        ui=obj('TitledScrollUI',{'isShowState':('?',True),'isPartsDirty':('?',False),'partsControls':('Q',parts)})
        repair_array=obj('SyntheticRepairArray',{});s.put(repair_array+0x18,'<i',1)
        repair_items=obj('List`1',{'_size':('i',1),'_version':('i',1),'_items':('Q',repair_array)})
        model=obj('EquipmentRepairListPrepareUIData',{'CostAmount':('q',5),'CurrentMoney':('q',20),
            'CanRepairEquipments':('?',True),'RepairableEquipments':('Q',repair_items)})
        component=obj('EquipmentRepairListUIComponent',{'ui':('Q',ui),'resourceScope':('Q',s.scope),'prepareUIData':('Q',model),'type':('i',0),'isActive':('?',True),'isModalOpened':('?',False),'isShowReserved':('?',False),'isConfirmButtonEnabled':('?',True)})
        instance=obj('EquipmentRepairListUIInstance',{'ui':('Q',ui),'equipmentRepairListUIComponent':('Q',component)})
        identity=[s.identity[0],instance,component,ui,slot,control,button]
        s.parts=parts;s.array=array;s.control=control
    s.put(s.player+0x28,'<Q',instance)
    s.ui=ui;s.slot=slot;s.component=component;s.instance=instance;s.identity=identity
    s.button=button;s.text=text;s.caption=caption;s.mode=mode;s.label=label
    return s


@pytest.fixture(params=['skip','confirm'])
def controls(request,monkeypatch):return synthetic_controls(monkeypatch,request.param)


def test_declared_synthetic_controls_reuse_retained_native_geometry(controls):
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native['profile']=='repair_'+controls.mode and native['present']
    assert native['identity']==controls.identity
    hit=native['buttons'][controls.label];original=controls.source['fact']['buttons']['重新嘗試']
    assert hit['rect']==original['rect'] and hit['control']==original['control'] and hit['usable']


@pytest.mark.parametrize('fault',['owner','binding','caption'])
def test_wrong_owner_control_or_caption_never_publishes_target(controls,fault):
    if fault=='owner':controls.set(controls.component,'ui',0)
    elif fault=='binding':controls.set(controls.slot,'<ButtonSkipSlot>k__BackingField' if controls.mode=='skip' else '<ConfirmButton>k__BackingField',0)
    else:controls.put(controls.caption+0x14,'<H',ord('错'))
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('fault',['hiding','event','source','source_invalid','source_empty','action'])
def test_dialogue_skip_requires_current_model_and_callback(monkeypatch,fault):
    s=synthetic_controls(monkeypatch,'skip')
    if fault=='hiding':s.set(s.component,'isHiding',True)
    elif fault=='event':s.set(s.component,'eventType',2)
    elif fault=='source':s.set(s.component,'sourceGroup',0)
    elif fault=='source_invalid':s.set(s.text_source,'<IsValid>k__BackingField',False)
    elif fault=='source_empty':s.set(s.enabled_source,'<HasAnyActualData>k__BackingField',False)
    else:s.set(s.component,'onSkipped',0)
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('fault',['destroyed','inactive','modal','reserved','other_type','parts_dirty','part_hidden','duplicate_parts'])
def test_confirmation_requires_current_equipped_list_and_unique_visible_control(monkeypatch,fault):
    s=synthetic_controls(monkeypatch,'confirm')
    if fault=='destroyed':s.set(s.scope,'isDestroyed',True)
    elif fault=='inactive':s.set(s.component,'isActive',False)
    elif fault=='modal':s.set(s.component,'isModalOpened',True)
    elif fault=='reserved':s.set(s.component,'isShowReserved',True)
    elif fault=='other_type':s.set(s.component,'type',1)
    elif fault=='parts_dirty':s.set(s.ui,'isPartsDirty',True)
    elif fault=='part_hidden':s.set(s.control,'isShowState',False)
    else:s.put(s.parts+0x1c,'<i',2)
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2) is None


def test_disabled_skip_model_remains_visible_but_unusable(monkeypatch):
    s=synthetic_controls(monkeypatch,'skip');s.set(s.enabled_data,'Interatable',False)
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and not native['buttons'][s.label]['usable']


def test_disabled_button_is_not_enabled_by_external_caption(controls):
    controls.put(controls.o.field(controls.button,'enabled'),'<?',False)
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and not native['buttons'][controls.label]['usable']


def test_owner_change_invalidates_otherwise_current_control(controls,monkeypatch):
    snapshot=process.MemorySnapshot
    def changed(*args,**kwargs):
        current=snapshot(*args,**kwargs);validate=current.validate
        def finish(diagnostics=None):
            controls.put(controls.player+0x28,'<Q',controls.source['fact']['identity'][1]);return validate(diagnostics)
        current.validate=finish
        return current
    monkeypatch.setattr(repair_ui,'MemorySnapshot',changed)
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2) is None
