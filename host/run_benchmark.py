"""One-command benchmark: receivers + packet capture + serial reading + analysis + report export.

Live run (ESP32 already flashed with `python -m host flash`):
    python -m host.run_benchmark [--label TEXT] [--no-capture] [--port DEV] [--iface IF]

Re-analyse existing data into a new run directory:
    python -m host.run_benchmark --from-log serial.log [--pcap capture.pcapng]
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from host import analyze_rtt, analyze_wire, export_report
from host.config import (
    ROOT,
    RUNS_DIR,
    Settings,
    default_iface,
    describe_network,
    find_serial_port,
    find_tool,
    load_settings,
    write_latest,
)
from host.logformat import PROTOCOLS, LogParser, Sample, WifiInfo
from host.receivers import ReceiverError, start_receivers
from host.serial_reader import hold_in_reset, read_serial_until_done


def capture_filter(ports: dict[str, str]) -> str:
    return " or ".join(f"port {p}" for p in ports.values())


class PreflightError(RuntimeError):
    """One or more preflight checks failed; the message lists every problem."""


# ---------------------------------------------------------------- preflight


def check_broker(host: str, port: int) -> str | None:
    try:
        with socket.create_connection((host, port), timeout=2):
            return None
    except OSError:
        return f"Mosquitto not reachable on {host}:{port} - run `python -m host broker`."


def check_port_free(kind: int, port: int, label: str) -> str | None:
    with socket.socket(socket.AF_INET, kind) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", port))
        except OSError:
            return f"{label} port {port} is already in use - stop the other receiver/server."
    return None


def check_dumpcap(iface: str | None) -> str | None:
    dumpcap = find_tool("dumpcap")
    if dumpcap is None:
        return "dumpcap not found - install Wireshark/tshark, or pass --no-capture."
    if not iface:
        listing = ""
        try:
            out = subprocess.run([dumpcap, "-D"], capture_output=True, text=True, timeout=10)
            listing = "\n" + out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return (
            "Cannot detect the capture interface on this OS - set CAPTURE_IFACE in .env or "
            "pass --iface with a name or number from `dumpcap -D`:" + listing
        )
    try:
        result = subprocess.run([dumpcap, "-D"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"dumpcap failed to run: {exc}"
    if result.returncode != 0 or not result.stdout.strip():
        return (
            "dumpcap cannot list interfaces - on Linux add yourself to the `wireshark` group "
            "(`sudo usermod -aG wireshark $USER`, then log in again); on Windows install "
            "Npcap with Wireshark. Or pass --no-capture."
        )
    if not iface.isdigit() and iface not in result.stdout:
        return f"Interface {iface!r} not listed by `dumpcap -D`."
    return None


def preflight(cfg: Settings, port: str, iface: str | None, capture: bool) -> str:
    """Run all checks, return the serial port. Raises PreflightError listing every failure."""
    problems = [
        check_broker("127.0.0.1", cfg.MQTT_PORT),
        check_port_free(socket.SOCK_STREAM, cfg.HTTP_PORT, "HTTP"),
        check_port_free(socket.SOCK_DGRAM, cfg.COAP_PORT, "CoAP"),
        check_dumpcap(iface) if capture else None,
    ]
    try:
        port = find_serial_port(port)
    except RuntimeError as exc:
        problems.append(str(exc))
    failed = [p for p in problems if p]
    if failed:
        raise PreflightError("Preflight failed:\n  - " + "\n  - ".join(failed))
    return port


# ---------------------------------------------------------------- capture


def start_capture(iface: str, target: Path, bpf: str) -> subprocess.Popen:
    proc = subprocess.Popen(
        [find_tool("dumpcap") or "dumpcap", "-i", iface, "-f", bpf, "-w", str(target), "-q"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(1.0)
    if proc.poll() is not None:
        raise RuntimeError(f"dumpcap exited immediately: {proc.stderr.read().strip()}")
    return proc


def stop_capture(proc: subprocess.Popen) -> None:
    time.sleep(1.0)  # let in-flight frames land
    if sys.platform == "win32":
        proc.terminate()  # no SIGINT for child processes on Windows; dumpcap flushes on exit
    else:
        proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------- progress


class Progress:
    """One-line live display fed with raw serial lines."""

    def __init__(self, total: int, host_ip: str | None = None) -> None:
        self.total = total
        self.host_ip = host_ip
        self.warned_subnet = False
        self.parser = LogParser()
        self.ok = dict.fromkeys(PROTOCOLS, 0)
        self.failed = dict.fromkeys(PROTOCOLS, 0)
        self.last_rtt: dict[str, float | None] = dict.fromkeys(PROTOCOLS)
        self.seq = 0
        self.rssi: int | None = None
        self.tty = sys.stdout.isatty()
        self._last_print = 0.0

    def feed(self, line: str) -> bool:
        for event in self.parser.feed(line):
            if isinstance(event, Sample):
                self.seq = max(self.seq, event.seq)
                (self.ok if event.ok else self.failed)[event.protocol] += 1
                if event.ok:
                    self.last_rtt[event.protocol] = event.rtt_ms
            elif isinstance(event, WifiInfo):
                if event.ip:
                    self.check_subnet(event.ip)
                if event.rssi_dbm is not None:
                    self.rssi = event.rssi_dbm
        now = time.monotonic()
        if now - self._last_print > (0.2 if self.tty else 5):
            self._last_print = now
            self.render()
        # --count N: stop once all three protocols have reported sample N (the firmware itself
        # would keep going until its own cycles*burst limit and print [DONE]).
        return self.seq >= self.total and all(
            self.ok[p] + self.failed[p] >= self.total for p in PROTOCOLS
        )

    def check_subnet(self, esp_ip: str) -> None:
        """Warn once when the ESP32 and this computer are clearly on different /24 networks."""
        if self.warned_subnet or not self.host_ip:
            return
        self.warned_subnet = True
        if esp_ip.rsplit(".", 1)[0] == self.host_ip.rsplit(".", 1)[0]:
            print(f"\nESP32 joined at {esp_ip}: same network as this computer ({self.host_ip}).")
            return
        print(
            f"\nWARNING: the ESP32 is at {esp_ip} but HOST_IP is {self.host_ip}: different "
            "networks, so every request will fail. Connect this computer to the ESP32's "
            "Wi-Fi network (or the router's LAN port), then re-run.",
            file=sys.stderr,
        )

    def render(self, final: bool = False) -> None:
        parts = [f"seq {self.seq}/{self.total}"]
        for p in PROTOCOLS:
            rtt = f" {self.last_rtt[p]:.1f}ms" if self.last_rtt[p] is not None else ""
            fail = f"/{self.failed[p]}fail" if self.failed[p] else ""
            parts.append(f"{p} {self.ok[p]}ok{fail}{rtt}")
        if self.rssi is not None:
            parts.append(f"RSSI {self.rssi} dBm")
        text = " | ".join(parts)
        if self.tty:
            print("\r\033[K" + text, end="\n" if final else "", flush=True)
        else:
            print(text, flush=True)


# ---------------------------------------------------------------- analysis


def git_rev() -> str | None:
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return (rev + ("-dirty" if dirty else "")) if rev else None


def analyze_run(run_dir: Path, meta: dict, warmup: int) -> dict:
    """RTT + wire analysis for run_dir/serial.log (+ capture.pcapng); updates and returns meta."""
    data, _ = analyze_rtt.analyze(run_dir / "serial.log", run_dir, warmup=warmup)
    wifi = data.first_wifi
    latest_rssi = next((w.rssi_dbm for w in reversed(data.wifi) if w.rssi_dbm is not None), None)
    meta["wifi"] = {
        "channel": wifi.channel if wifi else None,
        "rssi_dbm": (wifi.rssi_dbm if wifi and wifi.rssi_dbm is not None else latest_rssi),
        "ssid": wifi.ssid if wifi else None,
        "bssid": wifi.bssid if wifi else None,
        "ip": wifi.ip if wifi else None,
    }
    meta["esp_ip"] = meta.get("esp_ip") or meta["wifi"]["ip"]
    meta["boot"] = {"mode": data.boot.mode, **data.boot.fields} if data.boot else None
    meta["samples_per_protocol"] = int(data.samples.groupby("Protocol").Sequence_No.nunique().max())
    pcap = run_dir / "capture.pcapng"
    if pcap.is_file():
        try:
            esp_ip, _ = analyze_wire.analyze_capture(
                pcap,
                run_dir,
                meta["wifi"]["ip"],
                count=meta["samples_per_protocol"],
                ports=meta.get("ports"),
            )
        except analyze_wire.WireError as exc:
            if not meta["wifi"]["ip"]:
                raise
            print(f"warning: {exc} Retrying with auto-detected ESP32 IP.")
            esp_ip, _ = analyze_wire.analyze_capture(
                pcap,
                run_dir,
                None,
                count=meta["samples_per_protocol"],
                ports=meta.get("ports"),
            )
        meta["esp_ip"] = esp_ip
    return meta


def print_summary(run_dir: Path) -> None:
    results = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    run = results["run"]
    print(
        f"\nRun {run['id']}  ({run['samples_per_protocol']} samples/protocol, "
        f"warm-up {run['config'].get('warmup')})"
    )
    header = (
        f"{'':6}{'mean':>9}{'median':>9}{'p95':>9}{'p99':>9}{'ok':>7}{'fail':>6}"
        f"{'wire B':>9}{'x':>7}{'frames':>8}{'retx':>6}{'loss%':>7}"
    )
    print(header + "\n" + "-" * len(header))
    for name, p in results["protocols"].items():
        r, w = p["rtt_ms"], p["wire"]
        wire = (
            (
                f"{w['wire_b_per_msg']:>9.1f}{w['overhead_x']:>7.2f}{w['frames_per_msg']:>8.2f}"
                f"{w['retx_frames']:>6}{w['loss_pct']:>7.2f}"
            )
            if w
            else f"{'(no capture)':>37}"
        )

        def num(v: float | None) -> str:
            return f"{v:>9.2f}" if v is not None else f"{'-':>9}"

        print(
            f"{name:6}{num(r['mean'])}{num(r['median'])}{num(r['p95'])}{num(r['p99'])}"
            f"{p['esp_ok']:>7}{p['esp_failed']:>6}{wire}"
        )
    if all(p["esp_ok"] == 0 for p in results["protocols"].values()):
        print(
            "\nEvery request failed. Most likely the ESP32 and this computer are on different "
            "networks (compare the ESP32 ip in serial.log with HOST_IP), or a firewall blocks "
            "the HTTP/MQTT ports (TCP) and the CoAP port (UDP). See docs/HOWTO.md, troubleshooting."
        )
    print(f"\nRTT in ms. Results: {run_dir / 'results.json'}\nFigures: {run_dir / 'figures'}")


# ---------------------------------------------------------------- live run


def run_live(args: argparse.Namespace, cfg: Settings, run_dir: Path, meta: dict) -> None:
    capture = not args.no_capture
    iface = args.iface or cfg.CAPTURE_IFACE or default_iface()
    port = preflight(cfg, args.port or cfg.SERIAL_PORT, iface, capture)
    total = args.count or cfg.samples_per_protocol
    print(
        "This computer: "
        + describe_network(cfg.host_ip(), default_iface())
        + "\nThe ESP32 must join a network in the same range (checked when it reports its IP)."
    )
    timeout = args.timeout or (cfg.expected_seconds * total / cfg.samples_per_protocol * 1.5 + 90)
    meta.update(iface=iface if capture else None, serial_port=port, host_ip=cfg.host_ip())
    meta["config"].update(
        cycles=cfg.BENCH_CYCLES,
        burst=cfg.BENCH_BURST,
        gap_ms=cfg.BENCH_GAP_MS,
        cycle_gap_ms=cfg.BENCH_CYCLE_GAP_MS,
    )

    handler = logging.FileHandler(run_dir / "receivers.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger("receivers").addHandler(handler)
    logging.getLogger("receivers").setLevel(logging.INFO)
    sink = (run_dir / "receivers.log").open("a", encoding="utf-8")
    lock = threading.Lock()

    def on_message(protocol: str, payload: dict) -> None:
        with lock:
            sink.write(
                f"{datetime.now().isoformat(timespec='milliseconds')} "
                f"{protocol} RX seq={payload.get('seq')}\n"
            )
            sink.flush()

    print(f"Run directory: {run_dir}")
    proc = None
    rx = None
    device = None
    progress = Progress(total, cfg.host_ip())
    try:
        if not args.no_reset:
            # Stop a still-running ESP32 so its old samples do not reach this run.
            device = hold_in_reset(port, args.baud)
        rx = start_receivers(
            cfg.HTTP_PORT,
            "127.0.0.1",
            cfg.MQTT_PORT,
            cfg.MQTT_TOPIC,
            None,
            cfg.COAP_PORT,
            on_message,
        )
        if capture:
            bpf = capture_filter(cfg.ports())
            proc = start_capture(iface, run_dir / "capture.pcapng", bpf)
            print(f"Capturing on {iface} ({bpf})")
        print(f"Reading {port} (timeout {timeout:.0f}s, Ctrl+C to stop early) ...")
        meta["start"] = datetime.now().isoformat(timespec="seconds")
        _, reason = read_serial_until_done(
            port,
            args.baud,
            progress.feed,
            reset=not args.no_reset,
            timeout_s=timeout,
            save_to=run_dir / "serial.log",
            device=device,
        )
        progress.render(final=True)
        meta["end"] = datetime.now().isoformat(timespec="seconds")
        meta["stop_reason"] = reason
        meta["receiver_counts"] = dict(rx.counts)
        print(f"Serial finished: {reason}; received {dict(rx.counts)}")
        meta["http_connections"] = rx.http_connections
        http_msgs = rx.counts["HTTP"]
        if http_msgs and rx.http_connections > max(2, http_msgs // 10):
            print(
                f"WARNING: HTTP used {rx.http_connections} TCP connections for {http_msgs} "
                "messages, so keep-alive is NOT working and HTTP RTT/overhead include a "
                "handshake every time. Do not describe this run as keep-alive.",
                file=sys.stderr,
            )
        elif http_msgs:
            print(
                f"HTTP keep-alive OK: {rx.http_connections} TCP connection(s), {http_msgs} messages"
            )
    finally:
        if device is not None:
            device.close()
        if proc is not None:
            stop_capture(proc)
        if rx is not None:
            rx.stop()
        sink.close()
        logging.getLogger("receivers").removeHandler(handler)
        handler.close()


def run_from_log(args: argparse.Namespace, cfg: Settings, run_dir: Path, meta: dict) -> None:
    if not args.from_log.is_file():
        raise SystemExit(f"error: log file not found: {args.from_log}")
    shutil.copy2(args.from_log, run_dir / "serial.log")
    if args.pcap:
        if not args.pcap.is_file():
            raise SystemExit(f"error: capture not found: {args.pcap}")
        shutil.copy2(args.pcap, run_dir / "capture.pcapng")
    meta["host_ip"] = cfg.HOST_IP or None
    meta["config"].update(
        cycles=cfg.BENCH_CYCLES,
        burst=cfg.BENCH_BURST,
        gap_ms=cfg.BENCH_GAP_MS,
        cycle_gap_ms=cfg.BENCH_CYCLE_GAP_MS,
    )
    meta["from_log"] = str(args.from_log)
    meta["from_pcap"] = str(args.pcap) if args.pcap else None


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m host.run_benchmark",
        description="Run a full benchmark (receivers, capture, serial, analysis, export) "
        "or re-analyse existing data with --from-log. Flashing is done by `python -m host flash`.",
    )
    parser.add_argument("--label", help="free text stored in meta.json (e.g. 'channel 11')")
    parser.add_argument("--no-capture", action="store_true", help="skip dumpcap (RTT only)")
    parser.add_argument("--port", help="serial port (default: SERIAL_PORT or auto-detect)")
    parser.add_argument(
        "--iface", help="capture interface (default: CAPTURE_IFACE or default route)"
    )
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument(
        "--count", type=int, help="samples per protocol (default: BENCH_CYCLES * BENCH_BURST)"
    )
    parser.add_argument(
        "--timeout", type=float, help="serial timeout in seconds (default: computed)"
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="leading sequence numbers excluded from RTT statistics (default 1)",
    )
    parser.add_argument(
        "--no-reset", action="store_true", help="do not pulse RTS to reset the ESP32"
    )
    parser.add_argument(
        "--from-log", type=Path, help="re-analyse this serial log instead of a live run"
    )
    parser.add_argument("--pcap", type=Path, help="capture to analyse together with --from-log")
    parser.add_argument(
        "--http-port", type=int, help="HTTP port in the capture (default: HTTP_PORT from .env)"
    )
    parser.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    parser.add_argument(
        "--to-report",
        action="store_true",
        help="also copy results.json and figures into the report directory",
    )
    args = parser.parse_args()
    if args.pcap and not args.from_log:
        parser.error("--pcap requires --from-log")

    cfg = load_settings()
    now = datetime.now()
    run_id = now.strftime("%Y%m%d-%H%M%S")
    run_dir = args.runs_dir / run_id
    meta: dict = {
        "id": run_id,
        "date": now.strftime("%Y-%m-%d"),
        "label": args.label,
        "git_rev": git_rev(),
        "config": {"warmup": args.warmup},
        "ports": {**cfg.ports(), **({"HTTP": str(args.http_port)} if args.http_port else {})},
    }
    try:
        run_dir.mkdir(parents=True)
        if args.from_log:
            run_from_log(args, cfg, run_dir, meta)
        else:
            run_live(args, cfg, run_dir, meta)
        print("Analysing ...")
        meta = analyze_run(run_dir, meta, args.warmup)
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        export_report.export(run_dir, args.to_report)
        write_latest(args.runs_dir, run_dir)
    except (PreflightError, ReceiverError, RuntimeError, ValueError, analyze_wire.WireError) as exc:
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        raise SystemExit(f"error: {exc}") from exc
    print_summary(run_dir)


if __name__ == "__main__":
    main()
