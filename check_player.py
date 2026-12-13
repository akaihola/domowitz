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


def main() -> None:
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
        page.goto("http://127.0.0.1:18764/")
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
                route.fulfill(json={"ready": True})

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
        page.click("#play")
        page.get_by_text("USB · 7 notes").wait_for()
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
              receive({type:"meter", count:8, sounding:false, at:t + .6});
              receive({type:"meter", count:9, sounding:true, at:t + .68});
              video.currentTime = t + .75;
              updateSound();
              const bridged = video.muted;
              receive({type:"meter", count:9, sounding:false, at:t + .76});
              video.currentTime = t + .9;
              updateSound();
              return [before, during, bridged, video.muted];
            }""")
        ) == [False, True, True, False]
        page.locator("#results button").first.click()
        page.locator("#version").wait_for(state="visible")
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onError"}), "*")'
        )
        page.locator("#screen iframe").wait_for(state="detached")
        sessions[2].send(json.dumps({"type": "preview", "url": recording}))
        page.click('#output button[value="preview"]')
        page.wait_for_function("stream?.currentTime > .1 && playing")
        page.click("#stop")
        assert page.evaluate("stream.paused && stream.currentTime === 0")
        page.click("#play")
        page.wait_for_function("stream?.currentTime > .1 && playing")
        page.evaluate(
            "Object.defineProperty(document, 'hidden', {value:true, configurable:true});"
            "document.onvisibilitychange(); delete document.hidden"
        )
        assert page.evaluate("stream.paused && !playing")
        assert page.locator("#play").is_enabled()
        sessions[2].send(json.dumps({"type": "video", "url": recording}))
        page.wait_for_function("localReady && !video.seeking && video.currentTime > .1")
        assert page.evaluate("video.paused")
        assert [c["output"] for c in commands if c["type"] == "play"] == ["usb"]
        browser.close()
    print("Preview, silent output, fullscreen, transport and score comparison passed.")


if __name__ == "__main__":
    main()
