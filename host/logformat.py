"""Parser for the ESP32 serial log. The single source of truth for the line format.

Every tool (offline analysis, live demo, replay) parses ESP32 output through this
module, so a format change is made here and nowhere else. See docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

PROTOCOLS = ("HTTP", "MQTT", "CoAP")


@dataclass(frozen=True)
class Sample:
    """One protocol round trip as measured on the ESP32."""

    protocol: str
    seq: int
    rtt_ms: float | None  # None when the attempt failed
    ok: bool
    line_no: int = 0


@dataclass(frozen=True)
class WifiInfo:
    rssi_dbm: int | None = None
    channel: int | None = None
    ip: str | None = None
    bssid: str | None = None
    ssid: str | None = None


@dataclass(frozen=True)
class Boot:
    mode: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Done:
    samples: int


Event = Sample | WifiInfo | Boot | Done

_RTT = re.compile(
    r"^\[(?P<protocol>HTTP|MQTT|CoAP)\]\s+seq=(?P<seq>\d+)\b.*?"
    r"(?:RTT|latency)=(?P<us>\d+)\s+us"
)
_HTTP_RESULT = re.compile(r"^\[HTTP\]\s+seq=(?P<seq>\d+)\s+POST\b.*\bresult=(?P<result>ok|failed)")
_MQTT_DOWN = re.compile(r"^\[MQTT\]\s+seq=(?P<seq>\d+)\s+not connected")
_WIFI = re.compile(r"^\[WIFI\]\s+(?P<rest>.*)$")
_BOOT = re.compile(r"^\[BOOT\]\s+(?P<rest>.*)$")
_DONE = re.compile(r"^\[DONE\]\s+samples=(?P<n>\d+)")
_KV = re.compile(r"(\w+)=(\S+)")


def _wifi(rest: str) -> WifiInfo:
    # ssid may contain spaces, so it is always printed last and takes the remainder.
    ssid = None
    if m := re.search(r"(?:^|\s)ssid=(.*)$", rest):
        rest, ssid = rest[: m.start()], m[1].strip() or None
    kv = dict(_KV.findall(rest))
    rssi = kv.get("RSSI")
    channel = kv.get("channel")
    return WifiInfo(
        rssi_dbm=int(rssi) if rssi and rssi.lstrip("-").isdigit() else None,
        channel=int(channel) if channel and channel.isdigit() else None,
        ip=kv.get("ip"),
        bssid=kv.get("bssid"),
        ssid=ssid,
    )


def parse_line(line: str, line_no: int = 0) -> Event | None:
    """Parse one line without context. HTTP failures need LogParser (two-line event)."""
    line = line.strip()
    if m := _RTT.search(line):
        us = int(m["us"])
        ok = us > 0
        return Sample(m["protocol"], int(m["seq"]), us / 1000 if ok else None, ok, line_no)
    if m := _MQTT_DOWN.search(line):
        return Sample("MQTT", int(m["seq"]), None, False, line_no)
    if m := _WIFI.search(line):
        return _wifi(m["rest"])
    if m := _BOOT.search(line):
        kv = dict(_KV.findall(m["rest"]))
        return Boot(kv.pop("mode", "unknown"), kv)
    if m := _DONE.search(line):
        return Done(int(m["n"]))
    return None


class LogParser:
    """Stateful parser: folds `[HTTP] ... result=failed` into the following RTT line."""

    def __init__(self) -> None:
        self._http_failed: set[int] = set()
        self._line_no = 0

    def feed(self, line: str) -> list[Event]:
        self._line_no += 1
        if m := _HTTP_RESULT.search(line.strip()):
            if m["result"] == "failed":
                self._http_failed.add(int(m["seq"]))
            return []
        event = parse_line(line, self._line_no)
        if event is None:
            return []
        if (
            isinstance(event, Sample)
            and event.protocol == "HTTP"
            and event.seq in self._http_failed
        ):
            self._http_failed.discard(event.seq)
            event = Sample("HTTP", event.seq, None, False, event.line_no)
        return [event]


def parse_lines(lines: Iterable[str]) -> list[Event]:
    parser = LogParser()
    return [event for line in lines for event in parser.feed(line)]
