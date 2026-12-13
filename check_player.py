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
        browser.close()
    print("Preview, silent playback, fullscreen, skips, pause, resume and stop passed.")


if __name__ == "__main__":
    main()
