"""One private Pianoteq 8 instance for the selected performance."""

import asyncio
import json
import os
import socket
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from xml.etree import ElementTree

PINNED = Path(__file__).parent / ".cache/pianoteq/bin/Pianoteq 8"
PROFILE = Path.home() / ".config/Modartt/Pianoteq84.prefs"


def private_settings(source: Path, target: Path) -> None:
    """Retain local activation and audio routing without listening to MIDI inputs."""
    settings = ElementTree.parse(source)
    root = settings.getroot()
    for item in list(root):
        if item.get("name") in {"midi-setup", "midiArchiveEnabled"}:
            root.remove(item)
    midi = ElementTree.SubElement(root, "VALUE", name="midi-setup")
    ElementTree.SubElement(midi, "midi-setup", {"listen-all": "0"})
    ElementTree.SubElement(root, "VALUE", name="midiArchiveEnabled", val="0")
    settings.write(target, encoding="utf-8", xml_declaration=True)


class Pianoteq:
    def __init__(self, process: asyncio.subprocess.Process, port: int):
        self.process = process
        self.http = HTTPConnection("127.0.0.1", port, timeout=0.1)
        self.failed = False

    def call(self, method: str, **params):
        if self.process.returncode is not None:
            message = "Pianoteq exited. Select the recording again."
            raise OSError(message)
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        try:
            self.http.request(
                "POST",
                "/jsonrpc",
                json.dumps(request),
                {"Content-Type": "application/json"},
            )
            response = self.http.getresponse()
            # Pianoteq briefly accepts HTTP before registering its JSON-RPC endpoint.
            if response.status == 404 and method == "getAudioDeviceInfo":
                message = "Pianoteq is still starting"
                raise ConnectionRefusedError(message)
            reply = json.loads(response.read())
            if response.status != 200 or "result" not in reply:
                message = f"Pianoteq rejected {method}"
                raise OSError(message)
            return reply["result"]
        except (ValueError, HTTPException) as exc:
            # Retry a dropped or incomplete startup probe, never a MIDI message.
            if method == "getAudioDeviceInfo":
                message = "Pianoteq is still starting"
                raise ConnectionRefusedError(message) from exc
            message = "Invalid response from Pianoteq"
            raise OSError(message) from exc
        finally:
            # Pianoteq 8 closes the connection after every reply.
            self.http.close()

    def send(self, data: bytes) -> None:
        # A failed connection triggers process teardown. Avoid a timeout per key.
        if self.failed:
            message = "Pianoteq stopped responding"
            raise OSError(message)
        try:
            self.call("midiSend", bytes=list(data))
        except OSError:
            self.failed = True
            raise


@asynccontextmanager
async def launch() -> AsyncGenerator[Pianoteq]:
    binary = os.environ.get("PIANOTEQ", PINNED if PINNED.exists() else "Pianoteq 8")
    with tempfile.TemporaryDirectory(prefix="domowitz-pianoteq-") as directory:
        prefs = Path(directory) / "player.prefs"
        try:
            private_settings(PROFILE, prefs)
        except (OSError, ElementTree.ParseError) as exc:
            message = "Open Pianoteq 8 and configure its audio output first."
            raise OSError(message) from exc
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        process = await asyncio.create_subprocess_exec(
            binary,
            "--headless",
            "--prefs",
            str(prefs),
            "--serve",
            f"127.0.0.1:{port}",
            start_new_session=True,
            env={
                **os.environ,
                "HOME": directory,
                "XDG_CONFIG_HOME": directory,
                "XDG_DATA_HOME": directory,
                "XDG_CACHE_HOME": directory,
            },
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        instrument = Pianoteq(process, port)
        try:
            for _ in range(100):
                await asyncio.sleep(0.05)
                try:
                    info = await asyncio.to_thread(
                        instrument.call, "getAudioDeviceInfo"
                    )
                except (ConnectionRefusedError, TimeoutError, ConnectionResetError):
                    continue
                if info.get("status") == "running":
                    break
            else:
                message = "Pianoteq audio failed to start. Check its output device."
                raise OSError(message)
            yield instrument
        finally:
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 2)
                except TimeoutError:
                    process.kill()
                    await process.wait()
