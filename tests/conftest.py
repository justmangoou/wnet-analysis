from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LEGACY = ROOT / "data" / "legacy-2026-11-20"

FIXTURE_LOG = """\
boot garbage
[BOOT] mode=bench fw=2.0 cycles=2 burst=2 gap_ms=25 cycle_gap_ms=1000 host=192.168.1.5
[WIFI] channel=6 RSSI=-61 dBm ip=192.168.1.77 bssid=AA:BB:CC:DD:EE:FF ssid=My Net 2.4Ghz
[HTTP] seq=1 POST http://192.168.1.5:8080/telemetry status=204 bytes=51 result=ok
[HTTP] seq=1 RTT=100000 us (100.000 ms)
[MQTT] seq=1 PUBLISH 192.168.1.5:1883 topic=benchmark/telemetry bytes=51 result=ok
[MQTT] seq=1 RTT=2000 us (2.000 ms) PUBACK
[CoAP] seq=1 PUT 192.168.1.5:5683/telemetry message_id=1 RTT=30000 us (30.000 ms)
[HTTP] seq=2 POST http://192.168.1.5:8080/telemetry status=0 bytes=51 result=failed
[HTTP] seq=2 RTT=5000000 us (5000.000 ms)
[MQTT] seq=2 RTT=4000 us (4.000 ms) PUBACK
[CoAP] seq=2 PUT 192.168.1.5:5683/telemetry message_id=2 RTT=0 us (0.000 ms)
[HTTP] seq=3 POST http://192.168.1.5:8080/telemetry status=204 bytes=51 result=ok
[HTTP] seq=3 RTT=200000 us (200.000 ms)
[MQTT] seq=3 not connected host=192.168.1.5:1883
[CoAP] seq=3 PUT 192.168.1.5:5683/telemetry message_id=3 RTT=50000 us (50.000 ms)
[HTTP] seq=4 POST http://192.168.1.5:8080/telemetry status=204 bytes=51 result=ok
[HTTP] seq=4 RTT=300000 us (300.000 ms)
[MQTT] seq=4 RTT=6000 us (6.000 ms) PUBACK
[CoAP] seq=4 PUT 192.168.1.5:5683/telemetry message_id=4 RTT=70000 us (70.000 ms)
[DONE] samples=4 seq_first=1 seq_last=4
"""


@pytest.fixture
def fixture_log(tmp_path: Path) -> Path:
    path = tmp_path / "serial.log"
    path.write_text(FIXTURE_LOG, encoding="utf-8")
    return path
