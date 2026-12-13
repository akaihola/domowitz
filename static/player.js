"use strict";

const $ = id => document.getElementById(id);
const video = $("video");
const stage = $("stage");
const statusLine = $("status");
const controls = ["play", "back", "forward", "stop", "seek"];
const outputButtons = $("output").querySelectorAll("button");
const outputs = {
  preview: {label: "Preview audio", delay: 0},
  silent: {label: "Silent", delay: 500},
  pianoteq: {label: "Pianoteq", delay: 0},
  usb: {label: "USB", delay: 500}
};
let output = "preview";
let playing = false;
let localReady = false;
let downloading = false;
let previewTime = 0;
let previewState;
let previewSecond = -1;
let socket;
let run = 0;
let running = false;
// MIDI leads video. Apply its transitions only when the picture reaches them.
const releaseHold = 0.5; // seconds of video time
let changes = [];
let lastSound;
function updateSound() {
  while (changes.length) {
    // Mute one tick ahead when the piano delay gives us advance notice.
    const next = changes[0];
    if (next.at > video.currentTime + (next.sounding ? 0.04 : 0)) break;
    video.muted = changes.shift().sounding;
  }
}

function reportSound({sounding, at}) {
  if (typeof sounding !== "boolean" || sounding === lastSound) return;
  const releasing = lastSound && !sounding;
  lastSound = sounding;
  // Bridge tiny gaps between strikes so the recording does not chatter.
  if (sounding && changes.at(-1)?.sounding === false && changes.at(-1).at >= at) {
    changes.pop();
  }
  changes.push({sounding, at: releasing ? at + releaseHold : at});
  updateSound();
}
let awaitingMedia = false;
let rebuffer = false;
let scrubbing = null;
let idleTimer;
let embed;
let declined = false;
let fallback = false;
let selection = 0;
let selected;
let retryAt = 0;
let copyTimer;

$("copy").onclick = async () => {
  const url = $("url").value;
  try {
    await navigator.clipboard.writeText(url);
    if ($("url").value !== url) return;
    $("copy").textContent = "Copied";
    clearTimeout(copyTimer);
    copyTimer = setTimeout(() => { $("copy").textContent = "Copy YouTube URL"; }, 1600);
  } catch {
    $("url").hidden = false;
    $("url").select();
  }
};

$("retry").onclick = () => select(selected, embed ? previewTime : retryAt);
let jobURL;
let jobTimer;
let version = "original";
const youtube = "https://www.youtube.com";

function youtubeCommand(func, args = []) {
  embed?.contentWindow?.postMessage(JSON.stringify({event: "command", func, args}), youtube);
}

function previewControls() {
  return embed && output === "preview" && previewState !== null;
}

function openPreview(item) {
  previewTime = 0;
  previewState = null;
  previewSecond = -1;
  embed = document.createElement("iframe");
  embed.title = item.title;
  embed.dataset.video = item.id;
  embed.allow = "autoplay; encrypted-media; fullscreen";
  embed.referrerPolicy = "strict-origin-when-cross-origin";
  embed.src = youtube + "/embed/" + item.id + "?autoplay=1&playsinline=1&enablejsapi=1&origin=" +
    encodeURIComponent(location.origin);
  // Keep third-party scripts out of the window that controls MIDI.
  embed.onload = event => {
    event.target.contentWindow?.postMessage(JSON.stringify({event: "listening", id: 1}), youtube);
  };
  $("screen").append(embed);
  $("stop").disabled = false;
}

function closePreview() {
  fallback = false;
  if (!embed) return;
  embed.remove();
  if (localReady) transferTime();
  embed = null;
}

function transferTime() {
  if (previewTime > 0 && previewTime < video.duration) video.currentTime = previewTime;
  previewTime = 0;
}

window.addEventListener("message", event => {
  if (!embed || event.source !== embed.contentWindow || event.origin !== youtube) return;
  let message;
  try { message = JSON.parse(event.data); } catch { return; }
  if (document.hidden || !message) return;
  if (message.event === "onError") {
    mediaEvent("embed_error");
    closePreview();
    declined = true;
    playing = false;
    fallback = output === "preview" && previewState !== 0 && previewState !== 2;
    labels();
    if (localReady) {
      if (fallback) begin();
      else statusLine.textContent = "Ready · press Play";
    } else {
      statusLine.textContent = fallback ? "YouTube declined the embed. Opening local preview…" :
        "YouTube preview unavailable · downloading…";
    }
    return;
  }
  if (message.event === "onReady") {
    youtubeCommand("addEventListener", ["onStateChange"]);
    previewState ??= -1;
    labels();
  }
  const info = message.info;
  if (info?.videoData?.video_id && info.videoData.video_id !== embed.dataset.video) return;
  if (Number.isFinite(info?.duration) && info.duration > 0) {
    $("duration").textContent = clock(info.duration);
    $("seek").max = info.duration;
  }
  if (Number.isFinite(info?.currentTime) && info.currentTime >= 0) {
    previewTime = info.currentTime;
    prioritizePreview();
    showTime();
  }
  const state = message.event === "onStateChange" ? info : info?.playerState;
  if ([0, 1, 2].includes(state)) {
    // A remembered MIDI destination must never turn embed autoplay into MIDI.
    previewState = state;
    playing = state === 1 && output === "preview";
    if (output === "preview") statusLine.textContent = playing ? "YouTube preview" : "YouTube paused";
    labels();
  }
});

function clock(seconds) {
  return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
}

function send(type, fields = {}) {
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({type, run, velocity: +$("velocity").value, ...fields}));
  }
}

function mediaEvent(event) {
  send("media", {event, time: position(), ready: video.readyState, code: video.error?.code || 0});
}

for (const name of ["playing", "pause", "seeking", "seeked", "canplay", "waiting", "error"]) {
  video.addEventListener(name, () => mediaEvent(name));
}

function prioritizePreview() {
  if (!embed && !(playing && output === "preview")) return;
  const time = position();
  if (socket?.readyState === WebSocket.OPEN && Math.floor(time) !== previewSecond) {
    previewSecond = Math.floor(time);
    send("seek", {time, preview: true});
  }
}

function showControls() {
  clearTimeout(idleTimer);
  stage.classList.remove("idle");
  if (document.fullscreenElement && running) {
    idleTimer = setTimeout(() => stage.classList.add("idle"), 2500);
  }
}

// These controls change the physical piano, independently of the MIDI output.
let instrument;
let writingPiano = false;
let pianoRequest = 0;
const modeButtons = $("mode").querySelectorAll("button");

function pianoButtons() {
  const active = playing && output === "usb";
  $("volume").disabled = writingPiano || !instrument;
  for (const button of modeButtons) {
    button.disabled = writingPiano || active || !instrument?.idle;
    button.setAttribute("aria-pressed", String(button.value === instrument?.mode));
  }
  $("modeLabel").textContent = active ? "Piano mode · pause" : "Piano mode";
}

async function pianoSettings(change) {
  if (writingPiano) return;
  const request = ++pianoRequest;
  writingPiano = Boolean(change);
  pianoButtons();
  $("pianoNotice").hidden = true;
  try {
    const response = await fetch("/piano", change && {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(change)
    });
    if (response.status === 409) {
      const reason = await response.text();
      if (request !== pianoRequest) return;
      if (!change) instrument = null;
      $("pianoMessage").textContent = reason;
      $("pianoNotice").hidden = false;
    } else {
      if (!response.ok) throw new Error();
      const state = await response.json();
      if (request !== pianoRequest) return;
      instrument = state;
      if (!instrument.idle) {
        $("pianoMessage").textContent = "Stop the piano’s own player before changing mode.";
        $("pianoNotice").hidden = false;
      }
    }
  } catch {
    if (request !== pianoRequest) return;
    instrument = null;
    $("pianoMessage").textContent = "Cannot confirm Bösendorfer settings.";
    $("pianoNotice").hidden = false;
  } finally {
    if (request === pianoRequest) {
      writingPiano = false;
      if (!$("volume").matches(":active")) {
        if (instrument) $("volume").value = instrument.volume;
        $("level").value = instrument ? instrument.volume + "/100" : "—";
      }
      pianoButtons();
    }
  }
}

$("refreshPiano").onclick = () => pianoSettings();
$("volume").oninput = () => { $("level").value = $("volume").value + "/100"; };
$("volume").onchange = () => pianoSettings({volume: +$("volume").value});
for (const button of modeButtons) {
  button.onclick = () => {
    if (instrument && button.value !== instrument.mode) pianoSettings({mode: button.value});
  };
}
pianoSettings();
window.addEventListener("focus", () => pianoSettings());

function labels() {
  $("play").textContent = playing ? "Pause" : "Play";
  const preview = previewControls();
  $("play").disabled = !localReady && !preview;
  for (const id of ["back", "forward", "seek"]) $(id).disabled = !localReady && !preview;
  $("stop").disabled = !localReady && !embed && !fallback;
  $("delay").disabled = playing || output === "preview";
  $("liftLabel").hidden = output !== "usb" || version !== "original";
  $("lift").disabled = playing || version !== "original";
  versionHint();
  pianoButtons();
  for (const button of outputButtons) {
    button.setAttribute("aria-pressed", String(button.value === output));
    button.disabled = !localReady && !((embed || declined) && button.value === "preview");
  }
  showControls();
}

function setOutput(value) {
  output = value;
  $("delay").value = outputs[value].delay;
  labels();
}

function pause(message = "Paused") {
  ++run;
  awaitingMedia = false;
  playing = false;
  scrubbing = null;
  running = false;
  send("stop");
  video.pause();
  changes = [];
  lastSound = undefined;
  video.muted = false;
  $("meter").hidden = true;
  statusLine.textContent = message;
  labels();
}

async function startVideo(token) {
  try {
    await video.play();
    if (token !== run) return;
    running = true;
    if (output !== "preview") send("clock", {time: video.currentTime});
    showControls();
  } catch {
    if (token === run) pause("Video could not start. Press Play again.");
  }
}

function begin(bufferAt = null) {
  closePreview();
  pause();
  if (document.hidden || !localReady) return;
  if (output !== "preview" && !$("delay").reportValidity()) return;
  if (output === "usb" && !$("lift").reportValidity()) return;
  playing = true;
  rebuffer = bufferAt !== null;
  video.muted = output !== "preview";
  labels();
  // Re-seek paused video to flush decoded frames before setting the MIDI anchor.
  if (video.ended) video.currentTime = 0;
  else if (output !== "preview" && !video.seeking && video.currentTime > 0) {
    video.currentTime = video.currentTime;
  }
  awaitingMedia = true;
  whenReady();
}

function whenReady() {
  if (!awaitingMedia) return;
  if (video.seeking || video.readyState < 3) {
    statusLine.textContent = "Waiting for video…";
    return;
  }
  if (downloading && output !== "preview") {
    const ranges = video.buffered;
    const needed = Math.min(video.duration - .1, video.currentTime + 3);
    let ready = false;
    for (let i = 0; i < ranges.length; ++i) {
      if (ranges.start(i) <= video.currentTime + .1 && ranges.end(i) >= needed) ready = true;
    }
    if (!ready) {
      statusLine.textContent = "Buffering video…";
      return;
    }
  }
  awaitingMedia = false;
  if (output === "preview") {
    statusLine.textContent = "Preview · video sound only";
    startVideo(run);
  } else {
    statusLine.textContent = (rebuffer ? "Buffering notes at " : "Preparing notes at ") +
      clock(video.currentTime) + "…";
    send("play", {time: video.currentTime, delay: +$("delay").value / 1000,
                  output, version, rebuffer, lift: output === "usb" && version === "original" ? +$("lift").value : 0});
  }
}

function position() {
  return embed ? previewTime : video.currentTime;
}

function seekTo(target, resume = playing) {
  if (previewControls()) {
    scrubbing = null;
    previewTime = Math.max(0, target);
    youtubeCommand("seekTo", [previewTime, true]);
    showTime();
    return;
  }
  closePreview();
  pause();
  video.currentTime = Math.max(0, Math.min(target, video.duration));
  if (resume && target < video.duration) begin();
}

function showTime() {
  if (scrubbing !== null) return;
  $("position").textContent = clock(position());
  $("seek").value = position();
}

function versionHint() {
  const hints = [];
  if (output === "preview") hints.push("Choose a MIDI output to hear differences.");
  if (version.startsWith("aria")) hints.push("Aria notes can already include sustain.");
  if (version.endsWith("_fang") || version === "blend") {
    hints.push("Continuous pedal depth · untested on the Bösendorfer.");
  }
  $("versionHint").textContent = hints.join(" ");
}

function showVersions(versions, review) {
  const group = $("version");
  for (const [id, label] of Object.entries(versions)) {
    if ([...group.children].some(b => b.value === id)) continue;
    const button = document.createElement("button");
    button.value = id;
    button.textContent = label;
    button.setAttribute("aria-pressed", String(id === version));
    button.onclick = () => {
      if (id === version) return;
      version = id;
      $("currentVersion").textContent = label;
      for (const b of group.children) b.setAttribute("aria-pressed", String(b === button));
      if (playing && !embed && output !== "preview") begin();
      else labels();
    };
    group.append(button);
  }
  $("reviewText").textContent = review || "";
  $("review").hidden = !review;
  $("comparison").hidden = group.hidden = false;
  versionHint();
}

function resetJob(message) {
  clearTimeout(jobTimer);
  jobURL = null;
  version = "original";
  $("comparison").hidden = true;
  $("comparison").open = true;
  $("review").open = false;
  $("currentVersion").textContent = "Original";
  $("version").replaceChildren();
  $("version").hidden = true;
  $("thread").hidden = true;
  $("enhance").disabled = true;
  $("enhance").hidden = false;
  $("enhance").textContent = "Enhance with score";
  $("job").textContent = message;
}

async function checkJob(start = false) {
  const url = jobURL;
  if (!url) return;
  clearTimeout(jobTimer);
  $("enhance").disabled = true;
  if (start) $("job").textContent = "Starting T3 Code…";
  try {
    const response = await fetch(url, {method: start ? "POST" : "GET"});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (url !== jobURL) return;
    $("thread").hidden = true;
    if (data.link?.startsWith("https://app.t3.codes/threads/")) {
      $("thread").href = data.link;
      $("thread").hidden = false;
    }
    $("job").textContent = data.message || "";
    if (data.versions) showVersions(data.versions, data.review);
    if (data.ready) {
      $("enhance").hidden = !data.canStart;
      $("enhance").disabled = !data.canStart;
      $("enhance").textContent = "Generate comparisons";
      return;
    }
    if (data.canStart) {
      $("enhance").disabled = false;
      if (!data.message) {
        $("job").textContent = "Compare versions in T3 Code with Astra · may take as long as the piece or longer";
        return;
      }
      $("enhance").textContent = "Retry enhancement";
    }
  } catch {
    if (url !== jobURL) return;
    $("job").textContent = "Could not check the thread. Checking again…";
  }
  jobTimer = setTimeout(checkJob, 12000);
}

$("enhance").onclick = () => checkJob(true);

function receive(data) {
  if (data.run !== undefined && data.run !== run) return;
  switch (data.type) {
    case "downloaded":
      selected.stored = true;
      downloading = false;
      whenReady();
      break;
    case "video":
      downloading = Boolean(data.growing);
      if (!downloading) selected.stored = true;
      if (video.src && !downloading) {
        previewTime = video.currentTime;
        closePreview();
        pause("Recording changed · press Play");
        localReady = false;
        labels();
      }
      video.src = data.url;
      break;
    case "enhancement":
      jobURL = data.url;
      checkJob();
      break;
    case "progress":
      $("progress").textContent = data.done === data.total ? "Conversion complete" :
        data.done + " seconds of MIDI ready";
      $("converted").replaceChildren(...(data.spans || []).map(([start, end]) => {
        const span = document.createElement("i");
        span.style.left = (100 * start / data.duration) + "%";
        span.style.right = Math.max(0, 100 - 100 * end / data.duration) + "%";
        return span;
      }));
      $("seek").title = "Green shows converted MIDI · " + $("progress").textContent;
      break;
    case "go":
      updateSound();
      startVideo(run);
      break;
    case "starting":
      statusLine.textContent = "Starting Pianoteq…";
      break;
    case "meter":
      reportSound(data);
      statusLine.textContent = "";
      $("meter").hidden = false;
      $("meter").textContent = outputs[output].label +
        " · " + data.count + " notes";
      break;
    case "buffer":
      begin(data.at);
      break;
    case "end":
      pause("End of recording");
      break;
    case "releaseError":
      $("release").textContent = data.message;
      $("release").hidden = false;
      pause("Check the output before playing again.");
      break;
    case "error":
      pause(data.message);
      break;
  }
}

async function select(item, resumeAt = null) {
  selected = item;
  downloading = false;
  $("copy").disabled = false;
  $("copy").textContent = "Copy YouTube URL";
  $("url").hidden = true;
  $("url").value = "https://www.youtube.com/watch?v=" + item.id;
  $("retry").hidden = true;
  closePreview();
  declined = false;
  pause(resumeAt === null ? "Opening YouTube…" : "Reconnecting…");
  const token = ++selection;
  for (const id of controls) $(id).disabled = true;
  localReady = false;
  labels();
  resetJob("Available after conversion");
  $("title").textContent = item.title;
  $("cover").hidden = false;
  $("hint").textContent = statusLine.textContent;
  if (resumeAt !== null) previewTime = resumeAt;
  else if (item.stored) {
    previewTime = 0;
    fallback = output === "preview";
    $("hint").textContent = statusLine.textContent = "Opening saved performance…";
  } else openPreview(item);
  $("duration").textContent = $("position").textContent = "0:00";
  $("converted").replaceChildren();
  $("progress").textContent = "Loading for MIDI…";
  $("seek").value = 0;
  if (item.seconds) {
    $("duration").textContent = clock(item.seconds);
    $("seek").max = item.seconds;
  }
  labels();
  video.removeAttribute("src");
  video.load();
  if (socket && socket.readyState !== WebSocket.CLOSED) {
    const old = socket;
    old.onmessage = null;
    await new Promise(resolve => {
      old.addEventListener("close", resolve, {once: true});
      old.onclose = null;
      old.close();
    });
  }
  if (token !== selection) return;
  const ws = new WebSocket("ws://" + location.host + "/session/" + item.id);
  socket = ws;
  let error;
  ws.onopen = () => {
    if (ws !== socket) return;
    if (resumeAt !== null) send("seek", {time: resumeAt});
    else prioritizePreview();
  };
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === "error" && data.run === undefined) error = data.message;
    receive(data);
  };
  ws.onclose = () => {
    if (ws !== socket) return;
    retryAt = localReady || embed ? position() : resumeAt || 0;
    declined = false;
    localReady = false;
    $("retry").hidden = false;
    $("progress").textContent = "";
    resetJob("Reconnect to check score guidance");
    fallback = false;
    pause(error || "Disconnected at " + clock(retryAt));
    $("hint").textContent = "Recording unavailable";
    if (embed && output === "preview") playing = previewState === 1;
    labels();
  };
}

video.oncanplay = () => {
  if (socket?.readyState !== WebSocket.OPEN || !video.src) return;
  if (!localReady) {
    localReady = true;
    if (!embed) transferTime();
    $("cover").hidden = true;
    $("duration").textContent = clock(video.duration);
    $("seek").max = video.duration;
    for (const id of controls) $(id).disabled = false;
    labels();
    statusLine.textContent = output !== "preview" ? "Press Play for " + outputs[output].label :
      embed ? "YouTube preview · local playback ready" : "Ready";
    if ($("progress").textContent === "Loading for MIDI…") $("progress").textContent = "Transcribing…";
  }
  if (fallback && output === "preview") begin();
  whenReady();
};
video.onprogress = whenReady;
video.onseeked = () => {
  showTime();
  send("seek", {time: video.currentTime});
  whenReady();
};
video.ontimeupdate = () => {
  prioritizePreview();
  showTime();
};
video.onended = () => pause("End of recording");
video.onpause = () => {
  if (running && video.paused && !video.ended) pause();
};
video.onwaiting = () => {
  if (running) begin();
};
video.onerror = () => pause("Video failed to load. Select another performance.");
$("play").onclick = () => {
  if (previewControls()) {
    youtubeCommand(playing ? "pauseVideo" : "playVideo");
  } else if (playing) {
    closePreview();
    pause();
  } else begin();
};
$("stop").onclick = () => {
  if (previewControls() && !localReady) {
    youtubeCommand("pauseVideo");
    youtubeCommand("seekTo", [0, true]);
    return;
  }
  closePreview();
  previewTime = 0;
  pause("Stopped");
  if (video.src) video.currentTime = 0;
};
$("back").onclick = () => seekTo(position() - 10);
$("forward").onclick = () => seekTo(position() + 10);
$("seek").oninput = event => {
  if (scrubbing === null) {
    const previous = playing;
    if (!previewControls()) {
      closePreview();
      pause();
    }
    scrubbing = previous;
  }
  $("position").textContent = clock(+event.target.value);
};
$("seek").onchange = event => seekTo(+event.target.value, scrubbing ?? playing);
for (const button of outputButtons) {
  button.onclick = () => {
    if (output === button.value && (!embed || !localReady)) return;
    if (!localReady && declined && button.value === "preview") {
      setOutput("preview");
      fallback = true;
      return;
    }
    if (!localReady && embed && button.value === "preview") {
      playing = previewState === 1;
      setOutput("preview");
      statusLine.textContent = "YouTube preview";
      return;
    }
    mediaEvent("switch");
    const resumePreview = embed && previewState === 1 && button.value === "preview";
    closePreview();
    setOutput(button.value);
    if (playing || resumePreview) begin();
    else pause();
  };
}
$("delay").oninput = () => {
  if ($("delay").validity.valid) outputs[output].delay = +$("delay").value;
};
$("velocity").oninput = event => { $("force").value = Number(event.target.value).toFixed(2) + "×"; };
$("full").onclick = async () => {
  if (document.fullscreenElement) await document.exitFullscreen();
  else await stage.requestFullscreen();
};
document.onfullscreenchange = showControls;
for (const name of ["pointermove", "pointerdown", "keydown"]) stage.addEventListener(name, showControls);
document.onvisibilitychange = () => {
  if (document.hidden) {
    mediaEvent("hidden");
    if (embed && !localReady) declined = true;
    closePreview();
    if (playing) pause();
    labels();
  }
};
window.onpagehide = () => { closePreview(); pause(); socket?.close(); };
setInterval(() => {
  if (playing && output !== "preview") {
    updateSound();
    send(running ? "clock" : "waiting", {time: video.currentTime});
  }
}, 40);
labels();


const usb = document.querySelector(".usb");
document.addEventListener("keydown", event => {
  if (event.key === "Escape") usb.classList.add("dismissed");
});
for (const name of ["pointerenter", "focusin"]) {
  usb.addEventListener(name, () => usb.classList.remove("dismissed"));
}

// Measure the player without its header so hiding it cannot cause a layout loop.
function fitPlayer() {
  if (document.fullscreenElement) return;
  document.body.classList.toggle("compact", stage.offsetHeight - $("screen").offsetHeight + stage.clientWidth * 9 / 16 + 112 > innerHeight || innerWidth <= 820);
}
new ResizeObserver(fitPlayer).observe(stage);
window.addEventListener("resize", fitPlayer);
fitPlayer();
