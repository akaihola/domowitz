# Can the CPU transcribe ahead of playback?

Type: research
Status: resolved
Assignee: project owner
Blocked by:

## Question

Which model and window size can deliver notes, velocities and sustain quickly on a CPU?
How should we handle held notes across windows and skips beyond available events?

## Answer

Use [Kong’s model][model] once per server. Start on selection while preview is available.
The test computer processed ten seconds of Horowitz in about 3.2 seconds with four CPU threads.
Advance five seconds per window. Use overlapping audio for context and assign each attack to one window.
Carry note releases across boundaries. Estimate sustain switches from pedal predictions.
Wait at an unavailable position and prepare its window next.

Read the local evidence with `git show research/audio:research.md`.

[model]: https://zenodo.org/records/4034264
