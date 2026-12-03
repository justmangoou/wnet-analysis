# Showcase: multi-window live demo

`./run.sh showcase` opens every layer of the experiment in its own window, each running the real tool on real data.
It is a launcher: it starts the processes you would otherwise open by hand in six terminals, and says so. Nothing is
simulated in live mode. `--replay` uses the saved 2026-11-20 capture and is labelled REPLAY in every window title.

| Window | Real process | What to point at |
|---|---|---|
| Wireshark GUI | `wireshark -k -i IFACE -f "port 8080 or port 1883 or port 5683"` (profile `wnet-showcase`) | Colors: HTTP (TCP 8080), MQTT (TCP 1883), CoAP (UDP 5683). HTTP = headers + TCP ACKs; MQTT = PUBLISH on a long-lived connection; CoAP = one small UDP datagram. |
| tshark | `tshark -l ... -T fields` | The same frames as text. |
| wire bytes per message | `host.showcase.live_bytes` (tshark fields) | Frames and bytes per delivered message, the paper's overhead metric, online. |
| mosquitto -v | the broker (only if not already running) | CONNECT / PUBLISH log lines. |
| receivers | `host.receivers` | What the laptop actually received, per protocol. |
| dashboard | `host.demo --serial` | RTT measured on the ESP32 with `micros()`. |
| raw ESP32 serial | tail of the serial log | The raw lines the dashboard parses. |

## Run
```
./run.sh doctor
./run.sh showcase --dry-run      # prints every command and starts nothing
./run.sh showcase                # live, needs the ESP32 (flash `demo` env first)
./run.sh showcase --replay       # no hardware; fallback if the live setup fails
```
Live needs: ESP32 flashed with `./run.sh flash demo`, the laptop on the same 2.4 GHz network, `CAPTURE_IFACE`
(from `dumpcap -D`) and `SERIAL_PORT` in `.env`, Wireshark + Npcap, Mosquitto, firewall open for TCP 8080/1883 and
UDP 5683. Rehearse once beforehand. Ctrl+C in the launcher closes Wireshark and fallback console windows.
Windows Terminal panes are closed by hand.

## Things you must be able to explain
- The capture is on the laptop NIC, not an over-the-air 802.11 capture. It shows IP-level frames, so the bytes exclude
  the Wi-Fi MAC/PHY overhead.
- RTT is measured on the ESP32; wire bytes and loss come from the capture. Different vantage points.
- Legacy numbers (HTTP 1139 B, MQTT 217 B, CoAP 170 B per message) come from the old firmware (no keep-alive, MQTT QoS 0).
  The current firmware is not comparable (README).
- Why HTTP costs more: TCP handshake, headers, ACKs. Why MQTT is cheap here: one persistent connection, QoS 0.
  Why CoAP is small: UDP + 4-byte header, but it is not reliable by default.
- Likely questions: why a broker? what is QoS? what happens on packet loss in each protocol? why shuffle order?
