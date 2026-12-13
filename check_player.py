#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["playwright~=1.64.0"]
# ///
"""Exercise a running local server in a fresh, muted Chromium session."""

import json
from shutil import which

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
        page.wait_for_function("video.currentTime > 0.1 && video.muted")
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
        page.wait_for_function("!video.paused && video.muted")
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
        page.wait_for_function(
            "document.querySelector('#play').textContent === 'Pause'"
        )
        page.click('#output button[value="silent"]')
        page.wait_for_function("video.currentTime >= 8 && !video.paused && video.muted")
        assert starts[-1]["time"] == 8
        page.click("#stop")
        assert all(message["output"] == "silent" for message in starts)
        # A fresh selection with a stub session cannot dispatch a real T3 job.
        calls = []

        def job(route):
            calls.append(route.request.method)
            if len(calls) == 1:
                route.fulfill(json={"canStart": True})
            elif len(calls) == 2:
                route.fulfill(json={"message": "Awaiting settlement"})
            else:
                route.fulfill(json={"ready": True})

        page.route_web_socket(
            "**/session/**",
            lambda ws: ws.send(json.dumps({"type": "enhancement", "url": "/fake-job"})),
        )
        page.route("**/fake-job", job)
        page.locator("#results button").first.click()
        youtube.locator("body").evaluate(
            '() => parent.postMessage(JSON.stringify({event: "onStateChange", '
            'info: 1}), "*")'
        )
        page.wait_for_function(
            "document.querySelector('#play').textContent === 'Pause'"
        )
        assert page.locator("#play").is_disabled()
        assert page.locator("#output button:disabled").count() == 4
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
        browser.close()
    print("Preview, silent output, fullscreen, transport and score comparison passed.")


if __name__ == "__main__":
    main()
