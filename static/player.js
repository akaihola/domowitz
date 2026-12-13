"use strict";

const $ = id => document.getElementById(id);
const video = $("video");
const stage = $("stage");
const statusLine = $("status");
const controls = ["preview", "play", "back", "forward", "stop", "seek"];
const outputs = {
  silent: {button: "Play silently", label: "Silent", delay: 500},
  pianoteq: {button: "Play Pianoteq", label: "Pianoteq", delay: 0},
  usb: {button: "Play on piano", label: "USB", delay: 500}
};
let socket;
let run = 0;
let mode = "paused";
let running = false;
let awaitingMedia = false;
let scrubbing = null;
let idleTimer;
let embed;
let fallback = false;
let selection = 0;
const youtube = "https://www.youtube.com";

function openPreview(item) {
  embed = document.createElement("iframe");
  embed.title = item.title;
  embed.allow = "autoplay; encrypted-media; fullscreen";
  embed.referrerPolicy = "strict-origin-when-cross-origin";
  embed.src = youtube + "/embed/" + item.id + "?autoplay=1&playsinline=1&enablejsapi=1&origin=" +
    encodeURIComponent(location.origin);
  // Subscribe to player errors without running third-party scripts in the MIDI UI.
  embed.onload = event => {
    event.target.contentWindow?.postMessage(JSON.stringify({event: "listening", id: 1}), youtube);
  };
  $("screen").append(embed);
  $("stop").disabled = false;
}

function closePreview() {
  fallback = false;
  embed?.remove();
  embed = null;
}

window.addEventListener("message", event => {
  if (!embed || event.source !== embed.contentWindow || event.origin !== youtube) return;
  let message;
  try { message = JSON.parse(event.data); } catch { return; }
  if (message?.event !== "onError" || document.hidden) return;
  closePreview();
  statusLine.textContent = "YouTube declined the embed. Opening local preview…";
  if (video.readyState >= 3) begin("preview");
  else fallback = true;
});

function clock(seconds) {
  return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
}

function results(items) {
  $("results").replaceChildren();
  for (const item of items) {
    const button = document.createElement("button");
    const thumb = new Image();
    thumb.src = "https://i.ytimg.com/vi/" + item.id + "/mqdefault.jpg";
    thumb.alt = "";
    thumb.referrerPolicy = "no-referrer";
    const text = document.createElement("span");
    text.textContent = item.title;
    const caption = document.createElement("small");
    caption.textContent = [item.by, item.seconds && clock(item.seconds)].filter(Boolean).join(" · ");
    text.append(caption);
    button.append(thumb, text);
    button.onclick = () => {
      for (const other of $("results").children) other.removeAttribute("aria-current");
      button.setAttribute("aria-current", "true");
      select(item);
    };
    $("results").append(button);
  }
}

results([{
  id: "bVBvn7Ql9NY", title: "Scriabin · Étude in D♯ minor, Op. 8 No. 12",
  by: "Vladimir Horowitz · 1962", seconds: 130
}]);

$("search").onsubmit = async event => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  const label = $("resultsLabel");
  label.textContent = "Searching YouTube…";
  try {
    const response = await fetch("/search?q=" + encodeURIComponent($("query").value));
    if (!response.ok) throw new Error();
    const items = await response.json();
    label.textContent = items.length ? "YouTube results" : "No results. Try a different title.";
    results(items);
  } catch {
    label.textContent = "Search failed. Try a YouTube link.";
  } finally {
    button.disabled = false;
  }
};

function send(type, fields = {}) {
  if (socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({type, run, velocity: +$("velocity").value, ...fields}));
  }
}

function showControls() {
  clearTimeout(idleTimer);
  stage.classList.remove("idle");
  if (document.fullscreenElement && running) {
    idleTimer = setTimeout(() => stage.classList.add("idle"), 2500);
  }
}

function labels() {
  const usb = $("output").value === "usb";
  const playing = mode === "piano";
  $("play").textContent = playing ? "Pause" : outputs[$("output").value].button;
  $("preview").textContent = mode === "preview" ? "Pause preview" : "Preview audio";
  $("output").disabled = playing;
  $("delay").disabled = playing;
  $("warning").hidden = !usb;
  showControls();
}

function pause(message = "Paused") {
  ++run;
  awaitingMedia = false;
  mode = "paused";
  scrubbing = null;
  running = false;
  send("stop");
  video.pause();
  statusLine.textContent = message;
  labels();
}

async function startVideo(token) {
  try {
    await video.play();
    if (token !== run) return;
    running = true;
    showControls();
  } catch {
    if (token === run) pause("Video could not start. Press Play again.");
  }
}

function begin(next) {
  closePreview();
  if (document.hidden || !video.src || next === "paused") return;
  if (next === "piano" && !$("delay").reportValidity()) return;
  pause();
  mode = next;
  video.muted = mode === "piano";
  labels();
  if (video.ended) video.currentTime = 0;
  awaitingMedia = true;
  whenReady();
}

function whenReady() {
  if (!awaitingMedia) return;
  if (video.seeking || video.readyState < 3) {
    statusLine.textContent = "Waiting for video…";
    return;
  }
  awaitingMedia = false;
  if (mode === "preview") {
    statusLine.textContent = "Preview · video sound only";
    startVideo(run);
  } else {
    statusLine.textContent = "Preparing piano notes…";
    send("play", {time: video.currentTime, delay: +$("delay").value / 1000,
                  output: $("output").value});
  }
}

function seekTo(target, resume = mode) {
  pause();
  video.currentTime = Math.max(0, Math.min(target, video.duration));
  if (target < video.duration) begin(resume);
}

function showTime() {
  if (scrubbing !== null) return;
  $("position").textContent = clock(video.currentTime);
  $("seek").value = video.currentTime;
}

function receive(data) {
  if (data.run !== undefined && data.run !== run) return;
  switch (data.type) {
    case "video":
      video.src = data.url;
      break;
    case "progress":
      $("progress").textContent = data.done === data.total ? "Conversion complete" :
        "Converted " + Math.floor(100 * data.done / data.total) + "%";
      break;
    case "go":
      startVideo(run);
      break;
    case "starting":
      statusLine.textContent = "Starting Pianoteq…";
      break;
    case "meter":
      statusLine.textContent = outputs[$("output").value].label +
        " · " + data.count + " notes";
      break;
    case "buffer":
      begin("piano");
      break;
    case "end":
      pause("End of recording");
      break;
    case "error":
      pause(data.message);
      break;
  }
}

async function select(item) {
  closePreview();
  pause("Preparing local playback…");
  const token = ++selection;
  for (const id of controls) $(id).disabled = true;
  $("output").value = "silent";
  $("delay").value = outputs.silent.delay;
  labels();
  $("title").textContent = item.title;
  $("cover").hidden = false;
  $("hint").textContent = "Preparing local playback…";
  openPreview(item);
  $("duration").textContent = $("position").textContent = "0:00";
  $("progress").textContent = "";
  $("seek").value = 0;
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
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === "error" && data.run === undefined) error = data.message;
    receive(data);
  };
  ws.onclose = () => {
    if (ws !== socket) return;
    fallback = false;
    pause(error || "Disconnected. Select the recording again.");
    $("hint").textContent = "Recording unavailable";
    for (const id of controls) $(id).disabled = true;
    if (embed) $("stop").disabled = false;
  };
}

video.oncanplay = () => {
  if (!$("cover").hidden) {
    $("cover").hidden = true;
    $("duration").textContent = clock(video.duration);
    $("seek").max = video.duration;
    for (const id of controls) $(id).disabled = false;
    statusLine.textContent = embed ? "Local playback ready · starts at 0:00" : "Ready";
    $("progress").textContent ||= "Transcribing…";
  }
  if (fallback) begin("preview");
  whenReady();
};
video.onseeked = () => {
  showTime();
  send("seek", {time: video.currentTime});
  whenReady();
};
video.ontimeupdate = showTime;
video.onended = () => pause("End of recording");
video.onpause = () => {
  if (running && video.paused && !video.ended) pause();
};
video.onwaiting = () => {
  if (running) begin(mode);
};
video.onerror = () => pause("Video failed to load. Select another performance.");
$("play").onclick = () => mode === "piano" ? pause() : begin("piano");
$("preview").onclick = () => mode === "preview" ? pause() : begin("preview");
$("stop").onclick = () => {
  closePreview();
  pause("Stopped");
  if (video.src) video.currentTime = 0;
};
$("back").onclick = () => seekTo(video.currentTime - 10);
$("forward").onclick = () => seekTo(video.currentTime + 10);
$("seek").oninput = event => {
  if (scrubbing === null) {
    const previous = mode;
    pause();
    scrubbing = previous;
  }
  $("position").textContent = clock(+event.target.value);
};
$("seek").onchange = event => seekTo(+event.target.value, scrubbing || "paused");
$("output").onchange = () => {
  $("delay").value = outputs[$("output").value].delay;
  labels();
};
$("delay").oninput = () => {
  if ($("delay").validity.valid) outputs[$("output").value].delay = +$("delay").value;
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
    closePreview();
    if (mode !== "paused") pause();
  }
};
window.onpagehide = () => { closePreview(); pause(); socket?.close(); };
setInterval(() => {
  if (mode === "piano") send(running ? "clock" : "waiting", {time: video.currentTime});
}, 40);
