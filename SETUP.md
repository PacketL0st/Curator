# Setup checklist - every personal input Curator can ask for

**Only one thing is required: your own Spotify app (Client ID).** Everything else has a
working default, and the app tells you what is missing instead of failing silently.
Run `py -3 curator.py doctor` at any time to see the live state of all of it.

The **Owner status** column is for this PC: what `w0kes` already has configured.

## Fastest path

- **Installer:** run `Curator-Setup-<version>.exe` from GitHub Releases. Self-contained
  (bundles Python 3.11 + the packages): per-user install, no admin prompt, no system
  Python and no internet needed - the progress bar is the whole install.
- **Or from the repo folder:** double-click `install.bat` (installs Python 3.12 with
  winget when missing, creates `.venv`, installs the packages, makes shortcuts).
- Either way the app's **first-run wizard** opens by itself: it collects the Client ID
  (required), signs you in (required) and offers the library index (optional).

## Required

| Integration | What you need | Where it goes | Verify | Owner status |
| --- | --- | --- | --- | --- |
| **Spotify app (Client ID)** | Create an app at <https://developer.spotify.com/dashboard>: redirect URI `http://127.0.0.1:8888/callback` (exact - `localhost` is rejected), Web API ticked, copy the **Client ID** (no secret needed). The owning account needs **Premium**; new apps start in Spotify's Personal tier = owner + up to 5 people | `curator/config.json` -> `client_id`, **or** the environment variable `CURATOR_CLIENT_ID` | `doctor` -> `spotify login` | configured |
| **Spotify login** | Approve once in the browser | `py -3 curator.py login` -> `.curator_token.json` (git-ignored; refresh token lasts 180 days, re-run `login` when it expires) | `doctor` -> `spotify login` | configured |

Without a Client ID the app stops with the exact instruction:
*`No Spotify Client ID configured. Put it in ...config.json as {"client_id": "..."}`*.

## Optional - set only if you want that feature

| Integration | What you need | Where it goes | If you skip it | Owner status |
| --- | --- | --- | --- | --- |
| **Library index** | nothing - just run it | `py -3 curator.py collect` -> `snapshots/collection.json` (git-ignored) | matching falls back to plain Spotify search; mixes, `alltime`, `playstats` and "all-time" have nothing to rank; `doctor` warns "run collect" | built |
| **Microphone device** | pick yours in the app's **Setup** panel (Windows device index) | `config.json` -> `mic_device` (default `0` = system default) | voice cannot hear you; typing in the box still works | configured (headset, via the SteelSeries Sonar input line) |
| **Hold key** | choose in Setup | `config.json` -> `hold_key`: `numpad_enter` (default) · `right_ctrl` · `f9` · `insert` · `scroll_lock`; `hold_key_global` = works from any app | default is Numpad Enter, window-focused only | configured (Numpad Enter) |
| **Speech model** | nothing - pick it on the installer's model page, in wizard step 5, or in Setup; faster-whisper downloads it once on first use (`tiny.en` ~75 MB **recommended**, `base.en` ~140 MB, `small.en` ~465 MB - not bundled, the installer is the same size for all three) | `config.json` -> `local_stt.model` | - | downloaded (`tiny.en`) |
| **Activation phrases** | optional - edit in the app's **Setup** panel, up to 3 boxes | `config.json` -> `wake_phrases` (default `["system command", "hey spotify"]`) | the two defaults are used | configured (defaults) |
| **stats.fm username** | your public stats.fm profile name | `config.json` -> `statsfm_user` | `now`, `sync`, `playstats` answer "No stats.fm user set"; nothing else is affected | configured |
| **Cloud speech-to-text** | an OpenAI API key | `config.json` -> `cloud_stt.api_key` | local faster-whisper is used - the default, free, offline | intentionally not used |
| **Playlist description prefix** | the text every `create` playlist should start with | `config.json` -> `description_prefix` (default `Another banger...`; `--no-prefix` skips it once) | the default is used | configured (`Another banger...`) |
| **Wake threshold / timing** | only if the defaults don't suit your mic | `config.json` -> `voice_threshold`, `voice_silence_ms`, `voice_min_speech_ms`, `voice_buffer_seconds`, `idle_seconds` | the defaults in `config.example.json` are fine | configured |
| **Auto-update** | nothing once the repo is public; while it is private, a read-only GitHub token in `config.json` -> `github_token` | `config.json` -> `auto_update` (or the **auto-update** checkbox in Setup); one-off: `py -3 curator.py update` | off: you update yourself with `py -3 curator.py update` | off |
| **Headless (tray only)** | `pystray` (already in `requirements.txt`) | `config.json` -> `headless` (or the **headless** checkbox in Setup), or start `curator_gui.py --headless` | off: launches with the window | off |

## Personal extras - on your PC, not in the repo

These are conveniences set up for this machine. None of them is needed by the app; none
of them is published (they are in `.gitignore`).

| Extra | What it is | Why it is not in the repo | Owner status |
| --- | --- | --- | --- |
| **Toastify + `toastify-watch.ps1`** | third-party notification helper started after Spotify | the script hardcodes local paths and Toastify is a separate app | configured |
| **Taskbar shortcut** | `.lnk` pointing at `pythonw.exe curator\curator_gui.py` | a local shortcut, not source | configured |
| **Daily stats.fm sync task** | Windows Task Scheduler job running `py -3 curator.py sync` | personal automation | configured |

## Kept out of the public repo (personal data)

`git check-ignore` will list these; they live on disk only.

| Item | Why |
| --- | --- |
| `curator/config.json` | your Client ID, stats.fm username, device numbers |
| `curator/.curator_token.json` | your OAuth tokens |
| `curator/snapshots/` | your play history, library index, logs, voice phrases |
| `curator/backups/` | snapshots of your playlists from before edits |
| `curator/toastify-watch.ps1` | hardcodes your local paths |
| `AGENT_NOTES.md` | internal working notes |

The app icon (`curator/branding/curator.ico`, a recoloured Toastify icon) **is** in the
repo by the owner's decision — used by the window, the shortcut and the docs.

## What a fresh user has to do (short version)

1. Run `install.bat` (or the Curator installer): Python, a private `.venv`, the packages,
   the shortcuts and `curator\config.json` are prepared for you
2. In the first-run wizard: create the Spotify app, copy its Client ID, sign in
3. Optional in the same wizard: Build the library index (or `py -3 curator.py collect` later)

Manual equivalent: `py -3 -m pip install --no-deps faster-whisper==1.2.1` then
`py -3 -m pip install -r requirements.txt`, copy `config.example.json` to `config.json`,
paste the Client ID, `py -3 curator.py login`, `py -3 curator.py collect` (recommended),
`py -3 curator\curator_gui.py`.

Everything else (mic, hold key, stats.fm, cloud STT, Toastify, shortcut, scheduled sync)
is optional - see the tables above.
