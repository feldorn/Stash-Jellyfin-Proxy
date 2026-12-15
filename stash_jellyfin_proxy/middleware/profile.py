"""Resolve the player profile once per request and expose it to mapping code.

Pure ASGI (like RequestLoggingMiddleware) so streaming responses are not
wrapped. See players.matcher.current_profile().
"""
from stash_jellyfin_proxy.players.matcher import (
    reset_current_profile,
    resolve_profile,
    set_current_profile,
)


class PlayerProfileMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        ua = ""
        for key, value in scope.get("headers", []):
            if key.lower() == b"user-agent":
                ua = value.decode("latin-1")
                break
        token = set_current_profile(resolve_profile(ua))
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_profile(token)
