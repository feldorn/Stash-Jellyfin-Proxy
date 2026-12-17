"""/Items?Ids=... must only send scene ids to Stash's findScene."""
import asyncio
import json

from starlette.requests import Request

from stash_jellyfin_proxy.endpoints import items as items_mod


def _request(ids: str):
    return Request({"type": "http", "method": "GET", "path": "/Items",
                    "query_string": f"Ids={ids}".encode(),
                    "headers": [], "path_params": {}})


def test_ids_routes_scene_and_non_scene_ids(monkeypatch):
    scene_ids = []

    async def fake_query(query, variables=None):
        if "FindScene" in query:
            scene_ids.append(variables["id"])
            return {"data": {"findScene": None}}
        return {"data": {}}

    async def fake_details(req):
        iid = req.path_params["item_id"]
        return items_mod.JSONResponse({"Id": iid, "Name": "x"})

    async def no_genres():
        return set()

    monkeypatch.setattr(items_mod, "stash_query", fake_query)
    monkeypatch.setattr(items_mod, "endpoint_item_details", fake_details)
    import stash_jellyfin_proxy.mapping.genre as genre
    monkeypatch.setattr(genre, "genre_allowed_names", no_genres)

    resp = asyncio.run(items_mod.endpoint_items(_request("scene-7,8,series-19,unknown,folder,tagitem-3")))
    body = json.loads(resp.body)
    assert scene_ids == ["7", "8"]
    assert [i["Id"] for i in body["Items"]] == ["series-19", "tagitem-3"]


def test_item_details_rejects_non_numeric_ids(monkeypatch):
    async def fail_query(query, variables=None):
        raise AssertionError("Stash must not be queried")

    async def no_genres():
        return set()

    monkeypatch.setattr(items_mod, "stash_query", fail_query)
    import stash_jellyfin_proxy.mapping.genre as genre
    monkeypatch.setattr(genre, "genre_allowed_names", no_genres)
    req = Request({"type": "http", "method": "GET", "path": "/Items/unknown",
                   "query_string": b"", "headers": [], "path_params": {"item_id": "unknown"}})
    resp = asyncio.run(items_mod.endpoint_item_details(req))
    assert resp.status_code == 404
