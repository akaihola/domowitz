# First local player

Label: wayfinder:map

## Destination

Search and preview YouTube piano performances.
Start the Bösendorfer quickly and keep fullscreen video synchronized through pauses, stops and skips in either direction.

## Notes

Antti asked to build the player in this session after mapping the decisions.
Use one fast transcription path. Preview with sound. Mute the video during piano playback.
Support silent tests without USB, adjustable delay and a velocity multiplier.
A velocity multiplier scales each new strike. Piano delay means time from MIDI delivery to sound.
Release held notes and pedals whenever playback breaks.
Antti later requested [optional score guidance][guidance] after conversion.

## Decisions so far

- [Can the CPU transcribe ahead of playback?][audio] Yes in the CPU trial. Use overlapping windows.
- [How can preview and transcription share a timeline?][video] Preview immediately, then use one cached MP4 for synchronized playback.
- [Who controls the piano clock and releases?][clock] The server follows video time.

## Not yet specified

What refinements will the first timing and listening tests suggest?

## Out of scope

Automatic model switching and backfilling remain outside the first pass.
Live calibration needs the connected piano and Antti’s consent.

[clock]: issues/02-clock.md?f
[video]: issues/03-video.md?f
[audio]: issues/01-audio.md?f
[guidance]: ../../README.md?f#compare-a-score-guided-version
