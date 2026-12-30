# Curator

Voice control for Spotify on Windows. Hold a key, say what you want, let go:
play, skip, queue, mix, undo - plus a live now-playing card, a searchable command
log and a local library index. Speech recognition runs **locally**; no cloud, no
API keys for the voice part.

![Curator](docs/screenshot.png)

**Jump to:** [What it does](#what-it-does) · [Requirements for Use](#requirements-for-use) · [Setup](#setup) · [Customization Options](#customization-options) · [Commands](#commands) · [Limitations, Privacy, Testing & Licensing](#limitations-privacy-testing--licensing) · [More docs](#more-docs)

---

## What it does

- **Push-to-talk** on a key you choose (Numpad Enter by default), or hands-free
  **voice activation**: say **`system command`** or **`hey spotify`** (interchangeable)
  and the mic listens for your request for 15 s. One breath works too:
  `system command play [SONG]` / `hey spotify play [SONG]`. The window closes itself
  after 15 s of quiet; **Mic** toggles voice activation. Recognition tolerates what
  it actually hears (`hey spotifi`, `hey spot if I`, `a spotify`, `spodify`, a
  clipped `spotify ...`).
- **Playback**: play, pause, next, back, replay, volume, seek, like, shuffle,
  repeat. A single song plays inside its **album context**, so Spotify carries on
  (and autoplays) after it; `play` with nothing to resume starts Liked Songs
  instead of doing nothing.
- **Queue**: queue a song, a playlist or an artist; `skip queued` drops the last
  one; `clear queue` empties it. If nothing is playing, the first track is started
  so the rest has something to play after.
- **Mixes**: `mix 12 [SONG]` queues 12 songs from the neighbourhood of a song in
  your own library (same artists, then artists you play in the same playlists).
  **Every song appears once**: copies of the same song (same title + primary
  artist, e.g. album cut and single) collapse to the best-ranked one, and the
  seed song itself is never added back through another copy.
- **Undo**: reverses the last action - remembers the last 3 (play/pause, like,
  volume, repeat, shuffle, seek, track changes, queued songs).
- **History & stats**: `what did i play`, skip tracking, `playstats`, an all-time
  top-N ranking of your library (`alltime --top 100`).
- **UI**: borderless dark window with a rendered glass backdrop and rounded panels,
  a top-left clock + date callout with the volume readout and **M** mute button
  beside it, a live now-playing card (cover, title, up-next with queue position,
  progress bar with a moving time ticker) that ends just below the bar, its own
  **toolbar bar** underneath (never touching the card or the log): shuffle, back,
  play/pause, next and repeat as player-style icons (shuffle and repeat light up
  in the accent colour while on), a **Theme** editor, a Settings panel (the
  **cog** button), **Cmds** (every command), a live **Debug** log and a **Log**
  button that expands the log from 5 rows to up to 99 entries.
- **Headless (tray only)** and **auto-update** are one tick each in Setup.

---

## Requirements for Use

| Requirement | Detail |
| --- | --- |
| **Windows 10 or 11, 64-bit** | Only Windows is supported (audio capture, global hotkey and window code are Win32 only). Windows 8.1 and older exit with a clear message |
| **A microphone** | Any Windows input device. Pick it in **Setup** (hover a setting for its tooltip) or leave the default |
| **A Spotify account** | **Premium** is required by Spotify for playback control. Reading and searching the library works without it |
| **A Spotify client** | The official Spotify desktop app, or a third-party client such as [Spotifast](https://spotifast.rocks). Curator drives whichever one is playing: `launch` starts the client that is installed (Spotifast when its exe is present, otherwise Spotify via its `spotify:` link) and `window` places whichever is running. If a client refuses a Web API control (Spotifast answers 403 to play / next / previous), Curator relays the same action to Spotifast's own local CLI, so the buttons and voice commands still work |
| **Your own Spotify app (Client ID)** | Free, takes ~1 minute - see [Setup](#setup). No client secret needed |
| **Python 3.10+** | Only for the manual route and `install.bat` (developed and tested on 3.11). The installer bundles its own Python |
| **An internet connection** | Needed to talk to Spotify. Downloaded songs still play offline; Curator says so instead of failing silently |
| **Optional extras** | `stats.fm` username (play stats), an OpenAI key (cloud speech instead of local), Toastify + shortcut (personal launcher). Everything else has a working default |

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
2. It is self-contained - Python 3.11 and every package travel inside it (~70 MB
   download) - so installing is a plain file copy (about 15 seconds): no admin
   prompt, no system Python, no internet, and the progress bar is the whole install.
   It makes Start Menu and desktop shortcuts and starts Curator.
   One page asks which **voice recognition model** to use, with the size of each
   download and the recommendation (`tiny.en`). The models are not bundled, so
   the installer is the same size whichever you pick (see the table under
   [Setup panel](#setup-panel-cog-button)); a non-default choice is saved for
   the first launch. Silent installs skip the page and use `tiny.en`.
3. The **first-run wizard** opens by itself (below).

### 2. From the folder - `install.bat`

Download the repo and double-click **`install.bat`**. It does the same preparation
in place (installs Python with winget if one is missing, creates a private `.venv`,
installs the packages, makes shortcuts) and starts Curator. Re-running it is safe -
it only updates. The first-run wizard opens by itself.

### 3. The first-run wizard (either path above)

![Curator Setup wizard](docs/setup-wizard.png)

One window, five numbered steps, about 3 minutes - you only do this once:

| Step | What you do | Where the information comes from |
| --- | --- | --- |
| **1. Create a Spotify app (free)** | Click **Open Spotify Dashboard**, *Create app*, tick **Web API**, paste the Redirect URI, save | Dashboard: <https://developer.spotify.com/dashboard> |
| **2. Paste your Client ID** | Copy the app's **Client ID** from the dashboard, paste, **Save** | The Spotify app's page (32 letters and numbers; no secret needed) |
| **3. Sign in with Spotify** | Click **Sign in with Spotify**, approve in the browser | Your Spotify account (Premium for playback control) |
| **4. Index your library** (recommended, optional) | Click **Index Library** (~30 seconds; can be skipped and run later with `py -3 curator.py collect`) | Read automatically from your Spotify library |
| **5. Voice recognition model** | Pick one (or keep the recommended `tiny.en`) - see the table under [Setup panel](#setup-panel-cog-button) | Downloaded once on first use; the installer is the same size whichever you pick |

### Manual setup (if you prefer doing it yourself)

1. **Install the dependencies**

   ```
   py -3 -m pip install --no-deps faster-whisper==1.2.1
   py -3 -m pip install -r requirements.txt
   ```

   (The first line skips faster-whisper's onnxruntime dependency - ~52 MB that is
   only used for its optional voice-activity filter, which Curator never turns on.)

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
| **Microphone, hold key, wake level, pauses** (optional) | The **Setup** panel in the app | `curator/config.json` (written by Apply) | - |
| **Theme, background, window, clock, accessibility** (optional) | The **Theme** panel in the app | `curator/appearance.json` | - |
| **stats.fm username** (optional) | Your profile URL: `stats.fm/<username>` | `curator/config.json` -> `"statsfm_user"` | `py -3 curator.py now` |
| **Cloud speech key** (optional) | <https://platform.openai.com> -> API keys | `curator/config.json` -> `"cloud_stt": {"api_key": "..."}` | leave empty to keep everything local |
| **Update token** (optional) | A GitHub token with read-only repo access | `curator/config.json` -> `"github_token"` | only needed while the repo is private |

**Never committed** (git-ignored, stay on your PC): `curator/config.json`,
`.curator_token.json`, `snapshots/` (play history, library index, logs),
`backups/`, personal launcher scripts. See [SETUP.md](SETUP.md) for the full table.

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

### Setup panel (cog button)

Input device (enumerated from Windows), hold key (Numpad Enter / Right Ctrl / F9 /
Insert / Scroll Lock), "works from any app", whisper model, wake level, pause
length, **Debug on Startup**, **Auto-Update**, **Headless**. **Apply** writes
`config.json`; it restarts the listener only when a mic/recognition setting changed (and keeps an open listening loop alive with a fresh 15 s window). Every setting has a hover tooltip.

| Whisper model | Download | Speed | Use |
| --- | --- | --- | --- |
| `tiny.en` | ~75 MB | fastest (~0.3 s) | **recommended** - the default, best fit for short commands |
| `base.en` | ~140 MB | ~2x slower | copes better with noise and names |
| `small.en` | ~465 MB | ~4x slower | most accurate, heavy for short commands |

The models are **not bundled in the installer** - it is the same size whichever
one you pick. The chosen model downloads once, on first use (into your Hugging
Face cache). The same three choices are offered by the installer, the first-run
wizard (step 5) and Setup, and can be changed at any time.

### Voice behaviour

- **Hold key** (default Numpad Enter): hold, speak, release - that clip is
  recognised and run. Can be made to work from any app.
- **Hands-free activation**: `system command` or `hey spotify` opens a 15 s
  request window; one-breath requests (`hey spotify next`) run straight away.
  **Setup ▸ Activation Phrases** replaces or extends them (up to 3 phrases,
  saved as `wake_phrases`; empty boxes are skipped, all empty = the defaults).
  The built-in pair keeps its sound-alike tolerance while configured; a custom
  phrase is matched as heard and is added to the recognition prompt.
- **Mic** button: voice activation off/on (amber = push-to-talk only).
- **Checkmarks**: every action that writes to Spotify is read back afterwards and
  its result line ends in **✓** when Spotify confirms it (`Liked it ✓`) or **✗**
  in amber when it does not (`Liked it ✗`) - your cue that the click or command
  did not land. A line without a mark could not be checked (e.g. offline).

### Headless (tray only)

Tick **headless** in Setup (or start `curator_gui.py --headless`). Curator starts
with **no window at all** - just its icon in the system tray. Voice commands keep
working (`system command` hands-free; the hold key works from any app).
Right-click the tray icon -> **Exit** closes it. Set `headless` back to `false`
for the window again.

### Auto-update

Tick **Auto-Update** in Setup, or run `py -3 curator.py update` (`--check` only
reports). It downloads the newest code from GitHub and installs it ready for the
next launch. It never overwrites `config.json`, the login token, `appearance.json`
(the theme), `snapshots/`, `backups/` or personal edit recipes - only code and docs.
With no connection at launch the check is skipped quietly; auto-update can never
block the app.

### Settings file (`config.json`)

Everything the Setup panel writes lives in `curator/config.json` (start from
`curator/config.example.json`). Keys: `client_id`, `redirect_port` (8888),
`description_prefix`, `statsfm_user`, `mic_device`, `voice_threshold`,
`voice_silence_ms`, `voice_min_speech_ms`, `voice_buffer_seconds`, `idle_seconds`,
`confirm_destructive`, `auto_update`, `headless`, `hold_key`, `hold_key_global`,
`wake_phrases` (up to 3 activation phrases, default `["system command",
"hey spotify"]`), `local_stt` (`enabled`, `model`), `cloud_stt` (`api_key`,
`model`), `github_token`.
Full reference with defaults: [GUIDE.md §6](GUIDE.md#6-maintenance).

---

## Commands

Everything below works the same way **spoken** (hold the key, or inside the hands-free
window) and **typed** in the input box. `[SONG]` = song title, `[ARTIST]` = artist,
`[PLAYLIST]` = playlist name, `<n>` = a number. Press **Cmds** (or say
`commands`) for this list in the app.

![Commands window](docs/commands.png)

### Voice / typed commands

| Group | Command | What it does |
| --- | --- | --- |
| **Playback** | `play` · `resume` | Resume Spotify's current context; with nothing to resume, starts Liked Songs |
| | `pause` · `stop` · `stop music` · `stop the music` · `stop playback` | Pause the song (`stop` never turns the mic off) |
| | `next` · `skip` · `skip it` · `skip this song` · `next song` | Spotify's own next track |
| | `back` | Spotify's own previous track |
| | `replay` · `play last` · `play it again` | Replay the last song from its start (with no history: restarts the current song) |
| **Playing music** | `play <playlist>` | Play one of your own playlists by name |
| | `play liked songs` | Play your Liked Songs |
| | `play song <title>` | Play a song by title (Spotify catalog search) |
| | `play <song>` (or just say the title) | Play a song from your own library |
| | `play album <name>` | Play an album |
| | `play artist <name>` | Play an artist |
| **Queue** | `queue <song>` | Queue a song to play next (if nothing is playing, starts it) |
| | `queue playlist <name>` | Queue the first 20 tracks of a playlist |
| | `queue artist <name>` | Queue the first 20 tracks of an artist |
| | `skip queued` | Skip the track Curator queued, once it is playing |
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
| **Info** | `what is playing` · `what did i play` · `history` | Current song · your last 8 logged plays |
| **Mic** | `system command` · `hey spotify` (defaults; Setup ▸ Activation Phrases, up to 3) | Activation voice command: opens the hands-free window for 15 s |
| | `system command <request>` · `hey spotify <request>` (or your own phrase) | Activates and runs the request in one breath |
| | `stop listening` | Turn the mic off (voice activation off; never pauses the music - `stop` on its own pauses the song) |
| **App** | `commands` · `help` | Open the Commands window |
| | `close` · `shut down` · `exit` | Close Curator (asks `confirm` first) |

### Keyboard / mouse

| Control | Action |
| --- | --- |
| **Hold Numpad Enter** (or your chosen hold key) | Talk: the clip is recognised on release |
| **Enter** in the input box | Type and run a command |
| **↑ / ↓** | Recall earlier commands and scroll the log |
| Mouse wheel | Scroll the log back through the session |
| **Cmds** | The command list (this chart) |
| **Theme** | Appearance editor |
| **Cog** (gear icon) | Settings panel (takes the old Setup button's place) |
| **Debug** | Live debug log on/off |
| **Log** | Expand the log to up to 99 entries |
| **Shuffle ◀◀ ⏸/▶ ▶▶ Repeat** | Shuffle on/off (lit in the accent while on) · back · play/pause · next · repeat cycles off → all → one (repeat-one shows a small 1 inside the loop). Back and next grey out when Spotify forbids the skip |
| **M** + `XX%` | Header, right beside the clock + date: click **M** to mute (0%) or unmute (restores the last volume); `XX%` is the live Spotify volume on the active device, amber while muted |
| **Mic** | Voice activation off/on - at the far right, after Repeat |

### CLI (`py -3 curator.py <command>`)

| Group | Command | What it does |
| --- | --- | --- |
| **Playback** | `player` | What is playing now (track, progress, device, volume, shuffle) |
| | `play` / `pause` / `next` / `prev` / `replay` | Transport |
| | `like` / `like --remove` | Like or unlike the playing track |
| | `volume --set 40` / `--down` | Set or nudge the volume |
| | `shuffle on` / `off` | Toggle shuffle |
| **Voice** | `voice` / `voice --typed` | Listen for spoken commands (offline speech engine) |
| | `mic` | Name the input device and test whether audio reaches the recogniser |
| **Your music** | `query "text" [--online]` | Search your own collection |
| | `playlists` / `show NAME` | List playlists / print a playlist's tracks |
| | `search QUERY` / `song QUERY` | Search the Spotify catalog / play a song by name |
| **Edit playlists** | `create --file F` | Build a playlist from a recipe |
| | `plan NAME --file F` / `apply NAME --file F --yes` | Preview an edit / apply it (backs up first) |
| | `undo NAME --yes` | Restore a backup |
| **Stats** | `now` / `sync` / `playstats` | stats.fm: now playing / append new plays / summarise |
| | `collect` / `alltime --top 100` | Build the library index / score an all-time top-N |
| **Setup** | `launch` / `window` | Start Spotify, Toastify and voice / maximise Spotify on the second display |
| | `login` / `me` | Authorise (or re-authorise) / account check |
| | `logout` / `erase [--all]` | Disconnect (delete the stored token) / delete all data Curator stored on this PC |
| | `selftest` / `update [--check]` | Offline engine tests / install the newest version |

Every flag and format (edit plans, recipes, the `alltime` score): **[COMMANDS.md](COMMANDS.md)**.

---

## Limitations, Privacy, Testing & Licensing

### Limitations

- **Windows 10+ only.** No macOS/Linux backend; older Windows exits with a clear message.
- **Playlist restrictions.** Spotify lets this app create playlists and add songs,
  but renaming/visibility/deleting are refused for many apps. `mix <song>`
  therefore only *queues*; `mix <song> playlist` creates a real playlist that has
  to be deleted by hand in Spotify.
- **No clear-queue API.** `clear queue` has to skip through the queue, which also
  moves playback forward.
- **Autoplay lives in the Spotify app.** Single songs play inside their album context
  so Spotify continues after them; Spotify's own suggestions after a context ends
  need **Settings ▸ Playback ▸ Autoplay** switched on in the Spotify app (the API
  can't toggle it). Curator never picks what plays next: `next` / `back` are
  Spotify's own skips. If Spotify has nothing next it says so and changes nothing.
- **A device must be active.** Keep Spotify open on the machine for transport
  commands.
- **First-run wizard, by design:** a Spotify app is in Spotify's personal tier -
  the owner plus a few users. Each user makes their own free app; there is no
  shared key.

### Privacy

- The full policy is **[PRIVACY.md](PRIVACY.md)**: every permission, every file kept
  on your PC, every network destination, and how long data is kept.
- Voice is transcribed **locally** with faster-whisper. Nothing is uploaded unless
  you deliberately configure a cloud key.
- `curator/config.json`, `.curator_token.json` and `snapshots/` (play history,
  library index) stay on your machine and are git-ignored. There is no telemetry.
- The login token is **encrypted at rest** with Windows DPAPI (readable only by your
  Windows user). No client secret exists: sign-in is PKCE with your own Client ID.
- **Disconnect / delete at any time:** `py -3 curator.py logout` deletes the stored
  token, and `py -3 curator.py erase` deletes the token, `snapshots/` and `backups/`
  (`--all` also removes `config.json` and `appearance.json`).
- `stats.fm` is optional: with `statsfm_user` empty, nothing is sent anywhere and the
  `now` / `sync` / `playstats` commands simply say there is no user set.

### Testing

```
py -3 curator\curator.py selftest
py -3 curator\tests\test_matcher.py
py -3 curator\tests\test_voice.py
py -3 curator\tests\test_gui_smoke.py
```

- `selftest`: offline engine checks. `test_matcher` (52): command matching, queue, mix dedupe,
  playback, undo, confirmed writes, like/unlike copies, the Spotifast client bridge.
  `test_voice` (92): echo filter, endpoint,
  wake-phrase matching (incl. no false wakes on every-day words) and the configurable activation phrases, ring buffer,
  quota lock, whisper loading + warm-up. `test_gui_smoke` (150): the real Tk window, panels,
  editor, wizard (incl. the voice-model step), log rows, the fade-in launch.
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
  track on <https://open.spotify.com> (the link back to the content), and Settings
  shows the official Spotify logo for attribution. "Spotify", the Spotify logo and
  the Spotify marks are trademarks of Spotify AB; `curator/branding/` keeps the
  unmodified logo exactly as published in Spotify's developer brand assets and uses
  it only to attribute content.
- **Icon note:** `curator/branding/curator.ico` (the app/shortcut/tray icon) is a
  recoloured circular wave mark from the personal build. It is **scheduled to be
  replaced** - Spotify's Branding Guidelines do not allow an app logo that resembles
  the Spotify logo (the circle and the waves), recoloured or not. The MIT license
  above covers the code and the original artwork in this repo; third-party marks
  stay with their owners.

---

## More docs

| Document | What it covers |
| --- | --- |
| [GUIDE.md](GUIDE.md) | Full user guide: the window, every button, the Theme editor, how it works, maintenance, troubleshooting, files |
| [COMMANDS.md](COMMANDS.md) | Every CLI flag and command: playback, voice, playlists/recipes, stats, alltime, conventions |
| [PRIVACY.md](PRIVACY.md) | Privacy policy: permissions, what is stored on your PC, what leaves it, retention, disconnect/delete |
| [SETUP.md](SETUP.md) | Complete setup checklist: every personal input, what is required vs optional, where it lives, what stays on your PC |
| [config.example.json](curator/config.example.json) | Template for `curator/config.json` |
