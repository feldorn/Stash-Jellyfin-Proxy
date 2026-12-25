# Stash-Jellyfin Proxy

**Version 7.9.2**

A Python proxy server that lets Jellyfin-compatible media players browse and stream a [Stash](https://stashapp.cc/) library by emulating the Jellyfin HTTP API.

## Supported Clients

The proxy is designed for **dedicated Jellyfin-compatible media players**. The official Jellyfin iOS / iPadOS / Android apps are intentionally unsupported — they load the server's web UI in a WebView and require a `jellyfin-web` bundle the proxy doesn't ship.

| Client     | Platform           | Status            |
|------------|--------------------|-------------------|
| Infuse     | iOS / tvOS / macOS | Fully supported   |
| Swiftfin   | iOS / tvOS         | Fully supported   |
| SenPlayer  | iOS                | Fully supported   |
| Other Jellyfin-compatible third-party players | Various | May work; untested |

Per-client behavior (poster aspect, performer item type, library `CollectionType` for Series) is selected automatically by User-Agent and is fully configurable via the **Players** tab in the Web UI.

## Features

### Library
- **Full Stash integration**: Scenes, Performers, Studios, Groups, Tags
- **Series detection**: studios tagged with `SERIES_TAG` (default `Series`) become a `Shows` library — Swiftfin renders native Series → Season → Episode navigation; other clients see a regular collection of "shows" (configurable per-profile)
- **Playlists**: full create / rename / add / remove / delete from clients that expose playlist UI (Infuse, Jellyfin web). Backed by a Stash parent tag (`PLAYLIST_PARENT_TAG`, default `Playlists`) — each child tag is one playlist, its tagged scenes are its items. Swiftfin gets a read-only `BoxSet`-shaped view (its UI doesn't render the native Playlist type); SenPlayer sees each playlist as a one-season show so Next/Previous work. Playlist order is persisted in `playlist_order.json` beside the config
- **Tag-based libraries** (`TAG_GROUPS`): any Stash tag can become a top-level browsable folder
- **Saved Filters**: browse your Stash saved filters as folders, with sort parameters translated to GraphQL
- **Configurable Genres**: three modes for what shows up under "Genres" — every tag (`all_tags`), only descendants of a parent tag (`parent_tag`, default), or the top-N by scene count (`top_n`)
- **Filter panel** (Swiftfin): Years, Genres, Tags, Liked, Played — with hierarchy-aware tag filtering (depth: -1) and AND/OR genre logic
- **Per-library default sort**: separate defaults for Scenes / Studios / Performers / Groups / Tag Groups / Saved Filters when the client doesn't specify one

### Playback
- **Direct streaming** via async `httpx` with byte-range forwarding — no buffering layer
- **Subtitles**: SRT and VTT delivered from Stash captions
- **Rich metadata**: codec details, resolution, bitrate, frame rate, channel layout, container, video type
- **Play / resume / watched sync**: read from and written back to Stash. Scenes >90% watched are auto-marked played; otherwise resume position is saved. Each direction can be switched off per area (see [Watch state](#watch-state))

### Imagery
- **Aspect-aware image endpoint**: real portrait crops with configurable anchor (`POSTER_CROP_ANCHOR`); landscape sources are padded or cropped to the requested aspect rather than squashed
- **Per-client poster format**: each player profile picks portrait vs landscape posters and the performer item type (`Person` vs custom)
- **Library tiles**: scene-screenshot tiles with a 50% dim + label overlay; the same composite is applied to TAG_GROUPS folders
- **Studio logo fallback**: scenes inside SERIES studios prefer the parent studio's logo over the scene screenshot
- **Cache-busting `ImageTag`**: per-process tag rotation forces native clients (which key images by `(ItemId, ImageTag)`) to refresh on restart

### Home / Hero / Banner
- **Configurable hero source**: `recent` / `random` / `favorites` / `top_rated` / `recently_watched`
- **SenPlayer banner**: random scenes (with screenshots) drive SenPlayer's rotating home banner — choose a `recent` or `tag`-based pool

### Favorites
- **Scenes** and **Groups**: tag-based via `FAVORITE_TAG` (auto-created in Stash on first toggle, case-insensitive match against existing tags). `movieUpdate` mutation under the hood for groups.
- **Performers**: native Stash `favorite` boolean
- **Studios**: `studioUpdate` mutation
- **Series** (SERIES-tagged studios): the studio's native `favorite` flag
- **Tags**: native Stash tag `favorite` flag (`tagUpdate`)
- **Favorites screen** (Infuse asks once per type): Movies = favorite scenes that aren't series episodes, Episodes = favorite series scenes, Series = favorite SERIES studios, Collections = favorite tags (plumbing tags like `FAVORITE_TAG`, `SERIES_TAG` and `TAG_GROUPS` left out), People = favorite performers.
- All favorite toggles return a full `UserItemDataDto` so client UI reconciles correctly without a navigation round-trip.

### Web UI (port 8097)
9-tab configuration dashboard — every config key is reachable in the UI, no more hand-editing the conf file:

- **Dashboard** — proxy + Stash status, active streams, lifetime stats, recent log tail
- **Connection** — Stash URL / API key / GraphQL path / TLS, client credentials, with a live Test Connection probe
- **Libraries** — TAG_GROUPS, LATEST_GROUPS, Genres mode, Series detection (with regex tester for episode parsing)
- **Players** — live User-Agent feed of recent clients + a profile editor for per-client image policy
- **Playback** — hero source, default sort per library, banner mode
- **Watch State** — what watch progress is read from / written to Stash
- **Search** — scope toggles (scenes / performers / studios / groups), filter panel limits and logic
- **System** — server identity, performance (timeouts, page sizes, image cache size), logging, security (auth + IP banning), restart control
- **Logs** — filterable viewer with download and Copy button

### Operations
- **Hot config reload** via SIGHUP — Web UI saves rewrite the conf file in place and reload without dropping connections
- **v1 → v2 config migration** runs once on startup; old configs are auto-upgraded with a UI banner summarizing what changed
- **IP banning** for failed auth attempts (configurable threshold + rolling window)
- **Stream tracking** — every active stream visible in the Dashboard
- **Persisted stats** — proxy_stats.json tracks lifetime counts across restarts
- **Docker** — single image with PUID/PGID + TZ; published to GHCR on every `main` push

## Quick Start

### Standalone

Requires **Python 3.10+**.

```bash
pip install hypercorn starlette httpx Pillow setproctitle
python -m stash_jellyfin_proxy
```

Or, after `pip install -e .`:

```bash
stash-jellyfin-proxy
```

Then:

1. Open the Web UI at `http://localhost:8097`
2. Fill in `STASH_URL`, `STASH_API_KEY`, `SJS_USER`, `SJS_PASSWORD` on the Connection tab
3. Add the server in your Jellyfin client at `http://your-server:8096`

### Docker

```bash
docker run -d \
  --name stash-jellyfin-proxy \
  -p 8096:8096 \
  -p 8097:8097 \
  -v /path/to/config:/config \
  -e PUID=1000 \
  -e PGID=1000 \
  -e TZ=America/New_York \
  ghcr.io/feldorn/stash-jellyfin-proxy:latest
```

Image entrypoint runs `python -m stash_jellyfin_proxy` against `/config/stash_jellyfin_proxy.conf`.

## Configuration

`stash_jellyfin_proxy.conf` location: working directory by default, or set via `CONFIG_FILE` env var or `--config /path/to.conf`. The Web UI rewrites this file in place.

The full list lives in the conf file and the Web UI; the most common keys:

### Connection
| Key | Default | Description |
|---|---|---|
| `STASH_URL` | `http://localhost:9999` | Stash server URL |
| `STASH_API_KEY` | *(required)* | from Stash → Settings → Security |
| `STASH_GRAPHQL_PATH` | `/graphql` | use `/graphql-local` if Stash sits behind a SWAG reverse proxy |
| `STASH_VERIFY_TLS` | `false` | set `true` if Stash has a real cert |
| `SJS_USER` / `SJS_PASSWORD` | *(required)* | client login |
| `PROXY_PORT` | `8096` | Jellyfin API port |
| `UI_PORT` | `8097` | Web UI port (`0` to disable) |

### Library
| Key | Default | Description |
|---|---|---|
| `TAG_GROUPS` | empty | comma-separated tags shown as top-level folders |
| `LATEST_GROUPS` | `Scenes` | which folders feed Infuse "Recently Added": `Scenes`, `Studios`, `Performers`, `Groups`, `Tags`, `Series` or a `TAG_GROUPS` entry; empty = all |
| `FAVORITE_TAG` | empty | tag used for scene + group favorites (e.g. `Favorite`) |
| `SERIES_TAG` | `Series` | studios tagged with this become Series libraries |
| `SERIES_EPISODE_PATTERNS` | empty | newline-separated regex chain for parsing `S##E##` from titles |
| `SERIES_NUMBER_BY_DATE` | `false` | series studios where at most half of the titles match a pattern get one season per release year, episodes numbered in release order (undated scenes: season "Undated"). Next Up follows the same order. Adding an older scene shifts the numbers after it; watch state is not affected |
| `PLAYLIST_PARENT_TAG` | `Playlists` | parent tag whose direct children become Jellyfin playlists. Empty disables the feature |
| `ENABLE_FILTERS` | `true` | show Saved Filters folder |
| `ENABLE_TAG_FILTERS` | `false` | show Tags root folder |
| `ENABLE_ALL_TAGS` | `false` | include "All Tags" subfolder (slow with many tags) |

### Genres / Filter panel
| Key | Default | Description |
|---|---|---|
| `GENRE_MODE` | `parent_tag` | `all_tags` / `parent_tag` / `top_n` |
| `GENRE_PARENT_TAG` | `GENRE` | parent tag whose descendants become Genres |
| `GENRE_TOP_N` | `25` | for `top_n` mode |
| `FILTER_TAGS_MAX` | `50` | max entries per dimension in `/Items/Filters` |
| `GENRE_FILTER_LOGIC` | `AND` | `AND` (INCLUDES_ALL) or `OR` (INCLUDES) |
| `FILTER_TAGS_WALK_HIERARCHY` | `true` | a selected tag also matches its descendants |

### Search scope
| Key | Default |
|---|---|
| `SEARCH_INCLUDE_SCENES` / `_PERFORMERS` / `_STUDIOS` / `_GROUPS` | all `true` |

### Watch state
Controls whether watch progress flows Stash → players (read) and players → Stash (write). All default to `true` (full sync). Read toggles only change what players see — Stash itself is never modified by them.

| Key | Default | When `false` |
|---|---|---|
| `WATCH_STATE_READ_PLAYED` | `true` | every scene is reported unwatched (no played flag, play count, last-played date) |
| `WATCH_STATE_READ_PROGRESS` | `true` | no resume position — every scene starts from the beginning |
| `WATCH_STATE_READ_RESUME` | `true` | Continue Watching row is empty |
| `WATCH_STATE_READ_RECENT` | `true` | `HERO_SOURCE = recently_watched` falls back to `recent` |
| `WATCH_STATE_READ_NEXTUP` | `true` | Next Up row is empty |
| `WATCH_STATE_READ_FILTERS` | `true` | "Played" filter matches nothing, "Unplayed" matches everything; sorting by play count / date played uses the default sort |
| `WATCH_STATE_WRITE_RESUME` | `true` | resume position is not saved to Stash |
| `WATCH_STATE_WRITE_PLAYS` | `true` | no plays, play duration or auto-mark-played are recorded |
| `WATCH_STATE_WRITE_MANUAL` | `true` | "Mark as played/unplayed" from players is not applied to Stash |

Mixing directions is allowed: e.g. read on + write off means a scene marked played in a player shows as unwatched again on the next refresh. Some players (Infuse) cache watch state until the library is refreshed.

### Hero / banner
| Key | Default | Description |
|---|---|---|
| `HERO_SOURCE` | `recent` | `recent` / `random` / `favorites` / `top_rated` / `recently_watched` |
| `HERO_MIN_RATING` | `75` | minimum `rating100` for `top_rated` mode |
| `BANNER_MODE` | `recent` | SenPlayer banner pool: `recent` or `tag` |
| `BANNER_POOL_SIZE` | `200` | size of the random pool in `recent` mode |
| `BANNER_TAGS` | empty | comma-separated tags for `tag` mode |

### Per-library default sort
| Key | Default |
|---|---|
| `SCENES_DEFAULT_SORT` | `DateCreated` |
| `STUDIOS_DEFAULT_SORT` | `SortName` |
| `PERFORMERS_DEFAULT_SORT` | `SortName` |
| `GROUPS_DEFAULT_SORT` | `SortName` |
| `TAG_GROUPS_DEFAULT_SORT` | `PlayCount` |
| `SAVED_FILTERS_DEFAULT_SORT` | `PlayCount` |

### Image / metadata policy
| Key | Default | Description |
|---|---|---|
| `POSTER_CROP_ANCHOR` | `center` | crop anchor for portrait conversion |
| `OFFICIAL_RATING` | `NC-17` | string reported as `OfficialRating` |
| `SORT_STRIP_ARTICLES` | `The, A, An` | leading articles stripped for `SortName` |
| `ENABLE_IMAGE_RESIZE` | `true` | requires Pillow (always installed) |
| `IMAGE_CACHE_MAX_SIZE` | `100` | Pillow output cache entries |

### Player profiles
Per-client behavior is configured in INI-style `[player.<name>]` sections of the conf file (or via the Players tab in the Web UI). Each profile matches against User-Agent (substring, first-win, with a default fallback) and sets:

```
[player.swiftfin]
ua_match = Swiftfin
performer_item_type = Person
scene_poster_format = portrait
series_collection_type = tvshows
```

Playlist and folder shape can also be set per profile:

| Key | Default | Effect |
|---|---|---|
| `playlist_native` | on (off for Swiftfin / SenPlayer) | Native `Playlist` type with full create/edit UI; otherwise a `BoxSet` folder |
| `playlist_as_series` | on for SenPlayer | Each playlist is a one-season Series whose Episodes are its scenes, in playlist order |
| `folders_as_series` | on for SenPlayer | Each Studio is a Series with one Season per scene year, Episodes in date order |
| `cast_studio` | off | Adds the scene's studio to Cast & Crew; tapping it lists the studio's scenes |
| `cast_tags` | off | Adds the scene's genre tags (per `GENRE_MODE`) to Cast & Crew; tapping one lists its scenes |
| `episode_own_artwork` | on for Infuse | Episodes listed outside their series show their own picture instead of the studio's; seasons show their newest scene |

The Players tab exposes these as **Playlist Display** (native / folder / series), **Show Studio folders as series**, **Show studio / tags in Cast & Crew**, and **Show episodes and seasons with their own picture**.

`cast_studio` / `cast_tags` exist for Infuse, which shows a scene's studio and genres only as plain text but follows Cast & Crew entries: the proxy appends them after the performers (Ids `studio-<id>` / `tagitem-<id>`), and `/Items?PersonIds=` resolves those ids to the studio's or tag's scenes. Which tags appear follows the Genre settings, so the list matches the genres Infuse shows under the title. Other clients would list these entries as people, so leave the switches off for them.

`episode_own_artwork` exists for Infuse too: it draws an Episode with its season's poster and its series' backdrop, so scenes of a `SERIES_TAG` studio show the studio image in Recently Added, tag lists and on the detail screen. With the switch on, such an episode carries scene-bound ids (`series-<studio>s<scene>`, `season-<studio>-<n>s<scene>`): their images are the scene's, everything else resolves to the real series. A client that indexes the whole library (Infuse in Library Mode, untested) may list these as separate shows; turn the switch off there.

Unique UAs are logged to `<LOG_DIR>/ua_log.json` and surfaced in the Web UI for one-click profile creation.

### Performance / Logging / Security
| Key | Default |
|---|---|
| `STASH_TIMEOUT` / `STASH_RETRIES` | `30` / `3` |
| `DEFAULT_PAGE_SIZE` / `MAX_PAGE_SIZE` | `50` / `200` |
| `LOG_DIR` / `LOG_FILE` / `LOG_LEVEL` | `.` / `stash_jellyfin_proxy.log` / `INFO` |
| `LOG_MAX_SIZE_MB` / `LOG_BACKUP_COUNT` | `10` / `3` |
| `REQUIRE_AUTH_FOR_CONFIG` | `false` |
| `BAN_THRESHOLD` / `BAN_WINDOW_MINUTES` | `10` / `15` |
| `JELLYFIN_VERSION` | `10.11.0` |

Settings can also be set via environment variables (same names) — env vars win over the conf file and are shown read-only in the Web UI.

## Connecting Clients

In each client, add a Jellyfin server pointed at `http://your-server:8096` and log in with `SJS_USER` / `SJS_PASSWORD`.

- **Infuse** — add a share, choose Jellyfin as the type
- **Swiftfin** — add server, log in. Series studios appear under a `tvshows` library with native Series / Season / Episode navigation.
- **SenPlayer** — add a Jellyfin/Emby server. The home banner cycles through randomized scene screenshots (configurable).

## Architecture

```
Jellyfin client (Infuse / Swiftfin / SenPlayer)
        │
        ▼
   stash-jellyfin-proxy ── port 8096 (Jellyfin API)
   ─ Starlette + Hypercorn
   ─ async httpx → Stash GraphQL
   ─ per-client Player Profiles
   ─ TTLCache for connection state + filter cache
        │
        ▼
   Stash GraphQL API (port 9999)
```

The package is organized topically:

```
stash_jellyfin_proxy/
  __main__.py                  entry point + startup sequence
  runtime.py                   shared mutable state (single source of truth)
  app.py                       Starlette app + middleware stack
  errors.py                    StashUnavailable / StashError + handlers
  cache/ttl.py                 TTLCache
  config/                      bootstrap, loader, helpers, v1→v2 migration
  endpoints/                   items, images, playback, stream, search, user_actions, views, stubs
  mapping/                     scene → Jellyfin item shape, image policy, user DTO
  middleware/                  auth, request logging (pure ASGI), case-insensitive paths
  players/                     Profile dataclass + UA matcher with capture
  state/                       persisted stats, live stream tracking
  stash/                       async client + GraphQL helpers
  ui/                          Web UI handlers + templates
  util/                        ID helpers, image (PIL) helpers, episode-title parsing
```

Streaming uses `httpx.AsyncClient.send(stream=True)` + `aiter_bytes()` — byte ranges are forwarded directly, no buffering. The request-logging middleware is pure ASGI (not `BaseHTTPMiddleware`) so it doesn't wrap the response body.

## Requirements

- Python 3.10+
- Stash media server with API access enabled
- Dependencies: `hypercorn`, `starlette`, `httpx`, `Pillow`, `setproctitle` — installed automatically via `pip install -e .`

## Known Limitations

- **Single-user authentication**: one set of `SJS_USER` / `SJS_PASSWORD` credentials shared by every client.
- **Image cache busting on native clients**: clients key images by `(ItemId, ImageTag)` and ignore HTTP cache headers. The proxy rotates `ImageTag` per process restart so artwork refreshes; clearing the client's metadata cache is still the surest fix if a specific image gets stuck.
- **Official Jellyfin apps unsupported**: those apps require the `jellyfin-web` WebView bundle, which the proxy doesn't ship. See `BACKLOG.md` for the deferred design.
- **Series CollectionType is per-client**: only Swiftfin gets native `tvshows` navigation. Infuse and SenPlayer fall back to a flat BoxSet because their `tvshows` renderer shows a blank folder.

## Changelog

### v7.9.2

- **Roku app quitting on Play**: the official Jellyfin Roku app could exit to the home screen when you pressed Play. It expects a `VideoType` on each media source, which the proxy now sends. Reported and confirmed on a Roku Ultra by @EPE751 (#41).

### v7.9.1

- **Poster and backdrop mix-up**: when a scene's poster isn't cropped to portrait (episodes, and player profiles with landscape posters), the proxy cached it under the same key as the backdrop. Once the backdrop had loaded, it was served for both. Each now has its own cache entry.

### v7.9.0

Series artwork and numbering, plus two Infuse fixes (all contributed by @Tscherno).

- **Episodes with their own picture** ([#37](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/37)): Infuse showed scenes from Series-tagged studios with the studio's image in Recently Added, tag lists and on the detail screen. They now show their own picture. This is the new player-profile switch `episode_own_artwork`, on by default for Infuse and off for every other player. It is untested with Infuse in Library Mode, which may list each of these episodes as a separate show; turn the switch off there.
- **Season pictures** ([#38](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/38)): with the same switch on, each season shows its newest scene instead of the studio's image.
- **Number episodes by release date** ([#38](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/38)): new option `SERIES_NUMBER_BY_DATE`, off by default. Series studios where at most half of the titles carry season/episode numbers get one season per release year, with episodes in release order.
- **Partial dates** ([#39](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/39)): studios and performers with a date of only a year, or a year and month, now send a valid timestamp. Infuse could not open such a studio at all.
- **Studio list in Infuse** ([#40](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/40)): with `folders_as_series` on for the Infuse profile, a studio opened from the studio list shows its year seasons instead of jumping to its first episode.

### v7.8.0

Infuse favorites, Series Recently Added, and fewer Stash errors (all contributed by @Tscherno).

- **Favorites screen** ([#36](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/36)): Infuse's Series, Episodes and Collections sections now fill in. Series = Series-tagged studios marked favorite in Stash; Episodes = favorite-tagged scenes from those studios (left out of Movies, so each shows once); Collections = tags marked favorite in Stash, without the proxy's own marker tags. Favorite performers open as folders instead of failing to play. The heart on a series or a tag now sets that studio's or tag's favorite flag in Stash.
- **Series Recently Added** ([#34](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/34)): the Series library's Recently Added folder lists the newest episodes. `LATEST_GROUPS` accepts `Series`.
- **Item lookups** ([#35](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/35)): Infuse also looks up series, studios, tags and people through `/Items?Ids=`. These now return the right items instead of failing, and Stash no longer logs `strconv.Atoi` errors for them.

### v7.7.0

Recently Added for every library ([#33](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/33), contributed by @Tscherno). `LATEST_GROUPS` now accepts every built-in library (`Scenes`, `Studios`, `Performers`, `Groups`, `Tags`) as well as `TAG_GROUPS` entries, and matching ignores case. Before, only `Scenes` and tag groups were recognised, so Studios, Performers and Groups folders stayed empty in Infuse whenever the setting had a value.

- New: the Tags library has a Recently Added row (newest tags that have scenes). Playlist tags are left out, as in Tags > All Tags.
- The default stays `Scenes`, so nothing changes until you edit the setting. Empty still means every library.

### v7.6.0

Studio and tags as Cast & Crew links ([#32](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/32), contributed by @Tscherno). Two new player-profile switches, `cast_studio` and `cast_tags`, add a scene's studio and its genre tags to the Cast & Crew row after the performers. Infuse shows studio and genres only as plain text, but Cast & Crew entries are tappable, so this turns them into links to that studio's or tag's scenes.

- Both switches are off by default on every profile, so nothing changes until you turn them on (Web UI → Players → edit a profile).
- Which tags appear follows the genre settings (`GENRE_MODE` / `GENRE_PARENT_TAG` / `GENRE_TOP_N`).
- Per profile, because other clients would list these entries as people. In Infuse, refresh the library to see them.
### v7.5.0

Watch-state sync settings ([#31](https://github.com/feldorn/Stash-Jellyfin-Proxy/pull/31), contributed by @Tscherno). New **Watch State** page in the Web UI controls, separately for each direction, how played status, play count and resume position move between Stash and players. All settings default to on, so existing behavior is unchanged.

- **Read from Stash:** hide played status, hide resume position, empty Continue Watching, empty Next Up, drop "recently watched" as a banner source, and neutralize Played/Unplayed filters and play-based sorts. Useful for keeping Stash content out of Infuse's Recently Watched / Continue Watching rows and the Apple TV Top Shelf.
- **Write to Stash:** stop saving resume position, stop recording plays (including auto-mark-played at 90%), and ignore manual mark played/unplayed from players.
- Changes apply live on save. See the "Watch state" section above for each `WATCH_STATE_*` key.

### v7.4.1

Diagnostics for [#30](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/30): Infuse and Swiftfin on iPhone cellular stop after PlaybackInfo and never request the stream. No behavior change.

- Each PlaybackInfo request now logs a `🎬 PlaybackInfo client limits:` line with the bitrate cap the client sent (`MaxStreamingBitrate`, `MaxStaticBitrate`), the `Enable*` playback flags, and a summary of its DeviceProfile. The full DeviceProfile is logged at DEBUG.

### v7.4.0

Closes [#29](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/29) — playlist order didn't stick, and SenPlayer had no Next/Previous inside a playlist.

**Playlist ordering.** Stash tag memberships have no order, so the proxy now keeps playlist order in `playlist_order.json` beside the config. The tag is still the source of truth for *which* scenes are in a playlist; the stored order decides *where* they sit. New members go to the end (by scene id), and scenes no longer carrying the tag drop out automatically. The Jellyfin "Move" endpoint, previously a silent no-op, now reorders and saves (404 for a scene not in the playlist, 400 for a bad index). Applies to every client.

**SenPlayer Next/Previous.** SenPlayer only builds a play queue for TV episodes; for anything else it plays one item and stops. That's SenPlayer behavior — confirmed identical against a real Jellyfin 10.10 server. So for SenPlayer the proxy now presents:

- **Playlists** as a one-season show whose episodes are the playlist's scenes, in playlist order (`playlist_as_series`).
- **Studios** as a show with one season per scene year ("Undated" for scenes without a date), episodes in date order (`folders_as_series`).

Both are on by default for the `senplayer` profile and can be turned off in the Players tab. Tags and `TAG_GROUPS` libraries are unchanged — a show shape there either hid the all-scenes list or didn't give SenPlayer a usable path. Swiftfin and Infuse are unaffected.

**Also.**
- Players tab: new **Playlist Display** (native / folder / series) and **Show Studio folders as series** controls.
- Saving a profile in the Players tab no longer drops `playlist_native` / `playlist_as_series`, and profile edits apply immediately (the User-Agent match cache wasn't being cleared).
- Playlist items carry the same fields a real Jellyfin 10.10 server sends (`DateCreated`, `UserData`, `ParentId`, …).
- Session start/stop logs now include the client-reported play queue and `PlaylistIndex` / `PlaylistLength` — useful when diagnosing client queue behavior.

Note: Infuse's home-screen "Recent Playlists" row only appears for Plex servers — real Jellyfin doesn't get it either.

### v7.3.10

Fourth report from @tanlidoushen on [#28](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/28) that I initially missed and closed the issue without addressing — the video-stream chip on Yamby's scene detail-page header rendered blank while the audio chip showed fine.

**Root cause.** `mapping/scene.format_jellyfin_item` built the audio `MediaStream` with a `DisplayTitle` (e.g. `"AAC - Stereo"`) but the video stream had no `DisplayTitle` at all. Jellyfin SDK clients render the detail-header stream chips from `MediaStreams[].DisplayTitle`, so a missing value renders as blank. The media-info panel at the bottom of the page uses `Width` / `Height` / `Codec` directly, which is why that panel was unaffected.

**Fix.** When width/height are known, the video stream now gets both `DisplayTitle` and `Title` in the Jellyfin convention `{resolution bucket} {CODEC}` — `"4K H264"`, `"1080p HEVC"`, `"720p H264"`, `"SD MPEG4"`, or `"{h}p {CODEC}"` for unusual heights. When dimensions aren't known, no label is invented (chip stays blank rather than lie about the media). Reporter-verified code, applied as suggested.

**Tests.** 5 new in `tests/unit/test_scene_mapping.py` covering each resolution bucket and the no-dimensions fallback. 133 passing.

### v7.3.9

Closes [#28](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/28) — three related tag/genre bugs, all reported and root-caused by @tanlidoushen with confirmed local fixes.

**Bug 1 — `TAG_GROUPS` folder empty for a short/common tag name (e.g. `POV`).**
The tag lookup in `endpoints/items.py` (two sites) and `endpoints/views.py` used Stash's `findTags(filter: {q: <name>})` with the default `per_page: 25`. When a short tag name is a substring of many longer tags (`POV` inside "Anal POV", "Doggy POV", …), the exact-match tag can be sorted off the first page. The subsequent `.lower() == .lower()` check then fails → "Tag not found" → empty folder. Added `per_page: -1` to those three call sites to match the pattern already used in `search.py`/`playlists.py`.

**Bug 2 — `GenreIds` filter silently ignored (Yamby Android app).**
`endpoint_genres` emits genre items with `Id: "genre-<stash-tag-id>"`. `_parse_filter_params` in `endpoints/items.py` read `Genres` / `Tags` / `Years` (name-based) but not `GenreIds` (id-based), so when Yamby echoed the id back on a tap, the parameter was silently dropped and the full library came back unfiltered. Now:

- `endpoints/search.py` maintains a module-level `_GENRE_ID_NAMES` dict (`"genre-<id>" → name`), populated by `endpoint_genres` on every `/Genres` response (both the parent-filtered and library-wide branches).
- `_parse_filter_params` reads `GenreIds`, looks each id up in that dict, and appends the resolved name to `genres` — so the existing tag-name filter path takes over. Unresolved ids drop silently (the client is expected to call `/Genres` before tapping a genre, which every SDK client does).

**Bug 3 — Scene detail page has no genre section (Yamby, other Jellyfin SDK clients).**
Two gaps in `mapping/scene.format_jellyfin_item`:

- The `_SCENE_FIELDS` GraphQL fragments (two identical sites in `items.py`) fetched `tags { name }` without `id` — no id was available to attach even if the mapping code wanted it. Now fetches `tags { name id }` — extended to `studio.tags` and `parent_studio.tags` for symmetry (harmless small payload bump).
- The item dict emitted `Genres: string[]` (legacy, used by Infuse/Swiftfin) but never `GenreItems: NameGuidPair[]` (used by the current Jellyfin SDK to render the detail-page genre row). Now emits `GenreItems` with `Id: "genre-<tag-id>"` matching the shape `endpoint_genres` produces, so tapping a genre round-trips through the Bug 2 `GenreIds` resolver.

**Middleware canonical map extended.** Added `genreids`, `genres`, `tags`, `years` alongside issue #27's map so a fully-lowercase client (Roku-style) hits the same `.get("GenreIds") / .get("Genres")` reads.

**Tests.** 6 new: 4 in `tests/unit/test_scene_mapping.py` for `GenreItems` emission (shape, missing-id handling, empty-tag case, order preservation) and 2 in `tests/unit/test_middleware_paths.py` for the new canonical map entries. 128 passing total.

### v7.3.8

Closes [#27](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/27) — Roku Studios / Performers tiles were empty because the Roku Jellyfin channel sends **fully-lowercase query parameter names** (`parentid=`, `startindex=`, `personids=`), and the handlers in `endpoints/items.py` only read the mixed-case and camelCase spellings. Report and root-cause analysis by @madlens95 — including the confirmed local fix and a proposal to normalize query strings in middleware alongside the path normalization already there.

**One layer below the path fix from v7.3.0.** `CaseInsensitivePathMiddleware` (which arsfeld shipped in v7.3.0 for lowercase paths) only rewrote `scope["path"]`. `scope["query_string"]` was left alone, so `/items/` → `/Items` normalized fine but the `parentid=studio-5` in the query kept its lowercase spelling and `.get("ParentId") or .get("parentId")` fell to None.

**Fix — query-string normalization in the same middleware.** New `_normalize_query_string` helper parses the query string, matches each parameter name's lowercase form against a canonical spelling map (`{"parentid": "ParentId", "startindex": "StartIndex", …}`), and rewrites when it finds a hit. Unknown parameters pass through unchanged; the identity-check fast path skips the parse+encode when the query is already canonical. Every existing `.get("ParentId") or .get("parentId")` chain in the codebase now works for **all** client casings — Infuse camelCase, Swiftfin PascalCase, Roku lowercase — without touching the handlers. New endpoints just read the canonical spelling and get every client for free.

Affected parameters (all now normalized): `ParentId`, `StartIndex`, `Limit`, `Ids`, `PersonIds`, `SearchTerm`, `SortBy`, `SortOrder`, `SeasonId`, `EntryIds`, `Filters`, `Name`, `IncludeItemTypes`, and (new) `StudioIds`.

**Also (per the reporter's side-observation):** `endpoints/items.py` now handles a bare `StudioIds` query parameter by mapping it to `ParentId=studio-N`, so a client that filters studios via `StudioIds` alone (rather than nesting the studio into `ParentId`) reaches the same code path. Comma-separated values take the first entry to match the single-studio semantics of the existing `studio-` branch.

**Tests.** 14 new tests in `tests/unit/test_middleware_paths.py` cover both the pre-existing path normalization (regression) and the new query normalization: lowercase → canonical, mixed-case → canonical, canonical is a no-op, unknown params pass through, empty QS is a no-op, values aren't touched, and end-to-end path + QS in the same request.

### v7.3.7

Reported by a user testing v7.3.6 on iPad Brave: the new copy buttons didn't do anything. After a lot of red herrings, the actual bug turned out to be **static-asset caching** — the browser was executing a pre-v7.3.6 `app.js` from cache and never saw the new `.pw-copy` handler at all. The v7.3.6 code was fine.

**Cache-bust static assets on every release AND every restart.**
- `index.html` now references `/static/app.js?v={{ASSET_V}}` and `/static/app.css?v={{ASSET_V}}`. The template substitution injects `<__version__>-<PROXY_START_TIME>`, so any release change or restart forces browsers to fetch fresh. iOS Safari (and Chromium browsers wrapping WebKit on iPad — including Brave) are aggressive about static-asset caching to the point that hard-reload doesn't reliably evict; a query-string change is the reliable fix.

**Defensive clipboard improvements** — from iterating on the reported bug before the cache angle was clear.
- `copyText()` now detects iOS/iPad (`/iP(hone|ad|od)/` on `navigator.platform` OR touch-capable "Mac" which is how iPad reports itself in desktop-site mode) and takes an iOS-friendly path directly: `<textarea readonly>` + `focus` + `select` + `setSelectionRange(0, len)` + `document.execCommand("copy")`. The `setSelectionRange` after `.select()` is the specific step iOS Safari needs.
- New `copyLazy(getText, msg)` helper for cases where the value is fetched asynchronously (masked field reveal on the Connection tab). On non-iOS Chromium it uses `ClipboardItem({"text/plain": Promise<Blob>})` + `navigator.clipboard.write` — the correct pattern for preserving transient user activation across an `await`. Awaiting before `writeText` drops the user gesture in Chrome/Brave/Edge and gets rejected as `NotAllowedError`.
- Copy buttons flash `✓` for 700 ms on tap, so mobile users get immediate visual feedback that their click was received even if the clipboard operation itself fails.
- `copyText`'s `execCommand` fallback now correctly treats a `false` return as failure (was silently toasting "success" when the copy didn't actually happen).

### v7.3.6

Small quality-of-life addition on the **Connection** tab: copy buttons (⧉) next to the four fields you'd type into a Jellyfin-compatible player during setup — **API Key**, **Public URL**, **Username**, and **Password**. Same idea and same helpers as the Connect-a-Player modal on the Dashboard (which was, and remains, the fastest way to grab all three at once), but useful for anyone who lands on the Connection tab first and doesn't want to select-and-copy from an `<input>` on a touch device.

Masked fields (Password, API Key) fetch the real value via the existing `/api/config/reveal` endpoint before copying, so the clipboard carries the actual secret rather than asterisks or blank. Reuses the `.pw-wrap` / `.pw-reveal` styling and `copyText()` clipboard helper introduced in v7.2.0.

### v7.3.5

Closes [#26](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/26) (@stashcollection14) — Stash's per-scene "total play duration" column stayed at zero because the proxy was never sending the `playDuration` argument on `sceneSaveActivity`. Play count and progress updated correctly (fixed in v7.3.4); duration did not.

**Root cause.** Stash's `sceneSaveActivity(id, resume_time, playDuration)` mutation *accumulates* the `playDuration` argument into the scene's total. Our three call sites in `endpoints/views.py` (Progress, Stopped >90%, Stopped ≤90%) only passed `resume_time`, so play_duration was never touched.

**Fix.** All three call sites now send `playDuration = wall-clock seconds elapsed since the last event on this stream`. The delta comes from a small helper (`_consume_watched_delta`) that reads `last_progress_time` off the tracked `_active_streams` record, updates it, and returns the delta capped at 60 seconds per event. Using wall-clock time (not position delta) means the count is unaffected by seeking, and is naturally correct through pauses on well-behaved clients (they stop firing Progress events while paused, so no time accrues). The 60-second per-event cap defends against long client-side stalls or delayed Progress events that would otherwise inflate the count.

Log lines on each event now include the delta added so it's easy to spot-check in the log:
```
⏸ Saved resume + recorded play: scene-3814 at 1570s (21%, +14s duration)
▶ Auto-marked played: scene-3814 (100% watched, +8s duration)
```

### v7.3.4

Closes [#25](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/25) part 2 — partial-play sessions weren't being recorded in Stash's `play_history`. Reporter @tanlidoushen watched to 21% of a scene from Hills Lite, exited, and expected the scene to appear at the top of `?sortby=last_played_at&sortdir=desc`. The resume position was saved correctly, but `play_count` never incremented and no play_history entry was written — so Stash didn't know a play had happened.

**Root cause.** `endpoints/views.py` on `Sessions/Playing/Stopped` only called `sceneAddPlay` when the user watched >90%. Anything less was treated as pure "in progress" — resume position saved, no play recorded. Under this policy, a user who watched half a scene and exited had no evidence of the session in Stash's history.

**Fix.** Any session that stops past a 30-second position threshold now records a play via `sceneAddPlay` (which increments `play_count`, adds a `play_history` entry, and bumps `last_played_at`). Sessions under 30s still just save resume position — 30s is the "brief tap" threshold below which we assume an accidental click or stray seek, not a real watch. Existing >90% auto-mark behavior is unchanged (still records the play and clears the resume position).

**Behavior change to be aware of.** Every existing Infuse / Swiftfin / SenPlayer / Roku user will start seeing partial-watch sessions appear in Stash's play history and reflected in `last_played_at`. That matches how Stash's own web UI, Plex, Trakt, and most media systems track "you watched this" — but if you'd been relying on "only completed watches count," this is the release that changes it.

### v7.3.3

Two of the three issues from [#25](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/25) (reported by @tanlidoushen). The third — Hills Lite "Continue Watching" — is still under investigation pending a log excerpt from the reporter.

**GraphQL alias notices no longer log as warnings** (#25 issue 1a)
- Stash's `errors` array in GraphQL responses mixes real errors with informational notices — e.g., `"name 'SERIES' is used as alias for '系列'"` when a config name resolves via a Stash alias rather than a primary name. The proxy was logging the entire array at `WARNING`, so users with non-English primary tag names saw spurious noise on every lookup. Notices matching `is used as alias for` now log at `DEBUG`; real errors still log at `WARNING`.

**CJK glyphs on generated library covers** (#25 issue 1b)
- The tag-group virtual-library cover generator (`util/images.py`) uses PIL with DejaVu Sans Bold, which lacks CJK glyphs — Chinese/Japanese/Korean tag names rendered as tofu boxes (`[ ] [ ]`) on the cover art. Added a CJK-capable font path list preferred whenever the label contains any character in the CJK / halfwidth-fullwidth range (codepoint ≥ 0x2E80). Latin-only labels continue to use DejaVu, so existing covers are visually unchanged.
- **Dockerfile:** added `fonts-noto-cjk` so the Noto Sans CJK Bold TTC is available inside the container. Native (non-Docker) installs need to install a CJK font themselves; the picker will find Noto CJK, PingFang, or Hiragino Sans GB automatically at the standard system paths.

### v7.3.2

Fixes issue [#24](https://github.com/feldorn/Stash-Jellyfin-Proxy/issues/24) — `UnicodeDecodeError` on Windows native runs (Docker users were never affected). Reported by @stashcollection14 with the exact one-line fix.

**Root cause**
- Python's `Path.read_text()` and `open(path, 'r')` default to the platform's preferred encoding when none is supplied. On Linux/macOS that's UTF-8; on Windows it's `cp1252`, which can't decode the eyeball emojis (👁 / 🙈) the v7.2.0 dashboard template introduced for the Connect-a-Player password reveal. The proxy crashed at module import on Windows with `'charmap' codec can't decode byte 0x81`.

**Fix**
- Added `encoding='utf-8'` to every text-mode file open/read/write in the production code: the dashboard template (the reported site), config file reads and writes (loader, writer, helpers, migration, the v7.3.1 heal-append, dashboard config saver, banned-IPs writer), the log-tail reader, the stats JSON, and the auth debug dump. The same latent bug lived in 16 places; the reporter just happened to hit the one that crashes at import. Anything that reads or writes user-content text now decodes/encodes UTF-8 explicitly regardless of platform.
- Regression test: `tests/unit/test_encoding.py` locks that `index.html` contains bytes that `cp1252` can't decode, so removing the explicit `encoding='utf-8'` from `ui/api.py` would re-introduce the crash on Windows and fail CI.

### v7.3.1

Closes a gap from v7.3.0: existing v2 installs upgrading to v7.3.0 wouldn't see the new `[player.roku]` profile in their config or the Players tab, because `V2_DEFAULT_PLAYERS` is only consulted during the one-time v1→v2 migration that those installs already ran. Any later release adding a default profile would be invisible to them.

- **Startup heal for missing default player profiles.** After the schema-migration short-circuit (config already at `CONFIG_VERSION = 2`), check `V2_DEFAULT_PLAYERS` for any sections missing from the user's config and append them. Idempotent, additive-only — never modifies or removes existing sections, so a hand-customized `[player.roku]` survives untouched. No-op when the config is read-only (logs the issue and continues). Treats `V2_DEFAULT_PLAYERS` as a living "every install should have" list rather than a frozen v1→v2 snapshot.

### v7.3.0

Roku Jellyfin app support plus a path-matching bug that affected any client sending fully-lowercase URLs. All four commits authored by [@arsfeld](https://github.com/arsfeld) and pulled in from his fork.

**Roku support**
- New `[player.roku]` profile (landscape posters, BoxSet performer type) — only added on fresh installs / v1→v2 migration; existing v2 installs need to add it via the Players tab.
- Four new endpoint stubs the Roku app probes that the iOS-only clients don't: `/System/Configuration/Encoding` (advertises direct-play-only, no transcoding), `/Items/{id}/Images/Logo[/{index}]` (404 quietly — Stash has no logo concept), `/Items/{id}/Images` (advertises Primary + Backdrop; an empty list crashes the Roku app on the detail screen), and an explicit `/Items/Suggestions` route (previously matched `/Items/{item_id}` with `item_id="Suggestions"` and got shipped to Stash GraphQL as a numeric id).

**Path normalization (affects all clients)**
- `CaseInsensitivePathMiddleware` previously only ran template matching when the request path differed from its lowercase form, so any client sending fully-lowercase paths (`/items/scene-11/images`) silently bypassed both the static map and template matcher and fell through to `catch_all`. Roku does this; other clients may too. Now always runs template matching on static-map miss.
- Trailing-slash fallback: `/items/?…` now matches the registered `/Items` route. Routes explicitly registered with a trailing slash (`/Playlists/`) still resolve via the first lookup, so the fallback can't shadow them.

**Playback diagnostics**
- `PlaybackInfo` entry, `PlaybackInfo` response (with container/codec/resolution/bitrate/duration/sub-count), and stream-endpoint entry promoted from DEBUG to INFO. Production INFO logs now show a three-line trace of every playback attempt instead of a silent gap between client navigation and the existing `▶ Stream started` marker. Useful for diagnosing Roku/Streamyfin direct-play-vs-transcode failures.

### v7.2.0

New "Connect a Player" surface on the dashboard and a configurable public address, so the credentials and server URL a player needs are visible in one place instead of scattered across the config.

**Connect a Player**
- Dashboard header button opens a "Connect a Player" modal showing the server address, username, and password, each with a copy button. The password is masked with an eyeball reveal toggle and re-masks when the modal closes. Surfaced as an occasional-use popup rather than an always-on dashboard card.

**Public URL**
- New `PUBLIC_URL` config key (Connection → Public Address, live — no restart) for the externally-reachable Jellyfin API address. The proxy can't auto-detect this — its own IP is an internal Docker address and, behind a reverse proxy like SWAG, the public host/scheme/port live in the proxy — so the Connect card shows the server address only once `PUBLIC_URL` is set, with a prompt otherwise. No misleading auto-guessed address.

**Secret reveal**
- API Key and Client Password fields on the Connection tab gain an eyeball reveal. Since the form leaves secret inputs blank so "blank = unchanged" holds on save, revealing lazily fetches the real value from a new allowlisted `GET /api/config/reveal` endpoint and hiding clears it again — typing a new value keeps the edit.

**Fixes**
- Download Config now works behind a reverse proxy: replaced the top-level `window.location` navigation (which SWAG can intercept and which dropped the same-origin context) with a credentialed `fetch` → Blob download that parses the filename from `Content-Disposition`.

### v7.1.7

Issue #16 (SERVER_ID rotation) + issue #17 (favorites in Infuse) — bundled because the root cause of #17 turned out to be the same family of config-writer bugs as #16.

**Favorites**
- Case-insensitive comparison for `FAVORITE_TAG`. Configuring `FAVORITE_TAG=FAVORITE` against an existing Stash tag named `Favorite` had silently broken `IsFavorite` reads — the proxy applied the tag correctly (Stash's tag lookup is case-insensitive) but on read returned False, so Infuse never reflected the favorite back and never sent a remove.
- Toggle handlers no longer claim success when the Stash write fails (e.g. tag couldn't be created); the response now reflects the actual prior state.

**Config writer**
- Dashboard saves of brand-new keys now insert at global scope (just before the first `[section]` header, above any `# ==== ... ====` divider). Previously the new-key branch appended at the end of the file, where the loader binds `KEY = VALUE` into the trailing section's dict — so a freshly-set `FAVORITE_TAG` ended up as `cfg_sections["player.default"]["FAVORITE_TAG"]` and was invisible at runtime. Insertion logic shared between `save_config_value` (one-key writes) and the dashboard handler (bulk writes) via a `find_global_insert_idx` helper.
- Heal-on-read pre-pass: when the dashboard handler reads the config, it strips any line for a known global key sitting inside a `[section]` block and logs `Hoisting misplaced global key out of [...]: <KEY>`. The next save re-inserts at global scope, so existing files self-heal.
- Comment dedup so per-boot rewrites of `CONFIG_LAST_BOOT_AT` don't accumulate copies of the same comment line.
- Blank-line drift (one extra blank per restart) collapsed before write.

**Config persistence diagnostics**
- `SERVER_ID` and `ACCESS_TOKEN` are persisted on first generation (was being regenerated every boot in v7.0.0, breaking client reconnects — issue #16).
- Cross-restart persistence detector: bootstrap writes `CONFIG_LAST_BOOT_AT` every boot and a one-time `CONFIG_PERSISTENCE_INTRODUCED` marker. Combined with whether `SERVER_ID` was loaded, classify the file as `persisted` / `not_persistent` / `not_writable` / `unverified` and surface on the dashboard. Catches anonymous-volume / tmpfs / missing `/config` mount scenarios that look like save bugs from the user's side. The previous `os.access + open(r+)` writability probe is replaced by a save-and-read-back round trip.
- New dashboard banners for `not_writable` (existing) and `not_persistent` (new), each pointing at the likely cause.

**Version reporting**
- Single `__version__` constant in `stash_jellyfin_proxy/__init__.py`. Dashboard `/api/status`, startup log banner, and HTML brand badge all read it; previously three independent hardcoded strings had drifted across releases (dashboard stuck at v7.0.0, startup banner stuck at v7.1.1).

### v7.1.0

**Playlists**
- New `Playlists` library backed by a configurable parent tag (`PLAYLIST_PARENT_TAG`, default `Playlists`). Each direct child of that tag is one playlist; the scenes carrying that child tag are its items.
- Full Jellyfin `PlaylistsController` surface: create, rename, add/remove items, delete, list users — every mutation guarded so only tags that are direct children of the configured parent can be touched.
- Per-client rendering: native `Playlist` type for Infuse and the Jellyfin web client (full create/edit/delete UI); `BoxSet` shape for Swiftfin and SenPlayer (their UI lacks a native Playlist renderer — they can browse and play but not manage). Profile flag `playlist_native` overrides per-client if needed.
- Playlist tiles render as scene-screenshot composites with the playlist name as label overlay (same look as TAG_GROUPS).
- The playlist parent tag and its children are auto-hidden from the generic Tags listing, search hints, and per-scene Tags / Genres so the marker tags don't bleed into the rest of the UI.

### v7.0.0

The largest release in the project's history — a multi-month refactor (Phases 0 → 5B) plus a wave of post-tag polish.

**Architecture & packaging**
- **Now a proper Python package**. Run with `python -m stash_jellyfin_proxy` or the `stash-jellyfin-proxy` console script. The top-level `stash_jellyfin_proxy.py` launcher is gone — Dockerfile, compose, and CI all invoke the package. **Breaking change for users who pin the Docker `CMD` themselves**; published image is unaffected.
- **Async httpx** throughout — `requests` is no longer a dependency. Streaming is true byte-range pass-through with `aiter_bytes()`.
- Module layout broken out into `endpoints/`, `mapping/`, `middleware/`, `players/`, `stash/`, `state/`, `ui/`, `util/`, `config/`, `cache/`. Single source of truth in `runtime.py`.
- Pure-ASGI request-logging middleware so streams aren't wrapped.
- v1 → v2 config migration runs once at startup with a Web UI banner summarizing changes.
- TTLCache live-tracks Stash connectivity instead of polling per request.
- Global error contract (`StashUnavailable` / `StashError` / `BadRequest`) with consistent JSON shape.
- Characterization test harness + 92 unit tests.

**Series support (Phase 2)**
- Studios tagged `SERIES_TAG` are treated as TV series. Their scenes become Episodes everywhere — list, detail, image, search.
- Per-client `series_collection_type`: Swiftfin → `tvshows` (native Series → Season → Episode nav via `/Shows/{id}/Seasons` + `/Shows/{id}/Episodes`); other clients → `movies` (flat BoxSet).
- Episode-title parsing chain via `SERIES_EPISODE_PATTERNS` with a regex tester in the Web UI.
- Studio/Series detail pages get full About metadata; Season tiles render landscape; Episode posters force landscape.
- Auto-create tags is case-insensitive (config `Series` matches existing `series`).

**Player profiles (Phase 2)**
- Per-client behavior driven by `[player.*]` config sections — UA substring match, first-win, default fallback.
- Profile controls `performer_item_type`, `scene_poster_format`, `series_collection_type`.
- Unique UAs captured to `ua_log.json` and surfaced in the Web UI for one-click profile creation.

**Imagery (Phase 3)**
- Aspect-aware image endpoint with real portrait cropping and configurable anchor (`POSTER_CROP_ANCHOR`).
- Studio logo preferred over scene screenshot in the SERIES fallback chain.
- Library tiles redesigned: scene-screenshot background + 50% dim + label overlay, applied to library roots and TAG_GROUPS.
- `ImageTag` rotation per process restart busts native client image caches.

**Genres & filter panel (Phase 3 §7.1, Phase 4 §8.5)**
- `GENRE_MODE`: `all_tags` / `parent_tag` / `top_n` with `GENRE_PARENT_TAG` / `GENRE_TOP_N`.
- Swiftfin filter drawer: Years, Genres, Tags, Liked, Played — honored throughout `/Items` paths and search.
- AND/OR genre logic; hierarchy-aware tag filter (depth: -1).
- Genres + Tags sorted alphabetically in display and per-scene.

**Home / hero (Phase 4 §8.2, §8.4)**
- `HERO_SOURCE` configurable across `recent` / `random` / `favorites` / `top_rated` / `recently_watched` with `HERO_MIN_RATING`.
- Per-library default sort (`SCENES_DEFAULT_SORT`, `STUDIOS_DEFAULT_SORT`, etc.) for clients that don't specify SortBy.
- Phase 4 §8 Home tab + filter panel + sort defaults + library art finalized.

**Metadata (Phase 3 §7.2)**
- Sort article stripping (`SORT_STRIP_ARTICLES`) so "The X" sorts under X.
- `OFFICIAL_RATING` exposed as a config key (default `NC-17`).
- Scene metadata: full About panel content, taglines, parent-studio data on detail pages.

**Web UI (Phase 5A + 5B)**
- 8-tab sidebar nav replacing the single-page UI: Dashboard, Connection, Libraries, Players, Playback, Search, System, Logs.
- Live Test Connection probe, per-client Player Profile editor with live UA feed, client-side Series-Episode regex tester.
- Real-time dashboard with active streams + top-played scenes + persisted lifetime stats.
- HTML/CSS/JS extracted to template + `/static/app.css` + `/static/app.js`.
- Save-behavior badges with consistent symbology and hover tooltips.
- Logs tab with filter, download, and Copy button.

**Post-tag polish**
- Library-root `ImageTag` rotation extended to TAG_GROUPS tiles.
- Swiftfin: filter params honored in search + global `/Items` paths; rail-probe leak fixed on studio + group pages; CollectionType + LATEST_GROUPS startup crash fixed; `/Shows` endpoints wired; performer page no longer shows 7 empty category rails.
- SenPlayer: favorites toggle response now full `UserItemDataDto`; banner shows randomized scenes via `BANNER_MODE` / `BANNER_POOL_SIZE` / `BANNER_TAGS`.
- Findroid / iPad clients: missing endpoints stubbed; ImageBlurHashes set on all BoxSet folder items.
- Stop redirecting `/` to `/System/Info/Public` — the official Jellyfin app's startup probe relied on `/`.
- Series root tile no longer renders blank (missing `MENU_ICONS` entry).
- `/Items//` double-slash warning hardening.

### v6.02
- **SenPlayer home banner**: SenPlayer's rotating banner is now driven by randomized scenes with screenshots — two modes, `recent` and `tag`, exposed via the Web UI.
- **Unique per-scene `ImageTag` and `Etag`**: distinct `ImageTags.Primary` (`p<id>`) and `BackdropImageTags` (`b<id>`) per scene; `Etag` derived from play state so clients refetch when state changes.
- **Favorite toggle fix**: `POST` / `DELETE` on `/Users/{userId}/FavoriteItems/{id}` (and the `UserFavoriteItems` aliases) returns a full `UserItemDataDto` so client UI reconciles without a navigation round-trip.
- **DateLastContentAdded sort**: SenPlayer's default sort key for Studios / Performers / Groups now maps to `created_at`.

### v6.01
- **Group favorites** via the same `FAVORITE_TAG` tag-toggle approach used for scenes (`movieUpdate` mutation + `tags { name }` in every group query).

### v6.00
- Multi-client support (Infuse, SenPlayer fully; Swiftfin and others partial — closed out completely in v7.0.0).
- Full Swiftfin compatibility pass: `/UserFavoriteItems/` aliases, `ImageBlurHashes` on every BoxSet item.
- Play / resume / watched sync — `play_count`, `resume_time`, `last_played_at` round-trip with Stash. >90% watched = auto-played + cleared resume.
- Tag-based favorites for scenes (replaces the broken `organized` approach), native field for performers, `studioUpdate` for studios.
- `RunTimeTicks` always present in `MediaSources`; stop handler resolves duration from Stash if the client posts 0.
- Android client support: case-insensitive path middleware; `/ClientLog/Document` stub.
- Rich `MediaStreams` metadata (codec, resolution, bitrate, frame rate, channel layout).

### v5.04
- Sort support across Performers / Studios / Groups / Tags / saved filters.
- Removed genre/tag cap.

### v5.03
- Partial-date ISO-8601 fix for scenes that previously failed to load.
- Performer `PrimaryImageTag` set to null for performers without images.

### v5.02
- Rich `MediaStreams` metadata.
- Subtitle delivery (SRT / VTT).
- Saved Filters browsing.
- Performer / Studio / Group image serving.
- Tag-based library folders.

### v5.00
- Initial release: Jellyfin API emulation, Stash GraphQL integration, Web UI, Docker.

## License

MIT — see `LICENSE`.
