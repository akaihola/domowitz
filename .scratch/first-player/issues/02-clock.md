# Who controls the piano clock and releases?

Type: research
Status: resolved
Assignee: project owner
Blocked by:

## Question

How should video time drive USB output with a configurable piano delay?
Compare browser and server ownership for interruptions, simultaneous tabs, stalls and connection loss.

## Answer

Use the local video clock and one server writer. Start MIDI one piano delay before video after every jump.
Follow video position while playing. Release all pedals and held notes on interruption or lost progress.
Already delivered notes can still sound during the delay. Restore sustain after seeking without replaying earlier strikes.

Read the local evidence with `git show research/clock:research.md`.
