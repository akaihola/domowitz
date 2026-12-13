# Transcribing ahead on the CPU

Try [Kong’s model][model] with [piano-transcription-inference 0.0.6][package] on CPU.
Load it once during preview.
[Zenodo][metadata] lists 171,966,578 bytes and MD5 `22b961b77c1878239fec963362097045`.
Verify the download before loading it.
The downloaded model matched that checksum.
Its SHA-256 was `c3fa9730725bf4a762f1c14bc80cd5986eacda01b026f5a4a2525cd607876141`.

On 2026-12-13, the test computer processed [Kong’s Liszt sample][sample] silently with Python 3.13 and four PyTorch 2.15 CPU threads.
Imports took 2.02 seconds and model loading took 4.74 seconds.
Three ten-second windows starting at 0, 5 and 0 seconds took 3.16, 3.16 and 3.22 seconds.
The first returned 127 notes and six pedal intervals.
This leaves about 1.8 seconds per hop before accounting for concurrent video playback.
The trial excluded decoding, piano output and accuracy checks.

Use [16 kHz mono audio and 100 prediction frames per second][config].
Follow [upstream’s 10-second windows and five-second hops][windows].
Keep the first 7.5 seconds, then the middle five seconds per window.
Trim the last window to the recording length.

[The decoder][decoder] ends held notes after six seconds or at the last frame.
It can omit a pedal still down at the end.
Carry active pitches and sustain across windows using [frame predictions][events].
Emit each strike once, including its velocity.
Release the previous strike before repeating a pitch.

On a skip, silence notes and pedals and discard stale results.
Prioritize the destination window and wait for coverage before resuming video.
Measure startup separately from steady playback.
Each new window must finish within five seconds on average.

[model]: https://zenodo.org/records/4034264
[metadata]: https://zenodo.org/api/records/4034264
[package]: https://pypi.org/project/piano-transcription-inference/0.0.6/
[config]: https://github.com/qiuqiangkong/piano_transcription_inference/blob/master/piano_transcription_inference/config.py
[windows]: https://github.com/qiuqiangkong/piano_transcription_inference/blob/master/piano_transcription_inference/inference.py
[decoder]: https://github.com/qiuqiangkong/piano_transcription_inference/blob/master/piano_transcription_inference/piano_vad.py
[events]: https://github.com/qiuqiangkong/piano_transcription_inference/blob/master/piano_transcription_inference/utilities.py
[sample]: https://github.com/qiuqiangkong/piano_transcription_inference/blob/master/resources/cut_liszt.mp3
