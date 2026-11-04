#!/usr/bin/env python3
"""Export packet-level overhead and loss metrics from a pcap/pcapng capture."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import pyshark
import seaborn as sns

FILTERS = {
    "HTTP": "http.request.method == POST",
    "MQTT": "mqtt.msgtype == 3",
    "CoAP": "coap",
}
COLUMNS = [
    "Timestamp",
    "Protocol",
    "Sequence_No",
    "Frame_Length",
    "Payload_Bytes",
    "Overhead_Bytes",
    "Overhead_Pct",
    "Status",
]


def field(packet, *names):
    for name in names:
        value = packet
        try:
            for part in name.split("."):
                value = getattr(value, part)
            return str(value)
        except (AttributeError, KeyError, TypeError):
            pass
    return None


def payload_json(packet, protocol):
    names = {
        "HTTP": ("http.file_data", "data.data"),
        "MQTT": ("mqtt.msg", "data.data"),
        "CoAP": ("coap.payload", "data.data"),
    }[protocol]
    for value in (field(packet, *names),):
        if not value:
            continue
        try:
            value = bytes.fromhex(value.replace(":", "")).decode()
        except (ValueError, UnicodeDecodeError):
            pass
        match = re.search(r"\{[^{}]*\"seq\"\s*:\s*\d+[^{}]*\}", value)
        if match:
            try:
                result = json.loads(match.group())
                if "seq" in result:
                    return result
            except json.JSONDecodeError:
                pass
    return None


def read_protocol(path: Path, protocol: str) -> list[dict]:
    rows = []
    capture = pyshark.FileCapture(str(path), display_filter=FILTERS[protocol],
                                  keep_packets=False)
    try:
        for packet in capture:
            payload = payload_json(packet, protocol)
            frame_length = field(packet, "length", "frame_info.len")
            if payload is None or frame_length is None:
                continue
            payload_bytes = len(
                json.dumps(payload, separators=(",", ":")).encode("utf-8")
            )
            frame_length = int(frame_length)
            overhead = max(frame_length - payload_bytes, 0)
            rows.append({
                "Timestamp": str(getattr(packet, "sniff_time", "")),
                "Protocol": protocol,
                "Sequence_No": int(payload["seq"]),
                "Frame_Length": frame_length,
                "Payload_Bytes": payload_bytes,
                "Overhead_Bytes": overhead,
                "Overhead_Pct": overhead / payload_bytes * 100,
                "Status": "RECEIVED",
            })
    finally:
        capture.close()
    return rows


def add_loss_rows(rows, expected_start, expected_count):
    if not rows:
        return rows
    protocol = rows[0]["Protocol"]
    counts = Counter(row["Sequence_No"] for row in rows)
    seen = set(counts)
    for row in rows:
        row["Status"] = "DUPLICATE" if counts[row["Sequence_No"]] > 1 else "RECEIVED"
    expected = set(range(expected_start, expected_start + expected_count))
    rows.extend({
        "Timestamp": "",
        "Protocol": protocol,
        "Sequence_No": sequence,
        "Frame_Length": 0,
        "Payload_Bytes": 0,
        "Overhead_Bytes": 0,
        "Overhead_Pct": 0,
        "Status": "MISSING",
    } for sequence in sorted(expected - seen))
    return rows


def plot(frame: pd.DataFrame, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    received = frame[frame.Status != "MISSING"]
    sns.set_theme(style="whitegrid")
    means = received.groupby("Protocol", as_index=False).Overhead_Pct.mean()
    axis = sns.barplot(data=means, x="Protocol", y="Overhead_Pct")
    axis.bar_label(axis.containers[0], fmt="%.2f%%")
    axis.set_ylabel("Overhead (%)")
    plt.tight_layout()
    plt.savefig(output / "average_overhead.png", dpi=300)
    plt.close()
    sns.boxplot(data=received, x="Protocol", y="Frame_Length")
    plt.tight_layout()
    plt.savefig(output / "frame_length_boxplot.png", dpi=300)
    plt.close()
    loss = frame.assign(missing=frame.Status.eq("MISSING")).groupby("Protocol").missing.mean().mul(100)
    axis = sns.barplot(x=loss.index, y=loss.values)
    axis.bar_label(axis.containers[0], fmt="%.2f%%")
    axis.set_ylabel("Packet loss (%)")
    plt.tight_layout()
    plt.savefig(output / "packet_drop_rate.png", dpi=300)
    plt.close()


def capture_with_tshark(
    interface: str,
    seconds: int,
    capture_path: Path,
    capture_filter: str | None,
) -> None:
    command = [
        "tshark",
        "-i",
        interface,
        "-a",
        f"duration:{seconds}",
        "-w",
        str(capture_path),
    ]
    if capture_filter:
        command.extend(["-f", capture_filter])
    print(f"Capturing on {interface} for {seconds}s -> {capture_path}")
    try:
        subprocess.run(command, check=True)
    except FileNotFoundError as error:
        raise SystemExit("tshark was not found; install Wireshark first") from error
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"tshark capture failed with exit code {error.returncode}") from error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "capture",
        type=Path,
        nargs="?",
        help="Existing .pcap/.pcapng file; omit when using --interface",
    )
    parser.add_argument("--interface", help="Capture interface for automatic tshark capture")
    parser.add_argument(
        "--capture-seconds",
        type=int,
        default=60,
        help="Automatic capture duration (default: 60)",
    )
    parser.add_argument(
        "--capture-file",
        type=Path,
        default=Path("benchmark_capture.pcapng"),
        help="Output file for automatic capture",
    )
    parser.add_argument(
        "--capture-filter",
        help="Optional BPF filter, e.g. 'host 192.168.1.50'",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("benchmark_audit"))
    parser.add_argument("--expected-start", type=int)
    parser.add_argument("--expected-count", type=int)
    args = parser.parse_args()
    if args.capture_seconds <= 0:
        parser.error("--capture-seconds must be greater than zero")
    if args.interface:
        if args.capture is not None:
            parser.error("do not provide capture when using --interface")
        capture = args.capture_file
        capture.parent.mkdir(parents=True, exist_ok=True)
        capture_with_tshark(
            args.interface,
            args.capture_seconds,
            capture,
            args.capture_filter,
        )
    elif args.capture is not None:
        capture = args.capture
    else:
        parser.error("provide a capture file or use --interface")
    rows = []
    for protocol in FILTERS:
        protocol_rows = read_protocol(capture, protocol)
        if args.expected_start is not None and args.expected_count is not None:
            protocol_rows = add_loss_rows(protocol_rows, args.expected_start,
                                           args.expected_count)
        rows.extend(protocol_rows)
    if not rows:
        raise SystemExit("No benchmark JSON payloads found")
    frame = pd.DataFrame(rows, columns=COLUMNS)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output_dir / "packet_audit.csv", index=False)
    received = frame[frame.Status != "MISSING"]
    summary = received.groupby("Protocol").Overhead_Pct.agg(
        Mean="mean", Median="median", Min="min", Max="max",
        Standard_Deviation="std")
    summary["Total_Bandwidth_Bytes"] = received.groupby("Protocol").Frame_Length.sum()
    summary["Packet_Loss_Rate_Pct"] = (
        frame.groupby("Protocol").Status.apply(lambda values: (values == "MISSING").mean() * 100)
    )
    summary.to_csv(args.output_dir / "metrics_summary.csv")
    plot(frame, args.output_dir)
    print(summary.to_string())


if __name__ == "__main__":
    main()
