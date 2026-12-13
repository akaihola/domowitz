# Transcribing piano performances

[FFmpeg][media] decodes the video into mono audio at 16 kHz.
[Domowitz][score] runs [Kong and colleagues’ piano model][kong] on the local CPU.
Each ten-second window contributes five seconds of attacks, with surrounding audio for context.
Kong predicts key, onset, release, velocity and the probability that sustain is down.
The [initial timing trial][trial] found it could keep ahead of playback.
The [local comparison][comparison] found Kong strongest on attacks and Aria closest on velocity.

## Why pedal releases can sound muddy

The [model][pedals] learned two sustain states. A probability of 0.5 does not mean half pedal.
Every 10 ms we compare the probability with 0.5. Original playback sends controller 64 with 127 down and zero up.
[Fang variants][comparison] send intermediate values. For the sound meter, 64 or above counts as down.
Playback suppresses changes below three units except threshold crossings and endpoints.

In [Grimaud’s Beethoven Op. 110][grimaud], the first lift starts at 13.14 seconds and lasts 180 ms.
Seven keys remain down throughout it, including adjacent G and A-flat.
The transcription may hold notes longer than Grimaud did. The pedal cannot damp a key held down.
Later lifts at 14.71 and 23.84 seconds last only 100 and 80 ms respectively.

With USB selected, try **Min. lift** at 150 ms, then compare zero on the same passage.
This extends short releases by delaying the next pedal press.
It can also shorten notes that should ring. It cannot remove a held note or add a missing lift.
The original file, Pianoteq and score enhancement retain the original pedal data.

To calibrate the mechanism, compare identical chords with all keys released before lifting sustain.
Record the decay with a fixed microphone while varying the release interval.
Then hold the interval constant and vary pedal depth separately.
A second trial with one key held distinguishes string damping from overlapping notes.
These tests need permission before using the piano or microphone.

## Alternatives worth comparing

- [Fang and colleagues][fang] estimate continuous pedal depth. Their [checkpoint][depth] shows no lift where Kong and Aria agree in Grimaud.
  Their inference script takes precomputed features. Room acoustics can bias their results.
- [Aria-AMT][aria] is another piano transcription model. It releases three earlier notes at the first Grimaud lift.
- [Basic Pitch][basic] is a lightweight general converter. [MT3][mt3] also covers multiple instruments.
  For this player, a replacement must also reproduce dynamics and pedal timing.

## Direct Astra trial

[GPT-6.3 Astra][astra] accepts audio directly. I tried the [six seconds starting at 0:45][excerpt] on 2026-12-13.
I listened at normal and half speed, with synthesized pitch references, before checking the archived notes.
My direct pass estimated 24 attacks. Kong returned 48.
Four agreed on pitch within 50 ms of onset. I missed many simultaneous notes.
This measures agreement on one excerpt. Neither transcription is a verified reference.
I did not estimate velocities or pedal depth from this pass.

Keep Kong for immediate playback. [Score enhancement][enhancement] gives Astra the existing notes and a score to check against audio.

[media]: ../media.py?f
[score]: ../score.py?f
[kong]: https://arxiv.org/abs/2010.01815
[pedals]: https://arxiv.org/pdf/2010.01815#page=6
[trial]: ../.scratch/first-player/issues/01-audio.md?f
[grimaud]: https://www.youtube.com/watch?v=8duMwTZ8yUg&t=9s
[excerpt]: https://www.youtube.com/watch?v=8duMwTZ8yUg&t=45s
[fang]: https://arxiv.org/abs/2507.04230
[depth]: https://github.com/kunfang98927/PedalDetection
[aria]: https://github.com/EleutherAI/aria-amt
[basic]: https://github.com/spotify/basic-pitch
[mt3]: https://github.com/magenta/mt3
[astra]: https://developers.openai.com/api/docs/models/gpt-6.3-astra
[enhancement]: ../README.md?f#compare-a-score-guided-version
[comparison]: comparison.md?f
