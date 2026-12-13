# Domowitz

> This is a prototype developed using AI coding agents and not intended for production use.

Find a YouTube piano performance, preview it, then watch it while the Bösendorfer plays along.

## Run locally

Use uv, Python 3.13, yt-dlp, Node and FFmpeg on x86-64 Linux.
From the repository root, run

```bash
uv run python app.py
```

Open [Domowitz][player] in Chromium on the same computer. Keep the terminal open. Ctrl+C stops the server.
The address `http://localhost:18764/` redirects to the same player.
If a temporary user service already runs Domowitz, skip startup. Stop that service with `systemctl --user stop domowitz`.
The first launch installs dependencies and downloads [Kong’s piano model][model] (164 MiB).

1. Choose Horowitz, search YouTube, or paste a YouTube link. Scroll down for more results.
2. **Preview audio** is the default output. Choose **Silent test** to check MIDI playback without touching USB.
3. Switch outputs during playback or pause first. **Play** and **Pause** control the selected output.
4. Seek with the slider or jump ten seconds either way. Move the pointer to reveal fullscreen controls.

Use the star beside a title to bookmark it. **History** lists recent selections first.
The × removes an entry from the current list. Bookmarks, history and saved playback files are independent.
**History** and **Bookmarks** open saved performances locally.

Domowitz remembers Output across selections until you reload the page.
Press **Play** to start a remembered MIDI output. Selecting a video never starts the piano by itself.
Use **Copy YouTube URL** beside the title for the original link. If clipboard access fails, copy the selected text.
With **Preview audio** selected, you can pause and seek in YouTube while the file downloads.
YouTube may require a click. If it declines the embed, Domowitz tries to play the incoming MP4.
Green sections on the timeline show where MIDI is ready. Skipping can leave gaps that conversion fills later.
The note counter sits beside **Stop**. Hover over the USB button or focus it for the movement warning.
Conversion starts during preview. Use recordings you have permission to download.
Output switches unlock when the browser can play local video. Skipping ahead prioritizes the new position.
Most combined YouTube MP4s support MIDI while the download continues. Other formats must finish downloading first.
The first switch uses YouTube’s last reported position, or zero if none arrived.
An ad or a different cut can affect this handoff. Further switches use the local video clock.

During MIDI playback, you hear the recording between piano passages, including speech and applause.
Played notes and sustain mute it until half a second after release. The picture determines when the sound switches.
**Silent test** simulates these changes without sending notes. You can still hear the recording during rests.

<details>
<summary>How playback starts and what stays on disk</summary>

The player reads the opening of a growing MP4 when its index precedes its audio and video.
It waits for ten seconds of audio before transcribing the first five seconds.
MIDI also needs three seconds of buffered video while downloading. A distant seek can wait for more data.
A separate opening download would repeat the YouTube lookup and could introduce a timing difference.
Waiting for the whole file remains the fallback when the MP4 layout is unsuitable.

Domowitz keeps the videos under `.cache/recordings/`. Each recording can take up to 300 MB.
It keeps titles, bookmarks, history and converted notes under `.library/`.
Every window saves note timing, velocity and sustain. The player restores those details on the next visit.
A completed transcription also creates `.library/<video ID>/<SHA-256>/performance.mid` at the original velocities.
The hash identifies the exact video. A changed video gets a separate transcription.
Returning to a complete performance skips both audio decoding and transcription.

There is no automatic pruning. Stop the server before manually removing large MP4s to reclaim space.
Leave `.library/` intact. A missing video needs another download before synchronized playback.

</details>

## Play through your computer’s speakers

Select **Pianoteq**. Press **Play** if paused.
Domowitz sends the same notes and pedals to Pianoteq.
The software delay starts at zero. Adjust it separately from the USB delay.

<details>
<summary>Pianoteq setup</summary>

Domowitz uses a separate headless Pianoteq 8 process with a private copy of your settings.
It disables physical MIDI inputs and recording history in that copy.
The local control port closes when you change recordings or leave the page.

Set `PIANOTEQ` to the executable path if needed.
Otherwise Domowitz tries `.cache/pianoteq/bin/Pianoteq 8`, then `Pianoteq 8` on your PATH.

</details>

## Play the Bösendorfer

**Playback moves keys and pedals.** Stop other players, check piano mode and start at low volume.

Connect your computer to the piano’s square USB TO HOST socket.
Choosing **USB · Bösendorfer** during playback starts the piano immediately.
If paused, press **Play** when ready. Selecting another recording never starts USB playback by itself.
**Velocity** scales new strikes. The default of 1.00× preserves the estimated velocities.

For optional network controls, create `.piano-id` in the repository root and restart Domowitz.
Enter only the piano’s device ID, `DKV` followed by twelve hexadecimal digits. Omit the `.local` suffix.
Git ignores this file. Without a valid ID, Domowitz skips network requests to the piano. USB playback remains available.
Domowitz checks the responding instrument’s ID before reading or changing its settings.

**Piano volume** changes the Bösendorfer’s master setting over the local network, even when another output is selected.
**Quiet** uses the piano’s electronic sound and can still be audible. **Acoustic** lets the hammers strike the strings.
Pause USB playback and wait one second before changing mode. The piano’s own player must also be stopped.
Domowitz checks the instrument on page load, on focus and after each change. It never restores settings automatically.
If the piano is unreachable, MIDI playback still works over USB.

With USB and Original selected, **Min. lift (ms)** delays pressing sustain again after short lifts. Pause to adjust it.
Zero preserves the transcription. Compare 150 ms for passages where harmonies blur.
See [pedal timing and transcription alternatives][transcription] for limitations.
If soft notes disappear, see [calibrating dynamics][velocity] before increasing the multiplier.

Pause to adjust piano delay. Use 500 ms with MIDI IN Delay enabled, or start at zero with it disabled.
Increase the delay if the piano sounds late. Decrease it if the piano sounds early.

Stop before unplugging. The piano can still play messages already sent during its delay.
Cable loss or forced termination can prevent releases.
If notes stick, stop other players and verify the Yamaha port with `amidi -l`.
On that port, reset pedals 64, 66 and 67 and send All Notes Off on channel 1.

## Compare a score-guided version

After conversion, choose **Enhance with score**. For an older score edit, choose **Generate comparisons**.
This starts one T3 Code thread with GPT-6.3 Astra, using your provider allowance.
The local models can take as long as the piece or longer. You can listen while they run.

1. Follow **Open T3 thread**. Astra compares attacks, velocities, releases and pedal tracks against the performance.
   It also looks for a public score and checks possible changes against the audio.
2. Review the findings and settle the thread in T3. Domowitz checks every twelve seconds while the recording is selected.
3. Open **Compare MIDI** and **Astra’s listening notes**. The recommendation never switches playback for you.
   **Score-enhanced** appears when there is a valid score edit.
4. Choose Pianoteq or USB and switch versions while listening. Each change releases keys and pedals at the current position.
   The video waits for the selected piano delay, then resumes at the next attacks. Paused playback stays paused.
   **Preview audio** always plays the recording.

<details>
<summary>Which differences to listen for</summary>

- **Original** uses the saved Kong notes and pedal. Set the USB minimum lift to zero for a neutral comparison.
  Other versions ignore this manual setting.
- **150 ms lift** lengthens short pedal releases on every MIDI output.
  **Earlier releases** shortens matching Kong notes when Aria ends them at a lift near Kong’s pedal release.
- **Aria** uses its own notes and pedal. Aria’s notes can already include sustain.
- **Kong + Fang** and **Aria + Fang** replace the pedal with continuous estimates.
  The acoustic response to intermediate values remains untested. Aria with Fang may extend notes twice.
- **Astra edit** uses the reviewed notes with Kong’s pedal. **Astra + Fang** substitutes continuous pedal.
  **Astra + blended pedal** also clears sustain where Kong and Aria both show pedal up.
- **Score-enhanced** uses a separate score-guided edit and Kong’s pedal.
  Some versions can sound identical where the models agree.

See the [measured comparison][comparison] for limitations and the Grimaud listening example.

</details>

<details>
<summary>Requirements and local files</summary>

Score enhancement requires the T3 command, a running T3 server and this checkout registered as a project.
The thread runs with the project’s T3 permissions. The prompt directs it to work in a private job directory.
The [worker][worker] uses an isolated environment, lower scheduling priority and four Torch threads.
Its first run caches about 595 MiB of verified downloads under `.cache/comparison/`.
It decodes the same video as the player. Aria reads overlapping 30-second windows with 20 seconds of attacks each.
Fang normalizes each 30-second block separately. Its window centers fall six 10 ms frames after the start.
Only Aria receives silent padding. Long Aria notes can end at a window boundary.
Fang holds its last estimate across tails shorter than one 128 ms analysis window.
A dense window exceeding Aria’s token limit fails the job.

Each job saves the original notes and pedal, model outputs and reviewed edits under `.cache/enhancements/`.
Keep that directory to reopen comparisons after restarting. Retries reuse one recording copy per video hash.
A previous settled score remains selectable while a new thread runs.
A missing or invalid Astra edit leaves the validated model versions available after settlement.
Retries reuse validated model tracks for the same recording, model weights and worker revision.
Check the T3 thread before retrying.

</details>

<details>
<summary>Timing, accuracy and limits</summary>

- One tab controls playback. Hiding it pauses playback. A stalled video or lost connection stops MIDI output.
- The server sends channel 1 strikes, explicit releases and sustain. Fang variants send intermediate pedal values.
  Audio cannot reveal precise dynamics or pedal depth. Long holds may end early near window edges.
- A seek or output switch releases all held notes and pedals, then restores estimated sustain and starts at the next attack.
  Video waits through the piano delay on every restart. USB timing still needs a listening test.
- Local playback needs a combined MP4, usually 360p, under 30 minutes and 300 MB.
  A missing format or YouTube restriction can prevent conversion. You can still try the embed.
- Leaving during conversion keeps completed windows. The current window may need repeating.

</details>

<details>
<summary>Recover from a timing error or inspect an incident</summary>

If video jumps or stalls, Domowitz releases the keys and pedals. Press **Play** to resume.
Conversion continues. If the connection closes, choose **Reconnect** to return paused near the last position.
Reconnect restores **Original**. Choose your version again when available, then press **Play**.
When playback catches up with conversion, Domowitz waits for more notes and restarts automatically.

A systemd user service writes to the user journal. To inspect the last 15 minutes, run

```bash
journalctl --user -u domowitz.service --since '15 minutes ago' --no-pager -o cat | grep 'session='
```

With a manual launch, look in the terminal instead. Journal retention follows your system settings.
The log contains YouTube video IDs, playback positions, output settings, conversion progress, video events and timing errors.
It excludes search terms, media access tokens and individual MIDI messages.
For an incident report, include the approximate wall-clock time and recording title.

Match `session` for one selection and `run` for one playback attempt. Times are seconds.
A conversion line separates worker queue time from processing time. Converted seconds can include sections after a skip.
The `go` line shows the wait before video starts, including the piano delay.
The `finished` line reports the last clock offset, sample interval, clock age and longest scheduler gap.
A positive offset means the browser reported a position ahead of the server’s estimate.

</details>

## Development

Run `uv run pytest` for offline tests. They use a temporary file in place of a USB device.
Run `uv run --script check_player.py --comparison` for the muted version-switch test.
It intercepts every request, including T3, media and the piano.
With the saved Grimaud experiment and models cached, run the optional model check.

```bash
DOMOWITZ_MODEL_TEST=1 OMP_NUM_THREADS=4 uv run --locked --isolated --group comparison pytest test_compare.py
```

With the server running and no recording selected, run `./check_player.py` for the [Chromium test][smoke].
It downloads the suggested recording and runs muted with silent MIDI output.
Mute the browser during manual tests too. **Silent test** leaves the original audio audible between passages.
See [agent notes][agents] for project conventions.

## Planning

See the [first player decisions][map].

We use [Matt Pocock’s Wayfinder][wayfinder] for design questions that span sessions.
The skill lives in a local clone, outside version control.

<details>
<summary>Install in a new checkout</summary>

Run these commands from the repository root.

```bash
git clone https://github.com/mattpocock/skills .agents/vendor/mattpocock-skills
mkdir -p .agents/skills .claude/skills
for path in engineering/{wayfinder,research,domain-modeling,prototype} productivity/grilling; do
    name=${path##*/}
    ln -s "../vendor/mattpocock-skills/skills/$path" ".agents/skills/$name"
    ln -s "../../.agents/skills/$name" ".claude/skills/$name"
    printf "/.agents/skills/%s\n/.claude/skills/%s\n" "$name" "$name" >> .git/info/exclude
done
echo /.agents/vendor/mattpocock-skills >> .git/info/exclude
```

</details>

[wayfinder]: https://github.com/mattpocock/skills/tree/main/skills/engineering/wayfinder
[map]: .scratch/first-player/map.md
[player]: http://127.0.0.1:18764/
[model]: https://zenodo.org/records/4034264
[velocity]: docs/velocity.md
[transcription]: docs/transcription.md
[agents]: AGENTS.md
[smoke]: check_player.py
[comparison]: docs/comparison.md
[worker]: compare.py
