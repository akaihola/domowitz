# How can preview and transcription share a timeline?

Type: research
Status: resolved
Assignee: project owner
Blocked by:

## Question

Which YouTube search and video path supports quick starts, audio extraction, fullscreen and reliable seeks locally?

## Answer

Search with yt-dlp. Fetch a temporary combined MP4 on selection, then share it between the browser and FFmpeg.
This avoids timing differences between separate streams. Startup depends on the download and fullscreen quality depends on the available format.
The test computer fetched the Horowitz sample in 3.33 seconds with Node enabled.

Read the local evidence with `git show research/video:research.md`.
