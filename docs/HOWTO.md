# Running the experiment, step by step

This guide lets you redo the whole research from a clean laptop: install tools, flash
the ESP32, run the benchmark, build the report. Every command is shown for
Linux/macOS and Windows where they differ. Run all commands from the repository root.

Contents: [1 Prerequisites](#1-prerequisites) -
[2 First-time setup](#2-first-time-setup) -
[3 Configure `.env`](#3-configure-env) -
[4 Network checklist](#4-network-checklist) -
[5 Flash](#5-flash-the-firmware) -
[6 Run](#6-run-the-experiment) -
[7 Run directory](#7-what-is-in-a-run-directory) -
[8 Report](#8-produce-the-report-and-write-the-analysis) -
[9 Repeat and compare](#9-repeat-runs-and-compare) -
[10 Methodology](#10-fairness-and-methodology-notes) -
[11 Troubleshooting](#11-troubleshooting)

## 1. Prerequisites

You need:

- A laptop with Wi-Fi, on Linux, macOS or Windows 10/11.
- An ESP32 dev board (ESP32-DevKit, `esp32dev`) and a **data** USB cable (not charge-only).
- A **2.4 GHz** Wi-Fi network. The ESP32 cannot join 5 GHz. A phone hotspot works.
- Software: Python 3.11 or newer, Mosquitto, Wireshark (provides `tshark` and `dumpcap`),
  Typst (only to build the PDF). PlatformIO is installed by `setup` into `.venv`.

### Arch / CachyOS

```bash
sudo pacman -S python mosquitto wireshark-cli typst
sudo usermod -aG wireshark,uucp $USER      # capture + serial permissions
# log out and back in
```

### Ubuntu / Debian

```bash
sudo apt install python3 python3-venv mosquitto tshark wireshark-common
# answer "Yes" when asked whether non-root users may capture packets
sudo usermod -aG wireshark,dialout $USER   # capture + serial permissions
# log out and back in
sudo snap install typst                    # or download from github.com/typst/typst/releases
sudo systemctl disable --now mosquitto     # we start our own broker with `broker`
```

### macOS (Homebrew)

```bash
brew install python mosquitto typst
brew install --cask wireshark              # installs ChmodBPF so dumpcap works without sudo
```

Install the USB-serial driver for your board if `ls /dev/cu.*` shows no `usbserial`
device: CP210x (Silicon Labs) or CH340/CH341 (WCH). Look at the chip next to the USB port.

### Windows 10/11 (PowerShell)

```powershell
winget install Python.Python.3.12
winget install EclipseFoundation.Mosquitto
winget install WiresharkFoundation.Wireshark
winget install Typst.Typst
```

Notes for Windows:

- During the Wireshark install, keep **Npcap** ticked. Add `C:\Program Files\Wireshark`
  and `C:\Program Files\mosquitto` to `PATH` if `tshark -v` or `mosquitto -h` are not found.
- Install the CP210x or CH340 driver. The board then shows as `COMx` in Device Manager.
- If Mosquitto was installed as a service, stop it so `broker` can use port 1883:
  `net stop mosquitto` (administrator shell).

Check the versions:

```bash
python3 --version && mosquitto -h | head -1 && tshark --version | head -1 && typst --version
```

```bat
python --version && tshark --version && typst --version
```

## 2. First-time setup

Linux / macOS:

```bash
./setup.sh
./run.sh doctor
```

Windows:

```bat
setup.bat
run.bat doctor
```

`setup` creates `.venv`, installs the Python packages (including PlatformIO) and copies
`.env.example` to `.env` if `.env` does not exist. It never overwrites your `.env`.
`doctor` checks every prerequisite and prints a fix hint for each problem. Run it again
until it reports no errors. Run it whenever something stops working.

## 3. Configure `.env`

`.env` is git-ignored and holds your Wi-Fi secrets. Edit it with any editor
(`$EDITOR .env`, or `notepad .env`). Real environment variables override the file.

| Key | Default | Meaning |
|-----|---------|---------|
| `WIFI_SSID` | `UET-Wifi-T1 2.4Ghz` | Name of the 2.4 GHz network the ESP32 joins. Quotes are optional; spaces are allowed. |
| `WIFI_PASSWORD` | empty | Wi-Fi password. Empty means open network. Never printed by any tool. |
| `HOST_IP` | empty | Laptop IP that the ESP32 sends to. Empty means auto-detect at **build** time. |
| `HTTP_PORT` | `8080` | TCP port of the HTTP receiver. |
| `MQTT_PORT` | `1883` | TCP port of the Mosquitto broker. |
| `COAP_PORT` | `5683` | UDP port of the CoAP receiver. |
| `MQTT_TOPIC` | `benchmark/telemetry` | Topic the ESP32 publishes to and the receiver subscribes to. |
| `BENCH_CYCLES` | `100` | Number of bursts in `bench` firmware. |
| `BENCH_BURST` | `10` | Samples per burst. Samples per protocol = cycles x burst = 1000. |
| `BENCH_GAP_MS` | `25` | Pause between samples inside a burst. |
| `BENCH_CYCLE_GAP_MS` | `1000` | Pause between bursts. |
| `DEMO_INTERVAL_MS` | `1000` | Demo firmware: one sample per interval, forever. |
| `SERIAL_PORT` | empty | ESP32 serial port. Empty means auto-detect (Linux/macOS only). Windows: set `COM3` or similar. |
| `CAPTURE_IFACE` | empty | Interface for `dumpcap`. Empty means the interface of the default route. |

Rules:

- All keys except `SERIAL_PORT` and `CAPTURE_IFACE` are compiled **into the firmware**.
  After changing any of them you must flash again (`flash bench`).
- `HOST_IP` empty means the IP of the laptop **at build time**. If you flash at home
  and present in class, the IP is different. Re-flash on the new network.
- One run takes about `BENCH_CYCLES x (BENCH_BURST x BENCH_GAP_MS x 3 + BENCH_CYCLE_GAP_MS)`
  = 175 s plus protocol time with the defaults. Use `BENCH_CYCLES=10` for a quick test.

## 4. Network checklist

Do this before every session. Most failures are network failures.

1. **Same network.** Laptop and ESP32 join the same SSID. The SSID must be 2.4 GHz.
   Some routers use one name for both bands. Pick a name or band-lock that is 2.4 GHz only.
2. **No client isolation.** Many university and guest networks block traffic between
   clients (AP isolation). Symptom: the ESP32 joins Wi-Fi but every protocol fails and the
   capture is empty. Test: ping the laptop from a phone on the same network. If that fails,
   use a **phone hotspot** (2.4 GHz mode) or your own router.
3. **Find the laptop IP.**

   ```bash
   ip -4 addr show scope global      # Linux
   ipconfig getifaddr en0            # macOS (en0 = Wi-Fi; check with `ifconfig`)
   ```

   ```bat
   ipconfig
   ```

   Use the IPv4 of the Wi-Fi adapter. Leave `HOST_IP` empty to let the build detect it,
   or set it explicitly to avoid surprises with VPN or Docker adapters.
4. **Firewall: allow inbound TCP 8080, TCP 1883, UDP 5683.**

   Ubuntu (ufw):

   ```bash
   sudo ufw allow 8080/tcp && sudo ufw allow 1883/tcp && sudo ufw allow 5683/udp
   ```

   Arch with firewalld (skip if no firewall is active):

   ```bash
   sudo firewall-cmd --add-port=8080/tcp --add-port=1883/tcp --add-port=5683/udp
   ```

   Windows (administrator PowerShell or cmd):

   ```bat
   netsh advfirewall firewall add rule name="wnet-http" dir=in action=allow protocol=TCP localport=8080
   netsh advfirewall firewall add rule name="wnet-mqtt" dir=in action=allow protocol=TCP localport=1883
   netsh advfirewall firewall add rule name="wnet-coap" dir=in action=allow protocol=UDP localport=5683
   ```

   Also set the Wi-Fi network profile to **Private** (Settings, Network, Wi-Fi, properties).
   Public profiles block inbound traffic even with rules.

   macOS: when asked "Do you want the application python to accept incoming network
   connections?" click Allow. Same for `mosquitto`.
5. **Do not use a VPN** during the run. It changes the default route and the capture interface.
6. **Keep the laptop plugged in and awake.** Disable sleep for the session.

## 5. Flash the firmware

Close any serial monitor first. Plug in the ESP32. Start with the benchmark firmware.

Linux / macOS:

```bash
./run.sh flash bench
```

Windows:

```bat
run.bat flash bench
```

The build prints the configuration that is baked in (the Wi-Fi password is never shown):

```
[pio_env] host=192.168.1.23 ssid=UET-Wifi-T1 2.4Ghz (password set)
```

Check that `host=` is the laptop IP from step 4. If not, set `HOST_IP` in `.env`
and flash again. Use `./run.sh build bench` to compile without uploading.

If the upload hangs on `Connecting........`, hold the **BOOT** button on the board until
the upload starts, then release it.

Open `./run.sh monitor` once to look at the board (reset it with the EN button).
You should see these lines. **Close the monitor with Ctrl+C before the next step**, because
only one program can use the serial port.

```
[BOOT] mode=bench fw=2.0 cycles=100 burst=10 gap_ms=25 cycle_gap_ms=1000 host=192.168.1.23
[WIFI] channel=6 RSSI=-58 dBm ip=192.168.1.77 bssid=AA:BB:CC:DD:EE:FF ssid=UET-Wifi-T1 2.4Ghz
[MQTT] connected
[HTTP] seq=1 POST http://192.168.1.23:8080/telemetry status=-1 bytes=51 result=failed
```

The last line only appears if no receiver is running yet, which is expected here.

## 6. Run the experiment

You need two terminals.

**Terminal A: the MQTT broker.** Leave it open for the whole session.

```bash
./run.sh broker
```

```bat
run.bat broker
```

Mosquitto prints `Opening ipv4 listen socket on port 1883.` The broker allows anonymous
access on all interfaces. Use it only on the closed experiment network.

**Terminal B: the benchmark.**

```bash
./run.sh bench --label "ch6 baseline"
```

```bat
run.bat bench --label "ch6 baseline"
```

Options (all optional):

| Flag | Meaning |
|------|---------|
| `--label TEXT` | Free text saved in `meta.json` (for example `channel 11`, `hand over ESP32`). |
| `--no-capture` | Skip `dumpcap`. You get RTT only, no wire bytes or loss. |
| `--port P` | Serial port (default `SERIAL_PORT` or auto-detect). |
| `--iface I` | Capture interface (default `CAPTURE_IFACE` or the default route interface). |
| `--count N` | Samples per protocol to expect (default `BENCH_CYCLES x BENCH_BURST`). |
| `--warmup N` | Leading sequence numbers excluded from RTT statistics (default 1). |

The run does these steps for you:

1. **Preflight.** Checks the broker answers on `127.0.0.1:1883`, ports 8080/TCP and 5683/UDP
   are free, `dumpcap` can capture on the interface, and a serial port exists. It lists
   **all** problems at once, for example:

   ```
   error: Preflight failed:
     - Mosquitto not reachable on 127.0.0.1:1883 - run `python -m host broker`.
     - dumpcap has no permission to capture - add yourself to the `wireshark` group ...
   ```

   (`./run.sh broker` is the same command.)
2. Starts the three receivers and `dumpcap` (filter `port 8080 or port 1883 or port 5683`).
3. Resets the ESP32 (pulses RTS), reads the serial port, saves it to `serial.log`, and
   stops at the `[DONE]` line.
4. Stops the capture, analyses RTT and wire data, writes `results.json`, updates
   `data/runs/latest`.

Expected terminal output:

```
Run directory: data/runs/20261128-210500
Capturing on wlan0 (port 8080 or port 1883 or port 5683)
Reading /dev/ttyUSB0 (timeout 352s, Ctrl+C to stop early) ...
seq 412/1000 | HTTP 412ok 21.4ms | MQTT 412ok 6.8ms | CoAP 410ok/2fail 33.0ms | RSSI -58 dBm
Serial finished: done; received {'HTTP': 1000, 'MQTT': 1000, 'CoAP': 997}
Analysing ...

Run 20261128-210500  (1000 samples/protocol, warm-up 1)
          mean   median      p95      p99     ok  fail   wire B       x  frames  retx  loss%
------------------------------------------------------------------------------------------------
HTTP     ...
MQTT     ...
CoAP     ...

RTT in ms. Results: data/runs/20261128-210500/results.json
Figures: data/runs/20261128-210500/figures
```

(The numbers above are placeholders, not measurements. The table lists mean, median,
p95, p99 RTT, successes and failures counted on the ESP32, then wire bytes per message,
overhead factor, frames per message, retransmitted frames and loss percentage.)

The ESP32 serial output during the run looks like this (real format):

```
[HTTP] seq=7 POST http://192.168.1.23:8080/telemetry status=204 bytes=51 result=ok
[HTTP] seq=7 RTT=21400 us (21.400 ms)
[MQTT] seq=7 PUBLISH 192.168.1.23:1883 topic=benchmark/telemetry bytes=51 result=ok
[MQTT] seq=7 RTT=6800 us (6.800 ms) PUBACK
[CoAP] response code=68
[CoAP] seq=7 PUT 192.168.1.23:5683/telemetry message_id=44021 RTT=33000 us (33.000 ms)
...
[WIFI] RSSI=-58 dBm
[DONE] samples=1000 seq_first=1 seq_last=1000
```

Do not touch the ESP32 or the laptop during the run (unless you test an effect on purpose).
If the run hangs, press Ctrl+C: the data collected so far is still analysed.

## 7. What is in a run directory

`data/runs/<YYYYMMDD-HHMMSS>/` (and `data/runs/latest`, a link to the newest):

| File | Content |
|------|---------|
| `serial.log` | Raw ESP32 output. The ground truth for RTT. |
| `capture.pcapng` | Packets on ports 8080, 1883, 5683. The ground truth for wire bytes and loss. |
| `receivers.log` | One line per sample received by the host, with timestamp. |
| `meta.json` | Run id, date, label, git revision, config, Wi-Fi channel/RSSI/IP, stop reason, receiver counts. |
| `rtt_audit.csv` | One row per sample: line number, protocol, seq, RTT, status. |
| `rtt_summary.csv` | Mean, median, min, p95, p99, max, std, samples, sent, failed per protocol. |
| `wire_summary.csv` | Sent, delivered, missing, duplicates, payload and wire bytes, frames, retransmissions. |
| `results.json` | Everything the report needs, one file ([schema](ARCHITECTURE.md#resultsjson-schema)). |
| `figures/*.png` | `rtt_mean`, `rtt_distribution`, `rtt_by_sequence`, `wire_bytes_per_message`, `frames_per_message`, `packet_drop_rate`. |

Runs made with `--no-capture` have no `capture.pcapng`, no `wire_summary.csv` and no
wire figures. Runs are git-ignored. Keep important ones by copying the folder.

## 8. Produce the report and write the analysis

```bash
./run.sh report                       # uses data/runs/latest
./run.sh report data/runs/20261128-210500
```

```bat
run.bat report
run.bat report data\runs\20261128-210500
```

This copies `results.json` and the six figures into `report/` and compiles
`report/ieee.pdf`. Compile again without copying: `./run.sh pdf`.

The paper `report/ieee.typ` is Vietnamese, IEEE two-column, **6 pages including
the cover**. Tables and figures fill themselves from `results.json`. Before the first run
they show a dash or a dashed placeholder. You write only the discussion text.

Find what is left to write:

```bash
grep -n "TODO" report/ieee.typ
```

```powershell
Select-String -Path report\ieee.typ -Pattern TODO
```

Places to fill:

| Section | What to write |
|---------|---------------|
| Abstract (Tóm tắt), end | One sentence with the headline result (fastest protocol, cheapest bytes, loss). |
| Độ trễ (latency) | Compare median, p95, p99. Explain peaks (Wi-Fi retransmissions), HTTP keep-alive and MQTT PUBACK. |
| Chi phí đường truyền (wire cost) | Explain bytes and frames per message from headers: TCP/IP/HTTP vs MQTT fixed header vs CoAP 4-byte header. |
| Độ tin cậy (reliability) | Discuss loss, retransmitted frames, CoAP CON vs TCP. |
| Kết luận (conclusion) | Best protocol per metric. Future work: TLS/DTLS, energy, more devices, lossy network. |

The Wi-Fi channel and RSSI in the parameters section come from the run automatically.

Rules to keep the paper at 6 pages:

- Write 3 to 6 sentences per TODO. Do not add figures or tables.
- Compile and check the page count after every edit:

  ```bash
  ./run.sh pdf && pdfinfo report/ieee.pdf | grep Pages
  ```

- Use the numbers from the tables, never from memory. Quote the run `id` and label.
- The font is Times New Roman. Without it, Typst warns and substitutes, and the page count
  can change. Install the font before the final build (see troubleshooting).

## 9. Repeat runs and compare

Each `bench` creates a new folder, so nothing is overwritten. Use labels to tell runs apart:

```bash
./run.sh bench --label "ch6 baseline"
./run.sh bench --label "hand over ESP32" --count 500
```

Use more than one run before claiming a result: three runs at the same spot show the
spread between runs. Change one factor at a time (channel, distance, time of day).

List all runs with their medians:

```bash
python3 -c "import json,glob; [print(r['run']['id'], r['run']['label'], {p: v['rtt_ms']['median'] for p, v in r['protocols'].items()}) for r in map(lambda f: json.load(open(f)), sorted(glob.glob('data/runs/*/results.json')))]"
```

```bat
python -c "import json,glob; [print(r['run']['id'], r['run']['label'], {p: v['rtt_ms']['median'] for p, v in r['protocols'].items()}) for r in map(lambda f: json.load(open(f)), sorted(glob.glob('data/runs/*/results.json')))]"
```

**Re-analyse saved data** (different warm-up, fix a typo in a label, analyse a capture made
by hand in Wireshark). This needs no hardware and creates a new run folder. Activate the
virtual environment first.

```bash
source .venv/bin/activate
python -m host.run_benchmark --from-log data/runs/20261128-210500/serial.log \
    --pcap data/runs/20261128-210500/capture.pcapng --warmup 2 --label "warmup 2"
```

```bat
.venv\Scripts\activate
python -m host.run_benchmark --from-log data\runs\20261128-210500\serial.log ^
    --pcap data\runs\20261128-210500\capture.pcapng --warmup 2 --label "warmup 2"
```

`--pcap` is optional and needs `--from-log`. Add `--to-report` to copy the result straight
into `report/`. `./run.sh bench-legacy` is the same command for the archived data
with `--warmup 0`.

## 10. Fairness and methodology notes

Know these points and defend them.

| Design choice | Why |
|---------------|-----|
| Same payload (~51 bytes JSON) for all protocols | Removes payload size as a variable. |
| Same sample goes out over all three protocols, one after another | Same moment, same radio conditions. |
| All 6 protocol orders shuffled in blocks of 6 samples (fixed seed) | No protocol is always first (cold ARP/TCP/cache) or last. |
| Wi-Fi modem sleep off (`WiFi.setSleep(false)`) | Power save adds tens of ms of random latency. |
| HTTP keep-alive (one persistent socket, request sent in one write, server speaks HTTP/1.1) | MQTT keeps one TCP connection, so HTTP must too. The old firmware did not (a new connection per request, 303 connections for 303 messages), which inflated its HTTP numbers. `bench` prints how many TCP connections HTTP used so you can check. The Arduino `HTTPClient` was dropped because it sent header and body as two segments, adding about 40 ms of server delayed ACK to every RTT (measured: 71 ms with it, 10 ms with one write). |
| MQTT QoS 1 (esp-mqtt) | QoS 0 has no acknowledgement; the RTT would be only the local send call. QoS 1 waits for `PUBACK`, comparable to the HTTP `204` and the CoAP `2.04`. |
| CoAP CON (confirmable) PUT | CON waits for the ACK/response, so RTT is a real round trip. NON would not be comparable. |
| RTT from `micros()` on the ESP32, one clock for start and stop | No clock synchronisation between devices is needed. Resolution is 1 us. |
| RTT measured as: send call until response/ACK arrives | HTTP: `POST()` returns; MQTT: `PUBACK` event; CoAP: response callback. |
| Failure = no response (timeout) or error | Failures are counted, not averaged into RTT. |
| Warm-up (`--warmup 1`) drops the first sequence number | The first sample includes TCP connect, ARP and MQTT session effects. Wire statistics still include all frames. |
| Wire bytes = all Ethernet frames of the protocol, both directions, divided by delivered messages | Includes handshakes, ACKs, responses and retransmissions. This is the real cost of delivering one message. |
| Loss = `seq` values missing in the capture | Measured independently of the ESP32 log and of the receiver applications. |
| Median and p95/p99 next to the mean | Wi-Fi latency has long tails; the mean hides them. |
| Sample every 25 ms, bursts of 10, 1 s between bursts | Enough load to see queuing, with time for each exchange to finish. |

Known limits to state honestly: one device, one AP, one location, no TLS/DTLS, no energy
measurement, a single channel and RSSI per run. The Wi-Fi channel and RSSI are recorded in
`meta.json` so runs can be compared.

## 11. Troubleshooting

Run `./run.sh doctor` (`run.bat doctor`) first. Then find your symptom.

| # | Symptom | Likely cause | Fix |
|---|---------|--------------|-----|
| 1 | `No serial port found` | Cable is charge-only, board not plugged in, driver missing, or Windows (no auto-detect) | Use a data cable. Install the CP210x/CH340 driver. Linux: `ls /dev/ttyUSB* /dev/ttyACM*`. Windows: find `COMx` in Device Manager and set `SERIAL_PORT=COM3` in `.env` or pass `--port COM3`. |
| 2 | `Permission denied: '/dev/ttyUSB0'` | User not in the serial group | Arch: `sudo usermod -aG uucp $USER`. Ubuntu/Debian: `sudo usermod -aG dialout $USER`. Log out and in again. Check with `groups`. |
| 3 | `Cannot open ... another program ... using it` / `Errno 16 busy` | `monitor`, another `bench` or `demo`, or a stale process holds the port | Close the monitor (Ctrl+C). Find the holder: `fuser /dev/ttyUSB0` (Linux). On Windows close PuTTY, Arduino IDE, VS Code serial monitor. |
| 4 | Upload fails: `Failed to connect to ESP32` | Board is not in download mode | Hold BOOT while `flash` shows `Connecting...`. Try another cable or USB port. Lower `upload_speed` in `firmware/platformio.ini` (921600 to 460800). |
| 5 | ESP32 prints `[WIFI] not connected` forever | Wrong SSID/password, or the network is 5 GHz only | Fix `.env`, flash again. The network must offer 2.4 GHz. Check the SSID spelling (case, spaces). Phone hotspot: enable "maximise compatibility" / 2.4 GHz band. |
| 6 | Many `[MQTT] seq=N not connected` | Broker not running, firewall on 1883, or `HOST_IP` wrong | Start `./run.sh broker` in another terminal. Open TCP 1883. Compare `host=` in the `[BOOT]` line with the real laptop IP. Check with `mosquitto_sub -h <ip> -t '#'` from another device. |
| 7 | HTTP `status=-1` | Connection refused: receiver not running, port 8080 closed, wrong IP | Run `bench`/`receivers`. Open TCP 8080. Check `HOST_IP`. |
| 0 | Every request fails: `[WIFI] WARNING host ... is not on my network`, `status=-1`, `MQTT not connected`, CoAP `retx=3 RTT=0` | The ESP32 joined Wi-Fi, but the laptop is on a different network (for example the laptop is on Ethernet `192.168.36.x` and the ESP32 is on the router `192.168.31.x`) | Put the laptop on the same router as the ESP32 (join its Wi-Fi or plug into its LAN port), run `./run.sh doctor` to see the new IP, and reflash (`./run.sh flash bench`) because `HOST_IP` is built into the firmware. |
| 0b | Flashing fails: `Invalid head of packet (0x00): Possible serial noise or corruption` | USB link too fast or unstable (long or thin cable, USB hub, cheap CP210x/CH340 board) | Upload speed is already 230400. If it still fails: use a short data cable straight into the laptop (no hub), then lower `upload_speed` in `firmware/platformio.ini` to 115200. If the board does not enter flash mode, hold the BOOT button while `Connecting....` is shown. |
| 0c | Same network, ping works, but every request fails; `tshark` on the capture shows the ESP32 sending SYN/UDP and the laptop never answering | Host firewall (`ufw`, `firewalld`, Windows Defender) drops inbound 8080/1883/5683 | `./run.sh doctor` prints the exact command. ufw: `sudo ufw allow from 192.168.x.0/24 to any port 8080 proto tcp` (same for 1883/tcp and 5683/udp). |
| 8 | HTTP `status=-11` (or `-4`, `-5`) | Read timeout / connection lost: packets dropped (firewall drops silently, weak signal, AP isolation) | Check firewall profile (Windows: Private). Check client isolation (section 4). Move the ESP32 closer to the AP. |
| 9 | All CoAP samples fail (`RTT=0`), HTTP and MQTT fine | UDP 5683 blocked, or the CoAP server did not bind the LAN address | Open UDP 5683 (section 4). The server binds to the laptop LAN IP, so connect to Wi-Fi **before** starting it. `receivers` prints `listening: ... CoAP :5683`. Check with `sudo ss -ulpn \| grep 5683` (Linux). |
| 10 | `Preflight failed: ... port 8080 is already in use` / `5683` | Earlier `receivers`, `bench` or `demo` still running | Stop it. Linux: `ss -ltnp \| grep 8080`. Windows: `netstat -ano \| findstr :8080`, then `taskkill /PID <pid> /F`. |
| 11 | `dumpcap has no permission to capture` | User not in `wireshark` group (Linux), no Npcap (Windows), no ChmodBPF (macOS) | Linux: `sudo usermod -aG wireshark $USER`, log out and in (on Debian, `sudo dpkg-reconfigure wireshark-common` first). Windows: reinstall Wireshark with Npcap. macOS: install the Wireshark cask. Or use `--no-capture`. |
| 12 | Capture file empty / `No frames on the benchmark ports` / `No JSON payloads` | Wrong interface (VPN, Docker, Ethernet instead of Wi-Fi), or AP isolation | List interfaces: `dumpcap -D`. Pass `--iface wlan0` (or set `CAPTURE_IFACE`). Disable VPN. Check client isolation. |
| 13 | Everything worked yesterday, now all fail | Laptop IP changed (new network or DHCP lease) but the firmware still has the old `HOST_IP` | `[BOOT] ... host=` shows the baked-in IP. Re-flash: `./run.sh flash bench`. Reserve a DHCP address, or set `HOST_IP` explicitly. |
| 14 | Mosquitto: `Address already in use` | System service already runs the broker | Linux: `sudo systemctl stop mosquitto`. macOS: `brew services stop mosquitto`. Windows: `net stop mosquitto`. |
| 15 | Run ends with `stop_reason: timeout`, no `[DONE]` | ESP32 stuck reconnecting, or serial cable glitch | Look at `serial.log`. Fix Wi-Fi, run again. `--timeout S` raises the limit. |
| 16 | `typst` prints `unknown font family: times new roman` | Font not installed | Arch: `sudo pacman -S ttf-liberation` (metric-compatible), Ubuntu: `sudo apt install fonts-liberation` or `ttf-mscorefonts-installer`. The PDF still builds, but check the page count stays at 6. Warnings about `Menlo` (monospace) are harmless. |
| 17 | `./run.sh report` fails: `data/runs/latest` is not a link but a text file `data/runs/LATEST` (Windows without symlink rights) | Expected fallback: the CLI reads the run folder name from `LATEST`. For a real link enable Developer Mode (Settings, For developers). You can always pass the folder: `run.bat report data\runs\<id>`. |
| 18 | Paper shows dashes and dashed boxes | `results.json` still has `"protocols": null` | Run `./run.sh report` after a successful `bench` (or `bench-legacy`). |
| 19 | `tshark not found` | Wireshark CLI not installed or not on `PATH` | Install (section 1). Windows: add `C:\Program Files\Wireshark` to `PATH`, open a new terminal. |
| 20 | Dashboard looks broken / garbled | Terminal too small or no Unicode | Enlarge to at least 100x30, or use a font with block characters. `python -m host.demo --serial --plain` prints one line per sample. |

Still stuck? Save the output of `./run.sh doctor`, `serial.log`, and the first 30 lines of
`./run.sh monitor`, and compare `host=` and `ip=` in the `[BOOT]`/`[WIFI]` lines with your
laptop IP and gateway.
