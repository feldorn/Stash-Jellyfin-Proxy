"""The Roku app calls LCase() on MediaSources[].VideoType without checking
that it exists, so every media source must carry it (issue #41)."""
import asyncio
import json

from starlette.requests import Request

from stash_jellyfin_proxy.endpoints import playback
from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item

SCENE = {
    "id": "7",
    "title": "Example",
    "files": [{"path": "/media/example.mp4", "duration": 60}],
    "captions": [],
}


def test_item_media_source_has_video_type():
    item = format_jellyfin_item(SCENE)
    assert item["MediaSources"][0]["VideoType"] == "VideoFile"


def test_playback_info_media_source_has_video_type(monkeypatch):
    async def fake_query(query, variables=None):
        return {"data": {"findScene": SCENE}}

    monkeypatch.setattr(playback, "stash_query", fake_query)
    request = Request({
        "type": "http", "method": "GET", "path": "/", "headers": [],
        "query_string": b"", "path_params": {"item_id": "scene-7"},
    })
    body = json.loads(asyncio.run(playback.endpoint_playback_info(request)).body)
    assert body["MediaSources"][0]["VideoType"] == "VideoFile"
