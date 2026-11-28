"""RTT statistics and plots from an ESP32 serial log.

Usage: python -m host.analyze_rtt serial.log [--warmup 1] [--output-dir DIR]
Writes rtt_audit.csv, rtt_summary.csv and rtt_mean/rtt_distribution/rtt_by_sequence.png.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

from host.logformat import PROTOCOLS, Boot, Done, Sample, WifiInfo, parse_lines  # noqa: E402

COLORS = {"HTTP": "#c0504d", "MQTT": "#4f81bd", "CoAP": "#9bbb59"}
ORDER = list(PROTOCOLS)
DPI = 300


@dataclass
class LogData:
    """Everything extracted from one serial log."""

    samples: pd.DataFrame
    wifi: list[WifiInfo] = field(default_factory=list)
    boot: Boot | None = None
    done: Done | None = None

    @property
    def first_wifi(self) -> WifiInfo | None:
        """The connection-time [WIFI] line (the one carrying channel/ip), if any."""
        return next(
            (w for w in self.wifi if w.channel is not None), self.wifi[0] if self.wifi else None
        )


def load_log(path: Path) -> LogData:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return log_from_lines(lines)


def log_from_lines(lines: list[str]) -> LogData:
    events = parse_lines(lines)
    rows = [
        {
            "Log_Line": e.line_no,
            "Protocol": e.protocol,
            "Sequence_No": e.seq,
            "RTT_us": round(e.rtt_ms * 1000) if e.rtt_ms is not None else 0,
            "RTT_ms": e.rtt_ms if e.rtt_ms is not None else 0.0,
            "Status": "RECEIVED" if e.ok else "FAILED",
        }
        for e in events
        if isinstance(e, Sample)
    ]
    if not rows:
        raise ValueError("No RTT lines found; check that the file is an ESP32 serial log")
    return LogData(
        samples=pd.DataFrame(rows),
        wifi=[e for e in events if isinstance(e, WifiInfo)],
        boot=next((e for e in events if isinstance(e, Boot)), None),
        done=next((e for e in events if isinstance(e, Done)), None),
    )


def summarize(frame: pd.DataFrame, warmup: int = 1, first_seq: int = 1) -> pd.DataFrame:
    """Per-protocol statistics over sequence numbers >= first_seq + warmup."""
    measured = frame[frame.Sequence_No >= first_seq + warmup]
    ok = measured[measured.Status == "RECEIVED"]
    summary = ok.groupby("Protocol").RTT_ms.agg(
        Mean="mean",
        Median="median",
        Min="min",
        P95=lambda s: s.quantile(0.95),
        P99=lambda s: s.quantile(0.99),
        Max="max",
        Standard_Deviation="std",
        Samples="count",
    )
    sent = measured.groupby("Protocol").size()
    # Keep protocols with zero successes (all failed) so the loss shows up as 100 %.
    summary = summary.reindex([p for p in ORDER if p in sent.index])
    summary["Sent"] = sent
    summary["Samples"] = summary.Samples.fillna(0).astype(int)
    summary["Failed"] = summary.Sent - summary.Samples
    summary["Loss_Pct"] = summary.Failed / summary.Sent * 100
    return summary


def _save(fig_path: Path) -> None:
    plt.tight_layout()
    plt.savefig(fig_path, dpi=DPI)
    plt.close()


def plot(frame: pd.DataFrame, output: Path) -> None:
    """`frame` holds successful, post-warm-up samples only."""
    output.mkdir(parents=True, exist_ok=True)
    order = [p for p in ORDER if p in set(frame.Protocol)]
    sns.set_theme(style="whitegrid")

    plt.figure(figsize=(8, 5))
    axis = sns.barplot(
        data=frame,
        x="Protocol",
        y="RTT_ms",
        errorbar=None,
        order=order,
        hue="Protocol",
        palette=COLORS,
        legend=False,
    )
    for container in axis.containers:
        axis.bar_label(container, fmt="%.1f ms")
    axis.set_title("RTT trung bình theo giao thức")
    axis.set_ylabel("RTT (ms)")
    axis.set_xlabel("Giao thức")
    _save(output / "rtt_mean.png")

    plt.figure(figsize=(8, 5))
    sns.boxplot(
        data=frame,
        x="Protocol",
        y="RTT_ms",
        order=order,
        hue="Protocol",
        palette=COLORS,
        legend=False,
    )
    axis = plt.gca()
    axis.set_yscale("log")
    axis.set_title("Phân bố RTT (thang log)")
    axis.set_ylabel("RTT (ms, thang log)")
    axis.set_xlabel("Giao thức")
    _save(output / "rtt_distribution.png")

    plt.figure(figsize=(10, 5))
    sns.lineplot(
        data=frame,
        x="Sequence_No",
        y="RTT_ms",
        hue="Protocol",
        hue_order=order,
        palette=COLORS,
        marker="o",
    )
    plt.yscale("log")
    plt.title("RTT theo số thứ tự bản tin (thang log)")
    plt.ylabel("RTT (ms, thang log)")
    plt.xlabel("Số thứ tự bản tin")
    _save(output / "rtt_by_sequence.png")


def analyze(
    serial_log: Path, output_dir: Path, warmup: int = 1, first_seq: int = 1, make_plots: bool = True
) -> tuple[LogData, pd.DataFrame]:
    """Full pipeline: parse, write CSVs (+ figures), return the data and summary."""
    output_dir.mkdir(parents=True, exist_ok=True)
    data = load_log(serial_log)
    data.samples.to_csv(output_dir / "rtt_audit.csv", index=False)
    summary = summarize(data.samples, warmup, first_seq)
    summary.to_csv(output_dir / "rtt_summary.csv")
    if make_plots:
        measured = data.samples[data.samples.Sequence_No >= first_seq + warmup]
        received = measured[measured.Status == "RECEIVED"]
        if received.empty:
            print(
                "warning: no sample succeeded, so no RTT figures. Check serial.log: if every "
                "request failed, the laptop is probably not on the ESP32's network.",
                file=sys.stderr,
            )
        else:
            plot(received, output_dir / "figures")
    return data, summary


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m host.analyze_rtt",
        description="RTT statistics and plots from a saved ESP32 serial log.",
    )
    parser.add_argument("serial_log", type=Path, help="serial log captured from the ESP32")
    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="leading sequence numbers excluded from statistics (TCP connect, ARP)",
    )
    parser.add_argument("--first-seq", type=int, default=1)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("benchmark_audit"),
        help="writes rtt_*.csv here and figures into <dir>/figures",
    )
    args = parser.parse_args()
    try:
        _, summary = analyze(args.serial_log, args.output_dir, args.warmup, args.first_seq)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(summary.round(3).to_string())


if __name__ == "__main__":
    main()
