# Use one local video for preview and transcription

Search with [yt-dlp] using `--flat-playlist --dump-json "ytsearch5:…"`.
Download the selected video with `--ignore-config --js-runtimes node --no-playlist -f 18`.
Show an error if that combined MP4 format is missing.
Reuse completed files by video ID and serve them with byte ranges.

Play the MP4 in an [HTML video element][media] and decode its audio with [FFmpeg].
Preview with sound and mute during piano playback.
Request [fullscreen] on the player container directly from a click.
Stop scheduling notes when seeking or waiting for data.
Resume from the actual `currentTime` once seeking ends and playback advances.
An [iframe] can land on an earlier keyframe when seeking outside buffered data.

## Local silent trial

On 2026-12-13, yt-dlp 2026.11.23 found three results for “horowitz chopin” in 1.97 seconds.
Without Node, format 18 was missing for [Horowitz].
With Node, downloading 1.96 MiB took 3.33 seconds including setup.
The 640×360 H.264 and AAC streams both started at zero.
FFmpeg decoded 130.6 seconds in 0.13 seconds with `-vn -ac 1 -ar 16000 -f f32le -`.

Muted headless Chromium opened the local file.
Paused seeks to 97.53 and 5.25 seconds fired `seeked` after 13 and 27 milliseconds.
Both positions matched, and playback advanced after resuming.
HTTP serving, visible fullscreen, sound and longer videos remain untested.

[yt-dlp]: https://github.com/yt-dlp/yt-dlp
[media]: https://html.spec.whatwg.org/multipage/media.html
[FFmpeg]: https://ffmpeg.org/ffmpeg.html
[fullscreen]: https://fullscreen.spec.whatwg.org/
[iframe]: https://developers.google.com/youtube/iframe_api_reference#seekTo
[Horowitz]: https://www.youtube.com/watch?v=bVBvn7Ql9NY
