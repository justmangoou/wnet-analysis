"""Tests for the terminal demo: aggregator, replay pacing, rendering."""

from __future__ import annotations

import threading
import time

from rich.console import Console

from host.demo import sources
from host.demo.render import build
from host.demo.state import DemoState, percentile

LOG = """\
[BOOT] mode=demo fw=2.0 interval_ms=1000 host=192.168.1.5
[WIFI] channel=6 RSSI=-61 dBm ip=192.168.1.77 bssid=AA:BB:CC:DD:EE:FF ssid=Lab Wifi
noise from the bootloader
[HTTP] seq=1 POST http://192.168.1.5:8080/telemetry status=204 bytes=51 result=ok
[HTTP] seq=1 RTT=40000 us (40.000 ms)
[MQTT] seq=1 PUBLISH 192.168.1.5:1883 topic=t bytes=51 result=ok
[MQTT] seq=1 RTT=2000 us (2.000 ms) PUBACK
[CoAP] seq=1 PUT 192.168.1.5:5683/telemetry message_id=1 RTT=10000 us (10.000 ms)
[HTTP] seq=2 POST http://192.168.1.5:8080/telemetry status=0 bytes=51 result=failed
[HTTP] seq=2 RTT=3000000 us (3000.000 ms)
[MQTT] seq=2 RTT=4000 us (4.000 ms) PUBACK
[CoAP] seq=2 PUT 192.168.1.5:5683/telemetry message_id=2 RTT=0 us (0.000 ms)
[WIFI] RSSI=-70 dBm
[DONE] samples=6 seq_first=1 seq_last=2
"""


def run(state: DemoState, text: str, simulate_host: bool = False) -> sources.Feeder:
    feeder = sources.Feeder(state, simulate_host=simulate_host)
    for line in text.splitlines():
        feeder.feed_line(line)
    return feeder


def test_aggregator_counts_and_stats() -> None:
    state = DemoState("replay", "t", receivers=True)
    run(state, LOG, simulate_host=True)
    snap = state.snapshot()
    http, mqtt, coap = (snap["protocols"][p] for p in ("HTTP", "MQTT", "CoAP"))
    assert (http["sent"], http["ok"], http["failed"]) == (2, 1, 1)
    assert (coap["sent"], coap["ok"], coap["failed"]) == (2, 1, 1)
    assert mqtt["median"] == 3.0 and mqtt["mean"] == 3.0 and mqtt["last"] == 4.0
    assert http["host_received"] == 1  # simulated: host got what the ESP32 saw succeed
    assert http["success_pct"] == 50.0
    assert snap["seq"] == 2 and snap["done"] is True
    assert snap["wifi"]["channel"] == 6 and snap["wifi"]["rssi"] == -70
    assert snap["rssi_history"] == [-61, -70]
    assert http["window"] == [[1, 40.0], [2, None]]
    kinds = [e["kind"] for e in snap["events"]]
    assert "boot" in kinds and "done" in kinds and kinds.count("fail") == 2


def test_reset_and_host_received() -> None:
    state = DemoState("live", "x", receivers=True)
    run(state, LOG)
    state.host_received("MQTT")
    assert state.snapshot()["protocols"]["MQTT"]["host_received"] == 1
    state.reset()
    snap = state.snapshot()
    assert snap["protocols"]["HTTP"]["sent"] == 0 and snap["seq"] == 0
    assert snap["protocols"]["MQTT"]["median"] is None


def test_percentile_and_window_limit() -> None:
    assert percentile([], 50) is None
    assert percentile([1, 2, 3, 4], 50) == 2.5
    state = DemoState()
    feeder = sources.Feeder(state)
    for i in range(1, 101):
        feeder.feed_line(f"[MQTT] seq={i} RTT={i * 1000} us ({i}.000 ms) PUBACK")
    mq = state.snapshot()["protocols"]["MQTT"]
    assert len(mq["window"]) == 60 and mq["window"][0][0] == 41
    assert mq["p95"] > 94 and mq["sent"] == 100


def test_replay_runs_fast_and_finishes(tmp_path) -> None:
    path = tmp_path / "serial.log"
    path.write_text(LOG * 100, encoding="utf-8")
    state = DemoState()
    feeder = sources.Feeder(state, simulate_host=True)
    started = time.monotonic()
    sources.run_replay(feeder, path, speed=1000, loop=False, stop=threading.Event())
    assert time.monotonic() - started < 2
    snap = state.snapshot()
    assert snap["protocols"]["HTTP"]["sent"] == 200 and snap["link"] == "finished"


def test_replay_pacing_and_stop(tmp_path) -> None:
    path = tmp_path / "serial.log"
    path.write_text(LOG * 50, encoding="utf-8")  # 300 samples
    state = DemoState()
    stop = threading.Event()
    feeder = sources.Feeder(state)
    # 0.4 s / 100 per sample = 4 ms -> 300 samples take ~1.2 s
    t = threading.Thread(target=sources.run_replay, args=(feeder, path, 100.0, True, stop))
    t.start()
    time.sleep(0.5)
    n = sum(p["sent"] for p in state.snapshot()["protocols"].values())
    assert 30 < n < 250
    stop.set()
    t.join(2)
    assert not t.is_alive()


def test_render_smoke_wide_and_small() -> None:
    state = DemoState("replay", "t", receivers=True)
    run(state, LOG, simulate_host=True)
    for width, height in ((160, 45), (120, 32), (80, 24)):
        console = Console(record=True, width=width, height=height, force_terminal=True)
        console.print(build(state.snapshot(), width, height))
        text = console.export_text()
        assert "HTTP" in text and "MQTT" in text and "CoAP" in text
        assert "REPLAY" in text and "1139" in text  # legacy reference bytes
    assert "█" in text or "40" in text


def test_render_empty_state() -> None:
    console = Console(record=True, width=160, height=45)
    console.print(build(DemoState("live").snapshot(), 160, 45, paused=True))
    assert "PAUSED" in console.export_text()
