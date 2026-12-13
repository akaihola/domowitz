# Calibrating soft notes on the Bösendorfer

Try the same short phrase at 1.00× with the current ENSPIRE volume.
Raise the instrument volume gradually by ear, keeping Domowitz at 1.00×.
Compare both quiet notes and accents. Stop if the loudest notes become uncomfortable.
If accents sound right while soft strikes still vanish, measure the quiet end separately.

## Why the multiplier can disappoint

[Kong’s model][model] estimates strike velocity from recorded sound.
[Yamaha’s MIDI chart][chart] accepts attack velocities 1–127. Zero releases the key.
I found no published velocity-to-loudness curve for this Bösendorfer.
The [ENSPIRE volume control][volume] affects the piano and speakers.
Its effect on incoming USB notes here still needs a listening test.

At 1.50×, every estimate from 85 upwards becomes 127.
Accents lose their differences while a very quiet 12 still becomes only 18.
In a [cached passage][passage] from 0:17 to 0:37, the median estimate was 70 across 197 notes.
At 1.50×, the median became 105 and at least a tenth of strikes reached the ceiling.
A [quieter example][quiet] from 0:05 to 0:25 contained an estimate of 11.
These are model outputs. They tell us nothing directly about acoustic levels in the room.

## A short microphone test

[Fontana and colleagues][fontana] recorded Disklavier notes at several velocities at the pianist’s position.
A similar test can measure relative levels here without a calibrated sound meter.

1. Agree on a comfortable upper limit before sending notes. Keep master volume, lid and microphone position fixed.
2. Place an external microphone near the listening position. Disable automatic gain, compression and noise suppression.
3. Record room noise, then repeat isolated notes across bass, middle and treble without pedal.
   Begin softly and use small velocity steps where notes first become audible.
4. Check for pitched sound above the noise, excluding key clicks. Compare attack levels and count missed strikes.
5. Choose the quietest reliable strike by ear. Fit a smooth increasing curve that lifts quiet notes while preserving accent differences.
6. Compare the curve with 1.00× on an unfamiliar passage. Check both melody and accompaniment.

A microphone measures the piano’s response. The performer’s recording level and intended dynamics remain uncertain.
Keep any correction optional and specific to USB playback.

[chart]: https://data.yamaha.com/files/download/other_assets/0/887490/YH773B0_dkven_stpro_om_eu_en_web.pdf#page=55
[volume]: https://data.yamaha.com/files/download/other_assets/4/1358314/enspire_controller_st_pro_en_om_f0.pdf#page=5
[fontana]: https://avanzini.di.unimi.it/downloads/publications/fontana_smc15.pdf#page=3
[model]: https://arxiv.org/abs/2010.01815
[passage]: https://www.youtube.com/watch?v=hY_8NX1dhQA&t=17s
[quiet]: https://www.youtube.com/watch?v=Sq6gV-M3_sk&t=5s
