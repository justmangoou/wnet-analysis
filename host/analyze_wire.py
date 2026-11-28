"""Wire-level cost and delivery per protocol from a pcap (uses tshark fields).

Overhead = every byte on the wire (both directions, Ethernet frames incl. handshakes, ACKs,
responses, retransmissions) divided by delivered messages.

Usage: python -m host.analyze_wire capture.pcapng [--esp-ip IP] [--output-dir DIR]
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

from host.analyze_rtt import COLORS, DPI  # noqa: E402
from host.config import find_tool  # noqa: E402

PORTS = {"HTTP": "8080", "MQTT": "1883", "CoAP": "5683"}
ORDER = ["HTTP", "MQTT", "CoAP"]
FIELDS = [
    "frame.number",
    "ip.src",
    "tcp.srcport",
    "tcp.dstport",
    "udp.srcport",
    "udp.dstport",
    "frame.len",
    "frame.time_epoch",
    "tcp.analysis.retransmission",
    "tcp.payload",
    "udp.payload",
]
COLS = ["no", "src", "tsp", "tdp", "usp", "udp", "len", "time", "retx", "tpay", "upay"]
SEQ = re.compile(rb'"seq":(\d+)')
JSON = re.compile(rb'\{"seq":\d+[^{}]*\}')


class WireError(RuntimeError):
    """User-facing failure (tshark missing, unreadable capture, no sender found)."""


def load(capture: Path, ports: dict[str, str] | None = None) -> pd.DataFrame:
    """Read the capture with tshark; keep frames on the benchmark ports, tagged by protocol."""
    ports = ports or PORTS
    tshark = find_tool("tshark")
    if tshark is None:
        raise WireError(
            "tshark not found. Install Wireshark/tshark (Linux: `sudo apt install tshark`; "
            "macOS: `brew install wireshark`; "
            "Windows: `winget install WiresharkFoundation.Wireshark`)."
        )
    cmd = [tshark, "-r", str(capture), "-T", "fields", "-E", "separator=,"]
    for field in FIELDS:
        cmd += ["-e", field]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    except subprocess.CalledProcessError as exc:
        raise WireError(f"tshark could not read {capture}: {exc.stderr.strip()}") from exc
    frame = pd.read_csv(io.StringIO(out), names=COLS, dtype=str, keep_default_na=False)
    frame["len"] = frame["len"].astype(int)
    port_cols = frame[["tsp", "tdp", "usp", "udp"]]
    frame["protocol"] = None
    for name, port in ports.items():
        frame.loc[(port_cols == port).any(axis=1), "protocol"] = name
    return frame[frame.protocol.notna()]


def payloads(hex_text: str) -> list[bytes]:
    try:
        return JSON.findall(bytes.fromhex(hex_text))
    except ValueError:
        return []


def detect_esp_ip(frame: pd.DataFrame) -> str:
    """The ESP32 is the source that sends the JSON `{"seq":...}` payloads."""
    senders: Counter[str] = Counter()
    for src, tpay, upay in zip(frame.src, frame.tpay, frame.upay, strict=True):
        if src and payloads(tpay + upay):
            senders[src] += 1
    if not senders:
        raise WireError('No JSON payloads with "seq" found in the capture; cannot detect ESP32 IP.')
    return senders.most_common(1)[0][0]


def analyze(
    frame: pd.DataFrame, esp_ip: str, first: int = 1, count: int | None = None
) -> pd.DataFrame:
    """Per-protocol wire statistics. `count=None` means highest sequence seen - first + 1."""
    per_protocol = {}
    for name, group in frame.groupby("protocol"):
        uplink = group[group.src == esp_ip]
        seqs, json_bytes, times = [], [], []
        for hex_text, when in zip(uplink.tpay + uplink.upay, uplink.time, strict=True):
            for item in payloads(hex_text):
                seqs.append(int(SEQ.search(item)[1]))
                json_bytes.append(len(item))
                times.append(float(when))
        per_protocol[name] = (group, seqs, json_bytes, times)
    if not per_protocol:
        raise WireError(
            f"No frames on the benchmark ports ({'/'.join(PORTS.values())}) in the capture."
        )
    if count is None:
        highest = max((max(v[1]) for v in per_protocol.values() if v[1]), default=first)
        count = highest - first + 1
    expected = set(range(first, first + count))

    rows = []
    for name in ORDER:
        if name not in per_protocol:
            continue
        group, seqs, json_bytes, times = per_protocol[name]
        # The capture can hold more than this run. A restart of the ESP32 shows as the sequence
        # number dropping back (a TCP retransmission repeats a number but never drops by 20+).
        # t_first = start of this run (the last restart), or of the capture if none.
        restarts = [i for i in range(1, len(seqs)) if seqs[i] <= seqs[i - 1] - 20]
        t_first = times[restarts[-1]] if restarts else (min(times) if times else None)
        # 1. Leftovers: the ESP32 may still have been sending from an earlier run when the
        #    capture began (frames before t_first). Drop them and their frames.
        if restarts:
            t0 = t_first - 0.5  # keep the TCP handshake just before the first sample
            keep = [i for i, t in enumerate(times) if t >= t0]
            seqs, json_bytes, times = ([v[i] for i in keep] for v in (seqs, json_bytes, times))
            group = group[group.time.astype(float) >= t0]
        # 2. Extras: --count may stop the run while the ESP32 keeps sending. Ignore messages
        #    beyond the requested range that were sent after this run started, and their frames.
        extra = [
            t
            for t, q in zip(times, seqs, strict=True)
            if q not in expected and (t_first is None or t >= t_first)
        ]
        in_range = [i for i, q in enumerate(seqs) if q in expected]
        if not in_range:
            continue
        if extra:
            group = group[group.time.astype(float) < min(extra) - 0.01]
        seqs = [seqs[i] for i in in_range]
        json_bytes = [json_bytes[i] for i in in_range]
        delivered = len(set(seqs))
        payload = sum(json_bytes) / len(json_bytes)
        wire = group.len.sum() / delivered
        rows.append(
            {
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
            }
        )
    if not rows:
        raise WireError(f"No JSON payloads from {esp_ip} found; is --esp-ip correct?")
    return pd.DataFrame(rows).set_index("Protocol")


def plot(summary: pd.DataFrame, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")
    colors = [COLORS[p] for p in summary.index]

    fig, axis = plt.subplots(figsize=(8, 5))
    axis.bar(summary.index, summary.Payload_B, color="#2e7d32", label="Payload")
    axis.bar(
        summary.index,
        summary.Overhead_B,
        bottom=summary.Payload_B,
        color="#bdbdbd",
        label="Overhead (header, bắt tay, ACK, phản hồi)",
    )
    for i, (_, row) in enumerate(summary.iterrows()):
        axis.text(
            i,
            row.Wire_B_per_msg + 15,
            f"{row.Wire_B_per_msg:.0f} B\n({row.Overhead_x:.1f}× payload)",
            ha="center",
            fontsize=9,
        )
    axis.set_ylim(0, summary.Wire_B_per_msg.max() * 1.18)
    axis.set_ylabel("Byte trên đường truyền / bản tin")
    axis.set_title("Chi phí truyền một bản tin (tất cả khung hai chiều)")
    axis.legend(loc="center right")
    fig.tight_layout()
    fig.savefig(output / "wire_bytes_per_message.png", dpi=DPI)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    bars = axis.bar(summary.index, summary.Frames_per_msg, color=colors)
    axis.bar_label(bars, fmt="%.1f", padding=3)
    axis.set_ylabel("Số khung / bản tin")
    axis.set_title("Số khung mạng trung bình cho mỗi bản tin")
    fig.tight_layout()
    fig.savefig(output / "frames_per_message.png", dpi=DPI)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    loss = summary.Missing / summary.Sent * 100
    bars = axis.bar(summary.index, loss, color=colors)
    axis.bar_label(bars, fmt="%.1f %%", padding=3)
    axis.set_ylim(0, max(loss.max() * 1.4, 1))
    axis.set_ylabel("Tỉ lệ bản tin không tới máy thu (%)")
    axis.set_title("Tỉ lệ mất bản tin tại máy thu")
    fig.tight_layout()
    fig.savefig(output / "packet_drop_rate.png", dpi=DPI)
    plt.close(fig)


def analyze_capture(
    capture: Path,
    output_dir: Path,
    esp_ip: str | None = None,
    first: int = 1,
    count: int | None = None,
    make_plots: bool = True,
    ports: dict[str, str] | None = None,
) -> tuple[str, pd.DataFrame]:
    """Full pipeline; returns (esp_ip, summary) and writes wire_summary.csv + figures."""
    output_dir.mkdir(parents=True, exist_ok=True)
    frame = load(capture, ports)
    esp_ip = esp_ip or detect_esp_ip(frame)
    summary = analyze(frame, esp_ip, first, count)
    summary.to_csv(output_dir / "wire_summary.csv")
    if make_plots:
        plot(summary, output_dir / "figures")
    return esp_ip, summary


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m host.analyze_wire",
        description="Wire bytes, frames, retransmissions and loss per protocol from a pcap.",
    )
    parser.add_argument("capture", type=Path)
    parser.add_argument("--esp-ip", help="ESP32 IP in the capture (default: auto-detect)")
    parser.add_argument("--first-seq", type=int, default=1)
    parser.add_argument(
        "--count", type=int, help="messages sent per protocol (default: highest seq)"
    )
    for name, default in PORTS.items():
        parser.add_argument(
            f"--{name.lower()}-port", default=default, help=f"{name} port in the capture"
        )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("benchmark_audit"),
        help="writes wire_summary.csv here and figures into <dir>/figures",
    )
    args = parser.parse_args()
    try:
        esp_ip, summary = analyze_capture(
            args.capture,
            args.output_dir,
            args.esp_ip,
            args.first_seq,
            args.count,
            ports={n: str(getattr(args, f"{n.lower()}_port")) for n in PORTS},
        )
    except WireError as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"ESP32 IP: {esp_ip}")
    print(summary.round(2).T.to_string())


if __name__ == "__main__":
    main()
