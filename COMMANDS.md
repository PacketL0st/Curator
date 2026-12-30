# Curator - Command Reference

> New here? Read **[GUIDE.md](GUIDE.md)** first: one page covering the window,
> typed commands, maintenance and troubleshooting. This file is the deeper CLI
> reference.

Run everything from the `curator/` folder. Last updated: 2026-12-30.

---

## Playback

| Command | Does |
| --- | --- |
| `py -3 curator.py player` | Current track, progress, device, volume, shuffle |
| `py -3 curator.py play` / `pause` | Resume / pause |
| `py -3 curator.py next` / `prev` | Skip forward / back |
| `py -3 curator.py replay` | Play the last song again from the start (in the app: the previous track; CLI: the current one) |
| `py -3 curator.py like` / `like --remove` | Like / unlike the playing track |
| `py -3 curator.py volume --set 40` / `--down` | Set level, or nudge ±10 |
| `py -3 curator.py shuffle on` / `off` | Toggle shuffle |
| `py -3 curator.py song "QUERY"` | Search a track and play it |
| `py -3 curator.py now` | What the official Spotify player is playing right now |
| `py -3 curator.py window` | Restore, move and maximise the Spotify window on the second display |

### Playback contexts

`play <song>` / `play song <title>` / a library song start the track inside its
**album** context (`context_uri` + `offset`), never as a bare `{"uris": [track]}` -
the desktop client ignores the bare form (204, nothing plays, current playback
stops). The rest of the album then carries on and Spotify's own autoplay
(Settings ▸ Playback ▸ Autoplay) continues at the end. `play` with nothing to
resume starts Liked Songs; `queue <song>` / `queue playlist` / `queue artist` /
`mix` with nothing playing start the first track instead of queueing into an idle
player. Album lookups are cached in `snapshots/album-context.json`.

### Typed command notes (GUI)

| Phrase | Behaviour |
| --- | --- |
| `pause` · `stop` · `stop music` · `stop the music` · `stop playback` | Pause the song |
| `skip` · `skip it` · `skip this` · `skip this song` · `skip to next` · `next song` · `next track` | Spotify's own next track (same as `next` and the ▶▶ button). `skip ahead 30` (seek) and `skip queued` are matched first, so they still win |
| `skip queued` · `skip the queued song` · `remove last queued` · `remove queued` | Remove the last song Curator queued (skips it once it is playing) |
| `close` · `shut down` · `exit` · `quit program` | Close Curator (asks `confirm` first) |
| `queue playlist <name>` / `queue artist <name>` | Add the first **20** tracks one at a time, because Spotify's queue endpoint accepts single tracks only |
| `play <playlist>` | Works for any of your playlists by name (the playlist list is cached in `snapshots/playlists.json`) |

---

## Your music

| Command | Does |
| --- | --- |
| `py -3 curator.py playlists` | List playlists with ids |
| `py -3 curator.py show "NAME"` | Numbered track list (`--json FILE` to export) |
| `py -3 curator.py query "TEXT" [--online]` | Search your own collection (liked · playlists · replay rank) |
| `py -3 curator.py search "QUERY"` | Catalog search |
| `py -3 curator.py collect` | Cache library, playlists and Spotify's long-term affinity ranking into `snapshots/collection.json` |

---

## Playlists

| Command | Does |
| --- | --- |
| `py -3 curator.py create --file my-recipe.json` | Build a playlist from a recipe (`--yes` writes it) |
| `py -3 curator.py plan "NAME" --file my-plan.json` | Preview an edit |
| `py -3 curator.py apply "NAME" --file my-plan.json --yes` | Apply an edit (backs up first) |
| `py -3 curator.py undo "NAME"` | List / restore backups (`--yes` restores) |

### Edit plans (JSON) - the format `plan` / `apply` take

`ops` run **in order**, and `#12` always means the 12th slot *at that moment*, so a
multi-step edit never needs recomputed indexes.

```json
{
  "playlist": "[PLAYLIST]",
  "note": "why this change exists",
  "ops": [
    { "op": "remove", "match": "#12" },
    { "op": "remove_artist", "artist": "[ARTIST]" },
    { "op": "move", "match": "[SONG]", "position": 1 },
    { "op": "add", "search": "[ARTIST] - [SONG]", "position": 2 },
    { "op": "dedupe" },
    { "op": "trim", "max_minutes": 60 }
  ],
  "settings": { "name": "[PLAYLIST]", "description": "tight, no filler", "public": false }
}
```

| op | fields | does |
| --- | --- | --- |
| `remove` | `match`, optional `all` | drop one track (`all: true` drops every match) |
| `remove_artist` | `artist` | drop every track whose artist matches |
| `add` | `search`, optional `position` | search Spotify, insert (end by default); skips exact duplicates |
| `move` | `match`, `position` | move one track to a 1-based slot |
| `trim` | `max_items` and/or `max_minutes` | cut from the end until under the limit |
| `dedupe` | - | drop repeated URIs, keep the first |

`match` and `search` accept: `#12` or `12` (1-based slot) - `spotify:track:[ID]...` (URI) -
`id:[ID]...` (bare id) - `"[ARTIST] - [SONG]"`, `"[SONG]"` or a fragment like `"[TITLE FRAGMENT]"`.
An ambiguous text match **refuses and lists the candidates** instead of guessing - add
`"all": true` or use a `#index`.

### Recipes (JSON) - what `create` builds from

```json
{
  "name": "[PLAYLIST]",
  "description": "what it is, in one line",
  "public": false,
  "tracks": [
    "[ARTIST] - [SONG]",
    "spotify:track:[ID]",
    { "search": "[ARTIST] - [SONG]", "note": "why it's here" }
  ]
}
```

Entries resolve by URI or Spotify search (top result). Spotify's filters work inside a
search entry - `year:1990-1999`, `genre:"alt rock"`, `artist:"[ARTIST]"`, `album:...`.
Duplicates and entries that don't resolve are **reported, not silently dropped**. It
refuses to create a second playlist with a name you already own. Defaults to private, and
verifies the finished playlist against the recipe afterwards.

### Flags

| Flag | Applies to | Effect |
| --- | --- | --- |
| `--summary` | plan / apply | hide the full resulting order, show only what changed |
| `--json FILE` | plan / show | write the resulting order to a file |
| `--drop-local` | plan / apply | allow dropping local files / unavailable items (they can't be re-added via the API) |
| `--settings` | undo | also restore name, description, visibility from the backup |
| `--no-prefix` | create | skip the `Another banger...` description prefix for one run |
| `--allow-duplicate` | create | allow a second playlist with a name you already own |
| `--allow-public` | create | allow a recipe that asks for `"public": true` (refused by default) |

### Safety model

- **The description note is enforced, not remembered.** Every playlist `create` makes begins
  its description with `Another banger...` (`description_prefix` in `config.json`; never
  doubled). Titles are left exactly as the recipe says.
- **Visibility is reported, not assumed.** Spotify accepts `public: false` and ignores it
  (verified live: the PUT returns 200 and the playlist stays public). `create` sets it,
  re-reads the playlist, prints the real visibility and warns when it didn't stick.
  Privacy can only be changed in the Spotify app.
- **Backup every write.** Before any change, the previous track list, name, description and
  visibility go to `backups/<playlist-id>-<timestamp>-NN.json`. `undo "NAME" --yes`
  restores the newest; run it repeatedly to walk further back.
- **Guards that abort instead of guessing:** refuses to edit a playlist you don't own (and
  that isn't collaborative), refuses ambiguous matches, refuses to silently drop local or
  unavailable items, and verifies the playlist afterwards (non-zero exit if it doesn't match).

### Playlist limits (all on Spotify's side)

- **Rewrites reset "date added".** Applying edits replaces the item list; order and contents
  are exact, timestamps are not preserved.
- **No audio features.** Spotify removed `audio-features` and `recommendations` from the API,
  so nothing can sort by tempo, energy or danceability.
- **Search returns at most 10 tracks per query**; writes cap at 100 items per request
  (chunked automatically).
- **Refresh tokens expire 180 days** after approval - the tool says so and `login` fixes it.
- `py -3 curator.py selftest` runs the edit engine against fixtures, offline, no
  credentials needed.

---

## All-time Top (`alltime`)

| Command | Does |
| --- | --- |
| `py -3 curator.py collect` | Cache library + playlists + long-term ranking |
| `py -3 curator.py alltime --top 100` | Score a top-N, write a recipe (`snapshots/alltime-top.json`, `snapshots/alltime-recipe.json`) |

Weights (override with flags): `--w-saved 300` for being in Liked Songs,
`--w-playlist 60` per owned playlist containing the track, `--w-rank 200` for
Spotify's long-term top-track rank (from `user-top-read`, scaled 0..1). Other
flags: `--source FILE`, `--name`, `--details FILE`, `--recipe FILE`.

---

## Library cache

`collect` writes `snapshots/collection.json` (library, playlists, affinity
ranking). The GUI checks it at launch and refreshes it in the background 20 s later
once it is older than **30 days** (`LIBRARY_MAX_AGE_DAYS`), so the one-off burst
never competes with the first polls. `alltime` reads the same snapshot.

---

## Setup / health

| Command | Does |
| --- | --- |
| `py -3 curator.py login` | Authorize or re-authorize |
| `py -3 curator.py logout` | Disconnect: delete the stored login token (no network call) |
| `py -3 curator.py erase [--all] [--yes]` | Delete all data Curator stored on this PC: token, `snapshots/`, `backups/` (`--all` also `config.json` + `appearance.json`) |
| `py -3 curator.py me` | Account check |
| `py -3 curator.py doctor` | Check Windows version, Python, dependencies, login, player and library snapshot |
| `py -3 curator.py backup [--note TEXT]` | Zip the code into `backups/code-<stamp>.zip`; backups older than 30 days are pruned |
| `py -3 curator.py rollback [--list] [--file F] [--yes]` | List or restore a code backup |
| `py -3 curator.py selftest` | Offline engine test |
| `py -3 curator.py update` / `update --check` | Install the newest version from GitHub (`--check` only reports). Keeps `config.json`, the login token, `appearance.json`, `snapshots/`, `backups/` and personal edit recipes |

---

## Conventions

- New playlists start their description with `Another banger...`.
- Spotify ignores visibility through the API -> new playlists are public until you toggle them in the app.
- Every write backs up to `backups/` first; `undo` reverts one step.
- Actions that write to Spotify are read back and their result line ends in **✓** when confirmed (`Liked it ✓`) or **✗** in amber when not (`Liked it ✗`); no mark = could not be checked.
- Answers to yes/no questions can just be **`y`** or **`n`**.
- Terminal colours: **cyan** headings, **green** success, **red** errors, **amber** warnings, **grey** labels, white values. `CURATOR_COLOR=1` forces colour when piped; `NO_COLOR=1` disables it.
- `py -3 curator.py --help` prints a grouped command list (playback · your music · edit playlists · library · setup).
- `curator_gui.py --headless` starts tray-only with no window; right-click the tray icon -> Exit closes it.
