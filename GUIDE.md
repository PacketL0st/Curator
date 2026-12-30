# Curator - Guide

Everything the tool does, in one place. `COMMANDS.md` is the deep reference; this
page is the map.

---

## 1. What it is

A small always-on window that drives Spotify: hold one key, say what you want,
release. It also types, shows your library stats, and builds playlists.

**Start it:** the taskbar shortcut (Spotify -> Toastify -> Curator).
**Talk to it:** **hold numpad Enter**, speak, **release**.
**Type to it:** click the `> ` box, type, press Enter.
**First time:** run the installer (`Curator-Setup-<version>.exe` from Releases) or
`install.bat` in the repo folder. The installer is self-contained (its own Python, no
internet needed); `install.bat` builds a private `.venv` from your PC's Python (needs
internet once). Curator then opens its **setup wizard** by itself: create a Spotify
app -> paste the Client ID -> sign in -> optional library index.

---

## 2. The window

**Launch:** the window is built hidden and fully transparent, then appears
borderless at its final size - centred on the primary screen by default (the
theme's `position` setting) - and fades in over about 120 ms (10 steps). Nothing
default-sized, white or framed is ever painted first, so there is no flash and no
resize at startup.

```text
  +------------------------------------------------------------+
  | 6:27 PM [M] 37%     Curator              (o)  -  x         |  clock + date | M + volume | title | ring | min/close
  | 12/29/26                                                   |
  +------------------------------------------------------------+
  | +----+  Track title               Up Next... [1/2]         |  cover | now playing | up next
  | |art |  Artist                     Next song  [cd]         |
  | +----+  =====[#]===== 1:07                    3:54         |  bar | playhead time | total
  +------------------------------------------------------------+  player card ends under the bar
  | [Cmds] [Theme] [*] [Debug] [Log]   <>  <<  ||  >>  (o) [Mic] |  toolbar bar | shuffle <> back << play || next >> repeat (o), then Mic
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
| **`M` + `XX%`** | header, right beside the clock and date: the **M** button mutes (volume 0) and unmutes again (restores the last volume - the loudness the poller last saw); `XX%` is the live Spotify volume on the active device. Both turn amber while muted. Hover for tooltips (`Mute / unmute the player`, `Current Spotify volume on the active device`) |
| **cover** | current album art, left of the title. Spans from the top of the title down to the bottom of the progress bar |
| **track title** | the song playing, or `Nothing Playing` while nothing is on; the up-next block shows `Queue Empty` when nothing follows |
| **progress bar** | white fill up to a small black playhead. The current time sits above the playhead; the full track length is printed in white at the far right. The bar stops just short of the total |
| **mic ring** | grey = mic open and quiet, red arc = recording, slash = mic off. Sits left of the window controls, 24 px across |
| **`-` / `x`** | header window controls: bare glyphs that blend into the header (no boxes) and brighten on hover. `-` minimises, `x` closes Curator |
| **`Cmds`** | full command reference card (also by saying/typing `commands`, `show commands` or `help`) |
| **`Theme`** | live appearance editor (Appearance) with five tabs: **Theme**, **Background**, **Player**, **General**, **Access** - see Appearance below |
| **cog** | the gear icon between `Theme` and `Debug` (drawn like the transport icons): the Settings panel - input device, hold key (Numpad Enter / Right Ctrl / F9 / Insert / Scroll Lock), hold-from-any-app, whisper model, activation phrases (up to 3), wake level, pause ms, Debug on Startup. Apply writes `config.json`; it restarts the listener only when a mic/recognition setting changed, and an open listening loop gets a fresh 15 s window after that restart - no hand-editing. Hover any setting **name** (or its control) for a tooltip explaining what the setting does |
| **`Debug`** | live debug log on/off - sits right **before `Log`**. Opens a borderless Debug window beside the curator that tails what Curator is actively doing, timestamped: listener start-up and mic control (`arm`/`hold`/`send`), `READY`, each recorded clip and how long speech recognition took plus the text it produced, every spoken or typed command with the branch it took and the action it matched, the hands-free window countdown (once a second) and a heartbeat every 5 s when idle, every Spotify poll and its result, queue reads, track changes, feed lines and errors. Lights up while recording; click again (or the window's ✕ / Esc) to stop recording and close it. The same lines are saved to `snapshots/debug.log` (fresh file each time it is turned on; kept after it is off). **Setup ▸ Debug on Startup** turns it on at every launch |
| **`Log`** | expands the log from its compact rows (5 by default; 5 / 10 / 99 under **Theme ▸ Access ▸ log rows**) to up to **99 entries** (the newest 99). The window grows to fit - clamped to your monitor's work area, so on a 1080p screen about 60 rows are visible and you scroll for the rest. Lights up while expanded; click again to fold back in the spot the window grew from. Stays expanded through a Theme Apply |
| **shuffle** | the crossing-arrows icon at the start of the transport cluster (`<>` in the map): toggles Spotify shuffle (`shuffle on` / `shuffle off`). **Lit in the accent colour while shuffle is on**, dim while off. Undoable (`undo` puts shuffle back) |
| **repeat** | the looped-arrow icon after `▶▶` (`(o)` in the map): click to cycle **off → all → one** (Spotify's `off` / `context` / `track`). Lit in the accent colour for all and one; for **one** a small `1` appears inside the loop. Undoable (`undo` puts the previous repeat mode back) |
| **`Mic`** | voice activation on/off: lit = listening hands-free for `system command` or `hey spotify`, quiet amber = push-to-talk only. Sits at the far right of the toolbar bar, right after `repeat` |
| **`◀◀` `⏸`/`▶` `▶▶`** | back, play/pause, next - the player-style icons in the toolbar bar, with shuffle before `◀◀`, repeat after `▶▶` and `Mic` after that (drawn as `<>  <<  ||  >>  (o) [Mic]` in the ASCII map). Play/pause is a solid disc with a cut-out triangle (play) or two cut-out bars (pause); back and next are a bar + triangle. The icons are rendered with PIL at 4x and scaled down, so they are smooth rather than pixel-stepped. The toolbar is its **own bar below the player card** - the player card ends just below the progress bar, and neither the player panel nor the log shell touches the toolbar panel (8 px of backdrop above and below it). The middle glyph mirrors the real player state; the click acts on the opposite of it. A skip Spotify refuses (start of the playlist) is **greyed out** instead of firing a doomed request. **Next and back are Spotify's own skips only** (`next` / `previous`): Curator never starts a playlist, album or radio context and never picks what plays next, so the queue, autoplay and Spotify's recommendations stay exactly as Spotify has them. If Spotify has nothing next (end of queue / context) it says `nothing next - Spotify's queue ends here` and changes nothing. **`▶`** while paused resumes Spotify's own context untouched; with nothing at all to resume it starts Liked Songs so the button is never a dead press (see *How playback and the queue behave* in §4) |
| **`Up Next... [1/2]`** | the next song plus its queue position: first of two queued, with a small faded cover (`[cd]` in the map). Plain `Up Next...` when nothing is queued. If the now-playing or up-next title approaches the edge of its column, it shortens with `...` and fades into the card instead of clipping |
| **log** | last commands + results. 5 rows at a time, or up to 99 with **Log**. Wheel scrolls back, `↑`/`↓` recall + scroll. Shares one continuous panel with the input box (no divider line); the panel background fades from the log colour to the input colour across the gap between the two boxes, so they blend instead of meeting at a band, while the input area stays a touch lighter than the log so the two zones still read as separate; the lowest rows fade gently toward the panel (max 50%) as they approach the command line - no row is ever hidden. A spoken or typed command shows as **one** row (`› command`): the raw heard line is replaced by it, whatever the capitalisation. Every action that writes to Spotify is read back: the result ends in **✓** when Spotify confirms it (`Liked it ✓`) or **✗** shown in amber when it does not (`Liked it ✗`); a line with no mark could not be checked |
| **input** | type a command and press Enter. `↑`/`↓` walk this session |

The four text buttons (`Cmds`, `Theme`, `Debug`, `Log`), the cog, the five
transport boxes (shuffle, back, play/pause, next, repeat) and the `Mic` button on
the toolbar bar all share one height (20 px) with even 5 px gaps, so the row lines
up top and bottom. The full row needs 455 px of window width, so the smallest
window is **460 x 200 px** (was 420); with **Larger Buttons** on, the row needs
about 540 px, so keep the window at 540 px or wider. The rounded
panel corners and their 1 px rim are drawn 3x supersampled and scaled down, so the
curves are smooth instead of pixel-stepped. Three panels stack down the window: the
**player card** (it ends just under the progress bar), the **toolbar bar** and the
**log/command shell**; an 8 px gap of backdrop separates the toolbar panel from the
player panel above it and from the log shell below it, so none of them touch. Inside the
shell, the gap between the log box and the input box is a short vertical fade
from the log colour to the input colour (6 px tall in the default layout) - no
line, no lighter band, and the contrast between the two zones is kept.

Text follows one rule: standalone labels, buttons, placeholders and setting names
are **Title Case** (`Nothing Playing`, `Queue Empty`, `Show Clock`), while feedback
lines and other sentences keep sentence case with a capital first letter (`Playing
Velvet Static`).

### Appearance (`Theme` button)

Opens to the right of the curator, top edge in line with the curator's top edge, and
stays in line on every tab click (borderless panel, drag by its header, `Esc` or its
**✕** closes). Five tabs; unsaved edits stay while you switch tabs, **Apply** saves
and redraws the whole window while leaving the panel open so you can test back to
back, **Close** discards, **Reset tab** / **Reset all** fill the defaults until Apply.
Every setting name has a hover tooltip.

- **Preview changes live** (checkbox at the bottom, above Apply): while ticked, every
  change on any tab is shown in the Curator window straight away - in memory only,
  nothing is written to `appearance.json`. **Apply** still saves. Unticking it, or
  closing the panel, puts the saved theme back; the edits stay in the panel so you
  can tick it again or Apply them later. A preview never moves the window (the
  Position setting only acts on Apply).
- Tabs are built the first time you open them and then kept, still mapped, behind
  each other: clicking between already-opened tabs just raises the other one, which
  is near-instant (about 5-10 ms instead of the 150-370 ms it took to rebuild every
  widget per click). The panel keeps the size of the largest tab opened so far, so
  the Apply / Preview row stays put instead of jumping up and down per tab.
- Panel headers (Appearance, Commands, Settings, Debug, Keyboard shortcuts) are plain
  titles - no leading bullet.

| Tab | What you can change |
| --- | --- |
| **Theme** | 6 presets - **Nebula Glass** (default), **Velvet Silk** (purple), **Aurora Drift**, **Solar Bloom**, **Ocean Tide**, **Mono Contrast** - and a 4-column colour grid to fine-tune any of the 14 colours with a colour picker |
| **Background** | Backdrop style (Silk, Aurora, Bloom, Waves, Nebula, Gradient); glow colours from **Album art**, **Preset** or a **Custom hue**; preset glows; sliders for Glass opacity, Backdrop dim, Blur, Grain, Brightness, Saturation, Contrast, Vignette, Pattern size, Particles; Pattern direction; Motion off/subtle/full; an optional custom background picture |
| **Player** | Window size (type it, or **Standard** 600x360 / **Compact** 500x284); Position (Center, the four corners, or Last spot); Always on top; Vinyl deck (a static record beside the cover) |
| **General** | Show clock, Show date, Clock size (Small / Medium / Large), Motion frame rate (10 / 15 / 30 fps), version |
| **Access** | Text scale 100 / 115 / 130 / 150%; High contrast (Mono Contrast); Reduced motion; Larger buttons; Strong focus ring; Colour-blind-safe status colours; Extended tooltips; Log rows 5 / 10 / 99; **Keyboard shortcuts...** |

---

## 3. Talking to it

| Do this | Result |
| --- | --- |
| **Hold numpad Enter**, speak, **release** | that clip is recognised and run |
| Press **main Enter** | still submits the text box (typing is unaffected) |
| Say **`system command`** or **`hey spotify`** (hands-free) | **activation voice command**: opens hands-free input for 15 s - the next thing you say is the request, no key held. The two phrases are interchangeable |
| Say **`system command play [SONG]`** or **`hey spotify play [SONG]`** | activates and runs the request in one breath |
| Click **Mic** | voice activation off/on: lit = listening for `system command` / `hey spotify`, quiet amber = push-to-talk only |

- Only what you say **while holding** is sent; the buffer starts fresh on key-down
  and keeps 150 ms of run-up so the first syllable is not clipped.
- The hold only works while the Curator window is focused; numpad Enter behaves
  normally in every other app.

### Voice activation (`system command` / `hey spotify`)

Curator listens hands-free for two interchangeable phrases - **`system command`** or
**`hey spotify`** - whenever voice activation is on (on at launch; **`Mic`** turns
it off/on):

```
system command          <- heard hands-free: one log row, "Loop Opened - Listening"
play [SONG]            <- the request, heard hands-free and run as-is
```

`hey spotify` does exactly the same thing (`hey spotify` opens the same window -
with the same row - and `hey spotify play [SONG]` runs the request in one breath).
Either phrase works in one breath: `system command play [SONG]` / `hey spotify play
[SONG]` (a comma between the words and the plural `system commands` are accepted too).

**Changing the phrases** - **Setup ▸ Activation Phrases** holds up to three phrases
(saved as `wake_phrases` in `config.json`; the default pair is `system command` and
`hey spotify`). Say one alone to open the listening loop, or followed by a request
to run it in one breath (`hey jarvis play worth it`). Matching ignores case,
commas and spacing and accepts a plural last word (`hey jarvis` also matches
`Hey, Jarvis!` and `heyjarvis`). Only the two built-in phrases get the sound-alike
tolerance below, and only while they are still configured - remove `hey spotify`
and `hey spotifi` no longer wakes; a custom phrase is matched as heard (it is
added to the recognition prompt so Whisper learns it). Empty boxes are skipped; if
all three are empty the defaults come back, so the mic can never be left with no
way to wake it. Apply saves; a phrase change takes effect at once and does not
restart the listener or interrupt an open listening loop (only a mic/model/wake
setting restart does, and it keeps the loop open with a fresh 15 s window).
The Commands card, the Mic tooltip and `voice --help` show the phrases in force.

- Hearing `system command` or `hey spotify` opens the **hands-free input window** for **15 seconds**
  (`LISTEN_SECONDS` in `curator_gui.py`). Inside the window whatever you say is the
  request - no catchphrase needed. Each request heard, and speech above the wake
  level, restarts the 15 s so it cannot cut you off mid-request.
- After **15 s of quiet** the window closes by itself and the mic is back to
  listening for a wake phrase only. A window you opened with the phrase alone
  (log: `Loop Opened - Listening`) closes with `Loop Closed`; a one-breath request
  (`system command play ...`) opens and closes quietly - the request's own result
  row is the feedback, so no lone `Loop Closed` appears.
- Anything heard outside the window that is not a wake phrase is ignored and
  not even written to the log.
- Saying `system command` or `hey spotify` again inside the window just resets the 15 s. It never
  opens the Commands card (that is the **Cmds** button, or `commands` / `help`).
- **Mic** turns voice activation off (Mic amber - push-to-talk only) or back on;
  inside the input window `stop listening` turns it off too. Every launch starts
  with it on, and there is no `wake on` / `wake off` command any more.
  `stop listening` only stops the mic, never the music; `stop` on its own pauses
  the song like `pause` and never turns the mic off.
- Typed or held input may start with a catchphrase too - `system command next` /
  `hey spotify next` runs `next`; only a phrase that *starts* with one is
  stripped, so `play system command` or `play hey spotify` still searches for
  that title.
- **Push-to-talk and typing still work at any time** - a held clip or a typed line
  counts as an explicit request.
- Cost: while voice activation is on, the mic listens hands-free and transcribes
  what it hears (locally, via `tiny.en`) to look for the phrase; turn **Mic** off
  for push-to-talk only.
- **What recognition actually writes still counts as the built-in phrases**: `hey spotifi`,
  `hey spot if I`, `hey spotiphy`, `a spotify`, `spodify`, `heyspotify`, a clipped
  ending (`hey spot`) and a clipped start (`spotify play [SONG]` - the first
  syllable can be trimmed before speech is detected), plus `systems command` /
  `system comand` / `systemcommand`. A bare `spotify` only counts at the *start*
  of what was said, so `play spotify playlist` never activates the mic. While
  waiting in standby the recognizer is primed with the two wake phrases only (no
  song titles), so the catchphrase is what it expects to hear.

---

## 4. What you can say

**Playback** - `play` · `pause` · `resume` · `next` · `back` · `replay` · `skip`
(`pause` and `stop` pause the song - `stop music` / `stop the music` / `stop playback`
too; `skip` / `skip it` / `skip this song` / `next song` play Spotify's own next track)

**Music** - `play <playlist>` · `play liked songs` · `play song <title>` ·
`play album <name>` · `play artist <name>`

**Queue** - `queue <song>` · `queue playlist <name>` · `queue artist <name>` ·
`skip queued` (removes the last queued song)

**New** - `mix <song>` (20 songs) · `mix <song> 30` · `what did i play` ·
`history` · `undo`

**Volume** - `volume 50` · `louder` · `quieter` · `mute` · `unmute`

**Position** - `skip ahead 30` · `go back 15` · `restart`

**Other** - `repeat on|off|song` · `like this` · `unlike this` ·
`shuffle on|off` · `what is playing` · `system command` / `hey spotify` (opens the mic) ·
`stop listening` (turns the mic off - not the music) · `commands` · `close`

### How playback and the queue behave

Spotify's own playback is always preferred; Curator only starts something when
Spotify has nothing to continue with.

- **`play <song>` / `play song <title>` / a song from your library / `play album` /
  `play artist` / `play <playlist>`**: the track starts inside a **context** - a
  single song plays as its **album** positioned at that track. (The current
  desktop Spotify client ignores a bare single-track request: it answers OK but
  plays nothing and stops what was on.) So after the song the rest of the album
  carries on, and when the context ends **Spotify's own autoplay** takes over -
  keep **Settings ▸ Playback ▸ Autoplay** switched on in the Spotify app for it to
  keep suggesting songs. The album lookup is one `GET /tracks/{id}` per song,
  cached in `snapshots/album-context.json`.
- **`play` / `▶` when paused**: a plain resume - Spotify's context, queue and
  autoplay are untouched. If there is **nothing to resume** (the queue ran out, or
  the last play was a context-less single track) the log says so and it starts
  Liked Songs as a real context (`play - nothing was playing, so started liked
  songs`), or resumes that single track inside its album. Pressing `▶` is never a
  dead press.
- **`queue <song>` while something is playing**: queues the song right after the
  current one (`POST /me/player/queue`), then Spotify goes on with its own context
  and autoplay. **If nothing is playing** there is no queue to add to, so the song
  is started (in its album) instead and the log says `nothing was playing - started
  <song>`; `queue playlist` / `queue artist` / `mix` start the first track and
  queue the rest behind it the same way.
- **`next` / `back` / `replay` / `undo`** stay Spotify's own transport. Only when
  Spotify refuses `previous` (start of a context) does Curator replay the
  remembered song by URI - now also inside its album, so playback still carries
  on afterwards.

### What the new ones do

| Command | Behaviour |
| --- | --- |
| `mix [n] <song>` | **Queues** n songs near `<song>`, e.g. `mix 12 [SONG]` (default 20). Spoken amounts work too: `mix twelve [SONG]`. Nothing is left in your account. **No song is used twice**: copies of the same song (same title + primary artist, across releases) collapse to the one you liked / played most, and the seed song itself never comes back through another copy - a library with fewer distinct songs gives a shorter mix rather than a repeat |
| `mix <song> playlist` | Opt in to creating a playlist "Mix - <song>" instead (see the limitation below) |
| `what did i play` | The last 8 entries from the local play log, newest first |
| `undo` | Reverses the **last action** and remembers the last **3** actions, so repeat `undo` to walk them back (a 4th says nothing is left). Each kind has its own inverse: play<->pause, like<->unlike; volume, repeat, shuffle and seek put the old value back; anything that changed the track uses **Spotify's own `previous`** so the queue and play context stay intact (only if Spotify refuses - start of a context - does it replay the **song you were on before** by URI). **A queue command unqueues what it added**: Spotify has no API to delete a queued song, so one that is playing right now is skipped at once and one still waiting is skipped the moment it starts (that automatic skip is not counted in your skip stats). `clear queue` and `mix ... playlist` cannot be undone |
| `clear queue` | Empties the queue. Spotify has **no clear-queue API**, so this physically skips through every queued song (capped at 25) and leaves you on the last one. Asks for `confirm` first |

Similarity for both mix forms: same artists first, then artists you play in the same
playlists, then your most-played — Spotify's audio-features API is closed to this
app, so it uses your listening history instead. Dedupe rule: two tracks are the same
song when their normalized title and primary artist match (length is ignored - one
recording drifts a few seconds between releases); a remix or live version carries
its qualifier in the title and stays its own song.

> **Playlist limitation (measured on this account):** the app can *create* a
> playlist and *add songs*, and after a fresh `login` it can also **rename** it.
> It still cannot change a playlist's visibility (`public: false` is accepted with
> 200 but silently ignored) or delete one (`DELETE …/followers` → 403). So a created
> mix always lands **public** and has to be removed by hand in the Spotify app.
> That is why `mix` queues by default and creating is opt-in.

---

## 5. How it works (short version)

```
numpad Enter (hook) -> Python listener -> whisper tiny.en -> matcher -> Spotify API
                         140 ms ready      ~0.3 s           <1 ms      ~0.06 s
```

- **Listener**: `listen_py.py`, Python + winmm. Reaches ready in **140 ms**
  (the old PowerShell listener needed 2.3 s; it is gone now). Runs its own process; the GUI talks to it
  through a small control file (`hold`, `send`, `pause`, `resume`).
- **Transcription**: faster-whisper `tiny.en` on CPU, primed with the command
  vocabulary plus your own track titles (`hotword_titles`) so song names are heard
  correctly. A prompt-echo guard throws away noise that comes back as the prompt.
- **Matching**: `_match_phrase` finds the intent anywhere in the sentence, and for
  explicit `play/queue` requests falls back to the nearest library title
  ("[MISHEARD SONG]" -> *[SONG]*).
- **API connection**: one kept-alive HTTPS connection to Spotify is reused for
  every call (~62 ms measured, against ~200 ms for a fresh TLS handshake each
  time); commands and polls both got faster. A pooled socket the server has
  since closed is retried once on a fresh connection. Up to 4 idle sockets are
  kept for the poller and the command worker.
- **Polling (adaptive, backs off when idle)**: a command, a player button, a track
  change or the launch opens a **30 s fast window** (0.8 s while playing, 2 s
  paused); once it lapses the poller settles to **2.5 s** while a track plays on
  screen. When the curator is not in use it slows right down: **12 s** when the
  card is visible but paused or nothing is playing (`POLL_IDLE`), **8 s** while
  minimised or tray-only and playing (`POLL_HIDDEN_PLAYING`), and **30 s** while
  minimised/tray-only and paused or empty (`POLL_HIDDEN_PAUSED`). The queue is
  only read when the card can show it (10 s playing, 45 s paused), never while
  hidden or nothing plays. Restoring the minimised window refreshes at once, and
  any command still wakes the poller, so the card updates in ~0.3 s; 5 s after
  an error. Queue reads get a 3 s settle window so a just-queued song appears
  immediately. A pause also stops the progress bar repaint.
- **Quota lock**: a 429 asking for more than 30 s (`Retry-After`, Spotify's
  `QUOTA_EXCEEDED`) is stored as a deadline and not retried - every request fails
  at once with `Spotify rate limit: too many requests - try again in 7 h 27 min`
  (no network calls, no log spam) until it expires. Shorter waits are waited out.
  Voice activation and local commands keep working during a lock.

---

## 6. Maintenance

| Command | Does |
| --- | --- |
| `py -3 curator.py doctor` | Checks Windows version, python, listener, whisper model, mic, login, library snapshot |
| `py -3 curator.py backup --note "before-x"` | Zips the code into `backups/code-<stamp>.zip` |
| `py -3 curator.py rollback --list` | Lists code backups |
| `py -3 curator.py rollback` | Restores the newest (asks first; `--yes` to skip) |
| `py -3 curator.py skips` | Songs you skip most often, from the local logs |
| `py -3 curator.py sync` | Appends new plays from stats.fm to the play log |
| `py -3 curator.py playstats` | Plays, minutes, top tracks |
| `py -3 curator.py collect` | Refreshes the library snapshot used for matching and mixes |
| `py -3 curator.py update` (`--check`) | Installs the newest version from GitHub; settings, theme, token, snapshots, backups and personal edits stay |

**Tests:** `py -3 curator\tests\test_voice.py` (92),
`test_matcher.py` (52), `test_gui_smoke.py` (150), plus `py -3 curator\curator.py selftest`.
The GUI tests re-launch themselves on a private hidden Windows desktop, and park
every window far off-screen before it is first shown, so a test run never opens
a visible window, adds a taskbar button or changes focus. CI runs directly
because the runner is already non-interactive (`CURATOR_SHOW_TEST_WINDOWS=1`
puts the windows back on your desktop when deliberately working on visuals).

**Installing elsewhere:** `py -3 -m pip install --no-deps faster-whisper==1.2.1`, then
`py -3 -m pip install -r requirements.txt` (skips faster-whisper's unused onnxruntime dep).

### Settings you can edit by hand (`config.json`)

| Key | Default | Meaning |
| --- | --- | --- |
| `mic_device` | 0 | capture device index (0 = default) |
| `voice_threshold` | 900 | how loud speech must be for hands-free mode |
| `voice_silence_ms` | 450 | pause (ms) that ends an utterance (hands-free only); below 400 can cut you off |
| `voice_min_speech_ms` | 150 | shortest sound treated as speech; shorter bursts are discarded. 150 lets a one-syllable command like `play` (~200-250 ms) through - the old 300 silently dropped it now and then; the burst's opening chunk counts too |
| `voice_buffer_seconds` | 8 | how much audio the ring keeps |
| `confirm_destructive` | true | ask before `close` / `skip queued` |
| `local_stt.model` | tiny.en | `tiny.en` ~75 MB (recommended), `base.en` ~140 MB (~2x slower, better with noise and names), `small.en` ~465 MB (~4x slower). Downloaded once on first use; not bundled in the installer |
| `debug_on_startup` | false | true = open the live debug log (and its Debug window) automatically on every launch; same as the **Debug on Startup** checkbox in Setup |
| `wake_phrases` | `["system command", "hey spotify"]` | hands-free activation phrases, up to 3, set in **Setup ▸ Activation Phrases**. Cleaned on load: lower-case, trimmed, de-duplicated, fewer than 2 letters/digits ignored; nothing usable = the defaults come back. The built-in pair keeps its sound-alike matching while configured; custom phrases match as heard (case, punctuation, spacing, plural last word) |
| `auto_update` | false | true = at every launch check GitHub for a newer version and install it in the background (it runs next launch). Never touches `config.json`, the login token, `appearance.json`, `snapshots/` or `backups/`. If there is no connection at launch the check is skipped quietly and Curator starts normally - it can never block launch; same as the **auto-update** checkbox in Setup |
| `github_token` | (empty) | optional GitHub token (read-only access to the repo) for auto-update **only while the repo is private**; a public repo needs no token |
| `headless` | false | true = launch with no window at all - just the tray icon (same logo) and voice commands; tray icon ▸ Exit closes it. Same as the **headless** checkbox in Setup, or `curator_gui.py --headless` |

---

## 7. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `mic starting...` never clears | `py -3 curator.py doctor`, then restart the curator |
| Nothing happens on numpad Enter | click the Curator window first (the hook ignores other apps) |
| Says "heard nothing" | you released before speaking, or the mic is muted in Windows |
| `py ...` says "Python was not found" | use `py -3` - bare `py` with a script argument hits the Microsoft Store stub on some PCs |
| Command runs but the card lags | it should not - a command wakes the poller straight away; between commands it settles to 2.5 s while playing (12 s paused/empty; slower still when minimised) and goes fast (0.8 s for 30 s) after any command, player button, track change or restoring the window. Check `doctor` if it still lags |
| Wrong song plays | say the artist too (`play [SONG] [ARTIST]`), or add it to a playlist (library wins) |
| Offline / no internet | commands reply `Offline - no internet connection. Spotify can still play downloaded songs; Curator needs internet to control it`. DNS failures are not retried, so the message appears at once. Spotify keeps playing downloaded songs on its own; Curator reconnects by itself when the connection returns, and auto-update skips quietly on launch |
| `Up Next` says "Queue Empty" | nothing is queued and nothing follows (single track, no playlist) |
| `back` / `prev` errors or does nothing | Curator uses Spotify's own `previous`; only when Spotify refuses it (start of a playlist / single track) does the app replay the song it saw you on before, by URI. If it says nothing to go back to, there is no earlier song this session |
| Any "Spotify refused" message | `py -3 curator.py doctor` prints the device and what Spotify is refusing right now (`refuses now: pausing, skipping_prev, ...`) |
| "Spotify rate limit: too many requests - try again in ..." | Spotify locked the app for the time shown (429 `QUOTA_EXCEEDED`). Curator sends nothing until it expires - wait it out; sending early only extends the lock. Voice activation and local commands keep working |
| Voice command ignored / want to see why | Click **Debug** (button row, right before **Log**) or tick **Debug on Startup** in **Setup** → Apply and restart. The Debug window shows each clip, what it was recognised as, what it matched, whether the hands-free window was open, and `wake response: N ms after clip ready` so a slow wake can be measured. If it still misbehaves, send the last lines of `snapshots/debug.log` |

Logs: `snapshots/gui.log`, `snapshots/focus.log`, `snapshots/debug.log` (only while the Debug log has been turned on).

---

## 8. Files

| File | What it is |
| --- | --- |
| `curator_gui.py` | The window (Tk), keyboard hook, panels |
| `curator.py` | Engine: Spotify API, matcher, mixes, history, CLI |
| `listen_py.py` | Current microphone listener (Python) |
| `mic-check.ps1` | Optional: the `mic` command's level test |
| `config.json` | Settings (hand-editable) |
| `appearance.json` | Theme, background, player, general and accessibility settings from the Appearance panel (Nebula Glass defaults; a pre-overhaul file without `"preset"` is ignored) |
| `snapshots/` | Logs, library snapshot, play log, skip log, voice phrases |
| `backups/` | Pre-edit playlist snapshots and code backups |