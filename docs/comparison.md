# Piano transcription comparison

Keep [Kong][kong] for immediate playback. It found the most recorded attacks.
[Aria-AMT][aria] came closer on strike velocity. Its endings also suggest a fix for Grimaud.
[Fang][fang] estimated intermediate pedal positions but matched fewer lifts.
The [player][player] uses binary sustain by default. Variants with Fang can send intermediate values.

## The Grimaud chord change

In [Beethoven Op. 110][grimaud], Kong lifts sustain from 13.14 to 13.32 seconds.
Aria lifts from 13.15 to 13.36. Fang stays at 110–117 out of 127 during Kong’s lift.
The 150 ms minimum lift leaves this 180 ms gap alone.

Kong keeps A♭4, E♭4 and C3 down until 14.61, 14.93 and 16.68 seconds respectively.
Aria ends all three at 13.15 seconds. Lifting the pedal cannot damp strings whose keys remain down.

Compare [Kong’s MIDI][original] with [three earlier releases][edit] around 0:13.
These 20-second files differ musically only in those three releases.
The [full set][samples] includes continuous sustain as MIDI controller 64, abbreviated CC64.
Use a renderer that supports intermediate CC64 values.
There is no reference MIDI for this performance. The acoustic effect remains untested.

## Three openings with recorded MIDI

On 2026-12-13 I scored the first 20 seconds of three [MAESTRO v3][maestro] test recordings.
They contain 457 attacks and 28 pedal lifts. Each model received 30 seconds of mono audio at 16 kHz.

- Row 627 is Chopin’s Nocturne Op. 27 No. 1.
- Row 342 is Schubert’s Impromptu Op. 90 No. 4.
- Row 1217 is Rachmaninoff’s Prelude Op. 32 No. 8.

This small sample comes from a dataset used to train Kong. Other training overlap is possible.
I saved the estimates, editing choices and prediction hashes before scoring. The hashes cannot prove that order.
I chose the 80 ms editing rule after inspecting Grimaud. The later timing checks used the same saved predictions.

### Notes and combinations

F1 balances missed and extra notes. Higher is better.
The second F1 also requires a matching sound end under a simplified damper model.
Velocity error is the mean absolute difference on matched attacks, in MIDI units.

| Notes | Pedal | Attack F1 | With ends | Velocity error |
| --- | --- | ---: | ---: | ---: |
| Kong | Kong | 98.15% | 91.86% | 3.74 |
| Kong | Kong, 150 ms lift | 98.15% | 91.86% | 3.74 |
| Aria | Aria | 97.27% | 92.24% | 2.50 |
| Kong | Fang | 98.15% | 90.99% | 3.74 |
| Aria | Fang | 97.27% | 91.58% | 2.50 |
| Astra edit | Kong | 97.93% | 92.27% | 3.75 |
| Astra edit | Fang | 97.93% | 91.84% | 3.75 |
| Astra edit | Fang, enforcing agreed lifts | 97.93% | 91.84% | 3.75 |

Both models matched 444 of the same attacks. Aria’s absolute velocity error there was 2.48, against Kong’s 3.66.
Both averaged slightly above the recorded velocity. The instrument’s perceived softness needs a separate acoustic test.

**Direct Astra.** I transcribed Chopin from 6 to 12 seconds by ear using GPT-6.3 Astra.
I matched 2 of 18 attacks in 15 guesses. Kong and Aria each matched all 18.
This was one short attempt without velocity or pedal estimates.

**Astra edit.** I reviewed disputed attacks using nearby chords and changes in harmonic strength.
I removed three real Schubert notes and recovered one missing Rachmaninoff note.
I also shortened matched Kong notes when Aria ended them at a lift and Kong showed pedal up within 80 ms.
The last row forces Fang to zero wherever Kong and Aria both show pedal up.
The tiny differences in ending scores give no clear winner.

### Half-pedalling

The table shows mean absolute CC64 errors. Lower is better.
The last column counts lifts within 50 ms of a recorded lift, matched once each.

| Pedal | All frames | Partial frames | Matched / predicted lifts |
| --- | ---: | ---: | ---: |
| Kong | 10.63 | 50.97 | 27 / 30 |
| Kong, 150 ms lift | 11.46 | 51.76 | 27 / 30 |
| Aria | 10.81 | 51.47 | 27 / 29 |
| Fang | 13.03 | 22.97 | 22 / 34 |
| Fang, enforcing agreed lifts | 13.22 | 32.42 | 23 / 35 |

I counted downward crossings of 64. Changing this threshold affects Fang’s lift count.
The tables and MIDI use the center of [Fang’s 128 ms audio window][feature], rounded to the nearest 10 ms.
My first calculation stamped each prediction at the window start. That gave only 8 matches and 15.10 overall error.
Review exposed this timing sensitivity. Centering moves predictions 60 ms later on our grid.

Fang’s [training labels][labels] use a slightly different timeline.
The code spreads the labels across the clip and takes the middle sample of each group.
Repeating that mapping for our 30-second inputs gave 20 matches and 12.95 overall error.
Neither timing produces a lift at Grimaud’s chord change.

Just 821 of 6,000 frames had recorded CC64 between 11 and 94. Schubert supplied 681.
A constant 64 scored 13.20 on that subset. This check uses the known partial frames.
Fang beating binary output there offers weak evidence for accurate depth.
These figures do not establish how the Bösendorfer responds to intermediate values.

<details>
<summary>Scoring, CPU timings and reproducibility</summary>

[mir_eval][metrics] matched attacks one-to-one at the same pitch within 50 ms. Counts pool all three recordings.
For sound ends, sustain at CC64 ≥ 64 extends each note until a lift or repeated pitch.
All ends stop at 25 seconds. Tolerance is 50 ms or 20% of reference duration, whichever is larger.
[Aria’s tokenizer][tokenizer] already extends training notes under sustain. A second pedal track risks extending them twice.
Physical damping and reverberation can differ from this proxy. I sampled CC64 every 10 ms.

On the test CPU, [Domowitz’s Kong windows][windows] took 20.1–20.6 seconds per 30 seconds of reference audio.
Fang took 1.0–1.2 seconds including feature extraction, with normalization across the full clip.
Aria took 9.8–31.8 seconds to decode the first 25 seconds using 30 seconds of context.
These are single runs excluding model loading. Kong shared CPU time with another trial.
The Aria CPU adaptation used greedy decoding and stopped before the unstable window edge.
These timings cannot predict startup delay or guarantee continuous playback.

The [local experiment][local] keeps the scripts, input and prediction hashes, scores and MIDI.
[Reproduction instructions][recipe] include pinned revisions and checkpoint hashes.
The optional comparison dependency group adds the model loader. Ordinary playback needs only the base environment.

</details>

[kong]: https://arxiv.org/abs/2010.01815
[aria]: https://github.com/EleutherAI/aria-amt
[fang]: https://github.com/kunfang98927/PedalDetection
[grimaud]: https://www.youtube.com/watch?v=8duMwTZ8yUg&t=9s
[maestro]: https://magenta.tensorflow.org/datasets/maestro
[metrics]: https://mir-eval.readthedocs.io/latest/api/transcription.html
[tokenizer]: https://github.com/EleutherAI/aria-amt/blob/a1ab73fc901d1759ec3bc173c146b3c6a3040261/amt/tokenizer.py#L98
[windows]: ../score.py?f
[local]: ../.library/comparison-2026-12-13/?f
[recipe]: ../.library/comparison-2026-12-13/README.md?f
[original]: ../.library/comparison-2026-12-13/grimaud-samples/kong.mid?f
[edit]: ../.library/comparison-2026-12-13/grimaud-samples/three_releases.mid?f
[samples]: ../.library/comparison-2026-12-13/grimaud-midi.zip?f
[feature]: https://github.com/kunfang98927/PedalDetection/blob/daf49f3b7a3aacd62a57ed6710542c5b017b2495/src/audio2feat.py#L90
[labels]: https://github.com/kunfang98927/PedalDetection/blob/daf49f3b7a3aacd62a57ed6710542c5b017b2495/src/audio2feat.py#L134
[player]: ../README.md?f#compare-a-score-guided-version
