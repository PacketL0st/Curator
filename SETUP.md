# Setup Checklist - every input Curator can ask for

**Only one thing is required: your own Spotify app (Client ID).** Everything else
has a working default, and the app tells you what is missing instead of failing
silently. Run `py -3 curator.py doctor` at any time to see the live state of all
of it.

---

## Fastest path

- **Installer:** run `Curator-Setup-<version>.exe` from GitHub Releases.
  Self-contained (bundles Python 3.11 + the packages): per-user install, no admin
  prompt, no system Python and no internet needed - the progress bar is the whole
  install.
- **Or from the repo folder:** double-click `install.bat` (installs Python with
  winget when missing, creates `.venv`, installs the packages, makes shortcuts).
- Either way Curator's **first-run wizard** opens by itself: it collects the
  Client ID (required), signs you in (required) and offers the library index
  (optional).

---

## Required

| What | What you need | Where it goes | Verify |
| --- | --- | --- | --- |
| **Spotify app (Client ID)** | Create an app at <https://developer.spotify.com/dashboard>: redirect URI `http://127.0.0.1:8888/callback` (exact - `localhost` is rejected), Web API ticked, copy the **Client ID** (no secret needed). The owning account needs **Premium** for playback control; new apps start in Spotify's personal tier = owner + up to 5 people | `curator/config.json` -> `client_id`, **or** the environment variable `CURATOR_CLIENT_ID` | `doctor` -> `spotify login` |
| **Spotify login** | Approve once in the browser | `py -3 curator.py login` -> `.curator_token.json` (git-ignored; refresh token lasts 180 days, re-run `login` when it expires) | `doctor` -> `spotify login` |
| **Official Spotify desktop app** | Signed in on the same PC, one client | Outside Curator | `doctor` -> player |

Without a Client ID the app stops with the exact instruction:
*`No Spotify Client ID configured. Put it in ...config.json as {"client_id": "..."}`*.

---

## Optional - set only if you want that feature

| What | What you need | Where it goes | If you skip it |
| --- | --- | --- | --- |
| **Library index** | nothing - just run it | `py -3 curator.py collect` -> `snapshots/collection.json` (git-ignored; auto-refreshed in the background after 14 days at launch) | matching falls back to plain Spotify search; mixes and `alltime` have nothing to rank; `doctor` warns "run collect" |
| **Playlist description prefix** | the text every `create` playlist should start with | `config.json` -> `description_prefix` (default `Another banger...`; `--no-prefix` skips it once) | the default is used |
| **Auto-update** | nothing; while a repo is private, a read-only GitHub token | `config.json` -> `auto_update` (or the **Auto-Update** checkbox in Settings); one-off: `py -3 curator.py update` | off: you update yourself with `py -3 curator.py update` |
| **Headless (tray only)** | `pystray` (already in `requirements.txt`) | `config.json` -> `headless` (or the **Headless** checkbox in Settings), or start `curator_gui.py --headless` | off: launches with the window |
| **Debug on Startup** | nothing | `config.json` -> `debug_on_startup` (or the **Debug on Startup** checkbox in Settings) | off: the Debug button turns it on when needed |
| **Confirm destructive** | nothing | `config.json` -> `confirm_destructive` (default `true`) | - |
| **Theme / window / clock / accessibility** | nothing | `curator/appearance.json` (written by the **Theme** panel) | Nebula Glass defaults are used |

---

## Kept out of the public repo (personal data)

`git check-ignore` will list these; they live on disk only.

| Item | Why |
| --- | --- |
| `curator/config.json` | your Client ID and settings |
| `curator/.curator_token.json` | your OAuth tokens (encrypted at rest with Windows DPAPI) |
| `curator/snapshots/` | your library index, cached album contexts, playlist cache, logs |
| `curator/backups/` | snapshots of your playlists from before edits and code backups |
| `AGENT_NOTES.md` | internal working notes (not part of the app) |

---

## What a fresh user has to do (short version)

1. Run `install.bat` (or the Curator installer): Python, a private `.venv`, the packages,
   the shortcuts and `curator\config.json` are prepared for you
2. In the first-run wizard: create the Spotify app, copy its Client ID, sign in
3. Optional in the same wizard: build the library index (or `py -3 curator.py collect` later)

Manual equivalent: `py -3 -m pip install -r requirements.txt`, copy `config.example.json`
to `config.json`, paste the Client ID, `py -3 curator.py login`,
`py -3 curator.py collect` (recommended), `py -3 curator\curator_gui.py`.

Everything else (auto-update, headless, debug on startup, library refresh) is
optional - see the tables above.
