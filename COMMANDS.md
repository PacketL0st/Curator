# Curator — command reference

> New here? Read **[GUIDE.md](GUIDE.md)** first: one page covering the window, the
> voice commands, maintenance and troubleshooting. This file is the deeper reference.

Run everything from the `curator/` folder.
Last updated: 2026-12-30

> **To extend this note:** add a line under **Additions** at the bottom:
> `- **2026-01-15** — `command args` — what it does`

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
| `py -3 curator.py launch` | Full start: Spotify → placement → Toastify → voice (the shortcut runs this) |
| `py -3 curator.py window` | Restore + maximise Spotify on the second display |
| `py -3 curator.py mic` | Name the default input device and test whether audio reaches the recogniser |

## Voice

```
py -3 curator.py voice
```

**Phrases:** play · resume · pause · **stop** · next · **skip** (also: skip it · skip this · skip this song · skip to next · next song · next track) · previous · back · **replay** (also: play last · last song · play it again) · like this · save this · unlike this · louder · quieter · volume up · volume down · what is playing · shuffle on · shuffle off · **stop listening** · **close** · **shut down** · **play liked songs** · **play <playlist name>** · **play song <title>** · **queue <song>** · **queue playlist <name>** · **queue artist <name>**

The **Cmds** button - or typing/saying `commands`, `show commands`, `list commands` or `help` - opens the reference window: one row per group, built from `VOICE_HELP` in the engine so it cannot drift from the matcher. Esc or ✕ closes it. **Neither `system command` nor `hey spotify` opens it**: they are the two interchangeable activation voice commands - heard hands-free (voice activation is on by default) either opens the hands-free input window for **15 s** (`LISTEN_SECONDS`) and the next thing you say is the request, no catchphrase needed; the window closes itself after 15 s of quiet and the mic goes back to listening for a wake phrase only. `system command <request>` / `hey spotify <request>` runs the request. There is no `wake on` / `wake off` command.

**The activation phrases are configurable** - **Setup ▸ Activation Phrases** has three boxes (up to three phrases, saved as `wake_phrases` in `config.json`; defaults `system command` and `hey spotify`). Say one alone to open the listening loop, or followed by a request to run it in one breath. Matching ignores case, commas and spacing and tolerates a plural last word. Only the built-in pair keeps its sound-alike matching, and only while it is still configured; a custom phrase is matched as heard and is added to the recognition prompt so Whisper knows it. Empty boxes are skipped; all three empty brings the defaults back. Apply saves; a phrase change takes effect at once without restarting the listener or interrupting an open listening loop. The Commands card, Mic tooltip and `voice --help` list the phrases in force.

`queue playlist` / `queue artist` add the first **20** tracks one at a time, because Spotify's queue endpoint accepts single tracks only.

The built-in wake phrases tolerate what recognition writes for them: `hey spotifi`, `hey spot if I`, `hey spotiphy`, `a spotify`, `spodify`, `heyspotify`, a clipped `hey spot` or a clipped `spotify ...` start (the onset trim can drop the first syllable), and `systems command` / `system comand` / `systemcommand` (`sc.split_wake`, see *Additions*). A bare `spotify` only counts at the start of an utterance, so `play spotify playlist` never activates the mic. That tolerance is on only while the matching built-in phrase is still one of the configured phrases (remove `hey spotify` in Setup and `hey spotifi` no longer wakes; `systems command` follows `system command` the same way). In standby the recognizer is primed with the wake phrases only - no song-title hotwords - so the catchphrase is what it expects to hear.

**Playback contexts:** `play <song>` / `play song <title>` / a library song start the track inside its **album** context (`context_uri` + `offset`), never as a bare `{"uris": [track]}` - the desktop client ignores the bare form (204, nothing plays, current playback stops). The rest of the album then carries on and Spotify's own autoplay (Settings ▸ Playback ▸ Autoplay) continues at the end. `play` with nothing to resume starts Liked Songs; `queue <song>` / `queue playlist` / `queue artist` / `mix` with nothing playing start the first track instead of queueing into an idle player. Album lookups are cached in `snapshots/album-context.json`.

- `pause` and `stop` (and `stop music` / `stop the music` / `stop playback`) pause the song. `stop` never turns the mic off.
- `stop listening` turns the mic off (in the GUI: voice activation off until the Mic button or a typed `system command` / `hey spotify`); it never pauses the song. The longer phrase is matched first, so the `stop` inside `stop listening` never fires pause.
- `skip` plays Spotify's own next track - the same as `next` and the ▶▶ button (also `skip it` · `skip this` · `skip this song` · `skip to next` · `next song` · `next track`). `skip ahead 30` is a seek and `skip queued` drops the last queued song, so those still win.
- `close` / `shut down` / `exit` ends the program **and closes the window**.
- `play <playlist>` works for any of your ~40 playlists by name; the listener reloads those names at startup.

- Offline Windows speech engine. Microphone is open **only** while this runs.
- `voice --typed` runs the same matching from the keyboard.

## Shortcut (taskbar / Start Menu)

**Curator** opens in this order: **Spotify → Toastify → voice commands**.
Spotify is restored from minimized and **maximized** to fill the **second display** (`curator.py window`). Waits for Spotify and Toastify are capped at **5 s** each. The placement runs twice in voice mode, because Spotify can re-apply its own window state just after launch.

The shortcut runs `python.exe curator.py launch` directly — no PowerShell host, one process for the whole sequence.

Measured: **warm start 2.0 s**, **cold start 4.5 s** (Spotify's own startup dominates), placement **1.0 s**, module import **0.29 s**, process check **17 ms**. Was 7.9 s before, and 12.9 s before that.

`launch-curator.ps1` and `spotify-window.ps1` are now unused (kept on disk).

On open it asks how you want it:

| Key | Result |
| --- | --- |
| **SPACE** | opens **with** the microphone open (hold numpad Enter to talk) |
| **ESC** | opens **without** voice (Spotify + Toastify only, then the window **closes itself**) |

Already-running apps are skipped, never restarted. Set `CURATOR_MODE=voice` or `silent` to bypass the prompt. The window closes by itself in both paths — say `close` in voice mode, or wait ~9s after ESC while Spotify is positioned.

## Voice window (GUI)

Borderless: no OS title bar, so the header carries **– minimise** and **✕ close**; drag the header to move the window. Top-left of the header is a clock callout: the local time (e.g. `6:10 PM`, 12-hour, no leading zero) with the date under it (e.g. `12/29/26`), taken from the Windows clock and time zone and ticking every second - toggle it and pick Small / Medium / Large under Appearance ▸ General. Size, opening Position (Center, a corner, or Last spot), Always on top and the Vinyl deck live in Appearance ▸ Player (`window`, default `600x360`). Ask Bionic to change it — there are no resize handles.

### Headless mode (tray only)

**Setup ▸ headless** (`config.json` `"headless": true`) or `pythonw curator\curator_gui.py --headless` starts Curator with **no window at all**: just its icon in the system tray (the same logo, `curator/branding/curator.ico`) and voice commands. Hands-free `system command` / `hey spotify` works as usual; the hold key works from any app (there is no window to focus); typed input, the panels and the Debug window are off (the debug log still writes to `snapshots/debug.log` when enabled). Right-click the tray icon ▸ **Exit** closes it - tray Exit runs the same quit path as ✕ and stops the listener. Launching Curator again (window or headless) closes the running one, even when its window is hidden. Needs `pystray` (in `requirements.txt`).

The **player card** holds the track only and ends just below the progress bar. Under it sits the **toolbar bar** - its own rounded panel, 8 px of backdrop above and 8 px below, so it never touches the player card or the log shell: **Cmds** (Commands window), **Theme** (Appearance), a **cog** (Settings: voice + startup options; drawn like the transport icons), **Debug** and **Log** on the left, with the transport at the far right in the player's own order: **shuffle**, **back**, **play/pause**, **next**, **repeat**, then **Mic**. The transport icons are drawn in the Spotify style (solid disc with a cut-out triangle for play, cut-out bars for pause, bar + triangle for back / next, crossing arrows for shuffle, a looped arrow for repeat) and rendered with PIL at 4x, so they are antialiased. **Shuffle** and **repeat** are toggles: dim while off, accent colour while on; repeat cycles off → all → one, and repeat-one shows a small `1` inside the loop. Clicking shuffle / repeat is undoable like the spoken `shuffle on|off` / `repeat off|all|one` commands. The header carries the **volume** beside the clock: an **M** button (mute / unmute - restores the last volume the poller saw) and a live `XX%` readout of the active device's volume, both amber while muted. The toolbar needs 455 px of window width, so the minimum window is now **460 x 200** (with Larger Buttons on, about 540 px).

**Mic** turns **voice activation** off/on: lit = listening hands-free for `system command` or `hey spotify`, quiet amber = push-to-talk only. It is on at launch; turning it off also closes any open input window (`mic off - push-to-talk only`), and `stop listening` does the same (`stop` on its own pauses the song, not the mic). Saying either wake phrase writes one log row, `System Command - Listening`. **While the mic is off, a spoken wake phrase is not heard** - click **Mic** (or type `system command` / `hey spotify`, or hold numpad Enter and speak) before using voice again.

### Push to talk (numpad Enter)

**Hold numpad Enter → talk → release.** The request is recognised on release and only what you said while the key was down is sent (the buffer is flushed the moment the key goes down, so an earlier sentence can't leak into it). The header reads **Recording** (red) while held, then goes blank again — there is no "listening" state to show.

**This is the normal way voice is taken.** Voice activation is on at launch: the listener runs hands-free (the GUI sends it the `levels` control command when it is ready, which also starts the level stream for the mic ring; `quiet` stops that stream while staying armed, `arm` is armed with no stream) and watches for a wake phrase (`system command` or `hey spotify`) only - ambient conversation cannot trigger a command. **Mic** sends `idle` and returns to push-to-talk only. The hands-free input window that a wake phrase opens closes itself after 15 s of quiet.

| Key | Does |
| --- | --- |
| **numpad Enter** (held) | records; sending happens on release |
| **main Enter** | still submits the text box — unaffected |
| **Mic** button | voice activation off/on: lit = listening for `system command` / `hey spotify`, amber = push-to-talk only |

Tk cannot tell numpad Enter from the main Enter (both arrive as keysym `Return`), so the curator watches the physical key with a low-level keyboard hook and swallows it only while its own window is focused — numpad Enter keeps working normally in every other app. Auto-repeat is ignored, and leaving the window ends a hold instead of recording forever.

Right after launch the mic needs ~2.3 s before it can accept a hold; the header says `mic starting…` until then, and a press in that window is held over until the listener is ready rather than being dropped. Measured: hold 1.41 s → clip 1.30 s, release → result **513 ms**.

**Both panels are borderless too** (no OS title bar, no OS buttons). Each one draws its own `● Commands` / `● Appearance` header with a red **✕**, and you drag the panel by that header. There is nothing to maximise or resize by hand: each panel is sized to its own content.

Placement follows the curator, not the screen: **Theme** hugs the curator's right edge and **Cmds** its left edge, each **10 px** away and **vertically centred on the curator** — so neither ever covers the curator, and the two panels can't collide because they sit on opposite sides. If the preferred side is off the desktop (curator dragged against a monitor edge), the panel flips to the other side automatically; if the panel simply doesn't fit anywhere it is clamped onto the screen. Position is recomputed every time a panel opens — move the curator first, then open the panel. Panels do **not** follow the curator while they are already open.

The **Theme** panel (Appearance) is a five-tab editor: **Theme** (6 presets - Nebula Glass, Velvet Silk, Aurora Drift, Solar Bloom, Ocean Tide, Mono Contrast - plus a 4-column fine-tune colour grid; click a swatch → colour picker), **Background** (backdrop styles Silk / Aurora / Bloom / Waves / Nebula / Gradient; glow colours from Album art / Preset / Custom hue; sliders for Glass opacity, Backdrop dim, Blur, Grain, Brightness, Saturation, Contrast, Vignette, Pattern size and Particles; Pattern direction; Motion off / subtle / full; optional custom background picture), **Player** (window size with Standard 600x360 / Compact 500x284 buttons, Position, Always on top, Vinyl deck), **General** (Show clock, Show date, Clock size, Motion frame rate, version) and **Access** (Text scale 100/115/130/150%, High contrast = Mono Contrast, Reduced motion, Larger buttons, Strong focus ring, Colour-blind-safe status colours, Extended tooltips, Log rows 5/10/99, **Keyboard shortcuts...**). Unsaved edits stay while you switch tabs; **Apply** saves and redraws the curator (the panel stays open so changes can be tested back to back), **Close** discards, **Reset tab** / **Reset all** fill the defaults until you Apply; the small line under the buttons says what happened. `window` is clamped up to `460x200` and the panel tells you when it clamped. Every setting name has a hover tooltip. Every clickable control shares one look: a 1 px outline tinted from `accent` (one step brighter on hover) around a face a touch lighter than `panel2` - toolbar buttons, transport buttons, panel actions, colour swatches and the header minimise/close controls.

The **Settings** panel (the cog button) holds the voice settings: **input device** (which microphone the listener opens), **hold key** (the push-to-talk key; Numpad Enter, Right Ctrl, F9, Insert or Scroll Lock), **works from** (hold key active only in Curator, or from any app), **whisper model** (local speech recognition; `tiny.en` ~75 MB recommended / `base.en` ~140 MB / `small.en` ~465 MB - downloaded once on first use, the installer is the same size for every model), **wake level** (how loud the mic must be for the listening mic to count sound as speech), **pause ms** (how much silence ends a phrase while the mic is listening), **Debug on Startup** (tick it to launch with the live debug log already on), **auto-update** (tick it to download a newer version from GitHub in the background at launch - config, token, theme, snapshots, backups and personal edit recipes are never touched) and **headless** (tick it to launch with no window - tray icon only). Every setting has a hover tooltip on its **name** that says what the setting actually does, plus one on the control itself covering the choice. **Apply** writes `config.json`, re-arms the hold key, and restarts the listener only when an input-device, wake-level, pause, model, local/cloud STT or buffer setting actually changed. If a listening loop is open when that restart happens, the new listener refreshes it to a full 15 s window instead of dropping the user's next command; non-mic changes (hold key, activation phrases, Debug on Startup, auto-update, headless) apply without touching a healthy mic. **Debug on Startup** is saved by Apply and used from the next launch.

**Only one curator runs at a time.** Launching it again sends the existing window a close request (its mic listener shuts down cleanly) and then opens the new one; if the old window refuses to close, the new launch exits instead of leaving two on screen.

The track card: the cover is squared to span from the top of the title down to the bottom of the bar. The bar is **white**, with a slim **black needle** pinned to the exact position and the **current time printed just above the needle**, plus the **total length in white at its far right**, sitting on the bottom edge 2 px in so no digit is clipped — the track stops just short of that text. There is no "time left" label. The needle is redrawn **four times a second** between polls. The **up-next preview** sits above the bar at the far right: `Up Next...` caption, then the next **track name over its artist** with a 26 px faded cover. It refreshes on a track change, every 10 s while playing (every 45 s while paused), or immediately after a queue command — one extra API call each time, since `/me/player` does not include the queue; it is fetched while paused too (`queue empty` when nothing is queued). It is **not** fetched while the window is minimised/tray-only or while nothing is playing - there is no card to paint; restoring the window or starting a track reads it at once.

**Polling cadence — adaptive** (`POLL_*` at the top of `curator_gui.py`): a command, a player button, a track change or the launch opens a **30 s fast window** — **0.8 s while playing**, 2.0 s while paused. Once it lapses the poller settles to **2.5 s** (`POLL_SLOW`) while a track plays on screen, and backs off much further when the curator is not in use:

| State | `/me/player` | Queue |
| --- | --- | --- |
| Visible, playing, settled | 2.5 s (1,440/hr) | 10 s (360/hr) |
| Visible, paused or nothing playing | 12 s (`POLL_IDLE`, 300/hr) | 45 s paused / none when nothing plays |
| Minimised or tray-only, playing | 8 s (`POLL_HIDDEN_PLAYING`, 450/hr) | none |
| Minimised or tray-only, paused or nothing playing | 30 s (`POLL_HIDDEN_PAUSED`, 120/hr) | none |

A minimised or tray-only window never pays for the fast window either. **Restoring the window refreshes at once** (an immediate poll, the queue, and a fresh 30 s fast window), and any command, player button or voice request wakes the poller immediately, so the card shows the result after **one round trip (~0.3 s)**. A track started from another device is caught within one idle poll (at most 12 s, 30 s when hidden) and then goes fast. 5.0 s after an error so an offline spell or a rate limit cannot turn into a hammering loop. A 429 asking for more than 30 s (`Retry-After`, Spotify's `QUOTA_EXCEEDED`) is not retried: the session stores the deadline and every request fails at once with `Spotify rate limit: too many requests - try again in 7 h 27 min` (no network calls, no log spam) until it expires; shorter waits are still waited out. Voice activation and local commands keep working during a lock. **Offline / no connection:** a Spotify call fails fast (DNS failures are not retried; other errors get one short retry, 10 s per attempt) and shows one row in the log: `Offline - no internet connection. Spotify can still play downloaded songs; Curator needs internet to control it`. Spotify plays downloaded songs on its own; the poller retries every 5 s and the card recovers when the connection returns; auto-update skips quietly on launch. Measured inside a fast window: consecutive polls 0.72–0.93 s apart while playing, and `refresh_now` → fresh data in **304 ms**. A single `/me/player` call costs ~0.3 s here, so the request time is subtracted from the wait to keep the cadence honest.

**Queued songs get a settle window** (`QUEUE_SETTLE = 3.0`): Spotify takes a moment to report a song that was just queued, so one immediate read can come back with the old queue and then not be retried for 10 s (45 s while paused) — that was the visible lag. For three seconds after any queue/play command the queue is re-read on every poll, so a late change is caught within ~0.8 s. Measured after a command: first queue read at **253 ms**, then reads 0.73–0.92 s apart (4 reads in 3.6 s) instead of one read every 10 s (45 s while paused).

**What "Up Next" shows.** Spotify's queue endpoint merges the songs you queued by hand with the upcoming tracks of the album/playlist currently playing (up to 20 items), so the preview is the real next song either way — verified against a live playlist context, where it returned 20 playlist tracks. When nothing is next at all it reads `queue empty` **and the cover is blanked** (no leftover art from the previous song).

**The two titles never touch — and their tails fade instead of clipping.** Both are measured in pixels so at least **5 characters** of empty space stay between the now-playing name and the up-next block (the up-next block itself may take at most 45% of the card, and its own name/artist are fitted the same way). When text comes within **26 px** of the edge of its box, it is cut earlier with a trailing `...` kept 8 px clear of the edge, and the last **42 px** fade character-by-character toward the card colour — so a long title never hard-clips its last visible character against the side of the box. Short titles keep their full text in solid colour. Recalculated whenever a title changes or the window is restyled, so it also holds at the minimum 460 px width.

The box under the track card is one merged list: **commands and their results together**, newest at the bottom (`›` = your command, indented line = what happened). It shows **5 rows at a time** by default (5 / 10 / 99 under Appearance ▸ Access ▸ log rows) and keeps the whole session (500 rows) so you can read back. The log and the command line share **one continuous panel** - there is no divider line between them; the lowest visible rows fade gently toward the panel colour (at most 50%) as they reach the command box, following the wheel and the arrow keys, and no row is ever hidden. **Log** expands the list to the newest **99 entries**: the window grows to fit them, clamped to the monitor's work area, so on a 1080p screen about 60 show at once and you scroll for the rest. Click **Log** again to fold back to its compact rows in the same spot; the button lights up while expanded, and the expanded state survives a Theme Apply.

**Debug** (button right before **Log**) turns the live debug log on or off. While it is on, a borderless Debug panel sits beside the curator (left, like Commands; right while Commands is open) and tails what Curator is actively doing, timestamped to the millisecond: listener start-up, mic control writes (`arm`, `levels`, `quiet`, `hold`, `send`…), `READY`, each recorded clip and how long transcription took plus the text it produced, every spoken or typed command with the branch it took (standby ignored / activation phrase / window open) and the action it matched, the hands-free window countdown once a second, a heartbeat every 5 s when idle, every Spotify poll and its result, queue reads, track changes, feed lines and errors. The same lines are written to `snapshots/debug.log` (emptied each time the log is turned on; kept after it is turned off). The button lights up while recording; click it again, or the panel's ✕ / Esc, to stop recording and close the panel. **Setup ▸ Debug on Startup** makes Curator launch with the debug log already on.

| Input | Does |
| --- | --- |
| **Debug** button | live debug log on/off: opens the Debug window and records what Curator is doing right now (lit while on); click again to stop and close. Tick **Debug on Startup** in Setup to have it open on every launch |
| **Log** button | expands the log to the newest **99 entries** (window grows, clamped to the monitor; lit while open); click again to collapse to its compact rows where it started |
| **Mouse wheel** over the log | scrolls it, 2 lines per notch |
| **↑ / ↓** | recalls the previous/next command into the input box **and** walks the log with it, one line per press |
| typing a command | jumps the log back to the newest row |

If you scroll back, new feedback does **not** yank the view forward — it stays where you are reading until you scroll to the bottom (or type something). Pressing **Cmds**, or typing/saying `commands` or `help`, opens the full reference in its own window — `system command` / `hey spotify` do not: they are the activation voice commands (hearing either opens the 15 s hands-free input window for your request, then it closes itself), and `system command <request>` / `hey spotify <request>` just runs the request. The two phrases are interchangeable.

The ring in the top-right shows the microphone:

| Ring | Means |
| --- | --- |
| Grey circle | mic is open and idle — hold numpad Enter and the red arc fills as you talk |
| Red arc / filled dot | your voice is being recorded |
| Circle with a slash + amber `mic off · typing still works` | nothing is recording; typing still works, and the app retries on its own |
| Slashed circle + `mic off · click Mic` | retries used up — click **Mic** |

The ring is always on screen in that corner: it is painted from the first frame, and a theme Apply (or any window rebuild) repaints it at once instead of waiting for a sound.

**Mic** turns voice activation off/on (lit = listening hands-free for `system command` / `hey spotify`, amber = push-to-talk only). It has nothing to do with when a push-to-talk clip is sent — that is the numpad Enter hold.

### Voice pipeline: where the delay actually is

Measured on this machine (16-core CPU, `tiny.en`, 8 s ring buffer, synthesized test clip):

| Stage | Cost | Notes |
| --- | --- | --- |
| Wait for silence after you stop | **~450–500 ms** | `voice_silence_ms` in `config.json` (450 default); counted in real elapsed time on 50 ms audio blocks |
| Trim + normalise + write WAV | ~1–2 ms | ring trimmed to a 250 ms pre-roll; `system command play [SONG]` becomes a **2.2 s** clip instead of the full 8 s ring |
| Whisper `tiny.en` transcription | ~0.4–0.5 s | 8 CPU threads (capped); `base.en` is ~2x slower |
| Library lookup | ~40–100 ms | pre-normalized cached index; was **300–750 ms** scanning 15k tracks per request |
| Command matching | <1 ms | `_match_phrase` |
| Spotify API call | ~0.1–0.3 s | network |

One-breath **`system command play [SONG]`** now lands ~1.0–1.3 s after you stop talking — down from ~1.9–2.4 s, and it no longer gets dropped. Four things caused the old delay: a 650 ms setting actually took ~910 ms (the loop counted 50 ms but slept 70 ms), every clip carried the full 8 s ring of silence to Whisper, each play request rescanned all ~15k library tracks, and the echo guard could discard the whole phrase when "[SONG]" was in the title hotwords. If you want it snappier still, lower `voice_silence_ms` (below 400 ms a mid-sentence pause can cut you off). `voice_threshold` (900) decides how loud speech must be to count at all — raise it in a noisy room. The library index warms in the background at launch (~0.5 s once).

**Accuracy:** the transcriber is primed with the command vocabulary (`STT_PROMPT` in `curator.py`). Without it, "queue artist [ARTIST]" came back as `Q-artist [ARTIST]` and matched nothing — 3 of 8 test phrases failed; with it, 8 of 8 resolve. Held-out checks: 6 s of silence and 6 s of room noise both transcribe to **empty**, so the prompt does not invent commands. The matcher also rewrites a leading `Q` / `Q-` / `Cue` to `queue` as a second line of defence.

**Song titles are primed too** (`hotword_titles()`): the prompt carries this track, the next one, and the five most-played songs. This is aimed at the title mishearing class ("[SONG]" heard as "[MISHEARD SONG]"). Measured on a noisy *play [SONG]* clip: plain prompt → `play [MISHEARD SONG]` (and at higher noise `play, resume, play, resume,`); with the title in the prompt → `play, [SONG]`. Silence and noise still transcribe to **empty** with the hotwords in place.

Two guards sit around that:

| Guard | Stops |
| --- | --- |
| **Echo filter** (`_prompt_echo`) | a 4+ token line made only of the fixed command vocabulary and with no wake phrase — noise read back as the prompt would otherwise become a real `play:` command. A real `system command ...` / `hey spotify ...` request is never treated as an echo, even when every word is also in the prompt or hotwords |
| **Fuzzy library fallback** (`_fuzzy_collection_lookup`) | a misheard request falling through to a random catalogue search. Only for explicit `play <song>` / `queue <song>`: the closest library title wins if it scores ≥ 0.78 **and** no different title is within 0.02 of it. A shared-bigram candidate filter keeps this ~100 ms instead of ~450 ms |

Fuzzy in practice, on your library: `[MISHEARD SONG]` → **[SONG] (from [SOUNDTRACK])**, `[NONSENSE]` → nothing, `[PARTIAL TITLE]` → unchanged, `[SONG]` → exact match as before. A qualified variant counts as the same song, and copies are ranked by liked-then-most-played, so the version you actually listen to wins.

## Live stats (stats.fm, no Spotify scopes)

| Command | Does |
| --- | --- |
| `py -3 curator.py now` | What's playing right now |
| `py -3 curator.py sync` | Append new plays to `snapshots/plays.jsonl` |
| `py -3 curator.py playstats` | Plays, minutes, top tracks, skip estimate |

## Playlists

| Command | Does |
| --- | --- |
| `py -3 curator.py playlists` | List playlists with ids |
| `py -3 curator.py show "NAME"` | Numbered track list (`--json FILE` to export) |
| `py -3 curator.py query "TEXT" [--online]` | Search your own collection (liked · playlists · replay rank) |
| `py -3 curator.py search "QUERY"` | Catalog search |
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

| Flag | Applies to | Effect |
| --- | --- | --- |
| `--summary` | plan / apply | hide the full resulting order, show only what changed |
| `--json FILE` | plan / show | write the resulting order to a file |
| `--drop-local` | plan / apply | allow dropping local files / unavailable items (they can't be re-added via the API) |
| `--settings` | undo | also restore name, description, visibility from the backup |
| `--no-prefix` | create | skip the `Another banger...` description prefix for one run |
| `--allow-duplicate` | create | allow a second playlist with a name you already own |
| `--allow-public` | create | allow a recipe that asks for `"public": true` (refused by default) |

**Safety model**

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

**Playlist limits (all on Spotify's side)**

- **Rewrites reset "date added".** Applying edits replaces the item list; order and contents
  are exact, timestamps are not preserved.
- **No audio features.** Spotify removed `audio-features` and `recommendations` from the API,
  so nothing can sort by tempo, energy or danceability.
- **Search returns at most 10 tracks per query** (was 50); writes cap at 100 items per
  request (chunked automatically).
- **Refresh tokens expire 180 days** after approval - the tool says so and `login` fixes it.
- `py -3 curator.py selftest` runs the edit engine against fixtures, offline, no
  credentials needed.

## All-time Top (`alltime`)

| Command | Does |
| --- | --- |
| `py -3 curator.py collect` | Cache library + playlists + long-term ranking |
| `py -3 curator.py alltime --top 100` | Score a top-N, write a recipe (`snapshots/alltime-top.json`, `snapshots/alltime-recipe.json`) |

Renamed from the old subcommand (v1.1.9) - Spotify's trademark rules reserve the
old name, so it is no longer used anywhere in the app or docs.

## Setup / health

| Command | Does |
| --- | --- |
| `py -3 curator.py login` | Authorize or re-authorize |
| `py -3 curator.py logout` | Disconnect: delete the stored login token (no network call) |
| `py -3 curator.py erase [--all] [--yes]` | Delete all data Curator stored on this PC: token, `snapshots/`, `backups/` (`--all` also `config.json` + `appearance.json`) |
| `py -3 curator.py me` | Account check |
| `py -3 curator.py selftest` | Offline engine test |
| `py -3 curator.py update` / `update --check` | Install the newest version from GitHub (`--check` only reports). Keeps `config.json`, the login token, `appearance.json`, `snapshots/`, `backups/` and personal edit recipes |

## Scheduled tasks

- **Bionic - stats.fm daily sync** — daily 11:30 PM, appends plays to the log
- **Bionic - Curator top-100 reminder** — Thu 31 Dec 2026, 10:00 AM
- **Bionic - Toastify follows Spotify** — runs at logon, starts Toastify ~10s after Spotify appears (log: `curator/snapshots/toastify-watch.log`)

## Conventions

- New playlists start their description with `Another banger...`.
- Spotify ignores visibility through the API → new playlists are public until you toggle them in the app.
- Every write backs up to `backups/` first; `undo` reverts one step.
- Actions that write to Spotify are read back and their result line ends in **✓** when confirmed (`Liked it ✓`) or **✗** in amber when not (`Liked it ✗`); no mark = could not be checked.
- Answers to yes/no questions can just be **`y`** or **`n`**.
- Terminal colours: **cyan** headings, **green** success, **red** errors, **amber** warnings, **grey** labels, white values. `CURATOR_COLOR=1` forces colour when piped; `NO_COLOR=1` disables it.
- Toastify lives at `%LOCALAPPDATA%\Programs\Toastify\Toastify.exe` (moved off Downloads 2026-12-29).
- `py -3 curator.py --help` prints a grouped command list (playback · voice · your music · edit playlists · stats · setup).
- **If voice hears nothing:** check for a stray listener holding the microphone: `Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -like '*listen_py.py*'`. The listener (`listen_py.py`) is job-bound so it dies with the app, it refuses to start twice (single-instance mutex), and a fresh Curator asks a stray one to stand down (`quit` control file) before starting its own. Launch failures are logged to `curator/snapshots/launch.log`.

---

## Additions

- **2026-12-29** — voice control (`voice`), playback commands (`player play pause next prev like volume shuffle`), stats.fm live stats (`now sync playstats`).
- **2026-12-29** — playback write path verified live (pause → progress frozen → resume).
- **2026-12-29** — purple theme + block banners; `voice` pauses instead of exiting (Enter resumes, `q` quits); taskbar shortcut; Toastify now follows Spotify instead of the curator.
- **2026-12-29** — icon = Toastify mark in purple; shortcut prompt (SPACE = voice, ESC = silent); launch order Spotify → Toastify → voice.
- **2026-12-29** — voice can now close the app, and play a named playlist or liked songs; palette darkened (97/56/55).
- **2026-12-29** — Spotify forced to the second display at full size on launch; "play song <title>" voice command; `song` CLI command.
- **2026-12-29** — block-letter banners replaced by a compact `● title · status` header; narrower 40-column rules; player/now are two lines; pause is a status line.
- **2026-12-29** — `replay` command (voice / typed / `py -3 curator.py replay`): plays the last song again from its start; with nothing earlier in the session it restarts the current song. `restart` / `start over` really seek to 0 now (was a no-op). Renamed the app to Curator (`spotify_curator/` → `curator/`, `curator.py`, `.curator_token.json`, `CURATOR_CLIENT_ID`).
- **2026-12-30** — `hey spotify` is now interchangeable with `system command` as the hands-free wake phrase (same 15 s window, one-breath `hey spotify <request>`, typed/held stripping, echo filter, STT prompt).
- **2026-12-30** — single tracks (`play <song>`, `play song <title>`, library songs, the prev/replay/undo fallback) now start inside their **album context** (`context_uri` + `offset`) instead of a bare `uris` list: the desktop client ignores the bare form and it stops playback. `play` with nothing to resume starts Liked Songs; `queue` / `mix` while idle start the first track instead of queueing into nothing. Album lookup cached in `snapshots/album-context.json`.
- **2026-12-30** — wake phrases survive real-speech variants: `split_wake` accepts sound-alikes (`hey spotifi`, `hey spot if I`, `a spotify`, `spodify`, `heyspotify`, clipped `hey spot` / `spotify ...`, `systems command`, `systemcommand`); standby transcription no longer carries song-title hotwords, so the recognizer expects the wake phrase.
- **2026-12-30** — **Setup ▸ Activation Phrases**: up to three custom wake phrases (`wake_phrases` in `config.json`; defaults `system command`, `hey spotify`). Case/punctuation/spacing/plural-tolerant matching, longest phrase first; custom phrases are added to the Whisper prompt; the built-in sound-alike scan runs only while that built-in phrase is still configured; empty list falls back to the defaults; the Commands card, Mic tooltip, Settings messages and `voice --help` show the phrases in force.
- **2026-12-30** — voice fixes: `voice_min_speech_ms` default 300 → **150** (a one-syllable `play` measures ~200-250 ms and was silently dropped - the intermittent "I said play and nothing happened"), and the burst's opening chunk now counts as speech; `play` is read back and retried once when Spotify accepts the call but does not start (`play ✓` / `play ✗`). A one-breath wake (`system command play ...`) no longer closes with a lone `Loop Closed` - only a loop that wrote `Loop Opened - Listening` writes it.
- **2026-12-30** — confirmed writes: every Spotify write (play, pause, next, prev, replay, like/unlike, volume, mute, shuffle, seek, repeat, queue, mix, clear queue, play/queue named songs, build mix) is read back and its result ends in ` ✓` or ` ✗`; ✗ rows show amber.
- **2026-12-30** — voice-recognition models listed with their download size and a recommendation (`SPEECH_MODELS` in `curator.py`): the installer has a model page (`tiny.en` ~75 MB recommended / `base.en` ~140 MB / `small.en` ~465 MB; models download once on first use, so the installer size never changes), the first-run wizard has step 5 with the same choice, and the Setup panel tooltip/hint shows the same sizes. A non-default installer choice is written to `config.json` only on an interactive fresh install (silent installs and upgrades are untouched).
- **2026-12-30** - Spotify Developer Terms / Policy compliance (v1.1.9): the old year-end-style feature name is gone (the all-time ranking command is now `alltime`, default files `snapshots/alltime-top.json` + `snapshots/alltime-recipe.json`, docs and tests updated); [PRIVACY.md](PRIVACY.md) added (permissions, stored files, network destinations, retention, choices) and linked from the README before the install section; `logout` (delete the stored token = disconnect) and `erase [--all] [--yes]` (delete every local file) added and run before the config is loaded, so they work on a broken or unconfigured install; the login token is encrypted at rest with Windows DPAPI (`_dpapi_seal`; an older plaintext token is sealed the first time it is read); Spotify attribution in Settings (official unmodified Spotify icon, from developer.spotify.com brand assets) and a link back to the playing track on open.spotify.com when the album cover is clicked.
- **2026-12-30** - wake matcher false activations fixed (v1.1.10): the sound-alike scan for "hey spotify" compared one consonant skeleton s-p-t-f, so ordinary speech woke the mic and even ran the rest of the sentence as a command - "a spot of tea" -> wake + request "tea", "spot of lunch", "hey speed it up" -> "it up", "hey spit it out", "he sped off", "hi speed", "hey spout", "and spot of" (69 of 540 every-day test phrases; 0 before/after on the 13,111-title library corpus). `_wake_is_spotify` now requires the "spot-i-f" shape (spot + optional i/a + f + optional i/y: spotify, spotifi, spotiphy, "spot if I", "spot a fi", spodify -> spotify) and the clipped "hey spot" branch only accepts a real hey-word plus spot/spots/spoti/spotty. Verified with SAPI speech: "Hey, speed it up" used to return ('', 'it up'), now None; "hey spotify" / "system command" / "hey spotifi" / "hey spot if I" / "heyspotify" / "spotify ..." still wake. Tests: SplitWakeTests.test_everyday_sentences_with_similar_words_never_activate_the_mic (voice 88 -> 89).
- **2026-12-30** — smooth launch: the main window is built withdrawn (alpha 0), then revealed borderless at its final size (centred on the primary screen) and faded in (`-alpha` 0 → 1 in 10 steps of 12 ms, ~120 ms). No white default-sized frame and no shrink at startup. The wizard grows when a status line makes it taller; `docs/screenshot.png` and `docs/setup-wizard.png` refreshed to the current UI and the five-step wizard.

- **2026-12-30** — any Spotify client: `launch` / `window` now recognise Spotifast (spotifast.exe, any window class) as well as official Spotify; `launch` starts the client that is running, else Spotifast when its exe exists (`%LOCALAPPDATA%\Programs\Spotifast\spotifast.exe`), else Spotify through its `spotify:` link. When a player write is refused with 403 `Restriction violated` while Spotifast owns the active device, the action is relayed to Spotifast's own local CLI (`spotifast.exe play-uri|play|pause|next|previous|seek-to|volume|shuffle|repeat`) and the usual read-back still decides the ✓/✗ (`_player_write`, `_spotifast_verb` in curator.py).
- **2026-12-30** — truthful like/unlike: `unlike this` first reads the current state (`already liked` / `wasn't in liked songs` instead of a vacuous `removed from liked`), also removes saved duplicate catalog copies of the same recording (same normalized title + primary artist, length within 2 s - `_liked_copies`), and a no-op like/unlike is no longer remembered by `undo`. Undo's like/unlike now carries its own ✓/✗.
- **2026-12-30** — toolbar: the Setup text button is gone - a cog icon drawn in the transport-icon style (`IconButton` `cog`) sits between Theme and Debug and opens Settings; the Mic button moved to the far right, after the transport buttons. `docs/screenshot.png` refreshed.
- **2026-12-30** — toolbar moved out of the player card: the card now ends just under the progress bar (8 px panel padding, no toolbar inside), and the button row (Cmds, Theme, cog, Debug, Log | back, play/pause, next, Mic) lives in its own rounded **toolbar bar** panel below it - 8 px of backdrop between the player panel and the toolbar panel and 8 px between the toolbar panel and the log shell, so nothing touches (`TOOLBAR_GAP_TOP` / `TOOLBAR_GAP_BOTTOM`, third panel in `_panel_specs`, row in `app.tools_row` inside `app.tools`). Window stays 600x360; the log still shows 7 rows at the default size. `docs/screenshot.png` refreshed.

- **2026-12-30** — transport restyle + shuffle / repeat / volume (v1.1.6): the back, play/pause and next buttons are drawn in the Spotify player's style (solid disc with a cut-out triangle for play, cut-out bars for pause, bar + triangle for back / next) and every transport icon is now a PIL image rendered at 4x and scaled down with LANCZOS (_draw_icon / 
ender_icon / icon_photo in curator_gui.py), cached per window - so the edges are antialiased instead of Tk's pixel-stepped polygons; the cog keeps its Tk drawing and the old canvas shapes remain the no-PIL fallback. New **shuffle** (before back) and **repeat** (after next) IconButtons: toggles draw dim when off and in the accent colour when on, repeat cycles off → context (all) → track (one) with a small 1 inside the loop for repeat-one (	oggle_shuffle, cycle_repeat), both run off the UI thread like playback() and are undoable (undo restores the old shuffle / repeat state). Header: an **M** mute button and a live XX% volume readout right beside the clock and date (	oggle_mute, _sync_volume_ui), amber while muted; the poller now keeps the engine's unmute memory (_LAST_VOLUME) on the loudness actually in use. The toolbar row needs 455 px, so the minimum window is now 460 x 200 (was 420; with Larger Buttons on the row needs about 540 px). Tests: 148 GUI smoke tests (new: shuffle toggle + undo, repeat cycle + icon, header volume / mute). docs/screenshot.png refreshed.

- **2026-12-30** — voice wording (v1.1.7): `stop` now pauses the song exactly like `pause` (also stop it / stop playing / stop the song / stop music / stop the music / stop playback) and never turns the mic off any more; the microphone is stop listening only (the longer phrase is matched first, so the stop inside it never fires pause). skip is pinned to 
ext - the same as the &#9654;&#9654; button - and the variants skip it / skip this / skip this song / skip to next / 
ext song / 
ext track were added to VOICE_MAP; skip ahead N (seek) and skip queued still win because they are matched earlier / longer. VOICE_HELP lists stop under playback and only stop listening under mic (the Commands card follows it). Tests: matcher CASES extended (stop/skip variants, skipping/skipped are not commands), GUI 	est_stop_and_pause_pause_the_song_and_never_touch_the_mic (pause and stop pause the song and leave voice activation + the listening window alone; skip runs the next action).

- **2026-12-30** — voice activation latency (v1.1.11): root cause of the 3:38 PM slow wake was Settings ▸ Apply saving `config.json` at 3:38:39 and restarting a healthy listener at 3:38:41, five seconds after the `system command` clip at 3:38:36 - the open listening loop lost the next command. Apply now restarts only when a mic/recognition setting actually changed; if it must restart (device/threshold/silence/model), an open loop is kept and gets a fresh 15 s window when the new listener reports READY. Also: Spotify 429s now fail fast with the wait time when `Retry-After` is over 5 s or after one short retry (previously up to ~2 min of sleeping), the speech model is preloaded *and* warmed with one 0.5 s silent pass at launch (with a console warning if preload fails), and Debug logs `wake response: N ms after clip ready` plus listener restarts. Tests: voice 89 -> 92 (medium 429 lock, one-short-retry cap, warm-up), GUI 148 -> 150 (no restart for non-mic Apply, restart on model change, open loop refreshed after restart).

- **2026-12-30** — mix dedupe (v1.1.8): `mix` / `mix <song> playlist` never use the same song twice. `mix_candidates` now collapses copies of one song to the best-ranked one (liked first, then most played) and also excludes other copies of the seed song itself (`_song_key` / `_same_song` in curator.py). Same song = same normalized title + primary artist; length is ignored (one recording drifts a few seconds between releases, which let a compilation copy through before), while a remix / live version keeps its qualifier in the title and stays its own song. A thin library gives a shorter mix rather than repeating a song. Measured on the library snapshot: 49 of 107 sampled mixes had a repeated song before the change, 0 after; mixes echoing the seed song 3 -> 0. Tests: MixDedupeTests x3 in test_matcher (49 -> 52), same-song uniqueness check added to LibraryTests.test_mix_fills_to_the_requested_size.
