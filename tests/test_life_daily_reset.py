from datetime import datetime, timedelta, timezone

import pytest

from mm_assist.life_plan import controller
from mm_assist.life_plan.types import LifeSnapshot, PlanItem

TZ = timezone(timedelta(hours=8))
RESET = datetime(2026, 12, 8, 6, tzinfo=TZ).timestamp()


@pytest.fixture
def running(monkeypatch):
    controller.reset_controller_for_tests()
    old = PlanItem("p1", "feed", "old day")
    state = controller.LifeController(running=True, life_started_at=RESET - 3600,
        snapshot=LifeSnapshot(ok=True, taken_at=RESET - 10), queue=[old], current=old)
    monkeypatch.setattr(controller, "_STATE", state)
    monkeypatch.setattr(controller.execution_records, "interrupt_current", lambda: None)
    monkeypatch.setattr(controller, "_update_gather_yields", lambda *_: None)
    yield state
    controller.reset_controller_for_tests()


def test_reset_uses_taiwan_day():
    assert controller._latest_daily_reset(RESET - 1) == RESET - 86400
    assert controller._latest_daily_reset(RESET) == RESET


def test_crossing_reset_discards_only_unissued_plan_and_refreshes(monkeypatch, running):
    calls = []
    def read(**kwargs):
        calls.append(kwargs)
        return LifeSnapshot(ok=True, taken_at=kwargs["now"])
    monkeypatch.setattr(controller, "take_snapshot", read)
    monkeypatch.setattr(controller, "_top_up", lambda *args: None)
    assert controller.tick_facility_progress(now=RESET - 1).current == running.current
    after = controller.tick_facility_progress(now=RESET + 1)
    assert after.current is None and not after.queue
    assert after.snapshot.taken_at == RESET + 1 and after.life_started_at == running.life_started_at
    assert len(calls) == 1
    controller.tick_facility_progress(now=RESET + 20)
    assert len(calls) == 1


@pytest.mark.parametrize("reserved", ["paused", "gather"])
def test_reset_does_not_override_pause_or_inflight_gather(monkeypatch, running, reserved):
    monkeypatch.setattr(controller, "take_snapshot", lambda **k: pytest.fail("ran during pause/action"))
    if reserved == "paused":
        running.paused = True
    else:
        running.gather_pending_id = running.current.id
    after = controller.tick_facility_progress(now=RESET)
    assert after.queue and after.refresh_after == 0


def test_stale_post_reset_result_cannot_dispatch(monkeypatch, running):
    monkeypatch.setattr(controller, "take_snapshot", lambda **k: LifeSnapshot(ok=True, taken_at=RESET - 1))
    after = controller.tick_facility_progress(now=RESET + 1)
    assert not after.queue and after.refresh_requested and not after.snapshot.ok

