# Curator

A desktop companion for Spotify on Windows. Type (or click) what you want and
Curator does it: play, pause, skip, queue, mix, undo, like, volume, seek - with a
live now-playing card, a searchable command log and a local library index. Local-
first, no telemetry.

![Curator](docs/screenshot.png)

**Jump to:** [What it does](#what-it-does) · [Requirements for Use](#requirements-for-use) · [Setup](#setup) · [Customization Options](#customization-options) · [Commands](#commands) · [Limitations, Privacy, Testing & Licensing](#limitations-privacy-testing--licensing) · [More docs](#more-docs)

---

## What it does

- **Command box**: type commands like `play [SONG]`, `queue [PLAYLIST]`, `mix 12 [SONG]`, `volume 50`, `undo` and press Enter. The last rows sit above the box; `↑` / `↓` recall this session's commands and the mouse wheel scrolls back through older results.
- **Playback control**: play, pause, next, back, replay, volume, seek, like, shuffle, repeat. A single song plays inside its **album context**, so Spotify carries on (and autoplays) after it; `play` with nothing to resume starts Liked Songs instead of doing nothing.
- **Queue**: queue a song, a playlist or an artist; `skip queued` drops the last queued song; `clear queue` empties it. If nothing is playing, the first track is started so the rest has something to play after.
- **Mixes**: `mix 12 [SONG]` queues 12 songs from the neighbourhood of a song in your own library (same artists, then artists you share playlists with). **Every song appears once**: copies of the same song collapse to the best-ranked one, and the seed song is never added back through another copy.
- **Lean queue commands** (v1.3.1): `queue` / `mix` / `queue playlist|artist` confirm on Spotify's accepted write instead of re-reading the queue, `queue <song>` checks your own library before a catalog search, a pure queue add skips the API refresh (nothing about the current song changed), and the up-next list is re-read only until it shows the song you just queued. Spotify's queue endpoint takes one song per request, so a 20-song mix is always 20 writes - the calls around them drop by two thirds.
- **Undo**: reverses the last action - remembers the last 3 (play/pause, like, volume, repeat, shuffle, seek, track changes, queued songs).
- **Live card without polling (Windows media session)**: when Spotify is open, Windows' own media session (SMTC) supplies the title, artist, play state and position as *events* - the card updates the moment the player changes and Curator stops asking Spotify's API for that state (no API calls while nothing changes, none at all while minimised). The API is read only for the track link, cover art, volume, shuffle/repeat and the queue. No session or no `winrt` package (`"smtc": false` turns it off): the API poller takes over automatically.
- **Playlist tools (CLI)**: edit plans to reorder / add / remove tracks with a preview and automatic backup first, plus recipe-based playlist creation and a one-command restore.
- **All-time ranking**: `alltime --top 100` scores your library from Liked Songs, playlist membership and Spotify's long-term affinity ranking.
- **UI**: borderless window with a rendered glass backdrop and rounded panels, a top-left clock + date callout with the volume readout and **M** mute button beside it, a live now-playing card (cover, title, up-next with queue position, progress bar with a moving time ticker), a **toolbar bar** underneath (shuffle, back, play/pause, next, repeat, plus the Settings cog), **Cmds** (every command), **Theme** (appearance editor), a live **Debug** log and a **Log** button that expands the log from 5 rows to up to 99 entries.
- **Tray-only mode** and **auto-update** are one tick each in the cog (Settings) panel.

---

## Requirements for Use

| Requirement | Detail |
| --- | --- |
| **Windows 10 or 11, 64-bit** | Only Windows is supported (global hotkey and window code are Win32 only). Older Windows exits with a clear message |
| **A Spotify account (Premium)** | Spotify requires **Premium** for playback control. Reading and searching the library works without it |
| **The official Spotify desktop app** | Signed in on the same PC; one client only (third-party clients are not supported) |
| **Your own Spotify app (Client ID)** | Free, takes ~1 minute - see [Setup](#setup). No client secret needed |
| **Python 3.10+** | Only for the manual route and `install.bat` (developed and tested on 3.11). The installer bundles its own Python |
| **An internet connection** | Needed to talk to Spotify. Downloaded songs still play offline; Curator says so instead of failing silently |

`py -3 curator.py doctor` prints the live state of every requirement (and what is
still missing). The full checklist is in **[SETUP.md](SETUP.md)**.

**Before you install, read the [Privacy Policy](PRIVACY.md)**: what Curator reads from
Spotify, what it keeps on your PC, and how to disconnect and delete everything.

---

## Setup

**The only thing you must provide is your own Spotify app's Client ID.** Everything
else has a working default. Pick one of the three paths below.

### 1. Fastest path - the installer (no Python knowledge needed)

1. Download `Curator-Setup-<version>.exe` from
   [Releases](https://github.com/PacketL0st/Curator/releases) and run it.
2. It is self-contained - Python 3.11 and every package travel inside it - so
   installing is a plain file copy (about 15 seconds): no admin prompt, no system
   Python, no internet, and the progress bar is the whole install. It makes Start
   Menu and desktop shortcuts and starts Curator.
3. The **first-run wizard** opens by itself (below).

### 2. From the folder - `install.bat`

Download the repo and double-click **`install.bat`**. It does the same preparation
in place (installs Python with winget if one is missing, creates a private `.venv`,
installs the packages, makes shortcuts) and starts Curator. Re-running it is safe -
it only updates. The first-run wizard opens by itself.

### 3. The first-run wizard (either path above)

![Curator Setup wizard](docs/setup-wizard.png)

One window, four numbered steps, about 2 minutes - you only do this once:

| Step | What you do | Where the information comes from |
| --- | --- | --- |
| **1. Create a Spotify app (free)** | Click **Open Spotify Dashboard**, *Create app*, tick **Web API**, paste the Redirect URI, save | Dashboard: <https://developer.spotify.com/dashboard> |
| **2. Paste your Client ID** | Copy the app's **Client ID** from the dashboard, paste, **Save** | The Spotify app's page (32 letters and numbers; no secret needed) |
| **3. Sign in with Spotify** | Click **Sign in with Spotify**, approve in the browser | Your Spotify account (Premium for playback control) |
| **4. Index your library** (recommended, optional) | Click **Index Library** (can be skipped and run later with `py -3 curator.py collect`) | Read automatically from your Spotify library |

### Manual setup (if you prefer doing it yourself)

1. **Install the dependencies**

   ```
   py -3 -m pip install -r requirements.txt
   ```

2. **Create a Spotify app** at <https://developer.spotify.com/dashboard> ->
   *Create app*. Add the redirect URI `http://127.0.0.1:8888/callback` (exact string -
   `localhost` is rejected by Spotify), tick **Web API**, save, then copy the
   **Client ID** (no client secret needed).

3. **Make your config**

   ```
   copy curator\config.example.json curator\config.json
   ```

   Open `curator\config.json` and paste your client ID into `client_id`.

4. **Authorize**

   ```
   py -3 curator\curator.py login
   ```

   A browser opens; approve, and a token is saved locally.

5. **Index your library** (one-off, powers matching, mixes and undo)

   ```
   py -3 curator\curator.py collect
   ```

6. **Run it**

   ```
   py -3 curator\curator_gui.py
   ```

   (Or use the CLI: `py -3 curator\curator.py --help`.)

### Where everything lives

Every piece of information Curator can ask for, where you get it, where it is kept,
and how to check it. Everything marked *optional* has a working default.

| What | Where you get it | Where it lives | Check it with |
| --- | --- | --- | --- |
| **Spotify Client ID** (required) | <https://developer.spotify.com/dashboard> -> your app -> *Client ID* | `curator/config.json` -> `"client_id"`, the wizard's step 2, or the environment variable `CURATOR_CLIENT_ID` | `py -3 curator.py doctor` -> `spotify login` |
| **Redirect URI** | Fixed: `http://127.0.0.1:8888/callback` (Copy button in the wizard) | Pasted into your Spotify app's settings (dashboard) | - |
| **Spotify login** | Approve once in the browser (`login`, or wizard step 3) | `curator/.curator_token.json` (git-ignored; refresh token lasts 180 days - run `login` again when it expires) | `py -3 curator.py doctor` |
| **Library index** (optional, recommended) | Built automatically (`collect`, or wizard step 4) | `curator/snapshots/collection.json` | `py -3 curator.py collect` |
| **Theme, background, window, clock, accessibility** (optional) | The **Theme** panel in the app | `curator/appearance.json` | - |
| **Startup options** (optional) | The **cog** Settings panel in the app | `curator/config.json` (`debug_on_startup`, `auto_update`, `headless`) | - |
| **Playlist description prefix** (optional) | The text every `create` playlist starts with | `curator/config.json` -> `"description_prefix"` (default `Another banger...`) | - |

**Never committed** (git-ignored, stay on your PC): `curator/config.json`,
`.curator_token.json`, `snapshots/` (library index, cached album context, playlist
list, logs), `backups/`. See [SETUP.md](SETUP.md) for the full table.

---

## Customization Options

### Theme editor (`Theme` button)

![Theme editor - Theme tab](docs/theme-editor.png)

Opens to the right of the Curator window, top edges in line, and stays in line on
every tab. Five tabs; unsaved edits stay while you switch tabs, **Apply** saves and
redraws the window (the panel stays open so you can test back to back), **Close**
discards. Every setting name has a hover tooltip. **Preview changes live** (checkbox
above Apply) shows edits instantly without saving - untick it or close the panel to
put the saved theme back. Saved to `curator/appearance.json`.

| Tab | What you can change |
| --- | --- |
| **Theme** | 6 presets - **Nebula Glass** (default), **Velvet Silk** (purple), **Aurora Drift**, **Solar Bloom**, **Ocean Tide**, **Mono Contrast** - plus a colour grid to fine-tune any of the 14 colours |
| **Background** | Backdrop style (Silk, Aurora, Bloom, Waves, Nebula, Gradient); glow colours from Album art / Preset / Custom hue; sliders for Glass opacity, Backdrop dim, Blur, Grain, Brightness, Saturation, Contrast, Vignette, Pattern size, Particles; Pattern direction; Motion off/subtle/full; a custom background picture |
| **Player** | Window size (type it, or **Standard** 600x360 / **Compact** 500x284); Position (Center, the four corners, or Last spot); Always on top; Vinyl deck (a static record beside the cover) |
| **General** | Show clock, Show date, Clock size (Small / Medium / Large), Motion frame rate (10 / 15 / 30 fps) |
| **Access** | Text scale 100 / 115 / 130 / 150%; High contrast (Mono Contrast); Reduced motion; Larger buttons; Strong focus ring; Colour-blind-safe status colours; Extended tooltips; Log rows 5 / 10 / 99; **Keyboard shortcuts...** |

![Theme editor - Background tab](docs/theme-background.png)
![Theme editor - Access tab](docs/theme-access.png)

### Settings panel (cog button)

Three startup options, each with a hover tooltip on its name and its checkbox.
**Apply** writes `config.json`; the choices take effect on the next launch.

| Setting | Default | What it does |
| --- | --- | --- |
| **Debug on Startup** | off | Run the live debug log automatically every launch - records what Curator is doing (`snapshots/debug.log`) and opens the Debug window. The Debug button turns the same log on or off at any time |
| **Auto-Update** | off | Check GitHub for a newer version at every launch and install it in the background (the new version runs next launch). Never overwrites settings, theme, token, library cache or backups; skips quietly when offline |
| **Headless** | off | Tray only - no window. The icon sits in the system tray; right-click it -> **Exit** closes Curator |

### Tray-only mode

Tick **Headless** in Settings (or start `curator_gui.py --headless`). Curator starts
with **no window at all** - just its icon in the system tray. Right-click the tray
icon -> **Exit** closes it. Set `headless` back to `false` (or untick it in Settings
and restart) for the window again.

### Auto-update

Tick **Auto-Update** in Settings, or run `py -3 curator.py update` (`--check` only
reports). It downloads the newest code from GitHub and installs it ready for the
next launch. It never overwrites `config.json`, the login token, `appearance.json`
(the theme), `snapshots/`, `backups/` or personal edit recipes - only code and docs.
With no connection at launch the check is skipped quietly; auto-update can never
block the app.

### Settings file (`config.json`)

Everything Curator reads lives in `curator/config.json` (start from
`curator/config.example.json`). Keys: `client_id`, `redirect_port` (8888),
`description_prefix`, `confirm_destructive`, `debug_on_startup`, `auto_update`,
`headless`, `smtc` (`true` = use the Windows media session for now-playing state;
`false` = always poll the API), `github_token` (only while a repo is private). Full reference with
defaults: [GUIDE.md §6](GUIDE.md#6-maintenance).

---

## Commands

Everything below is typed in the input box and run with Enter, or clicked on the
toolbar. `[SONG]` = song title, `[ARTIST]` = artist, `[PLAYLIST]` = playlist name,
`<n>` = a number. Press **Cmds** (or type `commands`) for the list in the app.

![Commands window](docs/commands.png)

### Typed commands

| Group | Command | What it does |
| --- | --- | --- |
| **Playback** | `play` · `resume` | Resume Spotify's current context; with nothing to resume, starts Liked Songs |
| | `pause` · `stop` · `stop music` · `stop the music` · `stop playback` | Pause the song |
| | `next` · `skip` · `skip it` · `skip this song` · `next song` | Spotify's own next track |
| | `back` · `previous` | Spotify's own previous track |
| | `replay` · `play last` · `play it again` | Replay the last song from its start (with no history: restarts the current song) |
| **Playing music** | `play <playlist>` | Play one of your own playlists by name |
| | `play liked songs` | Play your Liked Songs |
| | `play song <title>` | Play a song by title (Spotify catalog search) |
| | `play <song>` (or just the title) | Play a song from your own library |
| | `play album <name>` | Play an album |
| | `play artist <name>` | Play an artist |
| **Queue** | `queue <song>` | Queue a song to play next (if nothing is playing, starts it) |
| | `queue playlist <name>` | Queue the first 20 tracks of a playlist |
| | `queue artist <name>` | Queue the first 20 tracks of an artist |
| | `skip queued` · `remove last queued` | Skip the track Curator queued, once it is playing |
| | `clear queue` | Empty the queue (skips through it - asks `confirm` first) |
| **Mix** | `mix <n> <song>` | Queue n (default 20) songs near `<song>` from your library - `mix 12 [SONG]`. No song twice: copies of the same song collapse to one and the seed is excluded; a thin library gives a shorter mix rather than a repeat |
| | `mix <song> playlist` | Create a private playlist "Mix - <song>" instead (opt-in) |
| **Undo** | `undo` | Reverse the last action; remembers the last 3 |
| **Volume** | `volume <0-100>` | Set the volume, e.g. `volume 50` |
| | `louder` · `volume up` · `quieter` · `volume down` | Nudge the volume ±10 |
| | `mute` · `unmute` | Mute / restore |
| **Position** | `skip ahead <n>` · `go back <n>` | Seek by n seconds |
| | `restart` · `start over` | Back to the start of the song |
| **Likes** | `like this` · `save this` · `unlike this` | Like / unlike the playing song. `unlike` also removes a saved duplicate copy of the same recording, and says `already liked` / `wasn't in liked songs` when there was nothing to change |
| **Repeat** | `repeat on` · `repeat off` · `repeat song` | Repeat the context / off / the one song |
| **Shuffle** | `shuffle on` · `shuffle off` | Toggle shuffle |
| **Info** | `what is playing` | Current song |
| **App** | `commands` · `help` | Open the command reference card |
| | `close` · `shut down` · `exit` | Close Curator (asks `confirm` first) |

### Keyboard / mouse

| Control | Action |
| --- | --- |
| **Enter** in the input box | Type and run a command |
| **↑ / ↓** | Recall earlier commands and scroll the log |
| Mouse wheel | Scroll the log back through the session |
| **Cmds** | The command reference card |
| **Theme** | Appearance editor |
| **Cog** (gear icon) | Settings panel (Debug on Startup, Auto-Update, Headless) |
| **Debug** | Live debug log on/off |
| **Log** | Expand the log to up to 99 entries |
| **Shuffle ◀◀ ⏸/▶ ▶▶ Repeat** | Shuffle on/off (lit in the accent while on) · back · play/pause · next · repeat cycles off -> all -> one (repeat-one shows a small 1 inside the loop). Back and next grey out when Spotify forbids the skip |
| **M** + `XX%` | Header, right beside the clock + date: click **M** to mute (0%) or unmute (restores the last volume); `XX%` is the live Spotify volume on the active device, amber while muted |

### CLI (`py -3 curator.py <command>`)

| Group | Command | What it does |
| --- | --- | --- |
| **Playback** | `player` | What is playing now (track, progress, device, volume, shuffle) |
| | `play` / `pause` / `next` / `prev` / `replay` | Transport |
| | `like` / `like --remove` | Like or unlike the playing track |
| | `volume --set 40` / `volume --down` | Set or nudge the volume |
| | `shuffle on` / `off` | Toggle shuffle |
| **Your music** | `query "text" [--online]` | Search your own collection |
| | `playlists` / `show NAME` | List playlists / print a playlist's tracks |
| | `search QUERY` / `song QUERY` | Search the Spotify catalog / play a song by name |
| **Edit playlists** | `create --file F` | Build a playlist from a recipe |
| | `plan NAME --file F` / `apply NAME --file F --yes` | Preview an edit / apply it (backs up first) |
| | `undo NAME --yes` | Restore a playlist from its most recent backup |
| **Library** | `now` | What is playing right now (official Spotify player) |
| | `collect` / `alltime --top 100` | Build or refresh the library index / score an all-time top-N |
| **Setup** | `window` | Restore, move and maximise the Spotify window on the second display |
| | `login` / `me` | Authorise (or re-authorise) / account check |
| | `logout` / `erase [--all]` | Disconnect (delete the stored token) / delete all data Curator stored on this PC |
| | `doctor` / `backup` / `rollback` | Check the setup / zip the code / restore a code backup |
| | `selftest` / `update [--check]` | Offline engine tests / install the newest version |

Every flag and format (edit plans, recipes, the `alltime` score): **[COMMANDS.md](COMMANDS.md)**.

---

## Limitations, Privacy, Testing & Licensing

### Limitations

- **Windows 10+ only.** No macOS/Linux backend; older Windows exits with a clear message.
- **Typed / clicked input only.** Curator is controlled through the command box and
  the toolbar buttons.
- **Official Spotify client only.** Third-party Spotify clients are not supported.
- **Playlist restrictions.** Spotify lets this app create playlists and add songs,
  but renaming/visibility/deleting are refused for many apps. `mix <song>`
  therefore only *queues*; `mix <song> playlist` creates a playlist that may have
  to be deleted by hand in Spotify.
- **No clear-queue API.** `clear queue` has to skip through every queued song
  (capped at 25), which also moves playback forward.
- **Autoplay lives in the Spotify app.** Single songs play inside their album context
  so Spotify continues after them; Spotify's own suggestions after a context ends
  need **Settings ▸ Playback ▸ Autoplay** switched on in the Spotify app (the API
  can't toggle it). Curator never picks what plays next: `next` / `back` are
  Spotify's own skips. If Spotify has nothing next it says so and changes nothing.
- **A device must be active.** Keep Spotify open on the machine for transport
  commands.
- **Library cache refreshes itself after 14 days** at launch (in the background);
  `collect` rebuilds it on demand. Code backups older than 30 days are pruned
  automatically.
- **First-run wizard, by design:** a Spotify app is in Spotify's personal tier -
  the owner plus a few users. Each user makes their own free app; there is no
  shared key.

### Privacy

- The full policy is **[PRIVACY.md](PRIVACY.md)**: every permission, every file kept
  on your PC, every network destination, and how long data is kept.
- `curator/config.json`, `.curator_token.json` and `snapshots/` (library index,
  caches, logs) stay on your machine and are git-ignored. There is no telemetry.
- The login token is **encrypted at rest** with Windows DPAPI (readable only by your
  Windows user). No client secret exists: sign-in is PKCE with your own Client ID.
- **Disconnect / delete at any time:** `py -3 curator.py logout` deletes the stored
  token, and `py -3 curator.py erase` deletes the token, `snapshots/` and `backups/`
  (`--all` also removes `config.json` and `appearance.json`).

### Testing

```
py -3 curator\curator.py selftest
py -3 curator\tests\test_matcher.py
py -3 curator\tests\test_engine.py
py -3 curator\tests\test_gui_smoke.py
```

- `selftest`: offline engine checks. `test_matcher` (50): command matching, playback
  parsing, queue, mix dedupe, undo, confirmed writes, like/unlike copies.
  `test_engine` (37): library cache, backup pruning, update/token handling, privacy
  and the command reference. `test_gui_smoke` (131): the real Tk window, panels,
  editor, wizard, log rows, the fade-in launch, the tray and the Windows media
  session (SMTC) source + poller path (fake session, no player needed).
- The GUI suite re-launches itself on a **private hidden Windows desktop** and parks
  every window off-screen before it is first shown, so a test run never opens a
  visible window, adds a taskbar button or changes focus.
- CI ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)) runs lint
  (`ruff check .`), the selftest and all three suites on every push. The installer
  build ([`installer.yml`](.github/workflows/installer.yml)) only runs by hand or on
  a `v*` tag.

### Licensing & Attribution

- **MIT** - see [LICENSE](LICENSE). Current version: the `VERSION` file at the top of
  the repo. Not affiliated with or endorsed by Spotify.
- **Spotify attribution:** music metadata, cover art and playback information are
  supplied by Spotify. In the window, clicking the album cover opens the playing
  track on <https://open.spotify.com> (the link back to the content), and the
  Settings panel shows the official Spotify logo for attribution. "Spotify", the
  Spotify logo and the Spotify marks are trademarks of Spotify AB; `curator/branding/`
  keeps the unmodified logo exactly as published in Spotify's developer brand assets
  and uses it only to attribute content.
- **Curator icon:** `curator/branding/curator.ico` is an original vinyl-record
  illustration (no Spotify logo elements), used for the window, the shortcut and
  the tray.

---

## More docs

| Document | What it covers |
| --- | --- |
| [GUIDE.md](GUIDE.md) | Full user guide: the window, every button, the Theme editor, how it works, maintenance, troubleshooting, files |
| [COMMANDS.md](COMMANDS.md) | Every CLI flag and command: playback, playlists/recipes, alltime, conventions |
| [PRIVACY.md](PRIVACY.md) | Privacy policy: permissions, what is stored on your PC, what leaves it, retention, disconnect/delete |
| [SETUP.md](SETUP.md) | Complete setup checklist: every input, what is required vs optional, where it lives, what stays on your PC |
| [config.example.json](curator/config.example.json) | Template for `curator/config.json` |
