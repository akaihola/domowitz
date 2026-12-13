# Let video lead and one server release the piano

The browser knows [playback position and interruptions][html].
Its rate-limited `timeupdate` event can leave 250 ms between updates.
A closed tab cannot send cleanup commands.
A server clock alone would keep playing through a video stall.

## Proposed first player

- Give one WebSocket exclusive control of one server MIDI writer.
  Reject competing tabs. Give each start a new ID and ignore stale messages.
  Preview uses video sound alone.
- At normal speed, pause and mute video at target T.
  Wait for seeking to finish and enough media and transcription beyond T plus delay D.
  Use D = 0.5 seconds initially, adjustable without changing piano settings.
  [Yamaha][delay] specifies this delay when enabled.
  Actual synchronization remains unmeasured.
- Start MIDI at T and acknowledge immediately. Start video D seconds later.
  This preserves the opening chord. Local message and decoder delays can introduce initial error.
  During playback, sample `currentTime` every 50 ms.
  For event E, schedule at [monotonic][clock] receipt time plus E minus video position minus D.
  Update future deadlines only. Keep one cursor to avoid duplicates.
- Stop on pause, seek, waiting, error, end, failed start, disconnect or lost progress.
  Allow D for startup, then try a 250 ms progress timeout.
  Track confirmed transcription coverage separately from the last note.
  Pause both sides before coverage falls below D plus a safety margin, except at the track end.
  Restart after buffering or a completed skip only if playback is still requested.
  Never burst through missed events.
  Skip earlier strikes and restore known pedal state.
- Cancel pending sends before cleanup. Release the keys and pedals even on shutdown.
  Zero pedals 64, 66 and 67, release every counted strike, then send All Notes Off.
  Report write failures. Cable loss or forced termination can prevent cleanup.
  Already delivered strikes may sound for another D after stopping.

Test these timings with a fake clock and silent writer before calibration.

[html]: https://html.spec.whatwg.org/multipage/media.html#time-marches-on
[delay]: https://europe.yamaha.com/files/download/other_assets/5/1613395/enspire_controller_en_om_v6.0_g0.pdf#page=45
[clock]: https://docs.python.org/3/library/time.html#time.monotonic
