# Curator - Guide

Everything the app does, in one place. [COMMANDS.md](COMMANDS.md) is the deep
reference for the CLI; this page is the map.

---

## 1. What it is

A small borderless window that drives the official Spotify desktop app on Windows.
Type a command, press Enter; press a toolbar button; or use the CLI. It also shows
a live now-playing card, a scrollable command log, a theme editor and a local
library index.

**Type to it:** click the `> ` box, type a command, press Enter.
**Click it:** shuffle, back, play/pause, next, repeat, mute, Theme, Cmds, Debug, Log, cog.
**First time:** run the installer (`Curator-Setup-<version>.exe` from Releases) or
`install.bat` in the repo folder, then follow the setup wizard that opens: create a
Spotify app -> paste the Client ID -> sign in -> optional library index.

---

## 2. The window

**Launch:** the window is built hidden and fully transparent, then appears
borderless at its final size - centred on the primary screen by default (the
theme's `position` setting) - and fades in over about 120 ms. Nothing
default-sized, white or framed is ever painted first, so there is no flash and no
resize at startup.

```text
  +------------------------------------------------------------+
  | 6:27 PM [M] 37%     Curator              (o)  -  x         |  clock + date | M + volume | title | min/close
  | 12/29/26                                                   |
  +------------------------------------------------------------+
  | +----+  Track title               Up Next... [1/2]         |  cover | now playing | up next
  | |art |  Artist                     Next song  [cd]         |
  | +----+  =====[#]===== 1:07                    3:54         |  bar | playhead time | total
  +------------------------------------------------------------+  player card ends under the bar
  | [Cmds] [Theme] [o] [Debug] [Log]   <>  <<  ||  >>  (o)     |  toolbar bar: buttons left, transport right
  +------------------------------------------------------------+
  |  > last 5 commands and results                             |  last 5 results, wheel scrolls
  |  > ...                                                     |
  +------------------------------------------------------------+
  |  > type here                                               |  type + Enter sends
  +------------------------------------------------------------+
```

Plain ASCII on purpose: every character is the same width in every font, so the
right wall never drifts. The drawing is a map, not a pixel match - the real
window is 600 x 360 px by default, with a rendered glass backdrop behind the
rounded panels (6 presets, 6 backdrop styles - see Appearance below).

| Part | What it does |
| --- | --- |
| **clock** | top-left of the header: the local time (e.g. `6:10 PM`, 12-hour, no leading zero) in a modern geometric face, sitting right above the date (e.g. `12/29/26`), ticking every second from the Windows clock and time zone. Show/hide the time and date and pick Small / Medium / Large under **Theme ▸ General** |
| **`M` + `XX%`** | header, right beside the clock and date: the **M** button mutes (volume 0) and unmutes again (restores the last volume); `XX%` is the live Spotify volume on the active device. Both turn amber while muted. Hover for tooltips |
| **cover** | current album art, left of the title, spanning from the top of the title down to the bottom of the progress bar. Click it to open the playing track on <https://open.spotify.com> |
| **track title** | the song playing, or `Nothing Playing` while nothing is on; the up-next block shows `Queue Empty` when nothing follows |
| **progress bar** | white fill up to a small black playhead. The current time sits above the playhead; the full track length is printed in white at the far right. The bar stops just short of the total |
| **`-` / `x`** | header window controls: bare glyphs that blend into the header (no boxes) and brighten on hover. `-` minimises, `x` closes Curator |
| **`Cmds`** | full command reference card (also by typing `commands`, `show commands` or `help`) |
| **`Theme`** | live appearance editor with five tabs: **Theme**, **Background**, **Player**, **General**, **Access** - see Appearance below |
| **cog** | the gear icon between `Theme` and `Debug` (drawn like the transport icons): the Settings panel - **Debug on Startup**, **Auto-Update**, **Headless**. Apply writes `config.json`. Hover any setting **name** (or its control) for a tooltip explaining what the setting does |
| **`Debug`** | live debug log on/off - sits right **before `Log`**. Opens a borderless Debug window beside Curator that tails what it is actively doing, timestamped: startup, every typed command and the branch it matched, each Spotify poll and its result, queue reads, track changes, feed lines and errors, plus a heartbeat every 5 s when idle. Click again (or the window's `x` / Esc) to stop recording and close it. The same lines are saved to `snapshots/debug.log`. **Settings ▸ Debug on Startup** turns it on at every launch |
| **`Log`** | expands the log from its compact rows (5 by default; 5 / 10 / 99 under **Theme ▸ Access ▸ Log rows**) to up to **99 entries** (the newest 99). The window grows to fit - clamped to your monitor's work area, so on a 1080p screen about 60 rows are visible and you scroll for the rest. Lights up while expanded; click again to fold back in the spot the window grew from. Stays expanded through a Theme Apply |
| **shuffle** | the crossing-arrows icon at the start of the transport cluster: toggles Spotify shuffle (`shuffle on` / `shuffle off`). **Lit in the accent colour while shuffle is on**, dim while off. Undoable |
| **repeat** | the looped-arrow icon after `▶▶`: click to cycle **off -> all -> one** (Spotify's `off` / `context` / `track`). Lit in the accent colour for all and one; for **one** a small `1` appears inside the loop. Undoable |
| **`◀◀` `⏸`/`▶` `▶▶`** | back, play/pause, next - player-style icons, rendered with PIL at 4x and scaled down so they are smooth. The toolbar is its **own bar below the player card** - the card ends just below the progress bar, and neither the player panel nor the log shell touches the toolbar panel. The middle glyph mirrors the real player state; the click acts on the opposite of it. A skip Spotify refuses (start of the playlist) is **greyed out** instead of firing a doomed request. **Next and back are Spotify's own skips only** (`next` / `previous`): Curator never picks what plays next, so the queue, autoplay and Spotify's recommendations stay exactly as Spotify has them. **`▶`** while paused resumes Spotify's own context untouched; with nothing at all to resume it starts Liked Songs so the button is never a dead press |
| **`Up Next... [1/2]`** | the next song plus its queue position: first of two queued, with a small faded cover. Plain `Up Next...` when nothing is queued. If the now-playing or up-next title approaches the edge of its column, it shortens with `...` and fades into the card instead of clipping |
| **log** | last commands + results. 5 rows at a time, or up to 99 with **Log**. Wheel scrolls back, `↑`/`↓` recall + scroll. Shares one continuous panel with the input box (no divider line); the panel fades from the log colour to the input colour between the two boxes, and the lowest rows fade gently toward the command line - no row is ever hidden. A typed command shows as **one** row (`› command`). Every action that writes to Spotify is read back: the result ends in **✓** when Spotify confirms it (`Liked it ✓`) or **✗** shown in amber when it does not (`Liked it ✗`); a line with no mark could not be checked |
| **input** | type a command and press Enter. `↑`/`↓` walk this session |

The text buttons (`Cmds`, `Theme`, `Debug`, `Log`), the cog and the five transport
boxes all share one height with even gaps, so the row lines up top and bottom. With
**Larger Buttons** on, keep the window wide enough for the row. The rounded panel
corners are drawn 3x supersampled, so the curves are smooth instead of pixel-stepped.

Text follows one rule: standalone labels, buttons, placeholders and setting names
are **Title Case** (`Nothing Playing`, `Queue Empty`, `Show Clock`), while feedback
lines and other sentences keep sentence case with a capital first letter.

### Appearance (`Theme` button)

Opens to the right of the Curator window, top edge in line with it, and stays in
line on every tab click (borderless panel, drag by its header, `Esc` or its `x`
closes). Five tabs; unsaved edits stay while you switch tabs, **Apply** saves and
redraws the whole window while leaving the panel open so you can test back to
back, **Close** discards, **Reset tab** / **Reset all** fill the defaults until
Apply. Every setting name has a hover tooltip.

- **Preview changes live** (checkbox at the bottom, above Apply): while ticked, every
  change on any tab is shown in the Curator window straight away - in memory only,
  nothing is written to `appearance.json`. **Apply** still saves. Unticking it, or
  closing the panel, puts the saved theme back; the edits stay in the panel so you
  can tick it again or Apply them later. A preview never moves the window.
- Tabs are built the first time you open them and then kept behind each other, so
  switching between already-opened tabs is near-instant.

| Tab | What you can change |
| --- | --- |
| **Theme** | 6 presets - **Nebula Glass** (default), **Velvet Silk** (purple), **Aurora Drift**, **Solar Bloom**, **Ocean Tide**, **Mono Contrast** - and a 4-column colour grid to fine-tune any of the 14 colours with a colour picker |
| **Background** | Backdrop style (Silk, Aurora, Bloom, Waves, Nebula, Gradient); glow colours from **Album art**, **Preset** or a **Custom hue**; preset glows; sliders for Glass opacity, Backdrop dim, Blur, Grain, Brightness, Saturation, Contrast, Vignette, Pattern size, Particles; Pattern direction; Motion off/subtle/full; an optional custom background picture |
| **Player** | Window size (type it, or **Standard** 600x360 / **Compact** 500x284); Position (Center, the four corners, or Last spot); Always on top; Vinyl deck (a static record beside the cover) |
| **General** | Show clock, Show date, Clock size (Small / Medium / Large), Motion frame rate (10 / 15 / 30 fps), version |
| **Access** | Text scale 100 / 115 / 130 / 150%; High contrast (Mono Contrast); Reduced motion; Larger buttons; Strong focus ring; Colour-blind-safe status colours; Extended tooltips; Log rows 5 / 10 / 99; **Keyboard shortcuts...** |

---

## 3. Typed commands and how they behave

Type into the `> ` box and press Enter. The last 5 commands and their results sit
directly above the box; `↑` / `↓` recall earlier entries and scroll the log, and
the mouse wheel scrolls the log back through the session. **Cmds** (or `commands`)
opens the full reference card.

**Playback** - `play` · `pause` · `stop` · `next` · `skip` · `back` · `replay`
**Music** - `play <playlist>` · `play liked songs` · `play song <title>` ·
`play album <name>` · `play artist <name>` · `play <song>`
**Queue** - `queue <song>` · `queue playlist <name>` · `queue artist <name>` ·
`skip queued` · `clear queue`
**Mix** - `mix <n> <song>` · `mix <song> playlist`
**Volume** - `volume 50` · `louder` · `quieter` · `mute` · `unmute`
**Position** - `skip ahead 30` · `go back 15` · `restart`
**Other** - `repeat on|off|song` · `like this` · `unlike this` ·
`shuffle on|off` · `what is playing` · `undo` · `commands` · `close`

### How playback and the queue behave

Spotify's own playback is always preferred; Curator only starts something when
Spotify has nothing to continue with.

- **`play <song>` / `play song <title>` / a song from your library / `play album` /
  `play artist` / `play <playlist>`**: the track starts inside a **context** - a
  single song plays as its **album** positioned at that track. So after the song
  the rest of the album carries on, and when the context ends **Spotify's own
  autoplay** takes over - keep **Settings ▸ Playback ▸ Autoplay** switched on in
  the Spotify app for it to keep suggesting songs. The album lookup is cached in
  `snapshots/album-context.json`.
- **`play` / `▶` when paused**: a plain resume - Spotify's context, queue and
  autoplay are untouched. If there is **nothing to resume**, it starts Liked Songs
  as a real context, or resumes the last single track inside its album. Pressing
  `▶` is never a dead press.
- **`queue <song>` while something is playing**: queues the song right after the
  current one, then Spotify goes on with its own context and autoplay. **If
  nothing is playing** the song is started (in its album) instead, and the log says
  so; `queue playlist` / `queue artist` / `mix` start the first track and queue the
  rest behind it the same way.
- **`next` / `back` / `replay` / `undo`** stay Spotify's own transport. Only when
  Spotify refuses `previous` (start of a context) does Curator replay the
  remembered song by URI - also inside its album, so playback still carries on
  afterwards.

### What the bigger commands do

| Command | Behaviour |
| --- | --- |
| `mix [n] <song>` | **Queues** n songs near `<song>`, e.g. `mix 12 [SONG]` (default 20). Nothing is left in your account. **No song is used twice**: copies of the same song (same title + primary artist, across releases) collapse to the one you liked most, and the seed song itself never comes back through another copy - a library with fewer distinct songs gives a shorter mix rather than a repeat |
| `mix <song> playlist` | Opt in to creating a playlist "Mix - <song>" instead (see the limitation below) |
| `undo` | Reverses the **last action** and remembers the last **3** actions, so repeat `undo` to walk them back (a 4th says nothing is left). Each kind has its own inverse: play<->pause, like<->unlike; volume, repeat, shuffle and seek put the old value back; anything that changed the track uses **Spotify's own `previous`** so the queue and play context stay intact (only if Spotify refuses does it replay the **song you were on before** by URI). **A queue command unqueues what it added**: Spotify has no API to delete a queued song, so one that is playing right now is skipped at once and one still waiting is skipped the moment it starts. `clear queue` and `mix ... playlist` cannot be undone |
| `clear queue` | Empties the queue. Spotify has **no clear-queue API**, so this physically skips through every queued song (capped at 25) and leaves you on the last one. Asks for `confirm` first |

Similarity for both mix forms: same artists first, then artists you share playlists
with, then your most-liked - Spotify's audio-features API is closed to this app, so
it uses your own library signals instead. Dedupe rule: two tracks are the same
song when their normalized title and primary artist match (length is ignored); a
remix or live version carries its qualifier in the title and stays its own song.

> **Playlist limitation:** the app can *create* a playlist and *add songs*. It
> cannot change a playlist's visibility (`public: false` is accepted with 200 but
> silently ignored) or delete one (`DELETE .../followers` -> 403). That is why `mix`
> queues by default and creating is opt-in.

---

## 4. How it works (short version)

```
typed command -> matcher -> Spotify Web API (kept-alive HTTPS connection)
                   <1 ms            ~60 ms
```

- **Matching**: `_match_phrase` finds the intent anywhere in the sentence, and for
  explicit `play/queue` requests falls back to the nearest library title.
- **API connection**: one kept-alive HTTPS connection to Spotify is reused for
  every call; a pooled socket the server has closed is retried once on a fresh
  connection. Up to 4 idle sockets are kept for the poller and the command worker.
- **Polling (adaptive, backs off when idle)**: only a command or a player button
  opens a **5 s fast window** (1 s while playing, 2 s paused); once it lapses the
  poller settles to **6 s** while a track plays on screen. A track change and the
  launch no longer open a fast window - the poll that saw the change already
  carries the new track. When Curator is not in use it slows right down: **12 s**
  when the card is visible but paused or nothing is playing, **60 s** while
  minimised or tray-only and playing, and **300 s** while minimised/tray-only and
  paused or empty. The queue is only read when the card can show it (60 s
  playing, 180 s paused), never while hidden or nothing plays. Restoring the
  minimised window refreshes at once, and any command wakes the poller, so the
  card updates in under a second; 5 s after an error. Queue reads get a 3 s
  settle window so a just-queued song appears immediately, and the window stops
  re-reading the moment a read shows the song that was queued (v1.3.1).
  Confirmations read Spotify back at most twice (`VERIFY_TRIES = 2`) - except
  queue adds, which Spotify's own accepted write (`204 Command received`)
  confirms without a read-back, and `queue <song>`, which checks your library
  (no API call) before a catalog search. Result: `queue <song>` ~2-3 calls
  instead of ~8-10, `mix 20` ~21-22 instead of ~26-28 - the 20 queue writes are
  the floor, because Spotify's queue endpoint takes one song per request (there
  is no batch form). `what is playing` polls once, and the playlist-name cache
  is refreshed once in the background at launch.
- **Windows media session (SMTC) - the event-driven source** (v1.3.0): when
  Spotify (or a supported player) publishes a media session, now-playing state
  comes from Windows instead of the API (`curator/smtc.py`,
  `winrt-Windows.Media.Control`): title, artist, play state and position arrive
  as **events** (the card updates the moment the player changes) at **zero
  Spotify API calls**. The API is then read only for what the session cannot
  carry - track URI (link-back, undo), cover URL, volume, shuffle/repeat and
  skip flags (`_api_enrich`) - once per track change while visible, on a slow
  refresh (60 s playing / 180 s paused), after a command or a window restore,
  plus the queue at its usual cadence. A pure queue command (`queue`, `mix`,
  `queue playlist/artist`) does not force that refresh - it cannot change what
  is playing. Minimised or tray-only: **no API calls
  at all**. No session (winrt missing, player closed, or `"smtc": false` in
  `config.json`) = the API poller below runs exactly as before. Visible and
  idle: about 120-180 calls/hour instead of ~660.
- **Quota lock**: a 429 asking for more than 30 s (`Retry-After`, Spotify's
  `QUOTA_EXCEEDED`) is stored as a deadline and not retried - every request fails
  at once with `Spotify rate limit: too many requests - try again in ...` until
  it expires. Shorter waits are waited out. Local commands keep working during a lock.

---

## 5. Maintenance

| Command | Does |
| --- | --- |
| `py -3 curator.py doctor` | Checks Windows version, python, dependencies, login, player and library snapshot |
| `py -3 curator.py backup --note "before-x"` | Zips the code into `backups/code-<stamp>.zip` (keeps the newest 30 days) |
| `py -3 curator.py rollback --list` | Lists code backups |
| `py -3 curator.py rollback` | Restores the newest (asks first; `--yes` to skip) |
| `py -3 curator.py collect` | Refreshes the library snapshot used for matching and mixes (also auto-refreshed after 30 days, 20 s after launch) |
| `py -3 curator.py update` (`--check`) | Installs the newest version from GitHub; settings, theme, token, snapshots, backups and personal edits stay |

**Tests:** `py -3 curator\tests\test_matcher.py` (46),
`test_engine.py` (37), `test_gui_smoke.py` (110), plus `py -3 curator\curator.py selftest`.
The GUI tests re-launch themselves on a private hidden Windows desktop, and park
every window far off-screen before it is first shown, so a test run never opens
a visible window, adds a taskbar button or changes focus. CI runs directly
because the runner is already non-interactive (`CURATOR_SHOW_TEST_WINDOWS=1`
puts the windows back on your desktop when deliberately working on visuals).

**Installing elsewhere:** `py -3 -m pip install -r requirements.txt` (Pillow and pystray).

### Settings you can edit by hand (`config.json`)

| Key | Default | Meaning |
| --- | --- | --- |
| `client_id` | (required) | Your Spotify app's Client ID (or the `CURATOR_CLIENT_ID` environment variable) |
| `redirect_port` | 8888 | Local port for the OAuth callback; the redirect URI is `http://127.0.0.1:<port>/callback` |
| `description_prefix` | `Another banger...` | Text every `create` playlist description starts with (`create --no-prefix` skips it for that playlist) |
| `confirm_destructive` | true | Ask before `close` / `clear queue` |
| `debug_on_startup` | false | true = open the live debug log (and its Debug window) automatically on every launch; same as the **Debug on Startup** checkbox in Settings |
| `auto_update` | false | true = at every launch check GitHub for a newer version and install it in the background (it runs next launch). Never touches `config.json`, the login token, `appearance.json`, `snapshots/` or `backups/`. If there is no connection at launch the check is skipped quietly and Curator starts normally; same as the **Auto-Update** checkbox in Settings |
| `github_token` | (empty) | Optional GitHub token (read-only access to the repo) for auto-update **only while the repo is private**; a public repo needs no token |
| `headless` | false | true = launch with no window at all - just the tray icon. Tray icon ▸ Exit closes it. Same as the **Headless** checkbox in Settings, or `curator_gui.py --headless` |

---

## 6. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `py ...` says "Python was not found" | use `py -3` - bare `py` with a script argument hits the Microsoft Store stub on some PCs |
| Command runs but the card lags | it should not - a command wakes the poller straight away; between commands it settles to 6 s while playing (12 s paused/empty; 60 s when minimised) and goes fast (1 s for 5 s) after any command, player button or restoring the window (not after a track change or the launch). Check `doctor` if it still lags |
| Wrong song plays | add the artist too (`play [SONG] [ARTIST]`), or add it to a playlist (library wins) |
| Offline / no internet | commands reply `Offline - no internet connection. Spotify can still play downloaded songs; Curator needs internet to control it`. Curator reconnects by itself when the connection returns, and auto-update skips quietly on launch |
| `Up Next` says "Queue Empty" | nothing is queued and nothing follows (single track, no playlist) |
| `back` / `prev` errors or does nothing | Curator uses Spotify's own `previous`; only when Spotify refuses it (start of a playlist / single track) does the app replay the song it saw you on before, by URI |
| Any "Spotify refused" message | `py -3 curator.py doctor` prints the device and what Spotify is refusing right now (`refuses now: pausing, skipping_prev, ...`) |
| "Spotify rate limit: too many requests - try again in ..." | Spotify locked the app for the time shown (429 `QUOTA_EXCEEDED`). Curator sends nothing until it expires - wait it out; sending early only extends the lock. Local commands keep working |
| Something looks wrong | Click **Debug** (before **Log**) or tick **Debug on Startup** in Settings and restart. The Debug window shows every command, what it matched, and each Spotify poll and its result. If it still misbehaves, send the last lines of `snapshots/debug.log` |

Logs: `snapshots/gui.log`, `snapshots/debug.log` (only after the Debug log has been turned on).

---

## 7. Files

| File | What it is |
| --- | --- |
| `curator_gui.py` | The window (Tk), panels, polling |
| `curator.py` | Engine: Spotify API, matcher, mixes, library, CLI |
| `setup_wizard.py` | First-run setup window (4 steps) |
| `config.json` | Settings (hand-editable) |
| `appearance.json` | Theme, background, player, general and accessibility settings from the Theme panel (Nebula Glass defaults) |
| `snapshots/` | Logs, library index (`collection.json`), cached album contexts, playlist cache, `alltime` output |
| `backups/` | Pre-edit playlist snapshots and code backups (code backups kept 30 days) |
