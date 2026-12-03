# Presentation runbook (live demo, about 5 minutes)

Goal: show the audience, live, that HTTP, MQTT and CoAP behave differently on the same
ESP32 and the same Wi-Fi, and that we can break and repair the network on purpose.
Read this once the day before and keep it open during the talk.

Setup and commands are explained in [HOWTO.md](HOWTO.md). Internals are in
[ARCHITECTURE.md](ARCHITECTURE.md).

## What the audience sees

`./run.sh demo` (Windows: `run.bat demo`) shows one full-screen dashboard:

```
+--------------------------- HTTP vs MQTT vs CoAP on ESP32 -------------------------+
| HTTP panel        | MQTT panel          | CoAP panel                                |
|  big median ms    |  big median ms      |  big median ms                            |
|  p95 / last/ mean |  p95 / last / mean  |  p95 / last / mean                        |
|  success %        |  success %          |  success %                                |
|  sent ok fail rx  |  sent ok fail rx    |  sent ok fail rx   (rx = host received)   |
|  sparkline (x=fail)|                    |                                           |
+-------------------+---------------------+-------------------------------------------+
| comparison: median RTT bars + wire bytes/msg bars | Wi-Fi RSSI line | events list   |
+-----------------------------------------------------------------------------------+
  keys:  r reset statistics    p pause / resume    q quit
```

Facts that matter during the talk:

- The three panels use the protocol colours: HTTP red, MQTT blue, CoAP green.
- Median, p95, mean and success% are **cumulative since start or the last `r`**. A short
  outage barely moves the median. Press `r` just before each experiment so effects show
  within seconds. The sparkline shows only the last 60 samples; `x` marks a failure.
- `host-rx` is what the laptop's own receivers got. If it is lower than `ok`, the ESP32
  believed a message was delivered that the host did not see.
- The RSSI line updates every 10 samples (about every 10 s). Set `DEMO_INTERVAL_MS=500` in
  `.env` and re-flash `demo` for a faster update.
- The "wire bytes per message" bars are **not live**: they come from the newest
  `results.json` (or the legacy numbers if none exists). Say so.
- Under 100x30 characters the dashboard switches to a compact table. It still works.

## T-1 day checklist

- [ ] Run the full pipeline once on the real hardware: `./run.sh bench`, then `./run.sh report`.
      Read the PDF. Page count is 6. No `TODO` is left (`grep -n TODO report/ieee.typ`).
- [ ] Flash the demo firmware and watch the dashboard for 5 minutes: `./run.sh flash demo`,
      `./run.sh demo`.
- [ ] Rehearse the three experiments below once. Time the whole talk (5 minutes).
- [ ] **Record a backup log from the new firmware.** The demo saves one automatically:
      `Raw serial log: data/runs/demo-<time>.log` is printed when you quit. Keep a file of
      3 to 5 minutes. Test it: `./run.sh demo-replay data/runs/demo-<time>.log --speed 1`.
- [ ] Test the **venue network** if you can (same SSID, 2.4 GHz, no client isolation).
      Otherwise plan on your own phone hotspot or a small router. Note the SSID/password.
- [ ] Charge the laptop. Pack: laptop charger, ESP32, **two** data USB cables, USB hub or
      adapter (HDMI/USB-C), a metal pot lid or aluminium foil/tin, phone for hotspot.
- [ ] Copy the repository, `report/ieee.pdf` and the PDF figures to a USB stick and
      to your phone (plan C).
- [ ] Windows: add the firewall rules once (HOWTO section 4) and set the Wi-Fi profile to
      Private.
- [ ] Make sure the lecturer slides show the same numbers as the PDF.

## T-30 min checklist

Do this in the room, before people arrive.

1. Join the Wi-Fi (2.4 GHz). Close VPN, Teams, backups, and other heavy network apps.
2. Disable sleep, notifications and the screen saver. Plug in the charger.
3. Open **three terminals**, large font (16 to 18 pt), dark theme, in the repository root:

   | Terminal | Purpose | Command |
   |----------|---------|---------|
   | A (small, side) | MQTT broker, so you can stop it live | `./run.sh broker` |
   | B (large, main) | the dashboard | `./run.sh demo` |
   | C (small, side) | spare: firewall commands, `monitor` | |

   Windows: `run.bat broker`, `run.bat demo`. Use Windows Terminal or `cmd` as administrator
   in terminal C if you plan the firewall experiment.
4. Terminal size for B: about **160x45** on the laptop screen. On a projector with a big
   font, check the size (`stty size` on Linux/macOS, `mode con` on Windows) is at least
   100 columns x 30 rows, or you get the compact layout.
5. If the laptop IP changed since you last flashed (new network), flash again:

   ```bash
   ./run.sh flash demo
   ```

   Look at the `host=` value in `[BOOT]`. It must match the laptop IP.
6. Start in this order: broker (A), then the dashboard (B), then power the ESP32 (or press EN).
7. Run `./run.sh doctor` in terminal C. Fix every error now.
8. Wait until all three panels show numbers and `success` is 100 %. Press `r` to reset.
   `host-rx` should equal `ok` for all three protocols.
9. Put the metal lid and the phone next to you. Keep the ESP32 where the audience can see it.

If anything is red at T-5 min, go to plan B right away.

## Demo script (about 5 minutes)

| Time | Screen | What you do | What you say |
|------|--------|-------------|--------------|
| 0:00 | dashboard | `r` to reset | "An ESP32 sends the same 51-byte sensor sample over three protocols, one after another, every second. The dashboard shows what the ESP32 measures with its own clock." |
| 0:30 | three panels | point at the big numbers | "Big number: median round-trip time. Median means half the messages were faster than this. p95 means 95 percent were faster: it shows the bad tail that users feel. A good median with a bad p95 means jitter." |
| 1:00 | HTTP panel | point at HTTP | "HTTP costs the most bytes. Every request carries text headers and sits on TCP: connection state, ACKs, and a response. We keep the connection alive, so this is not even the handshake cost." |
| 1:30 | MQTT panel | point at MQTT | "MQTT has a persistent connection to the broker and a tiny 2-byte header. We use QoS 1, so the time includes the broker's acknowledgement. It is a real round trip, not just a local call." |
| 2:00 | CoAP panel | point at CoAP | "CoAP runs on UDP with a 4-byte header, so it is the lightest on the wire. The price: no connection. Reliability is added by CoAP itself: a CON message is resent with the same message ID until the ACK arrives, up to 3 times. If all of them are lost, the sample is lost." |
| 2:30 | comparison panel | point at bytes bars | "Bytes on the wire per delivered message, measured from the packet capture: HTTP costs several times more than MQTT or CoAP." |
| 3:00 | experiment (a) | stop the broker | see below |
| 3:45 | experiment (b) | cover the ESP32 | see below |
| 4:30 | dashboard | `p` to freeze | "Summary: latencies are within a few milliseconds, CoAP wins on bytes, HTTP is the most convenient but the most expensive, and the network decides the tails. Full data and method are in the report." |
| 5:00 | | `q` or leave it running | Questions. |

Keep the sentences short. Do not read the numbers aloud; point at them.

## Live experiments

Always press `r` first so the new numbers are not buried in old statistics.

### (a) Stop the MQTT broker for 10 seconds

1. Say: "Now I stop the broker. Only MQTT should break."
2. In terminal A press **Ctrl+C**. Count to 10.
3. Watch: the MQTT sparkline fills with `x`, MQTT success% falls, events show `MQTT seq N failed`.
   HTTP and CoAP stay green. (The ESP32 prints `[MQTT] disconnected` and then
   `not connected` for each sample.)
4. Start the broker again in terminal A: `./run.sh broker`.
5. The ESP32 reconnects by itself, usually within about 10 seconds (the esp-mqtt default
   retry interval). MQTT samples turn green again.

Say: "A persistent connection is fast, but it is a state that can break. HTTP had no such state.
MQTT needs reconnect logic, and the application must decide what to do with the messages
lost during the outage. QoS 1 protects the delivery inside a session, not across an outage
that the client sees as 'not connected'."

### (b) Weaken the Wi-Fi signal

1. Say: "Now I make the radio link worse."
2. Cover the ESP32 with the metal lid, or wrap it in foil/tin, leaving the USB cable out.
   Or walk the board away as far as the cable allows, behind a wall or a person.
3. Watch: the RSSI line drops from about -55 dBm toward -80 dBm and below (it updates every
   10 samples, so wait 10 to 15 s). HTTP and CoAP p95 grow, `x` marks appear, CoAP
   success% drops first: CoAP retries 3 times in 2 s, so only bursts of loss get through.
4. Uncover the ESP32. Everything recovers. If the ESP32 loses Wi-Fi completely, events show
   `Wi-Fi reconnected`.

Say: "TCP hides loss by retransmitting, so HTTP and MQTT pay in latency: look at p95. CoAP
pays with a few retries inside its 2 s budget, and in lost messages when they all fail. Same radio, different failure mode."

Do not shield the laptop antenna, and do not leave the ESP32 covered for more than a minute.

### (c) Optional: block UDP 5683 (CoAP only)

Needs administrator rights. Prepare the commands in terminal C before the talk.

Block (Linux with ufw; `insert 1` puts the rule before the allow rule):

```bash
sudo ufw insert 1 deny 5683/udp
```

Unblock:

```bash
sudo ufw delete deny 5683/udp
```

Block (Windows, administrator terminal):

```bat
netsh advfirewall firewall add rule name="demo-block-coap" dir=in action=block protocol=UDP localport=5683
```

Unblock:

```bat
netsh advfirewall firewall delete rule name="demo-block-coap"
```

Watch: every CoAP sample fails after the 2 s timeout, `host-rx` stays flat, HTTP and MQTT
are unaffected. Say: "UDP gives us no error: the ESP32 just waits and times out. A TCP
connection to a closed or filtered port gives a refusal or a retransmission, so the failure
looks different." (TCP variant for comparison: block 8080/tcp the same way. HTTP samples then
fail after the TCP retries time out, which takes seconds.)

Remove the rule before you continue. Check with `ufw status` or
`netsh advfirewall firewall show rule name="demo-block-coap"`.

## Plan B: Wi-Fi or hardware fails

Switch in under 10 seconds. Press `q` in the dashboard, then:

```bash
./run.sh demo-replay data/runs/demo-<time>.log --speed 1   # your own recording (best)
./run.sh demo-replay                                       # archived legacy run, 1000 samples in ~1 min
```

```bat
run.bat demo-replay data\runs\demo-<time>.log --speed 1
run.bat demo-replay
```

The replay loops until you press `q`. The screen looks the same, with a `REPLAY` badge in the header. Tell the audience it is a
recording. **The default replay file is the legacy run (old firmware: HTTP without keep-alive,
MQTT QoS 0).** Say so; the HTTP median will look worse and the MQTT median better than with
the final firmware. `--speed 5` makes it slower so you can talk. The replay cannot show
experiments (a) to (c); describe them using the PDF figures.

If the dashboard itself does not run on your OS, print plain lines instead:

```bash
python -m host.demo --replay --plain
```

## Plan C: show the PDF

Open `report/ieee.pdf` (also on the USB stick and on the phone). Walk through
these figures in order: RTT distribution (boxplot, log scale), RTT by sequence (tails),
wire bytes per message, frames per message, packet drop rate. One sentence each:
what the axis is, which protocol is where, why.

## Likely questions

| Question | Short answer |
|----------|--------------|
| Why are the RTTs so close? | Each is one request and one reply on a warm path. MQTT has one persistent TCP connection, a 2-byte fixed header, and a fast C broker (Mosquitto) on the same LAN. No handshake per message. Caveat: our HTTP and CoAP servers are Python, so part of their RTT is server code, not protocol. We state this as a limitation. |
| Is `micros()` accurate enough? | It has 1 us resolution and one clock measures both start and stop, so no clock sync is needed. The 32-bit value wraps every 71 minutes; unsigned subtraction handles it. Task scheduling adds some microseconds, which is negligible against milliseconds of Wi-Fi. |
| Why shuffle the protocol order? | So no protocol is always first (cold ARP/TCP state) or always last. Otherwise the order itself would bias the result. |
| Why QoS 1 and not QoS 0? | QoS 0 has no acknowledgement: the "RTT" would only be the local send call (our legacy run did exactly that and looked unrealistically fast). QoS 1 waits for `PUBACK`, comparable to the HTTP `204` and CoAP `2.04`. |
| Why exclude the warm-up? | The first sample pays one-time costs: ARP, TCP connect, MQTT session. We want steady-state behaviour. Wire statistics still count every frame. |
| Why CoAP confirmable (CON)? | CON gets an ACK/response, so the RTT is a real round trip. A non-confirmable message has no response to time. |
| Why keep-alive for HTTP? | MQTT keeps its connection, so HTTP must too, or we compare "with handshake" to "without". The legacy run had no keep-alive and gave much worse HTTP numbers. |
| What about TLS / DTLS? | Not measured. TLS (HTTPS, MQTTS) and DTLS (CoAPS) add handshakes and bigger frames and would raise bytes and the first-message latency. Listed as future work. |
| Energy? | Not measured. We turned Wi-Fi modem sleep off for stable latency, which is not how a battery device runs. Future work: a current meter, with sleep on. |
| Would a congested network change the results? | Yes, likely larger tails for all, and more loss for CoAP. We used a quiet network. Experiment (b) is a small preview. |
| How is loss handled? (final runs lost nothing; legacy CoAP lost 9) | UDP itself does not retransmit. CoAP does it in the application layer (we resend a CON message up to 3 times within 2 s, with doubling timeouts), so it only loses a sample when all attempts fail. TCP (HTTP, MQTT) retransmits lost segments, so loss shows up as retransmitted frames and higher latency instead (the legacy HTTP capture had 340 retransmitted frames and still delivered everything). |
| How do you measure loss? | From the packet capture: sequence numbers sent by the ESP32 that never appear on the laptop's interface, independent of the ESP32 log. |
| How do you know the numbers are repeatable? | One command re-runs everything; every run is stored with its label, config and Wi-Fi channel; tests pin the legacy numbers. We report the run id in the paper. |
| Is the sample size enough? | 1000 per protocol per run. Medians are stable; p99 is based on about 10 samples, so treat it as indicative. |
| Which protocol would you choose? | By requirement: MQTT for publish/subscribe and many small messages, CoAP for constrained devices and minimal bytes when occasional loss is acceptable, HTTP when interoperability with web services matters more than cost. |

## During the talk

- If the dashboard freezes, press `p` twice. If the serial link drops, the header shows
  `reconnecting` and recovers by itself (unplug and replug only if it does not).
- Never start `./run.sh monitor` or `bench` while the dashboard runs: they fight for the
  serial port.
- Quit with `q`; the path of the saved log is printed.
- Test the dashboard keys (`r`, `p`, `q`) on your own OS at T-1. If anything fails, use `--plain` (see plan B).
