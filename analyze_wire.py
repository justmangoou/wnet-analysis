#!/usr/bin/env python3
"""Wire-level cost and delivery per protocol from a pcap (uses tshark fields).

Overhead = every byte on the wire (both directions, Ethernet frames incl.
handshakes, ACKs, responses, retransmissions) divided by delivered messages.
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

PORTS = {"HTTP": "8080", "MQTT": "1883", "CoAP": "5683"}
FIELDS = ["frame.number", "ip.src", "tcp.srcport", "tcp.dstport", "udp.srcport",
          "udp.dstport", "frame.len", "tcp.analysis.retransmission",
          "tcp.payload", "udp.payload"]
COLS = ["no", "src", "tsp", "tdp", "usp", "udp", "len", "retx", "tpay", "upay"]
SEQ = re.compile(rb'"seq":(\d+)')
JSON = re.compile(rb'\{"seq":\d+[^{}]*\}')


def load(capture: Path) -> pd.DataFrame:
    cmd = ["tshark", "-r", str(capture), "-T", "fields", "-E", "separator=,"]
    for field in FIELDS:
        cmd += ["-e", field]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    frame = pd.read_csv(io.StringIO(out), names=COLS, dtype=str, keep_default_na=False)
    frame["len"] = frame["len"].astype(int)
    ports = frame[["tsp", "tdp", "usp", "udp"]]
    frame["protocol"] = None
    for name, port in PORTS.items():
        frame.loc[(ports == port).any(axis=1), "protocol"] = name
    return frame[frame.protocol.notna()]


def payloads(hex_text: str) -> list[bytes]:
    try:
        return JSON.findall(bytes.fromhex(hex_text))
    except ValueError:
        return []


def analyze(frame: pd.DataFrame, esp_ip: str, first: int, count: int) -> pd.DataFrame:
    rows = []
    expected = set(range(first, first + count))
    for name, group in frame.groupby("protocol"):
        uplink = group[group.src == esp_ip]
        seqs, json_bytes, requests = [], [], 0
        for hex_text in uplink.tpay + uplink.upay:
            found = payloads(hex_text)
            for item in found:
                seqs.append(int(SEQ.search(item)[1]))
                json_bytes.append(len(item))
            requests += bool(found)
        delivered = len(set(seqs))
        payload = sum(json_bytes) / len(json_bytes)
        wire = group.len.sum() / delivered
        rows.append({
            "Protocol": name,
            "Sent": count,
            "Delivered": delivered,
            "Missing": len(expected - set(seqs)),
            "Duplicates": len(seqs) - delivered,
            "Payload_B": payload,
            "Wire_B_per_msg": wire,
            "Overhead_B": wire - payload,
            "Overhead_x": (wire - payload) / payload,
            "Frames_per_msg": len(group) / delivered,
            "Retransmitted_frames": int((group.retx == "1").sum()),
            "Total_frames": len(group),
            "Total_bytes": int(group.len.sum()),
        })
    return pd.DataFrame(rows).set_index("Protocol").loc[["HTTP", "MQTT", "CoAP"]]


def plot(summary: pd.DataFrame, output: Path) -> None:
    sns.set_theme(style="whitegrid")
    colors = {"HTTP": "#c0504d", "MQTT": "#4f81bd", "CoAP": "#9bbb59"}

    fig, axis = plt.subplots(figsize=(8, 5))
    axis.bar(summary.index, summary.Payload_B, color="#2e7d32", label="Payload")
    axis.bar(summary.index, summary.Overhead_B, bottom=summary.Payload_B,
             color="#bdbdbd", label="Overhead (header, bắt tay, ACK, phản hồi)")
    for i, (_, row) in enumerate(summary.iterrows()):
        axis.text(i, row.Wire_B_per_msg + 15, f"{row.Wire_B_per_msg:.0f} B\n({row.Overhead_x:.1f}× payload)",
                  ha="center", fontsize=9)
    axis.set_ylim(0, summary.Wire_B_per_msg.max() * 1.18)
    axis.set_ylabel("Byte trên đường truyền / bản tin")
    axis.set_title("Chi phí truyền một bản tin (tất cả khung hai chiều)")
    axis.legend(loc="center right")
    fig.tight_layout()
    fig.savefig(output / "wire_bytes_per_message.png", dpi=300)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    bars = axis.bar(summary.index, summary.Frames_per_msg,
                    color=[colors[p] for p in summary.index])
    axis.bar_label(bars, fmt="%.1f", padding=3)
    axis.set_ylabel("Số khung / bản tin")
    axis.set_title("Số khung mạng trung bình cho mỗi bản tin")
    fig.tight_layout()
    fig.savefig(output / "frames_per_message.png", dpi=300)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    loss = summary.Missing / summary.Sent * 100
    bars = axis.bar(summary.index, loss, color=[colors[p] for p in summary.index])
    axis.bar_label(bars, fmt="%.1f %%", padding=3)
    axis.set_ylim(0, max(loss.max() * 1.4, 1))
    axis.set_ylabel("Tỉ lệ bản tin không tới máy thu (%)")
    axis.set_title("Tỉ lệ mất bản tin tại máy thu")
    fig.tight_layout()
    fig.savefig(output / "packet_drop_rate.png", dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture", type=Path)
    parser.add_argument("--esp-ip", required=True, help="IP of the ESP32 in the capture")
    parser.add_argument("--first-seq", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--output-dir", type=Path, default=Path("benchmark_audit"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = analyze(load(args.capture), args.esp_ip, args.first_seq, args.count)
    summary.to_csv(args.output_dir / "wire_summary.csv")
    plot(summary, args.output_dir)
    print(summary.round(2).T.to_string())


if __name__ == "__main__":
    main()
