"""A scene's Primary and Backdrop are different renderings when the Primary
isn't portrait-cropped (episodes, landscape profiles), so neither may be
served from the other's cache entry, whichever is requested first."""
import asyncio

import pytest
from starlette.requests import Request

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import images

RAW = b"raw" * 1000  # tiny images are treated as missing art
EXPECTED = {"Primary": RAW, "Backdrop": b"fitted"}


def _get(kind):
    req = Request({"type": "http", "method": "GET", "path": f"/Items/scene-5/Images/{kind}",
                   "query_string": b"", "headers": [], "path_params": {"item_id": "scene-5"}})
    return asyncio.run(images.endpoint_image(req)).body


@pytest.mark.parametrize("is_episode", [True, False])
@pytest.mark.parametrize("order", [("Primary", "Backdrop"), ("Backdrop", "Primary")])
def test_primary_and_backdrop_do_not_share_cache(monkeypatch, is_episode, order):
    async def fetch(url, **kwargs):
        return RAW, "image/jpeg", {}
    monkeypatch.setattr(images, "fetch_from_stash", fetch)
    monkeypatch.setattr(images, "fit_to_landscape", lambda data: (b"fitted", "image/jpeg"))
    monkeypatch.setattr(images, "scene_poster_format", lambda request: "landscape")
    monkeypatch.setattr(images, "PILLOW_AVAILABLE", True)
    monkeypatch.setattr(runtime, "ENABLE_IMAGE_RESIZE", True)
    monkeypatch.setattr(runtime, "IMAGE_CACHE_MAX_SIZE", 10)
    monkeypatch.setattr(runtime, "IMAGE_CACHE", {})
    monkeypatch.setattr(runtime, "SERIES_SCENE_CACHE", {"5": is_episode})
    for kind in order + order:
        assert _get(kind) == EXPECTED[kind], kind
