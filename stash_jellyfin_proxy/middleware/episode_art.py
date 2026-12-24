"""Resolve scene-bound series/season ids (see mapping/episode_art.py).

Images of a bound id are the scene's own; any other request reaches the real
series/season, and ids in its JSON answer are bound again so the client can
match them. Independent of the profile switch, so ids a client has cached
keep working after it is turned off. Pure ASGI: responses to requests without
a bound id are never buffered.
"""
import json
import re

from stash_jellyfin_proxy.mapping.episode_art import bind_ids, split_bound_id


class EpisodeArtMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        scene_id = None
        is_image = False
        segments = scope["path"].split("/")
        for i, segment in enumerate(segments):
            plain, bound = split_bound_id(segment)
            if bound:
                scene_id = bound
                is_image = segments[i + 1:i + 2] == ["Images"]
                segments[i] = f"scene-{bound}" if is_image else plain

        def unbind(m):
            nonlocal scene_id
            plain, bound = split_bound_id(m.group(2).decode("latin-1"))
            # Ids= may mix ids of several scenes; endpoint_items splits those.
            if not bound or m.group(1).lower() == b"ids":
                return m.group(0)
            scene_id = scene_id or bound
            return m.group(1) + b"=" + plain.encode("latin-1")

        query = re.sub(rb"([^&=]+)=([^&]*)", unbind, scope.get("query_string", b""))

        if scene_id is None:
            await self.app(scope, receive, send)
            return
        scope = {**scope, "path": "/".join(segments), "query_string": query}
        if is_image:
            await self.app(scope, receive, send)
            return

        start = None
        body = b""

        async def send_bound(message):
            nonlocal start, body
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                if (headers.get(b"content-type", b"").startswith(b"application/json")
                        and b"content-encoding" not in headers):
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                body += message.get("body", b"")
                if message.get("more_body"):
                    return
                try:
                    body = json.dumps(
                        bind_ids(json.loads(body), scene_id),
                        ensure_ascii=False, separators=(",", ":"),
                    ).encode("utf-8")
                except ValueError:
                    pass  # empty or invalid JSON: pass on as it is
                headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        await self.app(scope, receive, send_bound)
