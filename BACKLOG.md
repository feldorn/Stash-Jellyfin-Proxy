# Future Additions

Backlog of scoped-but-not-yet-built features. Each entry includes what,
why, rough cost, and any known caveats so we don't relitigate the same
decision every time it comes up in conversation.

Items live here until they're either (a) promoted into a phase / sprint
and executed, or (b) explicitly declined and moved to an "Abandoned"
section below.

---

## Bundle `jellyfin-web` to support the official Jellyfin mobile apps

**Status:** deferred (2026-04-24). Current stance: this server only
works with a dedicated Jellyfin-compatible *media player* — Swiftfin,
Infuse, or SenPlayer. Official Jellyfin iOS / iPadOS / Android apps are
intentionally unsupported because they load the server's web UI in a
WebView rather than using the Jellyfin API directly.

**What:** the official Jellyfin mobile apps are WebView wrappers. After
validating a server via `/System/Info/Public`, they open a WebView
pointed at the server's root URL and expect `/web/index.html` to serve
the Jellyfin web client. We don't ship that bundle, so the WebView
renders whatever HTML we return at `/` — currently the small landing
page from `endpoints/system.py::endpoint_root()`.

**Why it's not a redirect fix:** the apps aren't "looking for identity at
`/`"; they're loading `/` as a web surface. Nothing short of actually
serving a Jellyfin-compatible web bundle at `/web/*` will make the app
behave like it's connected to a real Jellyfin server.

**Implementation sketch:**
1. Multi-stage `build_docker/Dockerfile`: copy `/jellyfin/jellyfin-web/`
   out of the official `jellyfin/jellyfin:latest` image into our image
   at `/app/web/`. (Already working in `Dockerfile.jfweb` for the dev
   stack — the main Dockerfile would mirror it.)
2. Starlette mount `/web/*` as a `StaticFiles` app rooted at `/app/web/`.
3. Override `/web/config.json` with a dynamic handler that synthesizes
   `{servers: [derive_local_address(request)], multiserver: false}`
   so new sessions land on this proxy automatically.
4. Change `endpoint_root` to `RedirectResponse("/web/index.html")`
   — matches real Jellyfin's root behaviour.

**Cost:**
- Image size: ~50 MB increase from the web bundle.
- Dockerfile change is small (the extract pattern already exists).
- No new Python dependencies; Starlette's StaticFiles is already there.

**Caveats:**
- `jellyfin-web` hits API endpoints Infuse / Swiftfin / SenPlayer never
  touch: admin dashboard, live TV, metadata editor, scheduled tasks,
  playback queue manipulation, session/socket orchestration, quick
  connect. Most will 404 or return empty — acceptable for the browse +
  play surface, user-visible for the admin surfaces. Each one is a
  potential follow-up stub.
- Pin the `jellyfin/jellyfin` version used in the extract stage so
  upstream changes don't silently break our bundle.

---

## Count a play by time watched, not by stop position

**Status:** low priority (logged 2026-12-14, found while checking v7.5.0
on prod). No user report.

**What:** on `/Sessions/Playing/Stopped`, `endpoints/views.py::endpoint_sessions`
records a play (`sceneAddPlay`) only when the *stop position* is
≥ 30 s (`MIN_PLAY_SECONDS`), or marks it played when the position is past 90%.
If the user watches for a while, rewinds to the start and then stops, no
play is recorded. Example: scene-18 in Infuse, about 2 minutes watched, then rewound
to 0:01 and stopped. Only the resume position (0.75 s) was saved;
`play_count` stayed 0 and `last_played_at` stayed empty.

**Fix sketch:** base `watched_meaningfully` on the session's accumulated
watched time instead of `position_seconds`. The proxy already tracks it
for `playDuration` (`_consume_watched_delta` / the active-stream entry);
it needs a per-session total, because the delta resets on each
Progress report. Keep the position check as a fallback for clients that
send no Progress reports. The 90% auto-mark-played rule stays
position-based.

**Caveats:** this changes when plays are recorded, so the Last Played
sort and Play Count shift slightly for sessions that end near the start.
It must stay behind `WATCH_STATE_WRITE_PLAYS` (`_record_play` already
handles that). Add a unit test next to `tests/unit/test_watch_state_writes.py`.

---

## Abandoned

*(none yet)*
