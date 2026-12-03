"""Pure command construction for the showcase panes (no process is started here)."""

from __future__ import annotations

import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from host.config import ROOT, Settings, find_tool

PY = sys.executable
LEGACY = ROOT / "data" / "legacy-2026-11-20"


@dataclass(frozen=True)
class Pane:
    title: str
    argv: tuple[str, ...]
    why: str  # one line the presenter can say about this pane


def bpf(cfg: Settings) -> str:
    return " or ".join(f"port {p}" for p in cfg.ports().values())


def tshark_text_cmd(cfg: Settings, iface: str | None, pcap: Path | None) -> tuple[str, ...]:
    exe = find_tool("tshark") or "tshark"
    cols = (
        "-T", "fields", "-E", "separator=  ",
        "-e", "frame.number", "-e", "ip.src", "-e", "ip.dst",
        "-e", "_ws.col.Protocol", "-e", "frame.len", "-e", "_ws.col.Info",
    )  # fmt: skip
    if pcap:
        return (exe, "-r", str(pcap), *cols)
    return (exe, "-l", "-i", str(iface), "-f", bpf(cfg), *cols)


def build_panes(
    cfg: Settings,
    *,
    iface: str | None,
    port: str | None,
    out_dir: Path,
    replay: bool,
    broker_running: bool,
) -> list[Pane]:
    """Terminal panes in layout order. Wireshark's GUI window is launched separately."""
    pcap = LEGACY / "benchmark.pcapng" if replay else None
    suffix = " (REPLAY)" if replay else ""
    source = ("--pcap", str(pcap)) if pcap else ("--iface", str(iface))
    panes = [
        Pane(
            "tshark" + (suffix or " (live packets)"),
            tshark_text_cmd(cfg, iface, pcap),
            "Same packets as Wireshark, as text: who sent what, how many bytes.",
        ),
        Pane(
            "wire bytes per message" + suffix,
            (PY, "-m", "host.showcase.live_bytes", *source),
            "The paper's wire-overhead metric computed online from the packets.",
        ),
    ]
    if replay:
        panes.append(
            Pane(
                "dashboard (REPLAY)",
                (PY, "-m", "host", "demo-replay"),
                "RTT per protocol, replayed from the saved 2026-11-20 log.",
            )
        )
        return panes
    serial_log = out_dir / "serial.log"
    dash = (PY, "-m", "host.demo", "--serial", *([port] if port else []))
    panes += [
        Pane(
            "receivers (laptop side)",
            (PY, "-m", "host.receivers"),
            "HTTP server, MQTT subscriber and CoAP server: what the laptop really received.",
        ),
        Pane(
            "dashboard (ESP32 RTT)",
            (*dash, "--no-receivers", "--log", str(serial_log)),
            "RTT measured on the ESP32 with micros(), per protocol.",
        ),
        Pane(
            "raw ESP32 serial",
            (PY, "-m", "host.showcase.tail", str(serial_log)),
            "The unprocessed serial lines the dashboard parses.",
        ),
    ]
    if not broker_running:
        mosq = find_tool("mosquitto") or "mosquitto"
        panes.insert(
            2,
            Pane(
                "mosquitto broker -v",
                (mosq, "-v", "-c", str(ROOT / "config" / "mosquitto.conf")),
                "MQTT needs a broker; -v logs each CONNECT/PUBLISH.",
            ),
        )
    return panes


def wireshark_cmd(
    cfg: Settings, iface: str | None, pcap: Path | None, save_to: Path | None
) -> tuple[str, ...]:
    exe = find_tool("wireshark") or "wireshark"
    base = (exe, "-C", "wnet-showcase")
    if pcap:
        return (*base, "-r", str(pcap))
    out = ("-w", str(save_to)) if save_to else ()
    return (*base, "-k", "-i", str(iface), "-f", bpf(cfg), *out)


def wt_args(panes: list[Pane], cwd: Path = ROOT) -> list[str]:
    """Windows Terminal command line: first pane in a new window, the rest split alternately."""
    args = ["wt", "-w", "new"]
    for i, pane in enumerate(panes):
        if i:
            args += [";", "split-pane", "-H" if i % 2 else "-V"]
        else:
            args += ["new-tab"]
        args += ["--title", pane.title, "-d", str(cwd), *pane.argv]
    return args


def tmux_script(panes: list[Pane], session: str = "wnet-showcase") -> list[list[str]]:
    cmds = [["tmux", "new-session", "-d", "-s", session, "-x", "220", "-y", "55",
             shlex.join(panes[0].argv)]]  # fmt: skip
    for pane in panes[1:]:
        cmds.append(["tmux", "split-window", "-t", session, shlex.join(pane.argv)])
        cmds.append(["tmux", "select-layout", "-t", session, "tiled"])
    return cmds


def have_wt() -> bool:
    return shutil.which("wt") is not None
