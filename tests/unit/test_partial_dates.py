"""Stash allows dates of only a year or year and month. Clients get full
timestamps: Infuse rejects the whole item over one malformed date."""
import asyncio
from datetime import datetime

import pytest

from stash_jellyfin_proxy.endpoints import items as items_mod
from stash_jellyfin_proxy.mapping.scene import format_jellyfin_item

CASES = [("2024", "2024-01-01"), ("2024-06", "2024-06-01"), ("2024-06-15", "2024-06-15")]


def _check(value, day):
    assert value == f"{day}T00:00:00.0000000Z"
    datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")


@pytest.mark.parametrize("date,day", CASES)
def test_studio_dates(monkeypatch, date, day):
    async def query(q, variables=None, retries=None):
        scenes = {"scenes": [{"date": date}]}
        return {"data": {"findStudio": {"id": "1", "name": "S", "scene_count": 1},
                         "earliest": scenes, "latest": scenes}}
    monkeypatch.setattr(items_mod, "stash_query", query)
    packet = asyncio.run(items_mod._fetch_studio_packet("1"))
    assert packet["ProductionYear"] == 2024
    _check(packet["PremiereDate"], day)
    _check(packet["EndDate"], day)


@pytest.mark.parametrize("date,day", CASES)
def test_performer_dates(monkeypatch, date, day):
    async def query(q, variables=None, retries=None):
        return {"data": {"findPerformer": {"id": "1", "name": "P", "birthdate": date, "death_date": date}}}
    monkeypatch.setattr(items_mod, "stash_query", query)
    packet = asyncio.run(items_mod._fetch_performer_packet("1"))
    _check(packet["PremiereDate"], day)
    _check(packet["EndDate"], day)


@pytest.mark.parametrize("date,day", CASES)
def test_scene_date(date, day):
    item = format_jellyfin_item({"id": "1", "title": "T", "date": date, "files": []})
    _check(item["PremiereDate"], day)
