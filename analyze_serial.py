#!/usr/bin/env python3
"""Parse ESP32 RTT logs and generate audit CSVs and presentation plots."""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

LINE = re.compile(
    r"^\[(?P<protocol>HTTP|MQTT|CoAP)\]\s+seq=(?P<seq>\d+).*?"
    r"(?:RTT|latency)=(?P<rtt_us>\d+)\s+us\s+\((?P<rtt_ms>[\d.]+)\s+ms\)"
)


def read_serial(port: str, baud: int, last_seq: int, reset: bool,
                save_to: Path) -> list[str]:
    """Read the ESP32 live until the CoAP line of last_seq arrives (or Ctrl+C)."""
    import serial

    lines: list[str] = []
    device = None
    log_file = save_to.open("w", encoding="utf-8")
    print(f"Reading {port} until seq={last_seq} (Ctrl+C to stop early)", flush=True)
    try:
        while True:
            try:
                if device is None:
                    device = serial.Serial(port, baud, timeout=1)
                    if reset:  # pulse RTS so the run starts again at the first sequence
                        device.dtr = False
                        device.rts = True
                        time.sleep(0.1)
                        device.rts = False
                        reset = False
                line = device.readline().decode("utf-8", errors="replace").rstrip()
            except (serial.SerialException, OSError):
                # USB-serial chips drop out briefly when the ESP32 resets; reopen.
                if device is not None:
                    device.close()
                    device = None
                time.sleep(0.5)
                continue
            if not line:
                continue
            print(line, flush=True)
            lines.append(line)
            log_file.write(line + "\n")
            log_file.flush()
            match = LINE.search(line)
            if match and match["protocol"] == "CoAP" and int(match["seq"]) >= last_seq:
                break
    except KeyboardInterrupt:
        print("\nStopped early.")
    finally:
        log_file.close()
        if device is not None:
            device.close()
    print(f"Saved raw log to {save_to}")
    return lines


HTTP_FAILED = re.compile(r"^\[HTTP\]\s+seq=(?P<seq>\d+).*result=failed")


def parse_log(lines: list[str]) -> pd.DataFrame:
    rows = []
    http_failed = {int(m["seq"]) for line in lines if (m := HTTP_FAILED.search(line))}
    for line_number, line in enumerate(lines, 1):
        match = LINE.search(line)
        if match:
            rows.append(
                {
                    "Log_Line": line_number,
                    "Protocol": match["protocol"],
                    "Sequence_No": int(match["seq"]),
                    "RTT_us": int(match["rtt_us"]),
                    "RTT_ms": float(match["rtt_ms"]),
                    "Status": (
                        "FAILED"
                        if (match["protocol"] == "CoAP" and int(match["rtt_us"]) == 0)
                        or (match["protocol"] == "HTTP" and int(match["seq"]) in http_failed)
                        else "RECEIVED"
                    ),
                }
            )
    if not rows:
        raise RuntimeError("No RTT lines found; check that serial output was captured")
    return pd.DataFrame(rows)


def plot(frame: pd.DataFrame, output: Path) -> None:
    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(8, 5))
    axis = sns.barplot(data=frame, x="Protocol", y="RTT_ms", errorbar=None,
                       order=["HTTP", "MQTT", "CoAP"])
    axis.bar_label(axis.containers[0], fmt="%.1f ms")
    axis.set_title("RTT trung bình theo giao thức")
    axis.set_ylabel("RTT (ms)")
    axis.set_xlabel("Giao thức")
    plt.tight_layout()
    plt.savefig(output / "rtt_mean.png", dpi=300)
    plt.close()

    plt.figure(figsize=(8, 5))
    sns.boxplot(data=frame, x="Protocol", y="RTT_ms", order=["HTTP", "MQTT", "CoAP"])
    axis = plt.gca()
    axis.set_yscale("log")
    axis.set_title("Phân bố RTT (thang log)")
    axis.set_ylabel("RTT (ms, thang log)")
    axis.set_xlabel("Giao thức")
    plt.tight_layout()
    plt.savefig(output / "rtt_distribution.png", dpi=300)
    plt.close()

    plt.figure(figsize=(10, 5))
    sns.lineplot(data=frame, x="Sequence_No", y="RTT_ms", hue="Protocol", hue_order=["HTTP", "MQTT", "CoAP"],
                 marker="o")
    plt.yscale("log")
    plt.title("RTT theo số thứ tự bản tin (thang log)")
    plt.ylabel("RTT (ms, thang log)")
    plt.xlabel("Số thứ tự bản tin")
    plt.tight_layout()
    plt.savefig(output / "rtt_by_sequence.png", dpi=300)
    plt.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("serial_log", type=Path, nargs="?",
                        help="Saved log file; omit when using --port")
    parser.add_argument("--port", help="Serial port to read live, e.g. /dev/cu.usbserial-0001")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--reset", action="store_true", help="Reset the ESP32 before reading")
    parser.add_argument("--save-log", type=Path, default=Path("serial.log"))
    parser.add_argument("--first-seq", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000, help="Samples to wait for")
    parser.add_argument("--output-dir", type=Path, default=Path("benchmark_audit"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.port:
        lines = read_serial(args.port, args.baud, args.first_seq + args.count - 1,
                            args.reset, args.save_log)
    elif args.serial_log:
        lines = args.serial_log.read_text(errors="replace").splitlines()
    else:
        parser.error("provide a log file or --port")
    frame = parse_log(lines)
    frame.to_csv(args.output_dir / "rtt_audit.csv", index=False)
    ok = frame[frame.Status == "RECEIVED"]
    summary = ok.groupby("Protocol").RTT_ms.agg(
        Mean="mean",
        Median="median",
        Min="min",
        Max="max",
        Standard_Deviation="std",
        Samples="count",
    )
    summary["Sent"] = frame.groupby("Protocol").size()
    summary["Failed"] = summary.Sent - summary.Samples
    summary["Loss_Pct"] = summary.Failed / summary.Sent * 100
    summary.to_csv(args.output_dir / "rtt_summary.csv")
    plot(ok, args.output_dir)
    print(summary.to_string())


if __name__ == "__main__":
    main()
