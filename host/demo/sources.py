"""Line sources feeding the dashboard: a live serial port or a replayed log."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

from host.demo.state import DemoState
from host.logformat import Event, LogParser, Sample

# Real time of one benchmark step (all three protocols for one seq) in the demo firmware.
# 1.2 s / speed 20 -> 1000 legacy samples in about 60 s.
SECONDS_PER_SEQ = 1.2
DEFAULT_SPEED = 20.0
BAUD = 115200


class Feeder:
    """Parses raw lines, updates the state and optionally tees them to a log file."""

    def __init__(
        self, state: DemoState, simulate_host: bool = False, log_file: IO[str] | None = None
    ) -> None:
        self.state = state
        self.simulate_host = simulate_host
        self.log_file = log_file
        self.parser = LogParser()
        self.sample_count = 0
        self.listeners: list[Callable[[Event], None]] = []

    def feed_line(self, line: str) -> list:
        line = line.rstrip("\r\n")
        if self.log_file is not None:
            try:
                self.log_file.write(line + "\n")
                self.log_file.flush()
            except (OSError, ValueError):
                self.log_file = None
        events = self.parser.feed(line)
        for event in events:
            self.sample_count += isinstance(event, Sample)
            self.state.apply(event, self.simulate_host)
            for listener in self.listeners:
                listener(event)
        return events


def default_replay_file(root: Path) -> Path:
    for rel in ("data/legacy-2026-11-20/serial.log", "serial.log"):
        if (root / rel).is_file():
            return root / rel
    return root / "data/legacy-2026-11-20/serial.log"


def run_replay(feeder: Feeder, path: Path, speed: float, loop: bool, stop: threading.Event) -> None:
    """Feed `path` line by line, sleeping so each sample takes SECONDS_PER_SEQ/3/speed."""
    delay = SECONDS_PER_SEQ / 3 / max(speed, 1e-3)
    feeder.state.set_link("connected", "replay started")
    while not stop.is_set():
        deadline = time.monotonic()
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if stop.is_set():
                    return
                if any(isinstance(e, Sample) for e in feeder.feed_line(line)):
                    deadline += delay
                    wait = deadline - time.monotonic()
                    if wait > 0 and stop.wait(wait):
                        return
                    if wait < -1:  # we fell far behind (very high speed): do not burst
                        deadline = time.monotonic()
        if not loop:
            feeder.state.set_link("finished", "replay finished")
            return
        feeder.state.reset()
        feeder.state.note("info", "replay restarted (loop)")


def serial_lines(port: str, stop: threading.Event) -> Iterator[str]:
    """Yield decoded lines from an already-open-able port until `stop`; raises on drop."""
    import serial

    with serial.Serial(port, BAUD, timeout=0.5) as ser:
        buf = b""
        while not stop.is_set():
            chunk = ser.read(ser.in_waiting or 1)
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                yield raw.decode("utf-8", errors="replace")


def open_check(port: str) -> None:
    """Open the port once to fail early with an actionable message."""
    import serial

    try:
        serial.Serial(port, BAUD, timeout=0.5).close()
    except serial.SerialException as exc:
        text = str(exc)
        if (
            "busy" in text.lower()
            or "Permission" in text
            or "Errno 13" in text
            or "Errno 16" in text
        ):
            raise SystemExit(
                f"Cannot open {port}: {text}\n"
                "Another program is using the port (PlatformIO serial monitor, minicom, another "
                "demo). Close it and retry; on Linux also check that your user is in the "
                "'dialout' group."
            ) from exc
        raise SystemExit(f"Cannot open {port}: {text}") from exc


def run_serial(feeder: Feeder, port_getter, stop: threading.Event) -> None:
    """Read forever; on any serial error show 'reconnecting' and retry every second."""
    import serial

    first = True
    while not stop.is_set():
        try:
            port = port_getter()
            feeder.state.set_link("connected", f"serial connected on {port}")
            for line in serial_lines(port, stop):
                feeder.feed_line(line)
            return
        except (serial.SerialException, OSError, RuntimeError) as exc:
            feeder.state.set_link(
                "reconnecting", "serial lost, reconnecting" if not first else None
            )
            feeder.state.note("warn", f"serial: {str(exc)[:90]}")
            first = False
            if stop.wait(1.0):
                return
