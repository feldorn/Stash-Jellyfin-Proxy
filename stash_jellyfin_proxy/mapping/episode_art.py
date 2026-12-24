"""Scene-bound series/season ids (player-profile switch episode_own_artwork).

Infuse draws an Episode with its Season's Primary and its Series' Backdrop,
so outside its series every scene of a SERIES studio shows the studio image.
With the switch on, such an Episode points at `series-<studio>s<scene>` and
`season-<studio>-<n>s<scene>` instead. EpisodeArtMiddleware resolves images
of those ids to the scene and everything else to the real series/season.
"""
import hashlib
import re
from typing import Any, Optional, Tuple

_PLAIN = r"(?:series-\d+|season-\d+-\d+)"
_PLAIN_RE = re.compile(_PLAIN)
_BOUND_RE = re.compile(rf"({_PLAIN})s(\d+)")


def split_bound_id(value: str) -> Tuple[str, Optional[str]]:
    """`series-28s5` -> (`series-28`, `5`); any other id -> (id, None)."""
    m = _BOUND_RE.fullmatch(value)
    return (m.group(1), m.group(2)) if m else (value, None)


def bind_ids(data: Any, scene_id: str) -> Any:
    """Bind every plain series/season id in a JSON-like structure to a scene,
    so a client that asked for a bound id gets matching ids back."""
    if isinstance(data, dict):
        return {k: bind_ids(v, scene_id) for k, v in data.items()}
    if isinstance(data, list):
        return [bind_ids(v, scene_id) for v in data]
    if isinstance(data, str) and _PLAIN_RE.fullmatch(data):
        return f"{data}s{scene_id}"
    return data


def with_season_art(season: dict, newest_scene_id: Any) -> dict:
    """Give a Season tile the picture of its newest scene (in place), so the
    seasons of a studio don't all look alike. The scene is named in the image
    tag, which clients send back with the image request.

    Every season also gets an Etag that follows its picture, as scenes do, so
    clients that check it can tell a cached season is out of date."""
    from stash_jellyfin_proxy.players.matcher import current_profile
    if newest_scene_id and current_profile().episode_own_artwork:
        primary, backdrop = f"p{newest_scene_id}", f"b{newest_scene_id}"
        season["ImageTags"] = {"Primary": primary}
        season["BackdropImageTags"] = [backdrop]
        season["ImageBlurHashes"] = {"Primary": {primary: "000000"}, "Backdrop": {backdrop: "000000"}}
    key = f"{season['Id']}|{season['Name']}|{season['ImageTags']['Primary']}"
    season["Etag"] = hashlib.md5(key.encode()).hexdigest()[:16]
    return season


def season_image_source(item_id: str, tag: Optional[str]) -> str:
    """Item whose image to serve: the scene a season's image tag names."""
    m = re.fullmatch(r"[pb](\d+)", tag or "")
    return f"scene-{m.group(1)}" if m and item_id.startswith(("season-", "fseason-")) else item_id
