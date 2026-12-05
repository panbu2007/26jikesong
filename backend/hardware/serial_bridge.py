"""Passive USB handshake. An enumerated port is only online after a valid telemetry frame."""
import asyncio
import json
from contextlib import suppress
from time import monotonic
from typing import Callable

import serial
from pydantic import ValidationError
from serial.tools import list_ports

from ..schemas import Esp32Telemetry, OledStatePayload


class SerialBridge:
    def __init__(self, port: str, baudrate: int):
        self.requested = port
        self.baudrate = baudrate
        self.port: str | None = None

    def candidates(self) -> list[str]:
        if self.requested.upper() != "AUTO":
            return [self.requested]
        # Bluetooth SPP ports (including localized Windows descriptions) have no USB VID.
        usb_ports = (p for p in list_ports.comports() if p.vid is not None)
        esp_vendors = {0x303A, 0x10C4, 0x1A86, 0x0403}
        ordered = sorted(usb_ports, key=lambda p: (
            (p.vid, p.pid) != (0x1A86, 0x55D3), p.vid not in esp_vendors, p.device))
        return [p.device for p in ordered]

    @staticmethod
    def offline_telemetry() -> Esp32Telemetry:
        return Esp32Telemetry(event="HEARTBEAT", presence=True, dist_cm=48.5, lux=420,
                              light_level="BRIGHT", vol=70, tap_action="none")

    def _open(self, name: str):
        handle = serial.Serial(port=None, baudrate=self.baudrate, timeout=0, write_timeout=0.1)
        handle.dtr = handle.rts = False
        handle.port = name
        handle.open()
        return handle

    async def run(self, receive: Callable[[Esp32Telemetry, str], None],
                  disconnected: Callable[[], None], output: Callable[[], tuple[int, OledStatePayload]]):
        while True:
            try:
                ports = await asyncio.to_thread(self.candidates)
            except (OSError, serial.SerialException):
                ports = []
            for name in ports:
                handle = None
                try:
                    handle = self._open(name)
                    buffer = bytearray()
                    last_rx = monotonic()
                    next_tx, sent_revision = 0.0, -1
                    sent_prefs = None
                    while monotonic() - last_rx < 2.5:
                        buffer.extend(handle.read(min(handle.in_waiting, 8192)))
                        while b"\n" in buffer:
                            line, _, rest = buffer.partition(b"\n")
                            buffer = bytearray(rest)
                            try:
                                frame = Esp32Telemetry.model_validate_json(bytes(line))
                            except ValidationError:
                                continue  # Ignore REPL banners and incomplete boot output.
                            self.port, last_rx = name, monotonic()
                            receive(frame, name)
                        if len(buffer) > 8192:
                            buffer.clear()
                        if self.port:
                            revision, oled = output()
                        if self.port and (monotonic() >= next_tx or revision != sent_revision):
                            if sent_revision == revision:
                                oled = oled.model_copy(update={"one_shot_anim": "none"})
                            if oled.save_prefs == sent_prefs:
                                oled = oled.model_copy(update={"save_prefs": None})
                            # ASCII escaping also works on MicroPython ports exposing a text-only REPL stream.
                            data = json.dumps(oled.model_dump(mode="json"), ensure_ascii=True,
                                              separators=(",", ":")).encode("ascii") + b"\n"
                            prefs_on_wire = oled.save_prefs
                            await asyncio.to_thread(handle.write, data)
                            if prefs_on_wire is not None:
                                sent_prefs = prefs_on_wire
                            sent_revision, next_tx = revision, monotonic() + 1 / 12
                        await asyncio.sleep(0.008)
                except (OSError, serial.SerialException):
                    pass  # Thonny may own the port. Mock and WebSocket remain usable.
                finally:
                    if handle:
                        with suppress(OSError, serial.SerialException):
                            handle.close()
                    if self.port:
                        self.port = None
                        disconnected()
            await asyncio.sleep(4)
