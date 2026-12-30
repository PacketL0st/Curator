# Curator - Privacy Policy

**Last updated:** 30 December 2026

Curator ("the app", "we") is a local Windows desktop app that you run on your own PC.
It talks to the Spotify Web API using a Spotify app **you** create. There is no Curator
server and no Curator account: nothing is sent to the author of this project.
Curator is not affiliated with or endorsed by Spotify.

---

## In short

- Everything Curator stores stays on **your** computer.
- No analytics, telemetry, ads, crash reporting or usage tracking of any kind.
- You can disconnect and delete everything at any time (see [Your choices](#your-choices)).

---

## What Curator accesses from Spotify

Curator asks Spotify for these permissions when you sign in, and uses them only to
do what you ask in the app:

| Permission (OAuth scope) | What it is used for |
| --- | --- |
| `user-read-private` | Show the signed-in account and plan (`me`, `doctor`) |
| `playlist-read-private`, `playlist-read-collaborative` | Read your playlists to search, preview and edit them |
| `playlist-modify-private`, `playlist-modify-public` | Create playlists and apply the edits you confirm |
| `user-library-read` | Read Liked Songs (and when each was saved) for search, mixes and the all-time ranking |
| `user-library-modify` | Like or unlike the track that is playing when you ask |
| `user-read-playback-state` | The now-playing card: track, artist, artwork, progress, volume, shuffle, repeat, the up-next preview |
| `user-modify-playback-state` | Play, pause, next, back, replay, volume, seek, shuffle, repeat, queue, mix |
| `user-top-read` | Spotify's long-term affinity ranking, used as one input of the `alltime` ranking |

Curator only requests the permissions it uses and does not ask for email, followers,
country, or any other profile data.

---

## What Curator stores on your PC

Everything lives inside the Curator folder (`curator/` by default):

| File / folder | What it holds | Notes |
| --- | --- | --- |
| `curator/.curator_token.json` | Your Spotify OAuth access and refresh token | Encrypted at rest with Windows DPAPI, readable only by your Windows user account |
| `curator/config.json` | Your Client ID and settings (description prefix, confirm-destructive, debug on startup, auto-update, headless) | Your input - never uploaded |
| `curator/appearance.json` | Theme and visual settings | Your input - never uploaded |
| `curator/snapshots/collection.json` | Library index: Liked Songs, your playlists, Spotify's long-term affinity ranking | Built from your Spotify data so commands answer fast |
| `curator/snapshots/playlists.json`, `album-context.json` | Cached playlist list and album contexts for fast playback | Rebuilt automatically when stale |
| `curator/snapshots/alltime-*.json` | Output of the `alltime` ranking (top list + recipe) | Only written when you run `alltime` |
| `curator/snapshots/gui.log`, `debug.log`, `focus.log`, `startup-error.log` | Local diagnostic logs | Only written on your PC; `debug.log` only when the Debug log is on |
| `curator/backups/` | Copies of playlists taken just before an edit, so `undo` works; zipped code backups | Spotify data / your own code; code backups older than 30 days are pruned automatically |

Nothing in this table is shared, synced or uploaded. The token is the only credential
stored, and it cannot be read outside your Windows account.

---

## What leaves your computer

| Destination | When | What is sent |
| --- | --- | --- |
| Spotify (`api.spotify.com`, `accounts.spotify.com`) | When Curator reads or changes your library, playlists or playback, or signs you in | Your token and the request itself (HTTPS only) |
| GitHub | Only when auto-update is on or you run `update` | An HTTPS download of the newest release |

No other network connections are made.

---

## How long data is kept

Your data stays on your PC until **you** delete it. The library index is refreshed in
the background when it is older than 14 days; code backups older than 30 days are
pruned automatically. Playlist backups stay until you erase them or run more edits.

---

## Your choices

| You want to | Do this |
| --- | --- |
| **Disconnect your Spotify account** | `py -3 curator.py logout` - deletes the stored token immediately; Curator can no longer reach your account. To also revoke the app itself, remove it at <https://www.spotify.com/account/apps/> |
| **Delete everything Curator stored** | `py -3 curator.py erase` - deletes the token, `snapshots/` and `backups/` on the spot (asks first; add `--yes` to skip). Add `--all` to also delete `config.json` and `appearance.json` |
| **Stop auto-updates** | Untick **Auto-Update** in Settings (or set `auto_update` to `false` in `config.json`) - Curator then makes no GitHub requests |
| **Remove the app entirely** | Disconnect and erase as above, then delete the Curator folder (and the shortcuts the installer made) |

Deletion is immediate and complete: nothing is held on any server, so nothing is
left to expire. A disconnected account is never contacted again.

---

## Security

- **Sign-in** uses the OAuth 2.0 Authorization Code flow with **PKCE**. No client
  secret exists, and none is stored or published; you bring your own Client ID.
- **Tokens at rest** are encrypted with Windows DPAPI (`CryptProtectData`), tied to
  your Windows user account. Token files written by versions before 1.1.9 are sealed
  the first time they are read.
- **In transit** every request uses HTTPS (TLS).
- **Incident contact:** if you believe your data or token was compromised, open an
  issue at <https://github.com/PacketL0st/Curator/issues> (or use the contact listed
  on the repository profile).

---

## Children

Curator is not directed at children. Do not use it with a Spotify account held by a
child under the age required in your country.

---

## Attribution

Spotify and the Spotify logo are trademarks of Spotify AB. Music metadata, cover art
and playback information are supplied by Spotify; clicking the album cover opens the
track on <https://open.spotify.com>. Curator is not affiliated with, endorsed by or
sponsored by Spotify.

---

## Changes to this policy

Any change is made in this file in the
[Curator repository](https://github.com/PacketL0st/Curator) with an updated date at
the top.
