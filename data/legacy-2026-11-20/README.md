# Legacy run (2026-11-20)

First measurement campaign, taken with the old firmware. Kept for reference and as a
regression fixture (`tests/test_legacy_regression.py`).

- HTTP without keep-alive (new TCP connection per request is visible in the capture).
- MQTT QoS 0: the RTT is the duration of the publish call, not a broker acknowledgement.
- 1000 samples per protocol, Wi-Fi channel 6, RSSI -61 dBm.
- `serial.log` = raw ESP32 output, `benchmark.pcapng` = dumpcap capture,
  `benchmark_audit/` = CSVs and figures produced by the old scripts.

The numbers in `report/constants.typ` come from this run (warm-up 0).
Re-analyse with:
`./run.sh bench-legacy` (equivalent to `python -m host.run_benchmark --from-log data/legacy-2026-11-20/serial.log --pcap data/legacy-2026-11-20/benchmark.pcapng --warmup 0`)
