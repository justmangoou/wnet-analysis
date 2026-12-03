"""Live "wire bytes per message" table fed by `tshark -l` (same metric as analyze_wire, online).

    python -m host.showcase.live_bytes --iface IF      # live capture
    python -m host.showcase.live_bytes --pcap FILE     # replay a saved capture (labelled REPLAY)

Wire bytes = every frame on the benchmark ports (both directions, handshakes, ACKs).
A message is counted once per (protocol, seq), from the JSON `{"seq":N,...}` seen on the wire.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

from host.config import find_tool, load_settings

FIELDS = [
    "tcp.srcport",
    "tcp.dstport",
    "udp.srcport",
    "udp.dstport",
    "frame.len",
    "tcp.payload",
    "udp.payload",
]
ORDER = ("HTTP", "MQTT", "CoAP")
SEQ = re.compile(rb'\{"seq":(\d+)')


@dataclass
class Stat:
    frames: int = 0
    bytes: int = 0
    seqs: set[int] = field(default_factory=set)

    @property
    def messages(self) -> int:
        return len(self.seqs)

    @property
    def bytes_per_msg(self) -> float | None:
        return self.bytes / self.messages if self.messages else None

    @property
    def frames_per_msg(self) -> float | None:
        return self.frames / self.messages if self.messages else None


class Tally:
    """Accumulates per-protocol frames/bytes from tab-separated tshark field lines."""

    def __init__(self, ports: dict[str, str]) -> None:
        self.ports = ports
        self.stats = {name: Stat() for name in ORDER}

    def feed(self, line: str) -> str | None:
        """Consume one line; return the protocol it belonged to (None if ignored)."""
        cols = line.rstrip("\r\n").split("\t")
        cols += [""] * (len(FIELDS) - len(cols))
        tsp, tdp, usp, udp, length, tpay, upay = cols[: len(FIELDS)]
        if not length.isdigit():
            return None
        port_set = {tsp, tdp, usp, udp}
        proto = next((n for n in ORDER if self.ports.get(n) in port_set), None)
        if proto is None:
            return None
        stat = self.stats[proto]
        stat.frames += 1
        stat.bytes += int(length)
        try:
            raw = bytes.fromhex(tpay + upay)
        except ValueError:
            raw = b""
        for match in SEQ.finditer(raw):
            stat.seqs.add(int(match[1]))
        return proto


def tshark_cmd(source: list[str]) -> list[str]:
    exe = find_tool("tshark")
    if exe is None:
        raise SystemExit("error: tshark not found - install Wireshark/tshark.")
    cmd = [exe, *source, "-l", "-T", "fields", "-E", "separator=/t"]
    for f in FIELDS:
        cmd += ["-e", f]
    return cmd


def render(tally: Tally, mode: str):
    from rich.table import Table

    table = Table(title=f"Wire cost per message ({mode})", expand=True)
    for col in ("Protocol", "Messages", "Frames", "Frames/msg", "Wire bytes", "Bytes/msg"):
        table.add_column(col, justify="right" if col != "Protocol" else "left")
    for name in ORDER:
        s = tally.stats[name]
        bpm = f"{s.bytes_per_msg:.0f}" if s.bytes_per_msg is not None else "-"
        fpm = f"{s.frames_per_msg:.1f}" if s.frames_per_msg is not None else "-"
        table.add_row(name, str(s.messages), str(s.frames), fpm, str(s.bytes), bpm)
    return table


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m host.showcase.live_bytes")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--iface", help="capture interface (see `dumpcap -D`)")
    src.add_argument("--pcap", help="read a saved capture instead (REPLAY)")
    ns = p.parse_args(argv)
    cfg = load_settings()
    ports = cfg.ports()
    if ns.pcap:
        source, mode = ["-r", ns.pcap], "REPLAY of a saved capture"
    else:
        bpf = " or ".join(f"port {v}" for v in ports.values())
        source, mode = ["-i", ns.iface, "-f", bpf], "LIVE"
    from rich.live import Live

    tally = Tally(ports)
    proc = subprocess.Popen(
        tshark_cmd(source), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    )
    try:
        with Live(render(tally, mode), refresh_per_second=4) as live:
            last = 0.0
            for line in proc.stdout or []:
                tally.feed(line)
                if time.monotonic() - last > 0.25:
                    live.update(render(tally, mode))
                    last = time.monotonic()
            live.update(render(tally, mode))
            if ns.pcap:
                print("\nReplay finished. Press Ctrl+C to close.")
                while True:
                    time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
