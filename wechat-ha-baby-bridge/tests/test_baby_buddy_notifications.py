import asyncio
import json

import pytest

from weixin_ha_bridge.adapters.baby_buddy import FakeBabyBuddyClient
from weixin_ha_bridge.adapters.database import create_schema, make_session_factory
from weixin_ha_bridge.adapters.fake_wechat import FakeWeChatAdapter
from weixin_ha_bridge.application.baby_buddy_notifications import (
    BabyBuddyNotificationPoller,
    RecordCursorStore,
    _duration_seconds,
)
from weixin_ha_bridge.application.notifications import NotificationService


def test_poller_bootstraps_then_notifies_only_new_records(tmp_path):
    asyncio.run(_exercise_poller(tmp_path))


async def _exercise_poller(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'bridge.db'}")
    create_schema(sessions)
    reader = FakeBabyBuddyClient()
    reader.records["feeding"] = [
        {
            "id": 10,
            "amount": "120.00",
            "start": "2026-07-30T08:00:00+08:00",
            "end": "2026-07-30T08:10:00+08:00",
        }
    ]
    adapter = FakeWeChatAdapter()
    state_path = tmp_path / "cursor.json"
    poller = BabyBuddyNotificationPoller(
        reader,
        NotificationService(sessions, adapter),
        "123",
        RecordCursorStore(state_path),
        30,
    )

    assert await poller.poll_once() == 0
    assert adapter.sent == []

    reader.records["feeding"].insert(
        0,
        {
            "id": 11,
            "amount": "90.00",
            "start": "2026-07-30T09:00:00+08:00",
            "end": "2026-07-30T09:05:00+08:00",
        },
    )
    assert await poller.poll_once() == 1
    assert adapter.sent == [
        (
            "123",
            "🍼 新喂奶记录：90.00mL；2026-07-30T09:05:00+08:00",
            "baby-buddy-record:feeding:11",
        )
    ]
    assert json.loads(state_path.read_text())["feeding"] == 11

    assert await poller.poll_once() == 0
    assert len(adapter.sent) == 1


def test_cursor_store_rejects_invalid_state(tmp_path):
    path = tmp_path / "cursor.json"
    path.write_text('{"feeding": -1}')

    with pytest.raises(ValueError, match="invalid"):
        RecordCursorStore(path).load()

    path.write_text("{")
    with pytest.raises(ValueError, match="cannot be read"):
        RecordCursorStore(path).load()


def test_record_templates_and_duration_parsing():
    assert RecordCursorStore.__name__ == "RecordCursorStore"
    assert _duration_seconds("1 01:02:03") == 90123
    assert _duration_seconds(None) == 0
    assert _duration_seconds("bad") == 0
    assert BabyBuddyNotificationPoller._data(
        "diaper", {"wet": True, "solid": True, "time": "now"}
    ) == ("record_diaper", {"detail": "尿湿+便便", "time": "now"})
    assert BabyBuddyNotificationPoller._data("sleep", {"duration": "00:30:00", "end": "now"}) == (
        "record_sleep",
        {"duration": "30", "time": "now"},
    )
    assert BabyBuddyNotificationPoller._data(
        "temperature", {"temperature": "37.2", "time": "now"}
    ) == ("record_temperature", {"temperature": "37.2", "time": "now"})
    assert (
        BabyBuddyNotificationPoller._data("diaper", {"wet": True, "solid": False, "time": "now"})[
            1
        ]["detail"]
        == "尿湿"
    )
    assert (
        BabyBuddyNotificationPoller._data("diaper", {"wet": False, "solid": True, "time": "now"})[
            1
        ]["detail"]
        == "便便"
    )
    assert (
        BabyBuddyNotificationPoller._data("diaper", {"wet": False, "solid": False, "time": "now"})[
            1
        ]["detail"]
        == "其他"
    )


def test_cursor_store_round_trip_and_shutdown(tmp_path):
    store = RecordCursorStore(tmp_path / "cursor.json")
    assert store.load() == {}
    store.save({"feeding": 7})
    assert store.load() == {"feeding": 7}

    poller = BabyBuddyNotificationPoller(
        FakeBabyBuddyClient(),
        NotificationService(
            _new_sessions(tmp_path),
            FakeWeChatAdapter(),
        ),
        "123",
        store,
        0,
    )
    asyncio.run(poller.shutdown())
    assert poller.stop_event.is_set()


@pytest.mark.anyio
async def test_poller_run_recovers_from_transient_failure(tmp_path, monkeypatch):
    poller = BabyBuddyNotificationPoller(
        FakeBabyBuddyClient(),
        NotificationService(_new_sessions(tmp_path), FakeWeChatAdapter()),
        "123",
        RecordCursorStore(tmp_path / "run-cursor.json"),
        1,
    )
    calls = 0

    async def flaky_poll_once():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary outage")
        poller.stop_event.set()
        return 0

    async def timeout_immediately(awaitable, *, timeout):
        del timeout
        awaitable.close()
        raise TimeoutError

    poller.poll_once = flaky_poll_once
    monkeypatch.setattr(asyncio, "wait_for", timeout_immediately)

    await poller.run()

    assert calls == 2


def _new_sessions(tmp_path):
    sessions = make_session_factory(f"sqlite:///{tmp_path / 'extra.db'}")
    create_schema(sessions)
    return sessions
