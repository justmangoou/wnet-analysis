"""Thread-safe aggregator behind the dashboard (`/api/state` and `/events`)."""

from __future__ import annotations

import bisect
import json
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from host.logformat import PROTOCOLS, Boot, Done, Event, Sample, WifiInfo

WINDOW = 60
RSSI_POINTS = 120
EVENT_POINTS = 60
RATE_SECONDS = 5.0

# Used when no results.json exists yet (numbers from the legacy benchmark run).
LEGACY_WIRE_BYTES = {"HTTP": 1139.0, "MQTT": 217.0, "CoAP": 170.0}


def load_reference(root: Path) -> dict[str, Any]:
    """Reference wire bytes per message: newest results.json, else the legacy numbers."""
    for rel in (
        "report/results.json",
        "data/runs/latest/results.json",
    ):
        try:
            data = json.loads((root / rel).read_text(encoding="utf-8"))
            values = {p: float(data["protocols"][p]["wire"]["wire_b_per_msg"]) for p in PROTOCOLS}
            if all(v > 0 for v in values.values()):
                run = data.get("run", {}).get("id", "")
                return {"bytes": values, "label": f"from benchmark run {run}".strip()}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {"bytes": dict(LEGACY_WIRE_BYTES), "label": "from last benchmark run"}


def percentile(sorted_values: list[float], q: float) -> float | None:
    """Linear-interpolated percentile (q in 0..100) of an already sorted list."""
    if not sorted_values:
        return None
    pos = (len(sorted_values) - 1) * q / 100
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


class _ProtoStats:
    def __init__(self) -> None:
        self.sent = self.ok = self.failed = self.host = 0
        self.window: deque[tuple[int, float | None]] = deque(maxlen=WINDOW)
        self.rtts: list[float] = []  # sorted
        self.total = 0.0
        self.last: float | None = None

    def add(self, sample: Sample) -> None:
        self.sent += 1
        if sample.ok and sample.rtt_ms is not None:
            self.ok += 1
            bisect.insort(self.rtts, sample.rtt_ms)
            self.total += sample.rtt_ms
            self.last = sample.rtt_ms
            self.window.append((sample.seq, sample.rtt_ms))
        else:
            self.failed += 1
            self.window.append((sample.seq, None))

    def snapshot(self) -> dict[str, Any]:
        n = len(self.rtts)
        return {
            "sent": self.sent,
            "ok": self.ok,
            "failed": self.failed,
            "host_received": self.host,
            "success_pct": round(100 * self.ok / self.sent, 2) if self.sent else None,
            "median": percentile(self.rtts, 50),
            "p95": percentile(self.rtts, 95),
            "mean": self.total / n if n else None,
            "last": self.last,
            "window": [[s, r] for s, r in self.window],
        }


class DemoState:
    """All numbers the dashboard shows. Every method is safe to call from any thread."""

    def __init__(
        self,
        mode: str = "replay",
        source: str = "",
        receivers: bool = False,
        reference: dict[str, Any] | None = None,
    ) -> None:
        self.mode = mode
        self.source = source
        self.receivers = receivers
        self.reference = reference or {
            "bytes": dict(LEGACY_WIRE_BYTES),
            "label": "from last benchmark run",
        }
        self._cond = threading.Condition()
        self._version = 0
        self._event_id = 0
        self._reset_locked()
        self.link = "waiting"

    # -- mutation -------------------------------------------------------------------------
    def _reset_locked(self) -> None:
        self._stats = {p: _ProtoStats() for p in PROTOCOLS}
        self._rssi: deque[int] = deque(maxlen=RSSI_POINTS)
        self._events: deque[dict[str, Any]] = deque(maxlen=EVENT_POINTS)
        self._stamps: deque[float] = deque()
        self._started = time.monotonic()
        self._seq = 0
        self._wifi = WifiInfo()
        self._boot: dict[str, Any] | None = None
        self._done = False

    def _bump(self) -> None:
        self._version += 1
        self._cond.notify_all()

    def _note(self, kind: str, text: str) -> None:
        self._event_id += 1
        self._events.append(
            {"id": self._event_id, "t": time.strftime("%H:%M:%S"), "kind": kind, "text": text}
        )

    def reset(self) -> None:
        with self._cond:
            self._reset_locked()
            self._note("info", "statistics reset")
            self._bump()

    def set_link(self, link: str, note: str | None = None) -> None:
        with self._cond:
            if link != self.link and note:
                self._note("warn" if link != "connected" else "info", note)
            self.link = link
            self._bump()

    def note(self, kind: str, text: str) -> None:
        with self._cond:
            self._note(kind, text)
            self._bump()

    def host_received(self, protocol: str) -> None:
        with self._cond:
            if protocol in self._stats:
                self._stats[protocol].host += 1
                self._bump()

    def apply(self, event: Event, simulate_host: bool = False) -> None:
        with self._cond:
            if isinstance(event, Sample):
                self._apply_sample(event, simulate_host)
            elif isinstance(event, WifiInfo):
                self._apply_wifi(event)
            elif isinstance(event, Boot):
                self._boot = {"mode": event.mode, **event.fields}
                self._done = False
                self._note("boot", f"ESP32 booted, mode={event.mode}")
            elif isinstance(event, Done):
                self._done = True
                self._note("done", f"benchmark done, {event.samples} samples")
            self._bump()

    def _apply_sample(self, s: Sample, simulate_host: bool) -> None:
        stats = self._stats.get(s.protocol)
        if stats is None:
            return
        stats.add(s)
        if s.ok and simulate_host:
            stats.host += 1
        self._seq = max(self._seq, s.seq)
        now = time.monotonic()
        self._stamps.append(now)
        while self._stamps and now - self._stamps[0] > RATE_SECONDS:
            self._stamps.popleft()
        if not s.ok:
            self._note("fail", f"{s.protocol} seq {s.seq} failed")

    def _apply_wifi(self, w: WifiInfo) -> None:
        old = self._wifi
        if w.rssi_dbm is not None:
            self._rssi.append(w.rssi_dbm)
        full = w.ip is not None or w.channel is not None
        if full and old.ip is not None:
            self._note("wifi", f"Wi-Fi reconnected, channel {w.channel}, RSSI {w.rssi_dbm} dBm")
        elif full:
            self._note("wifi", f"Wi-Fi connected, channel {w.channel}, RSSI {w.rssi_dbm} dBm")
        self._wifi = WifiInfo(
            rssi_dbm=w.rssi_dbm if w.rssi_dbm is not None else old.rssi_dbm,
            channel=w.channel if w.channel is not None else old.channel,
            ip=w.ip or old.ip,
            bssid=w.bssid or old.bssid,
            ssid=w.ssid or old.ssid,
        )

    # -- reading --------------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        with self._cond:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict[str, Any]:
        now = time.monotonic()
        span = min(RATE_SECONDS, max(now - self._started, 1e-6))
        recent = sum(1 for t in self._stamps if now - t <= RATE_SECONDS)
        w = self._wifi
        return {
            "version": self._version,
            "mode": self.mode,
            "source": self.source,
            "link": self.link,
            "receivers": self.receivers,
            "elapsed": now - self._started,
            "seq": self._seq,
            "rate": recent / span,
            "done": self._done,
            "boot": self._boot,
            "wifi": {"rssi": w.rssi_dbm, "channel": w.channel, "ip": w.ip, "ssid": w.ssid},
            "rssi_history": list(self._rssi),
            "protocols": {p: s.snapshot() for p, s in self._stats.items()},
            "reference": self.reference,
            "events": list(self._events),
        }
