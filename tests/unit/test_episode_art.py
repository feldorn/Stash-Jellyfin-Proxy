"""episode_own_artwork: Infuse draws an Episode with its Season's poster and
its Series' backdrop. Scene-bound series/season ids make both resolve to the
scene's own image while browsing still reaches the real series."""
import asyncio
import json
import sys

import pytest

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.mapping.episode_art import bind_ids, split_bound_id
from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item
from stash_jellyfin_proxy.middleware.episode_art import EpisodeArtMiddleware
from stash_jellyfin_proxy.players import matcher
from stash_jellyfin_proxy.players.profiles import Profile, load_profiles

SCENE = {"id": "5", "title": "T", "files": [{"path": "/x.mp4", "duration": 60}],
         "studio": {"id": "28", "name": "S", "tags": [{"name": "Series"}]},
         "tags": [], "performers": []}


@pytest.fixture(autouse=True)
def _series_tag(monkeypatch):
    monkeypatch.setattr(runtime, "SERIES_TAG", "Series")


@pytest.fixture
def own_art():
    token = matcher.set_current_profile(Profile(
        name="infuse", user_agent_match="Infuse", performer_type="BoxSet",
        poster_format="landscape", episode_own_artwork=True))
    yield
    matcher.reset_current_profile(token)


def test_switch_defaults_on_for_infuse_only():
    p = {x.name: x for x in load_profiles({
        "player.infuse": {"user_agent_match": "Infuse"},
        "player.swiftfin": {"user_agent_match": "Swiftfin"}})}
    assert p["infuse"].episode_own_artwork is True
    assert p["swiftfin"].episode_own_artwork is False
    assert p["default"].episode_own_artwork is False


def test_configured_switch_wins_over_default():
    p = {x.name: x for x in load_profiles({
        "player.infuse": {"user_agent_match": "Infuse", "episode_own_artwork": "false"},
        "player.x": {"user_agent_match": "X", "episode_own_artwork": "true"}})}
    assert p["infuse"].episode_own_artwork is False
    assert p["x"].episode_own_artwork is True


@pytest.mark.parametrize("value,expected", [
    ("series-28s5", ("series-28", "5")),
    ("season-28-0s5", ("season-28-0", "5")),
    ("series-28", ("series-28", None)),
    ("scene-5", ("scene-5", None)),
])
def test_split_bound_id(value, expected):
    assert split_bound_id(value) == expected


def test_bind_ids_only_touches_plain_series_and_season_ids():
    out = bind_ids({"Id": "season-28-0", "SeriesId": "series-28", "Name": "series-28 x",
                    "L": [{"ParentId": "series-28"}, "scene-5", "series-28s7"]}, "5")
    assert out == {"Id": "season-28-0s5", "SeriesId": "series-28s5", "Name": "series-28 x",
                   "L": [{"ParentId": "series-28s5"}, "scene-5", "series-28s7"]}


def test_episode_unchanged_when_off():
    item = format_jellyfin_item(SCENE)
    assert (item["SeriesId"], item["SeasonId"]) == ("series-28", "season-28-0")


def test_episode_outside_its_series_is_bound(own_art):
    item = format_jellyfin_item(SCENE, parent_id="tag-watchlist")
    assert item["Type"] == "Episode"
    assert (item["SeriesId"], item["SeasonId"]) == ("series-28s5", "season-28-0s5")


def test_episode_inside_its_series_keeps_plain_ids(own_art):
    for parent in ("series-28", "season-28-0"):
        assert format_jellyfin_item(SCENE, parent_id=parent)["SeriesId"] == "series-28"


def test_etag_changes_only_with_switch(own_art):
    on = format_jellyfin_item(SCENE)["Etag"]
    token = matcher.set_current_profile(None)
    off = format_jellyfin_item(SCENE)["Etag"]
    matcher.reset_current_profile(token)
    assert on != off


def _call(path, query=b"", body=b'{"Id": "series-28"}', ctype=b"application/json"):
    seen, sent = {}, []

    async def app(scope, receive, send):
        seen.update(path=scope["path"], query=scope["query_string"])
        await send({"type": "http.response.start", "status": 200, "headers": [
            (b"content-type", ctype), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body[:5], "more_body": True})
        await send({"type": "http.response.body", "body": body[5:]})

    async def send(m):
        sent.append(m)

    scope = {"type": "http", "path": path, "query_string": query, "headers": []}
    asyncio.run(EpisodeArtMiddleware(app)(scope, None, send))
    return seen, dict(sent[0]["headers"]), b"".join(m.get("body", b"") for m in sent[1:])


@pytest.mark.parametrize("item,kind", [("season-28-0s5", "Primary"), ("series-28s5", "Backdrop")])
def test_bound_images_resolve_to_the_scene(item, kind):
    seen, _, body = _call(f"/Items/{item}/Images/{kind}", b"tag=img", b"\xff\xd8jpegdata", b"image/jpeg")
    assert seen["path"] == f"/Items/scene-5/Images/{kind}"
    assert body == b"\xff\xd8jpegdata"


def test_bound_browse_reaches_real_series_and_answers_with_bound_ids():
    seen, headers, body = _call("/Shows/series-28s5/Episodes", b"SeasonId=season-28-0s5&Limit=5")
    assert seen == {"path": "/Shows/series-28/Episodes", "query": b"SeasonId=season-28-0&Limit=5"}
    assert json.loads(body) == {"Id": "series-28s5"}
    assert int(headers[b"content-length"]) == len(body)


def test_plain_requests_pass_through_untouched():
    seen, _, body = _call("/Shows/series-28/Episodes", b"a=%20b")
    assert seen == {"path": "/Shows/series-28/Episodes", "query": b"a=%20b"}
    assert body == b'{"Id": "series-28"}'


def test_ids_batch_keeps_two_episodes_of_one_series_apart(monkeypatch):
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from stash_jellyfin_proxy.endpoints import items as items_mod

    async def details(request):
        return JSONResponse({"Id": request.path_params["item_id"], "Type": "Series"})

    monkeypatch.setattr(items_mod, "endpoint_item_details", details)
    request = Request({"type": "http", "method": "GET", "path": "/Items", "headers": [],
                       "query_string": b"Ids=series-28s5,series-28s7,series-9", "path_params": {}})
    body = json.loads(asyncio.run(items_mod.endpoint_items(request)).body)
    assert [i["Id"] for i in body["Items"]] == ["series-28s5", "series-28s7", "series-9"]


def test_app_wires_the_middleware():
    from stash_jellyfin_proxy import app as app_mod
    assert EpisodeArtMiddleware in [m.cls for m in app_mod.middleware]


def test_ui_reads_and_saves_switch(monkeypatch, tmp_path):
    from stash_jellyfin_proxy.ui import api
    cfg = tmp_path / "p.conf"
    cfg.write_text("STASH_URL = x\n", encoding="utf-8")
    monkeypatch.setattr(runtime, "CONFIG_FILE", str(cfg))
    monkeypatch.setattr(runtime, "config_sections", {})
    monkeypatch.setattr(runtime, "PLAYER_PROFILES", [])
    from starlette.requests import Request

    async def receive():
        return {"type": "http.request", "more_body": False, "body": json.dumps(
            {"name": "infuse", "userAgentMatch": "Infuse", "episodeOwnArtwork": True}).encode()}

    asyncio.run(api.ui_api_players_save_profile(Request(
        {"type": "http", "method": "POST", "path": "/", "headers": [], "query_string": b""}, receive)))
    assert "episode_own_artwork = true" in cfg.read_text(encoding="utf-8")
    assert api._profile_dict(runtime.PLAYER_PROFILES[0])["episodeOwnArtwork"] is True
