from pathlib import Path
import pytest
from mm_assist.safety import lease

@pytest.fixture(autouse=True)
def clean_guard(monkeypatch):
    monkeypatch.setattr("mm_assist.safety.input.release_mouse_buttons", lambda: None)
    lease.reset_guard_state()
    yield
    lease.reset_guard_state()



def test_no_document_reads(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('protocol readiness must not read files')
    monkeypatch.setattr(Path, 'read_text', forbidden)
    monkeypatch.setattr(Path, 'is_file', forbidden)
    lease.assert_protocol_ready()


def test_empty_version(monkeypatch):
    monkeypatch.setattr(lease,'PROTOCOL_VERSION','')
    with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_unknown_version(monkeypatch):
    monkeypatch.setattr(lease,'PROTOCOL_VERSION','LIVE_TEST_PROTOCOL_V999')
    with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_nonstring_version(monkeypatch):
    for value in (None, 2, [], object()):
        monkeypatch.setattr(lease,'PROTOCOL_VERSION',value)
        with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_bad_lease_numbers(monkeypatch):
    for value in (0, -1, 60.0001, float('nan'), float('inf'), -float('inf')):
        monkeypatch.setattr(lease,'DEFAULT_LEASE_S',value)
        with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_bad_lease_types(monkeypatch):
    for value in (True, False, '60', None, [], complex(2,1)):
        monkeypatch.setattr(lease,'DEFAULT_LEASE_S',value)
        with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_valid_lease_limits(monkeypatch):
    for value in (0.01, 1, 60, 60.0):
        monkeypatch.setattr(lease,'DEFAULT_LEASE_S',value)
        lease.assert_protocol_ready()

def test_missing_action(monkeypatch):
    monkeypatch.setattr(lease,'ALLOWED_ACTIONS',frozenset({'click','key'}))
    with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_extra_action(monkeypatch):
    monkeypatch.setattr(lease,'ALLOWED_ACTIONS',frozenset({'click','drag','key','wheel'}))
    with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_invalid_action_types(monkeypatch):
    for value in (None, 'click drag key', {'click':True,'drag':True,'key':True}):
        monkeypatch.setattr(lease,'ALLOWED_ACTIONS',value)
        with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()

def test_bounded_lease_rejects_bad_duration():
    for value in (0,-1,60.1,float('nan'),float('inf')):
        with pytest.raises((ValueError,lease.GuardError)):
            with lease.bounded_test_lease(hwnd=1,intent='offline',lease_s=value):
                pytest.fail('entered invalid lease')

def test_failed_protocol_creates_no_lease(monkeypatch):
    monkeypatch.setattr(lease,'PROTOCOL_VERSION','wrong')
    with pytest.raises(lease.ProtocolNotReady):
        with lease.bounded_test_lease(hwnd=1,intent='offline'):
            pytest.fail('entered invalid protocol')
    assert lease.current_lease() is None

def test_production_cannot_skip_protocol(monkeypatch):
    lease.production_mode(True)
    monkeypatch.setattr(lease,'ALLOWED_ACTIONS',frozenset())
    with pytest.raises(lease.ProtocolNotReady): lease.assert_protocol_ready()
