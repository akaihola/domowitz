"""Read and change two settings on a configured ENSPIRE over the local network."""

import asyncio
import re
import time
from contextlib import contextmanager
from pathlib import Path

from aiohttp import ClientError, ClientSession, ClientTimeout, TCPConnector, web


def configured_device(path: Path) -> str | None:
    try:
        device = path.read_text(encoding="ascii").strip().upper()
    except (OSError, UnicodeError):
        return None
    return device if re.fullmatch(r"DKV[0-9A-F]{12}", device) else None


DEVICE = configured_device(Path(__file__).with_name(".piano-id"))
BASE = f"http://{DEVICE}.local/ctrl/" if DEVICE else ""


def valid_volume(value):
    return type(value) is int and 0 <= value <= 100


def valid_mode(value):
    return value in ("quiet", "acoustic")


async def get(client: ClientSession, path: str):
    async with client.get(BASE + path, allow_redirects=False) as response:
        if response.status != 200:
            raise OSError
        if path.endswith(".json") or path == "getSysInfo.php":
            return await response.json(content_type=None)
        return None


async def read_state(client: ClientSession) -> dict:
    data = await get(client, "master.json")
    volume = data["vol"]["main"]
    mode = data["piano"]["quiet"]
    if not valid_volume(volume) or not valid_mode(mode):
        raise ValueError
    if (
        data["rcs"]["status"] != "on"
        or data["rcs"]["mode"] != "normal"
        or data["msgbox"]["type"] != "clear"
        or data["sbc"]["headphone"] != "disconnected"
    ):
        raise web.HTTPConflict(text="Check piano power, headphones and alerts.")
    return {
        "volume": volume,
        "mode": mode,
        "idle": data["seq"]["status"] in ("stop", "nosong"),
    }


class Enspire:
    def __init__(self):
        self.writing = False
        self.changing_mode = False
        self.usb_until = 0.0

    @contextmanager
    def usb_playback(self, delay: float):
        if self.changing_mode:
            message = "Wait for the piano mode change, then press Play."
            raise ValueError(message)
        self.usb_until = float("inf")
        try:
            yield
        finally:
            # MIDI IN Delay can leave strikes in the piano after a stop.
            self.usb_until = time.monotonic() + max(0.5, delay)

    async def settings(self, request: web.Request):
        if not DEVICE:
            raise web.HTTPConflict(
                text="For network controls, set the ENSPIRE ID in .piano-id and restart Domowitz."
            )
        change = {}
        if request.method == "POST":
            try:
                change = await request.json()
            except ValueError:
                raise web.HTTPBadRequest() from None
            if not isinstance(change, dict) or len(change) != 1:
                raise web.HTTPBadRequest()
            if "mode" in change and valid_mode(change["mode"]):
                if time.monotonic() < self.usb_until:
                    raise web.HTTPConflict(
                        text="Pause USB playback and wait one second."
                    )
            elif not valid_volume(change.get("volume")):
                raise web.HTTPBadRequest()
            if self.writing:
                raise web.HTTPConflict(text="Another piano change is in progress.")
            self.writing = True
            self.changing_mode = "mode" in change
        try:
            async with ClientSession(
                timeout=ClientTimeout(total=2), connector=TCPConnector(force_close=True)
            ) as client:
                info = await get(client, "getSysInfo.php")
                if info["id"].upper() != DEVICE:
                    raise ValueError
                state = await read_state(client)
                if change:
                    state = await self.apply(client, state, change)
                return web.json_response(state)
        except (ClientError, OSError, ValueError, KeyError, TypeError, AttributeError):
            raise web.HTTPBadGateway(
                text="Cannot confirm Bösendorfer settings."
            ) from None
        finally:
            if change:
                self.writing = self.changing_mode = False

    async def apply(self, client: ClientSession, state: dict, change: dict) -> dict:
        name, value = next(iter(change.items()))
        if state[name] == value:
            return state
        if name == "mode":
            if not state["idle"]:
                raise web.HTTPConflict(text="Stop the piano’s own player first.")
            path = f"setPiano.php?quiet={value}"
        else:
            path = f"setVol.php?main={value}"
        await get(client, path)
        # A mode switch can briefly make the status unreadable. Retry only
        # the status request, never the command that moved the mechanism.
        for wait in (0.1, 0.3, 0.6, 1.0):
            await asyncio.sleep(wait)
            try:
                state = await read_state(client)
            except (ClientError, OSError, ValueError, KeyError, TypeError):
                continue
            if state[name] == value:
                return state
        raise web.HTTPBadGateway(
            text="Piano did not confirm the change. Check its controls."
        )
