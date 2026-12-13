# Calibrating soft notes on the Bösendorfer

Try the same short phrase at 1.00× with the current ENSPIRE volume.
Raise the instrument volume gradually by ear, keeping Domowitz at 1.00×.
Compare both quiet notes and accents. Stop if the loudest notes become uncomfortable.
If accents sound right while soft strikes still vanish, measure the quiet end separately.

## What the master volume does

[Yamaha’s controller manual][volume] says the main slider controls both piano and speakers.
Piano voice balance has a separate default mark of 100/127.
Static analysis of ENSPIRE firmware shows two distinct calculations.

**Main volume.** For a displayed integer `M` from 0 to 100, the controller sends the piano processor

```text
C = 10 + floor(0.9 × M)
```

For example, at 60/100 the command carries 64.
This value alone cannot tell us the hammer speed or sound pressure of a given note.
The calculation does not establish a percentage multiplier for MIDI velocity.

**Incoming notes.** The MIDI router separately adjusts nonzero note velocities on the piano route.
It uses channel volume (CC7), expression (CC11) and MIDI master volume (`V`).
Each division below rounds down.

```text
A = (((CC7 × CC11) div 127) × V) div 127
velocity_out = clamp((velocity_in × A) div 100, 1, 127)
```

The reset values are 100, 127 and 127 respectively. They preserve the incoming velocity.
The router checks CC7 and CC11 on channel 1. CC121 resets both.
Domowitz sends none of these three controls. Velocity zero still means release.

<details>
<summary>Where to verify the two calculations</summary>

- The web API’s `set_volume_main` passes the slider value to `soundctrld`.
  In 5.25.01, `vol_SetMainVol` at `0xac30` calls `vol_SendMainvolToCSP` at `0xabf4`.
  It multiplies by the double at `0xac20`, truncates, then adds ten.
  Version 5.02.00 uses the same calculation at `0xabc4`.
- `SendMidiPrm` at `0xa2e4` packs `6C B0 07 C` for route `0x1c`.
  The MIDI router’s ordinary CC7 check expects `B0 07` at the start of the message.
  The main command has source zero. In `patch_SEQandMIDIIN_ToDevice`, that source bypasses `_pre_writeHPI`.
  How the receiving piano processor uses the command remains unknown.
- In `midipatchd`, inspect `PianoPartPrmReset` at `0x9d1c`, `UpdatePianoPartVelocityATT` at `0x9d6c` and `_pre_writeHPI` at `0xa5a8`.
  The piano route uses `PianoPartVelocityATT`. The separate `VelocityATTseq2tg` calculation concerns the tone generator.

</details>

## Why the multiplier can disappoint

[Kong’s model][model] estimates strike velocity from recorded sound.
[Yamaha’s MIDI chart][chart] accepts attack velocities 1–127. Zero releases the key.
I found no published velocity-to-loudness curve for this Bösendorfer.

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
5. Repeat the same strikes at a second comfortable master setting, changing nothing else.
   Compare levels for each key and velocity. This separates a general level change from disappearing soft strikes.
6. Choose the quietest reliable strike by ear. Fit a smooth increasing curve that lifts quiet notes while preserving accent differences.
7. Compare the curve with 1.00× on an unfamiliar passage. Check both melody and accompaniment.

A microphone measures the piano’s response. The performer’s recording level and intended dynamics remain uncertain.
Keep any correction optional and specific to USB playback.

[chart]: https://data.yamaha.com/files/download/other_assets/0/887490/YH773B0_dkven_stpro_om_eu_en_web.pdf#page=55
[volume]: https://data.yamaha.com/files/download/other_assets/4/1358314/enspire_controller_st_pro_en_om_f0.pdf#page=5
[fontana]: https://avanzini.di.unimi.it/downloads/publications/fontana_smc15.pdf#page=3
[model]: https://arxiv.org/abs/2010.01815
[passage]: https://www.youtube.com/watch?v=hY_8NX1dhQA&t=17s
[quiet]: https://www.youtube.com/watch?v=Sq6gV-M3_sk&t=5s
