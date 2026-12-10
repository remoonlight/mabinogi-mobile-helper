import os
import subprocess
import sys
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from mm_assist.memory import client_build as build


def test_configuration_names_preserve_platform_order_and_refresh_each_scan(tmp_path,monkeypatch):
    names=['il2cpp_Z.json','il2cpp_a.json','il2cpp_st.json','il2cpp_ß.json',
        'il2cpp_İ.json','il2cpp_i.json','il2cpp_client_builds.json','IL2CPP_CAPS.JSON','unrelated.json']
    for name in names:(tmp_path/name).write_text('{}',encoding='utf8')
    (tmp_path/'il2cpp_dir.json').mkdir()
    monkeypatch.setattr(build,'ui_config',lambda name:tmp_path/name)
    expected=(['il2cpp_a.json','IL2CPP_CAPS.JSON','il2cpp_dir.json','il2cpp_i.json','il2cpp_İ.json',
        'il2cpp_st.json','il2cpp_Z.json','il2cpp_ß.json'] if os.name=='nt' else
        ['il2cpp_Z.json','il2cpp_a.json','il2cpp_dir.json','il2cpp_i.json','il2cpp_st.json','il2cpp_ß.json','il2cpp_İ.json'])
    assert list(build.configuration_files())==expected
    assert build.configuration_files()=={name:tmp_path/name for name in expected}
    (tmp_path/'il2cpp_b.json').write_text('{}',encoding='utf8')
    expected.insert(expected.index('il2cpp_a.json')+1,'il2cpp_b.json')
    assert list(build.configuration_files())==expected
    (tmp_path/'il2cpp_b.json').unlink()
    expected.remove('il2cpp_b.json')
    assert list(build.configuration_files())==expected


def test_directory_batch_preserves_stat_order_duplicates_and_changes(tmp_path,monkeypatch):
    one=tmp_path/'one';two=tmp_path/'two';one.mkdir();two.mkdir()
    paths=(one/'a',one/'b',two/'c',one/'a')
    for path in paths:path.write_bytes(path.name.encode())
    calls=[];scandir=os.scandir
    def scan(parent):calls.append(Path(parent));return scandir(parent)
    monkeypatch.setattr(build.os,'scandir',scan)
    expected=tuple(build._stat(p) for p in paths)
    assert build._file_stamps(paths)==expected and len(calls)==2
    paths[0].write_bytes(b'changed')
    assert build._file_stamps(paths)!=expected
    assert build._file_stamps(paths)==tuple(build._stat(p) for p in paths)
    paths[0].unlink();paths[0].write_bytes(b'replaced')
    assert build._file_stamps(paths)==tuple(build._stat(p) for p in paths)
    paths[1].unlink()
    with pytest.raises(FileNotFoundError):build._file_stamps(paths)


def test_empty_batch_and_case_variant_preserve_original_behavior(tmp_path):
    assert build._file_stamps(())==()
    path=tmp_path/'MixedCase.txt';path.write_text('value')
    variant=tmp_path/'MIXEDCASE.TXT' if sys.platform=='win32' else path
    assert build._file_stamps((variant,))==(build._stat(variant),)


@pytest.mark.parametrize('kind',['symlink','reparse'])
def test_link_files_keep_the_original_follow_target_stat_path(tmp_path,monkeypatch,kind):
    path=tmp_path/'file';path.write_text('target')
    expected=build._stat(path);calls=[];original=build._stat
    class Entry:
        name='file'
        def is_symlink(self):return kind=='symlink'
        def stat(self,**kwargs):return SimpleNamespace(st_file_attributes=0x400)
    @contextmanager
    def entries(parent):yield iter([Entry()])
    def single(p):calls.append(p);return original(p)
    monkeypatch.setattr(build.os,'scandir',entries)
    monkeypatch.setattr(build,'_stat',single)
    assert build._file_stamps((path,))==(expected,) and calls==[path]


def link_directory(link,target):
    try:os.symlink(target,link,target_is_directory=True)
    except OSError:
        if sys.platform!='win32':raise
        subprocess.run(['cmd','/c','mklink','/J',str(link),str(target)],check=True,capture_output=True)
        return lambda:link.rmdir()
    return lambda:link.unlink()


def test_directory_link_target_is_rechecked_during_every_batch(tmp_path,monkeypatch):
    one=tmp_path/'one';two=tmp_path/'two';one.mkdir();two.mkdir()
    for directory in (one,two):(directory/'value').write_text('same')
    link=tmp_path/'alias';remove=link_directory(link,one);path=link/'value'
    try:
        first=build._file_stamps((path,))
        assert first==(build._stat(path),)
        remove();remove=link_directory(link,two)
        assert build._file_stamps((path,))!=first
        assert build._file_stamps((path,))==(build._stat(path),)
        scandir=os.scandir
        class Retarget:
            def __enter__(self):
                self.entries=scandir(two)
                return self.entries.__enter__()
            def __exit__(self,*args):
                nonlocal remove
                self.entries.__exit__(*args)
                remove();remove=link_directory(link,one)
        monkeypatch.setattr(build.os,'scandir',lambda parent:Retarget())
        with pytest.raises(build.BuildRejected,match='client_file_changed'):
            build._file_stamps((path,))
    finally:remove()
