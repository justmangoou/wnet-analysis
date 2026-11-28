"""Turn a run directory into results.json (+ copy figures/results into the report).

Usage: python -m host.export_report data/runs/latest [--to-report]
Reads rtt_summary.csv, rtt_audit.csv, wire_summary.csv (optional) and meta.json (optional).
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from pathlib import Path

import pandas as pd

from host.config import REPORT_DIR
from host.logformat import PROTOCOLS


def _num(value: object, digits: int = 2) -> float | int | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return round(float(value), digits)


def _rtt(row: pd.Series) -> dict[str, float | int | None]:
    return {
        "mean": _num(row.Mean),
        "median": _num(row.Median),
        "p95": _num(row.P95),
        "p99": _num(row.P99),
        "min": _num(row.Min),
        "max": _num(row.Max),
        "std": _num(row.Standard_Deviation),
        "n": int(row.Samples),
    }


def _wire(row: pd.Series) -> dict[str, float | int | None]:
    return {
        "delivered": int(row.Delivered),
        "missing": int(row.Missing),
        "loss_pct": _num(row.Missing / row.Sent * 100),
        "duplicates": int(row.Duplicates),
        "payload_b": _num(row.Payload_B),
        "wire_b_per_msg": _num(row.Wire_B_per_msg),
        "overhead_b": _num(row.Overhead_B),
        "overhead_x": _num(row.Overhead_x),
        "frames_per_msg": _num(row.Frames_per_msg),
        "retx_frames": int(row.Retransmitted_frames),
    }


def build_results(run_dir: Path) -> dict:
    """Assemble the results.json structure documented in docs/ARCHITECTURE.md."""
    meta_path = run_dir / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
    rtt = pd.read_csv(run_dir / "rtt_summary.csv", index_col="Protocol")
    audit = pd.read_csv(run_dir / "rtt_audit.csv")
    wire_path = run_dir / "wire_summary.csv"
    wire = pd.read_csv(wire_path, index_col="Protocol") if wire_path.is_file() else None

    wifi = meta.get("wifi") or {}
    config = dict(meta.get("config") or {})
    run_id = meta.get("id", run_dir.name)
    per_protocol_total = audit.groupby("Protocol").Sequence_No.nunique()
    protocols = {}
    for name in PROTOCOLS:
        if name not in rtt.index:
            continue
        row = rtt.loc[name]
        protocols[name] = {
            "rtt_ms": _rtt(row),
            "esp_sent": int(row.Sent),
            "esp_ok": int(row.Samples),
            "esp_failed": int(row.Failed),
            "wire": _wire(wire.loc[name]) if wire is not None and name in wire.index else None,
        }
    return {
        "run": {
            "id": run_id,
            "date": meta.get("date") or f"{run_id[:4]}-{run_id[4:6]}-{run_id[6:8]}",
            "label": meta.get("label"),
            "esp_ip": meta.get("esp_ip"),
            "host_ip": meta.get("host_ip"),
            "wifi": {
                "channel": wifi.get("channel"),
                "rssi_dbm": wifi.get("rssi_dbm"),
                "ssid": wifi.get("ssid"),
            },
            "config": config,
            "samples_per_protocol": int(per_protocol_total.max()),
        },
        "protocols": protocols,
    }


def export(run_dir: Path, to_report: bool = False, report_dir: Path = REPORT_DIR) -> Path:
    """Write <run_dir>/results.json; with `to_report` also copy it and the figures."""
    results = build_results(run_dir)
    target = run_dir / "results.json"
    target.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if to_report:
        assets = report_dir / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        for figure in sorted((run_dir / "figures").glob("*.png")):
            shutil.copy2(figure, assets / figure.name)
        shutil.copy2(target, report_dir / "results.json")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m host.export_report",
        description="Build results.json from a run directory.",
    )
    parser.add_argument("run_dir", type=Path)
    parser.add_argument(
        "--to-report",
        action="store_true",
        help="also copy results.json and figures into the report directory",
    )
    parser.add_argument("--report-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args()
    try:
        path = export(args.run_dir, args.to_report, args.report_dir)
    except (OSError, KeyError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    print(f"wrote {path}" + (f" and copied to {args.report_dir}" if args.to_report else ""))


if __name__ == "__main__":
    main()
