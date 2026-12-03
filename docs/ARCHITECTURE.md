# Architecture

How the pieces fit together, which contracts hold them together, and how to extend them.
For usage see [HOWTO.md](HOWTO.md). For the presentation see [DEMO.md](DEMO.md).

## Data flow

```
                    firmware/ (ESP32)
   sample JSON -> HTTP | MQTT | CoAP (order shuffled) -> RTT via micros()
        |                         |
        | Wi-Fi 2.4 GHz           | USB serial, 115200 baud
        v                         v
  +-------------+          serial.log  (text lines, see contract below)
  | laptop      |                |
  | receivers   |                v
  | HTTP 8080   |        host/logformat.py   <-- the ONLY parser
  | MQTT 1883   |           |         |         |
  | CoAP 5683   |           v         v         v
  +------+------+     analyze_rtt   demo/    serial_reader
         |            (CSV, PNG)  dashboard  (live read, stops at [DONE])
         v                 |
  dumpcap (BPF: ports      |
  8080/1883/5683)          |
         |                 |
         v                 |
  capture.pcapng           |
         |                 |
         v                 v
  analyze_wire (tshark)  rtt_summary.csv, rtt_audit.csv, figures/
         |                 |
         v                 v
  wire_summary.csv    --> export_report.py --> results.json (+ meta.json)
                                                   |
                                  copy (report cmd) v
                                   report/results.json + report/assets/*.png
                                                   |
                                                   v
                                     report/ieee.typ  -->  ieee.pdf
```

Two independent sources of truth are combined on purpose:

- **RTT and success/failure** come from the ESP32's own log. It is the only place where
  start and stop of a round trip are on one clock.
- **Wire bytes and loss** come from the packet capture. It does not trust the ESP32
  or the receiver applications.

## Serial log line format (contract)

Defined and parsed only in `host/logformat.py`. The firmware (`firmware/src/*.cpp`) prints
it. Change the format in both places and in the tests. Lines that match nothing are ignored
(boot ROM garbage, `[MQTT] connected`, `[CoAP] response code=68`).

| Line | Printed by | Parsed into | Notes |
|------|-----------|-------------|-------|
| `[BOOT] mode=bench fw=2.0 cycles=100 burst=10 gap_ms=25 cycle_gap_ms=1000 host=192.168.1.5` | `main.cpp`, once after Wi-Fi | `Boot(mode, fields)` | demo: `mode=demo fw=2.0 interval_ms=1000 host=...`. Fields are `key=value` pairs. |
| `[WIFI] channel=6 RSSI=-61 dBm ip=192.168.1.77 bssid=AA:BB:CC:DD:EE:FF ssid=My Net 2.4Ghz` | `wifi_link.cpp`, at boot | `WifiInfo` | `ssid` is last and may contain spaces. |
| `[WIFI] RSSI=-58 dBm` | `wifi_link.cpp` | `WifiInfo(rssi_dbm)` | bench: after each burst. demo: every 10 samples. |
| `[HTTP] seq=7 POST http://H:8080/telemetry status=204 bytes=51 result=ok` | `http.cpp` | remembered; `result=failed` marks the seq as failed | First of two lines. Not a sample on its own. |
| `[HTTP] seq=7 RTT=21400 us (21.400 ms)` | `http.cpp` | `Sample("HTTP", 7, 21.4, ok)` | Becomes `ok=False` if the previous line said `result=failed`. |
| `[MQTT] seq=7 PUBLISH H:1883 topic=T bytes=51 result=ok` | `mqtt.cpp` | ignored | Informational. |
| `[MQTT] seq=7 RTT=6800 us (6.800 ms) PUBACK` | `mqtt.cpp` | `Sample("MQTT", 7, 6.8, ok)` | RTT = publish until `PUBACK` event. |
| `[MQTT] seq=7 not connected host=H:1883` | `mqtt.cpp` | `Sample("MQTT", 7, None, False)` | No RTT line follows. |
| `[CoAP] seq=7 PUT H:5683/telemetry message_id=44021 RTT=33000 us (33.000 ms)` | `coap.cpp` | `Sample("CoAP", 7, 33.0, ok)` | `RTT=0` means timeout (2 s) and is a failure. |
| `[DONE] samples=1000 seq_first=1 seq_last=1000` | `main.cpp` (bench only) | `Done(samples)` | Stops the live reader. |

General rules:

- A sample line matches `^\[(HTTP|MQTT|CoAP)\] seq=N ... (RTT|latency)=<n> us`.
  `latency=` is the legacy form (old firmware, QoS 0: `publish-call latency=...`).
- RTT of 0 us is always a failure. RTT is stored in ms (`us / 1000`).
- The HTTP failure rule needs state, so use `LogParser` (stateful), not `parse_line`.
- All three give up after 2 s (HTTP: `setConnectTimeout`/`setTimeout`, MQTT: PUBACK wait,
  CoAP: response wait), so failures are counted the same way.
- `coap-simple` sends CON messages but never retransmits them, so `firmware/src/coap.cpp`
  does it (RFC 7252 section 4.2): same message ID, resend after 250, 500 and 1000 ms
  (`COAP_ACK_TIMEOUT_MS`, `COAP_MAX_RETRANSMIT` in `main.h`), all inside the 2 s budget.
  The CoAP log line ends with `retx=N`. RTT counts from the first transmission, like
  TCP's retransmission delay counts in HTTP and MQTT. The RFC's default ACK_TIMEOUT of
  2 to 3 s is shortened so retransmissions fit in the 2 s budget.

## Run directory layout

Created by `host/run_benchmark.py` under `data/runs/<YYYYMMDD-HHMMSS>/`.
`data/runs/latest` points to the newest (symlink; where symlinks are not allowed, the text
file `data/runs/LATEST` holds the folder name). Runs are git-ignored.

```
data/runs/20261128-210500/
├── serial.log          raw ESP32 output (live run, or copied by --from-log)
├── capture.pcapng      dumpcap output (absent with --no-capture)
├── receivers.log       host-side "<time> <protocol> RX seq=N" (live runs only)
├── meta.json           id, date, label, git_rev, config, wifi, esp_ip, host_ip, iface,
│                       serial_port, start, end, stop_reason, receiver_counts, boot
├── rtt_audit.csv       Log_Line, Protocol, Sequence_No, RTT_us, RTT_ms, Status
├── rtt_summary.csv     Mean, Median, Min, P95, P99, Max, Standard_Deviation, Samples,
│                       Sent, Failed, Loss_Pct   (index: Protocol)
├── wire_summary.csv    Sent, Delivered, Missing, Duplicates, Payload_B, Wire_B_per_msg,
│                       Overhead_B, Overhead_x, Frames_per_msg, Retransmitted_frames,
│                       Total_frames, Total_bytes   (index: Protocol)
├── results.json        merged result for the report (schema below)
└── figures/            rtt_mean, rtt_distribution, rtt_by_sequence,
                        wire_bytes_per_message, frames_per_message, packet_drop_rate (.png)
```

## `results.json` schema

Built by `host/export_report.py` (`build_results`), read by `report/ieee.typ`. Before any
run, `report/results.json` is `{"run": null, "protocols": null}` and the paper shows
placeholders.

```json
{
  "run": {
    "id": "20261128-210500",
    "date": "2026-11-28",
    "label": "ch6 baseline",
    "esp_ip": "192.168.1.77",
    "host_ip": "192.168.1.23",
    "wifi": { "channel": 6, "rssi_dbm": -58, "ssid": "UET-Wifi-T1 2.4Ghz" },
    "config": { "warmup": 1, "cycles": 100, "burst": 10, "gap_ms": 25, "cycle_gap_ms": 1000 },
    "samples_per_protocol": 1000
  },
  "protocols": {
    "HTTP": {
      "rtt_ms": { "mean": 0.0, "median": 0.0, "p95": 0.0, "p99": 0.0,
                  "min": 0.0, "max": 0.0, "std": 0.0, "n": 0 },
      "esp_sent": 0,
      "esp_ok": 0,
      "esp_failed": 0,
      "wire": {
        "delivered": 0, "missing": 0, "loss_pct": 0.0, "duplicates": 0,
        "payload_b": 0.0, "wire_b_per_msg": 0.0, "overhead_b": 0.0,
        "overhead_x": 0.0, "frames_per_msg": 0.0, "retx_frames": 0
      }
    },
    "MQTT": { "...": "same shape" },
    "CoAP": { "...": "same shape" }
  }
}
```

- `wire` is `null` for runs without a capture.
- `rtt_ms` statistics only cover successful samples after the warm-up. `esp_sent`,
  `esp_ok`, `esp_failed` are counted over the same (post-warm-up) samples.
- `wire` counts the whole capture (warm-up included). `loss_pct = missing / sent * 100`
  where `missing` are sequence numbers never seen on the wire.
- `overhead_x = (wire_b_per_msg - payload_b) / payload_b`.
- Numbers are rounded to 2 decimals. `null` means not available.

## Module responsibilities

| Path | Responsibility |
|------|---------------|
| `run.sh`, `run.bat` | Entry points: call `python -m host <command>` with the venv Python. |
| `setup.sh`, `setup.bat` | Create `.venv`, install dependencies, create `.env`. |
| `host/cli.py` | Command dispatcher: `build`, `flash`, `broker`, `bench`, `report`, `demo`, ... |
| `host/doctor.py` | Environment checks with fix hints. |
| `host/config.py` | `.env` parsing, `Settings`, LAN IP, default interface, serial port discovery, run directories (`latest`/`LATEST`). |
| `host/logformat.py` | The only parser of the serial log (`Sample`, `WifiInfo`, `Boot`, `Done`, `LogParser`). |
| `host/serial_reader.py` | Read the serial port until `[DONE]`/timeout/Ctrl+C, reset the board, reconnect on USB drop, save the log. |
| `host/receivers.py` | HTTP (stdlib, HTTP/1.1 keep-alive, 204; counts TCP connections so `bench` can verify keep-alive), MQTT subscriber (paho), CoAP server (aiocoap, 2.04). |
| `host/run_benchmark.py` | Preflight, receivers, `dumpcap`, serial, analysis, export; also `--from-log` re-analysis. |
| `host/analyze_rtt.py` | Log to `rtt_audit.csv`, `rtt_summary.csv`, three RTT figures. |
| `host/analyze_wire.py` | pcap via `tshark` to `wire_summary.csv` and three wire figures. |
| `host/export_report.py` | CSV and meta to `results.json`; with `--to-report` copy results and figures into `report/`. |
| `host/demo/` | Terminal dashboard: `sources.py` (serial or replay), `state.py` (statistics), `render.py` (rich layout), `__main__.py` (keys, plain mode). |
| `firmware/src/main.cpp` | Setup, bench/demo loops, block-shuffled protocol order, `[BOOT]`/`[DONE]`. |
| `firmware/src/wifi_link.cpp` | Join Wi-Fi, modem sleep off, `[WIFI]` lines. |
| `firmware/src/{http,mqtt,coap}.cpp` | One sender per protocol with the RTT measurement and log lines. |
| `firmware/src/payload.cpp` | The JSON sample (`seq`, `ts`, `temp`, `humid`). |
| `firmware/include/main.h` | Macro defaults and the `Config` struct. |
| `firmware/pio_env.py` | PlatformIO pre-build script: `.env` to `-D` macros, HOST_IP auto-detect. |
| `config/mosquitto.conf` | Broker: port 1883, anonymous, no persistence, verbose log. |
| `report/ieee.typ` | The paper; reads `results.json` and `assets/*.png`. |
| `data/legacy-2026-11-20/` | Archived first campaign, used as regression fixture and replay source. |

Configuration flows from `.env` (precedence: real environment, `.env`, `.env.example`).
The host reads it through `host/config.py`; the firmware gets it as compile-time macros
through `firmware/pio_env.py`.

## How to add a 4th protocol

Example: add `AMQP` or `HTTPS`. Work through this list in order and run `./run.sh check` at the end.

1. **Firmware.**
   - Add `firmware/src/<proto>.cpp` with `bool send_<proto>(uint32_t seq, const char* payload, ...)`.
     Measure RTT with `micros()` from the send call until the application-level response.
     Use a 2 s timeout.
   - Print exactly the contract lines: `[<PROTO>] seq=N ... RTT=<us> us (<ms> ms)`;
     `RTT=0` on failure.
   - Declare it in `firmware/include/protocols.h`, add setup if needed, and add a
     third-to-fourth case in `send_sample()` in `main.cpp`. Extend `kOrders` and change
     `% 3` / `i < 3` to `% 4` / `i < 4`.
   - Add a port macro to `main.h` and `.env.example` (and `INT_KEYS` in `firmware/pio_env.py`
     and `Settings` in `host/config.py`). Add any library to `lib_deps` in `firmware/platformio.ini`.
2. **Host receiver.** Add a receiver in `host/receivers.py`, call `emit("<PROTO>", payload)`
   for every sample, and start/stop it in `start_receivers`/`Receivers.stop`.
   Open the new port in the firewall docs ([HOWTO section 4](HOWTO.md#4-network-checklist)),
   in the `BPF` filter in `host/run_benchmark.py`, and in the preflight checks.
3. **Log parsing.** Add the name to `PROTOCOLS` in `host/logformat.py` and to the regular
   expressions (`_RTT` alternatives). Add the line format to the table above.
4. **Analysis.**
   - `host/analyze_rtt.py`: add a colour in `COLORS`; `ORDER` follows `PROTOCOLS`.
   - `host/analyze_wire.py`: add the port to `PORTS` and the name to `ORDER`.
   - `host/export_report.py` follows `PROTOCOLS` automatically.
5. **Demo.** In `host/demo/render.py` add the colour to `COLORS` and check the layouts
   (three panels become four: the full layout uses `split_row` over `PROTOS`, the compact
   one lists rows). Add a reference wire value in `host/demo/state.py` (`LEGACY_WIRE_BYTES`).
6. **Report.** In `report/ieee.typ` extend the protocol list `P` and the tables, and keep
   the paper at 6 pages.
7. **Tests.** Add a log fixture line to `tests/conftest.py`, a parsing test to
   `tests/test_logformat.py`, a receiver test to `tests/test_receivers.py`. Update the
   assertions that count protocols (`tests/test_export_report.py`, `tests/test_demo_state.py`).
   The legacy regression test must still pass unchanged (the legacy log has three protocols).
8. **Docs.** Update the diagrams and tables in this file, the README, and the
   methodology table in HOWTO.

## Testing strategy

All tests run without hardware, Wi-Fi or a broker (`./run.sh test`).

| Layer | Tests | What they protect |
|-------|-------|-------------------|
| Parser | `tests/test_logformat.py` | Every line type, failure rules (RTT 0, `not connected`, HTTP `failed`), legacy `latency=` form, SSIDs with spaces. |
| Statistics | `tests/test_analyze_rtt.py` | Summary numbers on a small fixed log, warm-up handling, output files, empty log error. |
| Export | `tests/test_export_report.py` | `results.json` schema; `--to-report` copies files. |
| Receivers | `tests/test_receivers.py` | Real HTTP POST and CoAP PUT against the in-process receivers on free ports; broker down does not block start-up; clear error when a port is taken. |
| Config | `tests/test_config.py` | `.env` parsing (quotes, comments) and override order. |
| Dashboard | `tests/test_demo_state.py` | Aggregator, reset, percentile, replay pacing and stop, rendering in wide, small and empty cases (no terminal needed). |
| Regression | `tests/test_legacy_regression.py` | The archived 2026-11-20 data must keep giving the published numbers (mean/median RTT, 999/1000 HTTP, 9 CoAP failures, wire bytes 1139.13 / 216.82 / 170.17, 340 retransmitted frames). Wire part is skipped when `tshark` is missing. |

Not covered by automated tests (checked by hand with `doctor`, `bench` and the demo):
the firmware itself, `dumpcap`, the serial port, the real Mosquitto broker.
The firmware is at least compiled by CI (`pio run -e bench -e demo`).

CI (`.github/workflows/ci.yml`) runs three jobs on every push: Python lint and tests, a
firmware build of both environments, and a Typst compile of the report. Locally,
`./run.sh check` runs lint, tests, both firmware builds and the PDF build in one go.
