#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["playwright~=1.64.0"]
# ///
"""Exercise a running local server in a fresh, muted Chromium session."""

import json
from shutil import which
from textwrap import dedent

from playwright.sync_api import sync_playwright


def check_instrument(page):
    # The browser must never send a test write to the real instrument.
    state = {"volume": 50, "mode": "acoustic", "idle": True}
    writes = []

    def settings(route):
        if route.request.method == "POST":
            change = route.request.post_data_json
            writes.append(change)
            if change.get("mode") == "acoustic":
                route.fulfill(
                    status=409, body="Pause USB playback and wait one second."
                )
                return
            state.update(change)
        route.fulfill(json=state)

    page.route("**/piano", settings)
    page.goto("http://127.0.0.1:18764/")
    page.wait_for_selector('#mode button[value="acoustic"][aria-pressed=true]')
    assert not writes
    assert page.locator("#volume").input_value() == "50"
    page.click('#mode button[value="quiet"]')
    page.wait_for_selector('#mode button[value="quiet"][aria-pressed=true]')
    page.locator("#volume").press("ArrowRight")
    page.wait_for_function(
        'document.querySelector("#level").value === "51/100" && !writingPiano'
    )
    assert writes == [{"mode": "quiet"}, {"volume": 51}]
    assert page.locator("#velocity").input_value() == "1"
    assert page.locator("#force").inner_text() == "1.00×"
    assert page.locator("#lift").is_hidden()
    page.click('#mode button[value="acoustic"]')
    page.get_by_text("Pause USB playback and wait one second.").wait_for()
    assert page.locator("#volume").is_enabled()
    assert (
        page.locator('#mode button[value="quiet"]').get_attribute("aria-pressed")
        == "true"
    )
    page.click("#refreshPiano")
    page.locator("#pianoNotice").wait_for(state="hidden")


def check_comparisons():
    """A fully intercepted comparison. No T3 launch, piano, YouTube or player server."""
    import subprocess
    import tempfile
    from pathlib import Path
    from urllib.parse import urlparse

    with tempfile.TemporaryDirectory() as temp:
        movie = Path(temp) / "fixture.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=320x180:rate=25",
                "-t",
                "12",
                "-c:v",
                "libx264",
                "-movflags",
                "+faststart",
                str(movie),
            ],
            check=True,
        )
        clip = movie.read_bytes()
    calls = []
    commands = []
    versions = {
        "original": "Original",
        "enhanced": "Score-enhanced",
        "aria": "Aria",
        "kong_fang": "Kong + Fang",
    }

    def route(request):
        path = urlparse(request.request.url).path
        if path in ("/", "/player.js", "/library.js", "/style.css"):
            request.fulfill(path=Path("static") / (path[1:] or "index.html"))
        elif path == "/library":
            request.fulfill(json=[])
        elif path == "/fixture":
            request.fulfill(content_type="video/mp4", body=clip)
        elif path == "/compare":
            calls.append(request.request.method)
            if len(calls) == 1:
                request.fulfill(json={"canStart": True})
            elif len(calls) == 2:
                request.fulfill(json={"message": "Review and settle the T3 thread."})
            else:
                request.fulfill(
                    json={
                        "ready": True,
                        "versions": versions,
                        "review": "Listen at 0:04 <b>cue</b>",
                    }
                )
        else:
            request.abort()

    def session(ws):
        def message(frame):
            command = json.loads(frame)
            commands.append(command)
            if command["type"] == "play":
                ws.send(json.dumps({"type": "go", "run": command["run"]}))

        ws.on_message(message)
        ws.send(json.dumps({"type": "video", "url": recording}))
        ws.send(json.dumps({"type": "enhancement", "url": "/compare"}))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=which("chromium"), args=["--mute-audio"]
        )
        page = browser.new_page()
        page.set_default_timeout(6000)
        page.route("**/*", route)
        page.route_web_socket("**/session/**", session)
        check_instrument(page)
        recording = page.evaluate(
            "async () => URL.createObjectURL(await (await fetch('/fixture')).blob())"
        )
        page.evaluate('select({title:"Fixture",id:"bVBvn7Ql9NY",stored:true})')
        page.wait_for_function("localReady && running")
        page.click("#stop")
        page.click("#output button[value=silent]")
        page.click("#enhance")
        page.get_by_text("Review and settle the T3 thread.").wait_for()
        assert page.locator("#version").is_hidden()
        page.evaluate("checkJob()")
        assert calls == ["GET", "POST", "GET"]
        assert page.locator("#version [aria-pressed=true]").inner_text() == "Original"
        assert not page.locator("#reviewText b").count()
        page.click("#version button[value=aria]")
        assert not any(c["type"] == "play" for c in commands)
        page.click("#play")
        page.wait_for_function("running && video.currentTime>.25")
        page.click("#version button[value=kong_fang]")
        page.wait_for_function("running && version==='kong_fang'")
        page.click("#version button[value=original]")
        page.wait_for_function("running && version==='original'")
        page.click("#stop")
        actions = [c for c in commands if c["type"] in ("stop", "play")]
        starts = [c for c in actions if c["type"] == "play"]
        assert [c["version"] for c in starts] == ["aria", "kong_fang", "original"]
        assert starts[2]["time"] >= starts[1]["time"] >= 0.25
        assert all(
            actions[i - 1]["type"] == "stop"
            for i, c in enumerate(actions)
            if c["type"] == "play"
        )
        browser.close()


def main() -> None:
    import sys

    if "--comparison" in sys.argv:
        check_comparisons()
        print("Isolated comparison passed.")
        return
    starts = []

    def sent(frame):
        message = json.loads(frame)
        if message["type"] == "play":
            starts.append(message)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=which("chromium"), args=["--mute-audio"]
        )
        page = browser.new_page()
        page.on("websocket", lambda socket: socket.on("framesent", sent))
        # Simulate the embed error reliably, including for signed-in browsers.
        page.route(
            "https://www.youtube.com/embed/**",
            lambda route: route.fulfill(content_type="text/html", body="<body></body>"),
        )
        # Keep the real user's history and bookmarks untouched.
        entry = {}

        def library(route):
            if route.request.method == "POST":
                data = route.request.post_data_json
                if data["action"] == "visit":
                    entry.update(data["item"], seen=1, stored=True)
                elif data["action"] == "forget":
                    entry.pop("seen", None)
                elif data["action"] == "bookmark":
                    entry["saved"] = data["item"]["saved"]
            route.fulfill(json=[entry] if entry else [])

        page.route("**/library", library)
        check_instrument(page)
        page.locator("#results button").first.click()
        page.evaluate(
            "navigator.clipboard.writeText = async url => { window.copied = url; }"
        )
        page.click("#copy")
        assert page.evaluate("window.copied") == (
            "https://www.youtube.com/watch?v=bVBvn7Ql9NY"
        )
        page.evaluate(
            "() => { navigator.clipboard.writeText = async () => { throw Error(); }; }"
        )
        page.click("#copy")
        assert page.locator("#url").is_visible()
        assert page.evaluate("getSelection().toString() === window.copied")
        assert "autoplay=1" in (
            page.locator("#screen iframe").get_attribute("src") or ""
        )
        youtube = page.frame_locator("#screen iframe")
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onError"}), "*")'
        )
        page.wait_for_function("video.currentTime > 0 && !video.paused && !video.muted")
        assert page.locator("#screen iframe").count() == 0
        assert page.locator("#output button:visible").count() == 4
        page.click('#output button[value="silent"]')
        page.wait_for_function("video.currentTime > 0.1 && running")
        page.wait_for_function("!video.paused")
        page.click('#output button[value="preview"]')
        page.wait_for_function(
            "video.currentTime > 0.1 && !video.muted && !video.paused"
        )
        page.click("#play")
        page.click('#output button[value="silent"]')
        assert page.evaluate("video.paused")
        assert len(starts) == 1
        page.click("#play")
        page.wait_for_function("!video.paused && running")
        page.click("#full")
        page.wait_for_function("document.fullscreenElement?.id === 'stage'")
        page.click("#forward")
        page.wait_for_function("video.currentTime > 10 && !video.paused")
        page.mouse.move(50, 50)
        page.click("#back")
        page.wait_for_function("video.currentTime < 5 && !video.paused")
        page.click("#play")
        page.wait_for_function("video.paused")
        page.click("#play")
        page.wait_for_function("!video.paused")
        page.click("#stop")
        page.wait_for_function("video.paused && video.currentTime === 0")
        assert len(starts) == 5, starts
        page.click("#full")
        page.locator("#results button").first.click()
        page.wait_for_function("!document.querySelector('#output button').disabled")
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "infoDelivery", '
            'info: {currentTime: 8, playerState: 1}}), "*")'
        )
        page.wait_for_function("document.querySelector('#position').innerText==='0:08'")
        assert (
            page.locator('#output [aria-pressed="true"]').inner_text() == "Silent test"
        )
        assert page.locator("#play").inner_text() == "Play"
        page.click("#play")
        page.wait_for_function("video.currentTime >= 8 && !video.paused && running")
        assert starts[-1]["time"] == 8
        page.evaluate('send("clock", {time: video.currentTime + 3})')
        page.get_by_text("Video jumped.", exact=False).wait_for()
        assert page.locator("#play").is_enabled()
        assert page.locator("#output button:disabled").count() == 0
        assert page.evaluate("video.paused")
        page.click("#play")
        page.wait_for_function("!video.paused && running")
        page.click("#stop")
        page.click("#forward")
        page.wait_for_function("video.currentTime >= 10 && !video.seeking")
        page.evaluate("socket.close()")
        page.click("#retry")
        page.wait_for_function(
            "video.currentTime >= 10 && !video.seeking && video.paused"
        )
        assert page.locator("#play").is_enabled()
        assert page.locator("#screen iframe").count() == 0
        assert all(message["output"] == "silent" for message in starts)
        # A fresh selection with a stub session cannot dispatch a real T3 job.
        calls = []
        sessions = []
        commands = []
        recording = page.evaluate(
            "async () => URL.createObjectURL(await (await fetch(video.src)).blob())"
        )

        def mock_session(ws):
            sessions.append(ws)

            def capture(data):
                command = json.loads(data)
                commands.append(command)
                if command["type"] == "play":
                    ws.send(
                        json.dumps(
                            {
                                "type": "meter",
                                "run": command["run"],
                                "count": 7,
                                "sounding": False,
                                "at": command["time"],
                            }
                        )
                    )

            ws.on_message(capture)
            ws.send(json.dumps({"type": "enhancement", "url": "/fake-job"}))

        def job(route):
            calls.append(route.request.method)
            if len(calls) == 1:
                route.fulfill(json={"canStart": True})
            elif len(calls) == 2:
                route.fulfill(json={"message": "Awaiting settlement"})
            else:
                route.fulfill(
                    json={
                        "ready": True,
                        "versions": {
                            "original": "Original",
                            "enhanced": "Score-enhanced",
                        },
                    }
                )

        page.route_web_socket("**/session/**", mock_session)
        page.route("**/fake-job", job)
        page.locator("#results button").first.click()
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onStateChange", '
            'info: 1}), "*")'
        )
        page.wait_for_function("!document.querySelector('#enhance').disabled")
        assert len(sessions) == 1
        assert page.locator("#play").is_disabled()
        assert page.locator("#output button:disabled").count() == 3
        youtube.locator("body").evaluate(
            "() => { window.received = []; window.onmessage = event => "
            "received.push(JSON.parse(event.data).func); }"
        )
        page.click('#output button[value="preview"]')
        page.click("#play")
        page.click("#forward")
        assert youtube.locator("body").evaluate("window.received") == [
            "pauseVideo",
            "seekTo",
        ]
        page.click("#enhance")
        page.get_by_text("Awaiting settlement").wait_for()
        assert page.locator("#version").is_hidden()
        page.evaluate("checkJob()")
        assert page.locator("#version").is_visible()
        assert calls == ["GET", "POST", "GET"]
        page.click('#version button[value="enhanced"]')
        assert page.locator('#version [aria-pressed="true"]').inner_text() == (
            "Score-enhanced"
        )
        # Exercise remembered USB only on intercepted sockets, with no server.
        sessions[0].send(json.dumps({"type": "video", "url": recording}))
        page.wait_for_function(
            "!document.querySelector('#output button[value=usb]').disabled"
        )
        page.click('#output button[value="preview"]')
        page.wait_for_function("!video.paused && !video.muted")
        page.click("#stop")
        page.click('#output button[value="usb"]')
        page.locator("#results button").first.click()
        page.locator("#version").wait_for(state="visible")
        assert len(sessions) == 2
        assert (
            page.locator('#output [aria-pressed="true"]').get_attribute("value")
            == "usb"
        )
        sessions[1].send(json.dumps({"type": "video", "url": recording}))
        page.wait_for_function("!document.querySelector('#play').disabled")
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onStateChange", '
            'info: 1}), "*")'
        )
        page.click('#version button[value="enhanced"]')
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onError"}), "*")'
        )
        page.locator("#screen iframe").wait_for(state="detached")
        page.click("#forward")
        page.wait_for_function("video.currentTime >= 10 && !video.seeking")
        assert page.evaluate("video.paused")
        assert not any(c["type"] == "play" for c in commands)
        page.fill("#lift", "150")
        page.click("#play")
        page.get_by_text("USB · 7 notes").wait_for()
        assert next(c for c in commands if c["type"] == "play")["lift"] == 150
        assert page.locator("#mode button:disabled").count() == 2
        assert page.locator("#volume").is_enabled()
        # The simulated instrument runs ahead of the paused video.
        assert page.evaluate(
            dedent("""\
            () => {
              const t = video.currentTime;
              receive({type:"meter", count:8, sounding:true, at:t + .5});
              const before = video.muted;
              video.currentTime = t + .55;
              updateSound();
              const during = video.muted;
              // Kissin, Op. 39 at 1:31 and 1:37. Sample inside each rest.
              const rests = [];
              for (const [offset, gap] of [[.6, .275], [1, .255]]) {
                receive({type:"meter", count:8, sounding:false, at:t + offset});
                receive({type:"meter", count:9, sounding:true, at:t + offset + gap});
                video.currentTime = t + offset + .18;
                updateSound();
                rests.push(video.muted);
              }
              receive({type:"meter", count:10, sounding:false, at:t + 1.3});
              video.currentTime = t + 1.85;
              updateSound();
              return [before, during, ...rests, video.muted];
            }""")
        ) == [False, True, True, True, False]
        page.locator("#results button").first.click()
        page.locator("#version").wait_for(state="visible")
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onError"}), "*")'
        )
        page.locator("#screen iframe").wait_for(state="detached")
        page.click('#output button[value="preview"]')
        sessions[2].send(
            json.dumps({"type": "video", "url": recording, "growing": True})
        )
        page.wait_for_function("video.currentTime > .1 && running")
        page.click("#stop")
        assert page.evaluate("video.paused && video.currentTime === 0")
        page.click("#play")
        page.wait_for_function("video.currentTime > .1 && running")
        page.evaluate(
            "Object.defineProperty(document, 'hidden', {value:true, configurable:true});"
            "document.onvisibilitychange(); delete document.hidden"
        )
        assert page.evaluate("video.paused && !playing")
        assert page.locator("#play").is_enabled()
        sessions[2].send(json.dumps({"type": "downloaded"}))
        page.wait_for_function("localReady && !video.seeking && video.currentTime > .1")
        assert page.evaluate("video.paused")
        assert [c["output"] for c in commands if c["type"] == "play"] == ["usb"]
        page.evaluate(
            'receive({type:"progress",done:10,total:20,duration:20,spans:[[0,5],[10,15]]})'
        )
        assert page.locator("#converted i").count() == 2
        assert page.locator("#converted i").last.evaluate("e => e.style.left") == "50%"
        usb = page.locator(".usb")
        height = page.locator("#console").evaluate("e => e.offsetHeight")
        usb.hover()
        page.locator("#warning").wait_for(state="visible")
        assert page.locator("#console").evaluate("e => e.offsetHeight") == height
        page.keyboard.press("Escape")
        page.locator("#warning").wait_for(state="hidden")
        page.click("#bookmark")
        page.wait_for_selector("#bookmark[aria-pressed=true]")
        page.click("#views [value=history]")
        page.click(".remove")
        page.locator(".result").wait_for(state="detached")
        page.click("#views [value=saved]")
        page.locator(".result").wait_for()
        assert "seen" not in entry and entry["saved"]
        page.click(".remove")
        page.locator(".result").wait_for(state="detached")
        assert not entry["saved"]
        page.set_viewport_size({"width": 1080, "height": 620})
        page.locator("header").wait_for(state="hidden")
        page.wait_for_function(
            "Math.abs(list.getBoundingClientRect().bottom - innerHeight) < 1"
        )
        page.route("https://i.ytimg.com/**", lambda route: route.abort())
        page.route(
            "**/search?**",
            lambda route: route.fulfill(
                json={
                    "next": 16 if "offset=0" in route.request.url else None,
                    "items": [
                        {"id": str(i).zfill(11), "title": f"Recording {i}"}
                        for i in (
                            range(16)
                            if "offset=0" in route.request.url
                            else range(15, 19)
                        )
                    ],
                }
            ),
        )
        page.fill("#query", "sample")
        page.press("#query", "Enter")
        page.wait_for_function("list.querySelectorAll('.result').length === 16")
        page.evaluate("list.scrollTop = list.scrollHeight")
        page.wait_for_function("list.querySelectorAll('.result').length === 19")
        assert page.locator("#more").count() == 0
        browser.close()
    print("Preview, silent output, fullscreen, transport and score comparison passed.")


if __name__ == "__main__":
    main()
