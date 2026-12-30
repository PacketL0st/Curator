# Curator

Voice control for Spotify on Windows. Hold a key, say what you want, let go:
play, skip, queue, mix, undo - plus a live now-playing card, a searchable command
log and a local library index. Speech recognition runs **locally**; no cloud, no
API keys for the voice part.

![Curator](docs/screenshot.png)

## What it does

- **Push-to-talk** on a key you choose (Numpad Enter by default), or hands-free
  **voice activation**: say **`system command`** or **`hey spotify`** (the two
  are interchangeable) and the mic listens for your request for 15 s
  (`system command play [SONG]` / `hey spotify play [SONG]` works in one breath;
  the window closes itself after 15 s of quiet; **Mic** toggles voice activation).
- **Playback**: play, pause, next, back, volume, seek, like, shuffle, repeat. A
  single song plays inside its album context, so Spotify carries on (and autoplays)
  after it; `play` with nothing to resume starts Liked Songs instead of doing nothing.
- **Queue**: queue a song, a playlist or an artist; `skip queued` drops the last
  one; `clear queue` empties it.
- **Mixes**: `mix 12 [SONG]` queues 12 songs from the neighbourhood of a song in
  your own library (same artists, then artists you play in the same playlists).
- **History & stats**: `what did i play`, skip tracking, `playstats`, an
  all-time "wrapped" top-N of your library.
- **UI**: borderless dark window with a rendered glass backdrop and rounded panels,
  a top-left clock + date callout, live **Theme** editor (Theme, Background, Player,
  General and Access tabs - 6 presets, 6 backdrop styles, custom colours, text scale
  and accessibility options), settings panel, push-to-talk that bypasses the need to
  focus the window (optional), a **Debug** button that opens a live debug log of what
  the app is doing (optionally on every launch via **Debug on Startup** in Settings),
  and a **Log** button that expands the command log from 5 rows to up to 99 entries.

## Requirements

- **Windows 10 or 11, 64-bit.** Windows 8.1 and older are not supported (audio capture, global hotkey and window code are Win32 only)
- Python 3.10+ (developed and tested on 3.11) - only for the manual / `install.bat` route; the installer brings its own
- A microphone
- A Spotify account. **Premium** is required by Spotify for playback control;
  reading and searching the library works without it.

## Setup (bring your own Spotify app)

Each user runs their own Spotify app, so there is no shared key and no
25-user development limit. **The Spotify app is the only thing you must set up** - every
other personal input (stats.fm, cloud speech, Toastify, hold key, ...) is optional and
off by default. Full checklist of what is required, what is optional, and what stays on
your machine: **[SETUP.md](SETUP.md)**.

### Easiest way (no Python knowledge needed)

- **Installer:** download `Curator-Setup-<version>.exe` from
  [Releases](https://github.com/PacketL0st/Curator/releases) and run it. It is
  self-contained - Python 3.11 and every package travel inside it (~70 MB download) -
  so installing is a plain file copy (about 15 seconds): no admin prompt, no system
  Python, no internet, and the progress bar is the whole install. It makes Start Menu and desktop shortcuts
  and starts Curator.
- **From the folder:** download the repo, then double-click **`install.bat`**. It does
  the same preparation in place (installs Python 3.12 with winget if one is missing),
  makes shortcuts and starts Curator. Re-running it is safe - it only updates.

Either way Curator then opens its **first-run wizard**: create your Spotify app, paste
its Client ID, sign in, optionally index your library - about 3 minutes in one window.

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
   **Client ID** (no client secret needed). The account that owns the app needs
   **Premium** for playback control.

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

   (Or create a shortcut to `pythonw.exe` with `curator_gui.py` as the argument.)

   Or use the CLI: `py -3 curator\curator.py --help`.

## Talking to it

| Do this | Result |
| --- | --- |
| Hold **Numpad Enter**, speak, release | that clip is recognised and run |
| Say **`system command`** or **`hey spotify`** (or type either) | activates hands-free input for 15 s: the next thing you say is the request; it closes on its own. **Mic** = voice activation off/on. Both phrases are interchangeable |
| Type in the box and press Enter | same commands, no microphone |

Examples (`[SONG]` = song title, `[ARTIST]` = artist, `[PLAYLIST]` = playlist):
`play [SONG]`, `play liked songs`, `queue artist [ARTIST]`, `volume 40`,
`skip ahead 30`, `like this`, `mix 12 [SONG]`, `replay` (the last song again),
`what did i play`, `undo`, `clear queue`, `commands` (shows every command).

Full reference: **[GUIDE.md](GUIDE.md)** (usage, settings, troubleshooting) and
**[COMMANDS.md](COMMANDS.md)** (every CLI flag and command).

## Settings

Click **Setup** in the app: input device (enumerated from Windows), hold key
(Numpad Enter / Right Ctrl / F9 / Insert / Scroll Lock), "works from any app",
whisper model, wake level, pause length, Debug on Startup (open the live debug
log on every launch), auto-update (download a newer version in the background at
launch) and headless (tray only - voice commands, no window). Every setting has a
hover tooltip. **Apply** writes `config.json` and restarts the listener.

| Model | Size | Speed | Use |
| --- | --- | --- | --- |
| `tiny.en` | ~75 MB | fastest (~0.3 s) | default |
| `base.en` | ~145 MB | ~2x slower | better with noise and names |
| `small.en` | ~480 MB | ~4x slower | most accurate, heavy for short commands |

## Headless (tray only) and updates

- **Tray-only mode:** tick **headless** in Settings (or start
  `curator_gui.py --headless`). Curator starts with **no window at all** - just its
  icon in the system tray (the same logo). Voice commands keep working (`system
  command` hands-free; the hold key works from any app). Right-click the tray
  icon -> **Exit** closes it. Set `headless` back to `false` for the window again.
- **Auto-update:** tick **auto-update** in Settings, or run
  `py -3 curator\curator.py update` (`--check` only reports). The update downloads
  the newest code from GitHub and installs it ready for the next launch. It never
  overwrites `config.json`, the login token, `appearance.json` (the theme),
  `snapshots/`, `backups/` or your personal edit recipes - only code and docs.
  With no connection at launch the check is skipped quietly and Curator starts
  normally - auto-update can never block the app.

## Known limitations

- **Windows 10+ only.** No macOS/Linux backend; older Windows exits with a clear message.
- **Playlist restrictions.** Spotify lets this app create playlists and add
  songs, but renaming/visibility/deleting are refused for many apps. `mix <song>`
  therefore only *queues*; `mix <song> playlist` creates a real playlist that has
  to be deleted by hand in Spotify.
- **No clear-queue API.** `clear queue` has to skip through the queue, which also
  moves playback forward.
- **Autoplay recommendations are not in the API.** Curator never overrides
  Spotify's queue or autoplay: `next` is only Spotify's own skip. If Spotify has
  nothing next, Curator says so and changes nothing.
- **A device must be active.** Keep Spotify open on the machine for transport
  commands.

## Privacy

- Voice is transcribed **locally** with faster-whisper. Nothing is uploaded
  unless you deliberately configure a cloud key.
- `curator/config.json`, `.curator_token.json` and `snapshots/` (play
  history, library index) stay on your machine and are git-ignored.
- `stats.fm` is optional: with `statsfm_user` empty, nothing is sent anywhere and the
  `now` / `sync` / `playstats` commands simply say there is no user set.

## Tests

```
py -3 curator\curator.py selftest
py -3 curator\tests\test_matcher.py
py -3 curator\tests\test_voice.py
py -3 curator\tests\test_gui_smoke.py
```

The GUI suite runs on a private hidden Windows desktop, so running the tests
never shows a window, touches the taskbar or changes focus. CI runs lint
(`ruff check .`), the selftest and all three suites on every push (see
`.github/workflows/tests.yml`).

## License

MIT - see [LICENSE](LICENSE). Current version: see the `VERSION` file at the top of the repo. Not affiliated with or endorsed by Spotify.

**Icon:** `curator/branding/curator.ico` is a recoloured version of the Toastify app's
icon, included for personal, non-commercial use. Not an official Toastify asset.