"""Reusable live reader for the ESP32 serial console (reconnects when USB drops)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

from host.logformat import Done, LogParser


def reset_device(device) -> None:
    """Pulse RTS (wired to EN on common ESP32 dev boards) to restart the firmware."""
    device.dtr = False
    device.rts = True
    time.sleep(0.1)
    device.rts = False


def read_serial_until_done(
    port: str,
    baud: int = 115200,
    on_line: Callable[[str], bool | None] | None = None,
    reset: bool = False,
    timeout_s: float | None = None,
    save_to: Path | None = None,
    stop_event: threading.Event | None = None,
) -> tuple[list[str], str]:
    """Read lines from `port` until one of the stop conditions is met.

    Stops when the firmware prints `[DONE]`, `on_line(line)` returns True, `stop_event` is set,
    `timeout_s` elapses or Ctrl+C is pressed. Returns (lines, reason) with reason in
    {"done", "callback", "stopped", "timeout", "interrupted"}. Raises RuntimeError if the port
    cannot be opened at all.
    """
    import serial

    lines: list[str] = []
    parser = LogParser()
    device = None
    deadline = time.monotonic() + timeout_s if timeout_s else None
    log_file = save_to.open("w", encoding="utf-8") if save_to else None
    reason = "interrupted"
    opened_once = False
    started = time.monotonic()
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                reason = "stopped"
                break
            if deadline is not None and time.monotonic() > deadline:
                reason = "timeout"
                break
            try:
                if device is None:
                    device = serial.Serial(port, baud, timeout=0.5)
                    opened_once = True
                    if reset:
                        reset_device(device)
                        reset = False
                raw = device.readline()
            except (serial.SerialException, OSError) as exc:
                # USB-serial chips drop out briefly when the ESP32 resets; reopen.
                if device is not None:
                    device.close()
                    device = None
                elif not opened_once and time.monotonic() - started > 5:
                    raise RuntimeError(
                        f"Cannot open {port}: {exc}. Is another program (pio monitor?) using it, "
                        "and are you in the `dialout`/`uucp` group?"
                    ) from exc
                time.sleep(0.5)
                continue
            line = raw.decode("utf-8", errors="replace").rstrip()
            if not line:
                continue
            lines.append(line)
            if log_file:
                log_file.write(line + "\n")
                log_file.flush()
            if on_line is not None and on_line(line):
                reason = "callback"
                break
            if any(isinstance(e, Done) for e in parser.feed(line)):
                reason = "done"
                break
    except KeyboardInterrupt:
        reason = "interrupted"
    finally:
        if log_file:
            log_file.close()
        if device is not None:
            device.close()
    return lines, reason
