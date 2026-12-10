import time

import pytest

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects
from test_living_skill_memory import arena


@pytest.fixture(autouse=True)
def isolated_layout_cache(monkeypatch):
    from mm_assist.memory.readers import living_skill_ui
    monkeypatch.setattr(living_skill_ui,'_FIELD_LAYOUT_CACHE',{},raising=False)


@pytest.mark.parametrize('field',['class_name','field_count','field_table','field_name','field_owner','field_offset'])
def test_shared_snapshot_metadata_still_rechecks_every_used_byte(monkeypatch,field):
    source,first,put,read=arena(monkeypatch)
    ui=source['fact']['identity'][2];klass=first.ptr(ui)
    name=first.name(ui);layout=dict(first.fields(klass));table=first.ptr(klass+0x80)
    addresses={
        'class_name':(first.ptr(klass+0x10),'<B',ord('!')),
        'field_count':(klass+0x120,'<H',0),
        'field_table':(klass+0x80,'<Q',0),
        'field_name':(first.ptr(table),'<B',ord('!')),
        'field_owner':(table+16,'<Q',0),
        'field_offset':(table+24,'<i',4096),
    }
    second=_Objects(first.snapshot)
    assert second.name(ui)==name and second.fields(klass)==layout
    cached=_Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    assert cached.name(ui)==name and cached.fields(klass)==layout
    put(*addresses[field])
    diagnostic={}
    assert not first.snapshot.validate(diagnostic)
    assert diagnostic['error'].startswith('changed:')
    diagnostic={}
    assert not cached.snapshot.validate(diagnostic)
    assert diagnostic['error'].startswith('changed:')


def test_next_snapshot_reads_new_metadata_even_for_the_same_handle(monkeypatch):
    source,first,put,read=arena(monkeypatch)
    ui=source['fact']['identity'][2];klass=first.ptr(ui)
    assert first.name(ui)=='LivingSkillUI'
    table=first.ptr(klass+0x80);first.fields(klass)
    put(first.ptr(klass+0x10),'<B',ord('!'))
    put(table+16,'<Q',0)
    fresh=_Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    assert fresh.name(ui)=='!ivingSkillUI'
    with pytest.raises(ValueError,match='field owner/name'):fresh.fields(klass)
    assert not first.snapshot.validate()


def test_returned_layout_changes_do_not_escape_the_snapshot(monkeypatch):
    source,first,put,read=arena(monkeypatch)
    klass=first.ptr(source['fact']['identity'][2])
    layout=first.fields(klass);expected=dict(layout)
    layout[next(iter(layout))]=4096
    fresh=_Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    assert fresh.fields(klass)==expected and fresh.snapshot.validate()


def test_next_snapshot_reads_changed_field_name_with_unchanged_table(monkeypatch):
    source,first,put,read=arena(monkeypatch)
    klass=first.ptr(source['fact']['identity'][2]);expected=dict(first.fields(klass))
    table=first.ptr(klass+0x80);label=first.ptr(table);name=first.cstring(label)
    put(label,'<B',ord('!'))
    expected['!'+name[1:]]=expected.pop(name)
    fresh=_Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    assert fresh.ptr(klass+0x80)==table and fresh.fields(klass)==expected
    assert fresh.snapshot.validate() and not first.snapshot.validate()
