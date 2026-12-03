"""Launch the multi-window showcase.

    python -m host showcase            live: real ESP32, real Wi-Fi, real packets
    python -m host showcase --replay   same windows from the saved 2026-11-20 data (fallback)

Every window is the real tool running on real data; this launcher only opens them side by
side so the audience sees each layer at once. REPLAY windows are labelled as such.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from host.config import IS_WINDOWS, ROOT, default_iface, find_serial_port, find_tool, load_settings
from host.showcase import layout

PROFILE_SRC = Path(__file__).parent / "wireshark_profile"


def broker_up(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def profile_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA", Path.home())) / "Wireshark"
    else:
        base = Path.home() / ".config" / "wireshark"
    return base / "profiles" / "wnet-showcase"


def install_profile() -> None:
    dest = profile_dir()
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("colorfilters", "preferences"):
        shutil.copyfile(PROFILE_SRC / name, dest / name)
    print(f"Wireshark profile 'wnet-showcase' installed in {dest}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m host showcase", description=__doc__)
    p.add_argument("--replay", action="store_true", help="use saved data, no hardware")
    p.add_argument("--iface", help="capture interface (default: CAPTURE_IFACE)")
    p.add_argument("--port", help="serial port (default: SERIAL_PORT or auto-detect)")
    p.add_argument("--no-wireshark", action="store_true", help="terminal panes only")
    p.add_argument("--dry-run", action="store_true", help="print the commands, start nothing")
    ns = p.parse_args(argv)

    cfg = load_settings()
    iface = ns.iface or cfg.CAPTURE_IFACE or default_iface()
    port = None
    if not ns.replay and not ns.dry_run:
        if not iface:
            print("error: set CAPTURE_IFACE in .env or pass --iface (see `dumpcap -D`).")
            return 1
        if find_tool("tshark") is None or find_tool("wireshark") is None:
            print("error: Wireshark/tshark not found: winget install WiresharkFoundation.Wireshark")
            return 1
        try:
            port = find_serial_port(ns.port or cfg.SERIAL_PORT)
        except RuntimeError as exc:
            print(f"error: {exc}\nNo ESP32? Use: python -m host showcase --replay")
            return 1
    out_dir = ROOT / "data" / "showcase" / datetime.now().strftime("%Y%m%d-%H%M%S")
    running = broker_up("127.0.0.1", cfg.MQTT_PORT)
    panes = layout.build_panes(
        cfg, iface=iface, port=port, out_dir=out_dir, replay=ns.replay, broker_running=running
    )
    ws = None
    if not ns.no_wireshark:
        ws = layout.wireshark_cmd(
            cfg,
            iface,
            layout.LEGACY / "benchmark.pcapng" if ns.replay else None,
            None if ns.replay else out_dir / "capture.pcapng",
        )

    print("Panes:")
    for pane in panes:
        print(f"  - {pane.title}: {pane.why}")
    if ws:
        print("  - Wireshark GUI: packet list colored per protocol (live capture is saved)")
    if ns.dry_run:
        for pane in panes:
            print(" ".join(pane.argv))
        if ws:
            print(" ".join(ws))
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    children: list[subprocess.Popen] = []
    try:
        if ws:
            install_profile()
            children.append(subprocess.Popen(ws, cwd=ROOT))
            time.sleep(2)
        if layout.have_wt():
            subprocess.Popen(layout.wt_args(panes))
        elif IS_WINDOWS:
            new_console = subprocess.CREATE_NEW_CONSOLE  # type: ignore[attr-defined]
            for pane in panes:
                children.append(subprocess.Popen(pane.argv, cwd=ROOT, creationflags=new_console))
        elif shutil.which("tmux"):
            for cmd in layout.tmux_script(panes):
                subprocess.run(cmd, check=True)
            print("Attach with: tmux attach -t wnet-showcase")
        else:
            print("No Windows Terminal or tmux: run each command above in its own terminal.")
            return 1
        print("\nShowcase running. Press Ctrl+C here to close the Wireshark/console windows.")
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
