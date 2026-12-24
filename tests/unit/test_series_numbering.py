"""SERIES_NUMBER_BY_DATE: series studios without S/E titles get one season
per release year, episodes numbered in release order."""
import asyncio
import json

import pytest
from starlette.requests import Request

from stash_jellyfin_proxy import runtime
from stash_jellyfin_proxy.endpoints import items as items_mod, views
from stash_jellyfin_proxy.mapping import series_numbering as sn
from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item


def _scene(sid, studio, title, date, **kw):
    return {"id": sid, "title": title, "date": date, "files": [], "tags": [], "performers": [],
            "studio": {"id": studio, "name": f"S{studio}", "tags": [{"name": "Series"}]}, **kw}


# Studio 1: no numbered titles. Studio 2: 2 of 3 numbered. Studio 3: 1 of 2.
SCENES = [
    _scene("12", "1", "Later", "2024-05-01"),
    _scene("10", "1", "Tie B", "2024-01-01"),
    _scene("9", "1", "Tie A", "2024-01-01", play_count=1, last_played_at="2025-01-01"),
    _scene("30", "1", "Old import", "2023"),
    _scene("5", "1", "No date", None),
    _scene("20", "2", "X - S3:E4", "2022-01-01"),
    _scene("21", "2", "Y - S3:E5", "2022-02-01"),
    _scene("22", "2", "Extra", "2022-03-01"),
    _scene("40", "3", "Z - S1:E1", "2020-01-01"),
    _scene("41", "3", "Plain", "2020-02-01"),
]


@pytest.fixture
def stash(monkeypatch):
    calls = []

    async def query(q, variables=None, retries=None):
        calls.append(q)
        if "findScenes" not in q:
            if "findStudios" in q:
                return {"data": {"findStudios": {"studios": [{"id": i, "name": f"S{i}"} for i in "123"]}}}
            return {"data": {"findStudio": {"id": "1", "name": "S1"}}}
        sids = (variables or {}).get("sid") or ["1", "2", "3"]
        found = [s for s in SCENES if s["studio"]["id"] in sids]
        found.sort(key=lambda s: (s["date"] or "", int(s["id"])))  # date ASC, as asked for
        return {"data": {"findStudio": {"id": "1", "name": "S1"},
                         "findScenes": {"count": len(found), "scenes": found}}}

    async def tag(_name):
        return "882"

    monkeypatch.setattr("stash_jellyfin_proxy.stash.client.stash_query", query)
    monkeypatch.setattr("stash_jellyfin_proxy.stash.tags.get_or_create_tag", tag)
    monkeypatch.setattr(views, "stash_query", query)
    monkeypatch.setattr(items_mod, "stash_query", query)
    monkeypatch.setattr(runtime, "SERIES_TAG", "Series")
    monkeypatch.setattr(runtime, "SERIES_EPISODE_PATTERNS", r"S(\d+)[:\.]?E(\d+)")
    monkeypatch.setattr(runtime, "SERIES_NUMBER_BY_DATE", True)
    sn.invalidate()
    yield calls
    sn.invalidate()


def _numbers():
    asyncio.run(sn.ensure_index())
    return {s["id"]: sn.episode_numbers(s) for s in SCENES}


def test_default_is_off_and_live_toggle():
    from stash_jellyfin_proxy.ui import api
    assert runtime.SERIES_NUMBER_BY_DATE is False
    assert ("SERIES_NUMBER_BY_DATE", "SERIES_NUMBER_BY_DATE", "bool", False, True) in api._P5B_KEYS


@pytest.mark.parametrize("cfg,want", [
    ({}, False), ({"SERIES_NUMBER_BY_DATE": '"true"'}, True), ({"SERIES_NUMBER_BY_DATE": "false"}, False)])
def test_config_value(cfg, want):
    from stash_jellyfin_proxy.config.bootstrap import _load_series_number_by_date
    assert _load_series_number_by_date(cfg) is want


def test_off_keeps_title_parsing_and_never_queries(stash, monkeypatch):
    monkeypatch.setattr(runtime, "SERIES_NUMBER_BY_DATE", False)
    n = _numbers()
    assert (n["12"], n["20"]) == ((0, 0), (3, 4))
    assert sn.season_label("1", 0) == "Specials"
    assert stash == []


def test_unnumbered_studio_goes_by_release_date(stash):
    n = _numbers()
    # Same day: lower scene id first. Year-only dates count too.
    assert {k: n[k] for k in ("9", "10", "12", "30", "5")} == {
        "9": (2024, 1), "10": (2024, 2), "12": (2024, 3), "30": (2023, 1), "5": (0, 1)}
    assert (sn.season_label("1", 2024), sn.season_label("1", 0)) == ("2024", "Undated")


def test_mostly_numbered_studio_keeps_its_numbers(stash):
    n = _numbers()
    assert (n["20"], n["21"], n["22"]) == ((3, 4), (3, 5), (0, 0))
    assert (sn.season_label("2", 3), sn.season_label("2", 0)) == ("Season 3", "Specials")


def test_half_numbered_is_not_enough(stash):
    n = _numbers()
    assert (n["40"], n["41"]) == ((2020, 1), (2020, 2))


def test_index_is_loaded_once_and_reloaded_for_unknown_scene(stash, monkeypatch):
    _numbers()
    asyncio.run(sn.ensure_index())
    assert sum("findScenes" in c for c in stash) == 1
    new = _scene("99", "1", "Brand new", "2025-01-01")
    assert sn.episode_numbers(new) == (2025, 0)
    monkeypatch.setattr(sn, "_MIN_RELOAD_SECONDS", 0)

    async def reload():
        await sn.ensure_index()
        await asyncio.gather(*sn._tasks)
    asyncio.run(reload())
    assert sum("findScenes" in c for c in stash) == 2


def test_failed_load_falls_back_to_titles(stash, monkeypatch):
    async def broken(*a, **k):
        return {"errors": ["x"], "data": {}}
    monkeypatch.setattr("stash_jellyfin_proxy.stash.client.stash_query", broken)
    n = _numbers()
    assert (n["12"], n["20"]) == ((0, 0), (3, 4))


def test_item_carries_numbers_label_and_new_etag(stash, monkeypatch):
    asyncio.run(sn.ensure_index())
    item = format_jellyfin_item(SCENES[0])
    assert (item["ParentIndexNumber"], item["IndexNumber"]) == (2024, 3)
    assert (item["SeasonId"], item["SeasonName"], item["Name"]) == ("season-1-2024", "2024", "Later")
    monkeypatch.setattr(runtime, "SERIES_NUMBER_BY_DATE", False)
    assert format_jellyfin_item(SCENES[0])["Etag"] != item["Etag"]


def _get(endpoint, query=b"", **path):
    asyncio.run(sn.ensure_index())
    req = Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                   "query_string": query, "path_params": path})
    return json.loads(asyncio.run(endpoint(req)).body)["Items"]


def test_shows_endpoints(stash):
    seasons = _get(views.endpoint_shows_seasons, series_id="series-1")
    assert [(s["Id"], s["Name"], s["ChildCount"]) for s in seasons] == [
        ("season-1-0", "Undated", 1), ("season-1-2023", "2023", 1), ("season-1-2024", "2024", 3)]
    eps = _get(views.endpoint_shows_episodes, b"SeasonId=season-1-2024", series_id="series-1")
    assert [e["Id"] for e in eps] == ["scene-9", "scene-10", "scene-12"]


def test_items_browsing_matches_shows(stash):
    seasons = _get(items_mod.endpoint_items, b"ParentId=series-1")
    assert [s["Id"] for s in seasons] == ["season-1-0", "season-1-2023", "season-1-2024"]
    eps = _get(items_mod.endpoint_items, b"ParentId=season-1-2024")
    assert [e["Id"] for e in eps] == ["scene-9", "scene-10", "scene-12"]
    asyncio.run(sn.ensure_index())
    req = Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                   "query_string": b"", "path_params": {"item_id": "season-1-2024"}})
    assert json.loads(asyncio.run(items_mod.endpoint_item_details(req)).body)["Name"] == "2024"


def test_next_up_follows_release_date(stash):
    asyncio.run(sn.ensure_index())
    items = asyncio.run(views._compute_nextup(5))
    assert [i["Id"] for i in items] == ["scene-10"]


def test_app_loads_index_for_item_requests_only(stash):
    from stash_jellyfin_proxy import app as app_mod
    assert sn.SeriesNumberingMiddleware in [m.cls for m in app_mod.middleware]

    async def inner(scope, receive, send):
        pass
    mw = sn.SeriesNumberingMiddleware(inner)
    asyncio.run(mw({"type": "http", "path": "/Items/scene-1/Images/Primary"}, None, None))
    assert stash == []
    asyncio.run(mw({"type": "http", "path": "/Items/Latest"}, None, None))
    assert any("findScenes" in c for c in stash)


def test_number_in_file_name_still_counts_for_untitled_scene(stash, monkeypatch):
    monkeypatch.setattr(runtime, "SERIES_NUMBER_BY_DATE", False)
    item = format_jellyfin_item(_scene("50", "2", "", "2022-01-01", files=[{"path": "/x/Show S2E7.mp4", "duration": 1}]))
    assert (item["ParentIndexNumber"], item["IndexNumber"]) == (2, 7)


@pytest.fixture
def own_art():
    from stash_jellyfin_proxy.players import matcher
    from stash_jellyfin_proxy.players.profiles import Profile
    token = matcher.set_current_profile(Profile(
        name="infuse", user_agent_match="Infuse", performer_type="BoxSet",
        poster_format="landscape", episode_own_artwork=True))
    yield
    matcher.reset_current_profile(token)


def _tags(items):
    return [(i["ImageTags"]["Primary"], i["BackdropImageTags"]) for i in items]


def _all_season_lists(monkeypatch):
    from stash_jellyfin_proxy.endpoints import folder_series as fs
    from stash_jellyfin_proxy.stash import client
    monkeypatch.setattr(fs, "stash_query", client.stash_query)
    ordered = sorted((s for s in SCENES if s["studio"]["id"] == "1"), key=lambda s: (s["date"] or "", int(s["id"])))

    async def folder_scenes(*_):
        return ordered
    monkeypatch.setattr(fs, "_folder_scenes", folder_scenes)
    return (_get(views.endpoint_shows_seasons, series_id="series-1"),
            _get(items_mod.endpoint_items, b"ParentId=series-1"),
            _get(views.endpoint_shows_seasons, series_id="studio-1"))


def test_seasons_show_their_newest_scene(stash, monkeypatch, own_art):
    want = [("p5", ["b5"]), ("p30", ["b30"]), ("p12", ["b12"])]
    for seasons in _all_season_lists(monkeypatch):
        assert _tags(seasons) == want


def test_seasons_keep_studio_image_without_switch(stash, monkeypatch):
    for seasons in _all_season_lists(monkeypatch):
        assert _tags(seasons) == [("img", ["img"])] * 3


def test_season_detail_matches_its_list_entry(stash, own_art):
    asyncio.run(sn.ensure_index())
    req = Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                   "query_string": b"", "path_params": {"item_id": "season-1-2024"}})
    assert _tags([json.loads(asyncio.run(items_mod.endpoint_item_details(req)).body)]) == [("p12", ["b12"])]


@pytest.mark.parametrize("item,tag,want", [
    ("season-1-2024", "p12", "scene-12"), ("fseason-studio-1-2024", "b12", "scene-12"),
    ("season-1-2024", "img", "season-1-2024"), ("performer-3", "p12", "performer-3"),
    ("season-1-2024", None, "season-1-2024")])
def test_season_image_tag_names_the_scene(item, tag, want):
    from stash_jellyfin_proxy.mapping.episode_art import season_image_source
    assert season_image_source(item, tag) == want


def _etags(monkeypatch):
    return [[s["Etag"] for s in seasons] for seasons in _all_season_lists(monkeypatch)]


def test_season_etag_follows_its_picture(stash, monkeypatch, own_art):
    """A new newest scene changes that season's Etag and no other."""
    before = _etags(monkeypatch)
    assert all(len(set(tags)) == 3 for tags in before)
    assert _etags(monkeypatch) == before
    monkeypatch.setattr("%s.SCENES" % __name__, SCENES + [_scene("60", "1", "New", "2024-06-01")])
    after = _etags(monkeypatch)
    assert [(a[:2] == b[:2], a[2] == b[2]) for a, b in zip(after, before)] == [(True, False)] * 3


def test_season_etag_changes_with_switch(stash, monkeypatch):
    from stash_jellyfin_proxy.mapping.episode_art import with_season_art
    off = with_season_art({"Id": "season-1-2024", "Name": "2024", "ImageTags": {"Primary": "img"}}, "12")
    assert off["Etag"] and off["ImageTags"] == {"Primary": "img"}


def test_season_detail_has_the_etag_of_its_list_entry(stash, own_art):
    listed = _get(views.endpoint_shows_seasons, series_id="series-1")[-1]
    req = Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                   "query_string": b"", "path_params": {"item_id": listed["Id"]}})
    assert json.loads(asyncio.run(items_mod.endpoint_item_details(req)).body)["Etag"] == listed["Etag"]
