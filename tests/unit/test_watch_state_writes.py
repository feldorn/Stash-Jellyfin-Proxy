"""Watch-state write toggles in the scrobble receiver (POST /Sessions/Playing/*)."""
import asyncio
import json
import time

import pytest
from starlette.requests import Request

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import views
from stash_jellyfin_proxy.state import streams as _streams

ITEM = "scene-7"
TICKS = 10_000_000


def _request(path: str, body: dict):
    payload = json.dumps(body).encode()

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request({"type": "http", "method": "POST", "path": path, "query_string": b"",
                    "headers": [(b"content-type", b"application/json")]}, receive)


@pytest.fixture
def calls(monkeypatch):
    recorded = []

    async def fake_query(query, variables=None):
        recorded.append((query, variables or {}))
        if "sceneAddPlay" in query:
            return {"data": {"sceneAddPlay": {"count": 1}}}
        return {"data": {}}

    async def fake_title(_item_id):
        return "Test scene"

    monkeypatch.setattr(views, "stash_query", fake_query)
    monkeypatch.setattr(views, "get_scene_title", fake_title)
    for key in runtime.WATCH_STATE_KEYS:
        monkeypatch.setattr(runtime, key, True)
    monkeypatch.setitem(_streams._active_streams, ITEM,
                        {"title": "Test scene", "started": time.time() - 20})
    return recorded


def _progress(position_s: float):
    asyncio.run(views.endpoint_sessions(_request(
        "/Sessions/Playing/Progress", {"ItemId": ITEM, "PositionTicks": int(position_s * TICKS)})))


def _stopped(position_s: float, runtime_s: float = 100.0):
    asyncio.run(views.endpoint_sessions(_request(
        "/Sessions/Playing/Stopped",
        {"ItemId": ITEM, "PositionTicks": int(position_s * TICKS), "RunTimeTicks": int(runtime_s * TICKS)})))


def _saves(recorded):
    return [v for q, v in recorded if "sceneSaveActivity" in q]


def _plays(recorded):
    return [v for q, v in recorded if "sceneAddPlay" in q]


def test_progress_all_on_unchanged(calls):
    _progress(50)
    (save,) = _saves(calls)
    assert save["resume_time"] == 50.0
    assert save["playDuration"] is not None


def test_progress_resume_off(calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_RESUME", False)
    _progress(50)
    (save,) = _saves(calls)
    assert save["resume_time"] is None
    assert save["playDuration"] is not None


def test_progress_both_off_no_call(calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_RESUME", False)
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_PLAYS", False)
    _progress(50)
    assert calls == []


def test_stopped_complete_plays_off(calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_PLAYS", False)
    _stopped(95)
    assert _plays(calls) == []
    (save,) = _saves(calls)
    assert save["resume_time"] == 0
    assert save["playDuration"] is None


def test_stopped_partial_resume_off(calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_RESUME", False)
    _stopped(40)
    assert len(_plays(calls)) == 1
    (save,) = _saves(calls)
    assert save["resume_time"] is None


def test_stopped_all_writes_off_no_stash_calls_stream_cleared(calls, monkeypatch):
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_RESUME", False)
    monkeypatch.setattr(runtime, "WATCH_STATE_WRITE_PLAYS", False)
    _stopped(40, runtime_s=0)  # runtime 0 would normally trigger a duration lookup
    assert calls == []
    assert ITEM not in _streams._active_streams
