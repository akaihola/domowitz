# Domowitz

- Keep project knowledge here or in linked repository documents. Never use agent memory.
- Prefer the simplest working player. Commit small, tested steps frequently.
- For independent reviews of Codex work here, Antti prefers Claude Fable 5.2 with medium effort.
- Keep the first screen and the reading path short. Reveal details when needed.
- Test with silent output. Ask Antti before sending MIDI or changing piano settings.
- Read the [USB safety notes](README.md#play-the-bösendorfer) before live tests. Verify the piano port each time.

## Local playback

Run `uv run python app.py`. Run `uv run pytest` without hardware.
Intercept substitute recordings inside browser tests. A second player can appear in T3’s Servers list and mislead listeners.
The [first player map](.scratch/first-player/map.md) links the decisions.
YouTube previews immediately. [Cached recordings](recordings.py) give local playback and [FFmpeg](media.py) one timeline.
[Transcription](score.py) produces overlapping windows with one owner per attack.
[Transport](transport.py) follows the [browser clock](static/player.js) and leads video by the piano delay.
[ENSPIRE controls](enspire.py) verify the piano ID before writes. Keep mode changes separate from USB playback.
Keep [output cleanup](piano.py) inside the playback context.
Keep [Pianoteq](pianoteq.py) in a temporary home with private preferences, even for command-line diagnostics.
During testing, `--no-prefs` overwrote saved settings. Never rely on that flag for isolation.
Never assume a live device number or change piano settings to compensate for timing.
