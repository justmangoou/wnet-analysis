# HTTP vs MQTT vs CoAP on ESP32 over Wi-Fi

Final project, course **Mạng không dây (ELT3295 1)**, UET - VNU Hà Nội.

An ESP32 sends the same ~51-byte JSON sensor sample
(`{"seq":1,"ts":...,"temp":25,"humid":60}`) to a laptop on the same 2.4 GHz Wi-Fi
network, once over **HTTP** (`POST /telemetry`, keep-alive, server answers `204`),
once over **MQTT** (QoS 1, broker answers `PUBACK`) and once over **CoAP**
(confirmable `PUT /telemetry`, server answers `2.04`). The protocol order is shuffled in
blocks of six samples, covering all six orders. We measure three things: round-trip time (RTT, measured on the ESP32 with
`micros()`), bytes on the wire per delivered message, and message loss (both from a
packet capture analysed with `tshark`). The goal is a fair, repeatable comparison that
anyone can re-run with one command. The written report is a Vietnamese IEEE two-column
paper whose tables and figures fill in automatically from the measured data.

## How it works

```
 ESP32 (firmware/)                         Laptop (host/)
 +----------------------+   Wi-Fi 2.4GHz   +-------------------------------------+
 | sample every ~25 ms  |  HTTP  :8080 --> | HTTP server        (204)            |
 | HTTP  | MQTT | CoAP  |  MQTT  :1883 --> | Mosquitto broker   (PUBACK)         |
 | order shuffled       |  CoAP  :5683 --> | aiocoap server     (2.04)           |
 | RTT = micros()       |                  | dumpcap  --> capture.pcapng         |
 +----------+-----------+                  +-----------------+-------------------+
            | USB serial 115200                              |
            +--> serial.log --> analyze_rtt -----+           +--> analyze_wire (tshark)
                                                 v                      v
                                          results.json  <-- figures, CSV tables
                                                 v
                                   report/ieee.typ  -->  ieee.pdf
```

## Repository layout

```
.
├── run.sh / run.bat        entry point: ./run.sh <command>   (run.bat <command> on Windows)
├── setup.sh / setup.bat    first-time setup (venv, Python deps, .env)
├── .env.example            copy to .env and edit (Wi-Fi name, ports, run size)
├── firmware/               ESP32 code (PlatformIO, Arduino); envs: bench, demo
│   ├── src/                main, wifi_link, http, mqtt, coap, payload
│   ├── include/
│   └── pio_env.py          turns .env into compiler -D macros, auto-detects HOST_IP
├── host/                   Python tools running on the laptop
│   ├── receivers.py        HTTP + MQTT + CoAP receivers
│   ├── run_benchmark.py    the one-command experiment
│   ├── logformat.py        the only parser of the ESP32 serial log
│   ├── analyze_rtt.py      RTT statistics + figures
│   ├── analyze_wire.py     wire bytes / loss from the pcap
│   ├── export_report.py    builds results.json for the report
│   └── demo/               live terminal dashboard (rich)
├── tests/                  pytest suite
├── config/mosquitto.conf   broker configuration used by `broker`
├── data/
│   ├── runs/<id>/          one folder per experiment (git-ignored), runs/latest -> newest
│   └── legacy-2026-11-20/  first measurement campaign (old firmware), kept as a fixture
├── docs/                   HOWTO, DEMO, ARCHITECTURE
└── report/                 ieee.typ (the paper), results.json, assets/, template/, ieee.pdf
```

## Quickstart (about 5 minutes, ESP32 plugged in)

Install the system tools first (Python 3.11+, Mosquitto, Wireshark, Typst). Per-OS
commands are in [docs/HOWTO.md](docs/HOWTO.md#1-prerequisites).

Linux / macOS:

```bash
./setup.sh                 # 1. creates .venv, installs deps, copies .env.example to .env
$EDITOR .env               # 2. set WIFI_SSID and WIFI_PASSWORD (2.4 GHz network only)
./run.sh doctor            # 3. checks tools, ports, firewall, serial port
./run.sh broker            # 4. terminal A: Mosquitto in the foreground (leave it open)
./run.sh flash bench       # 5. terminal B: build and upload the benchmark firmware
./run.sh bench --label "my first run"   # 6. run the experiment (about 3 minutes)
./run.sh report            # 7. copy results into report and build ieee.pdf
```

Windows (Command Prompt or PowerShell, same folder):

```bat
setup.bat
notepad .env
run.bat doctor
run.bat broker
run.bat flash bench
run.bat bench --label "my first run"
run.bat report
```

The laptop must accept inbound TCP 8080, TCP 1883 and UDP 5683. If `bench` shows
zeros or failures, read the [troubleshooting table](docs/HOWTO.md#11-troubleshooting).

## Try it without hardware

No ESP32, no Wi-Fi, no Mosquitto needed. These use the archived 2026-11-20 data.

```bash
./run.sh bench-legacy      # re-analyse the archived log + pcap into data/runs/<id>/
./run.sh demo-replay       # the live dashboard, replaying the archived serial log
./run.sh test              # unit tests (the legacy numbers are pinned as a regression test)
```

```bat
run.bat bench-legacy
run.bat demo-replay
run.bat test
```

`bench-legacy` needs `tshark` for the wire-byte part. `demo-replay` only needs Python.

## Headline results (OLD firmware, legacy run 2026-11-20)

These numbers come from the first campaign, **not** from the current firmware.
That firmware used **HTTP without keep-alive** (a new TCP connection per request) and
**MQTT QoS 0** (the "RTT" was only the length of the publish call, with no broker
acknowledgement). The current firmware fixes both so the three protocols are compared
fairly. Expect the new HTTP numbers to be lower and the new MQTT RTT to be higher.
1000 samples per protocol, Wi-Fi channel 6, RSSI -61 dBm, warm-up 0.

| Metric (legacy)           | HTTP    | MQTT (QoS 0) | CoAP   |
|---------------------------|--------:|-------------:|-------:|
| RTT median (ms)           | 109.75  | 2.26         | 33.82  |
| Wire bytes per message    | 1139    | 217          | 170    |
| Messages lost (of 1000)   | 0       | 0            | 9      |

Reproduce this table exactly with `./run.sh bench-legacy`. Results of the current
firmware are produced by `./run.sh bench` and appear in `report/ieee.pdf`.

## Documentation

| File | For whom | Content |
|------|----------|---------|
| [docs/HOWTO.md](docs/HOWTO.md) | anyone redoing the research | prerequisites, setup, `.env`, network checklist, full run, report, troubleshooting |
| [docs/DEMO.md](docs/DEMO.md) | the presenter | checklists, 5-minute script, live experiments, plan B/C, Q&A |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | graders, maintainers | data flow, log format contract, `results.json` schema, how to add a protocol |
| [data/legacy-2026-11-20/README.md](data/legacy-2026-11-20/README.md) | reproducibility | what the old data is |

All commands: `./run.sh` without arguments prints the list. Short reference:

| Command | What it does |
|---------|--------------|
| `setup` | create `.venv`, install dependencies, create `.env` |
| `doctor` | check the environment and print fix hints |
| `build [bench\|demo]` | compile the firmware |
| `flash [bench\|demo]` | compile and upload the firmware |
| `monitor` | serial monitor (close it before `bench`/`demo`) |
| `broker` | Mosquitto in the foreground with `config/mosquitto.conf` |
| `receivers` | HTTP + MQTT + CoAP receivers only (print every sample) |
| `bench [--label T] [--no-capture] [--port P] [--iface I] [--count N] [--warmup N]` | the full experiment |
| `bench-legacy` | re-analyse archived data, no hardware |
| `report [RUN_DIR]` | copy results and figures into `report`, build the PDF |
| `pdf` | compile `ieee.typ` only |
| `demo [--serial PORT]` | live dashboard from the demo firmware (extra args go to `python -m host.demo`) |
| `demo-replay [FILE] [--speed N]` | same dashboard from a recorded log (loops until you press `q`) |
| `test`, `lint`, `fmt`, `check`, `clean` | development helpers |

## Team

- Nguyễn Hoàng Tuấn
- Đào Hải Vinh
- Trịnh Thị Kim Oanh

Course: Mạng không dây ELT3295 1, Trường Đại học Công nghệ (UET), ĐHQG Hà Nội.
Lecturers: Lâm Sinh Công, Cấn Quang Trường.
