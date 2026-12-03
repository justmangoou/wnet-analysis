"""Configuration shared by all host tools: `.env` file, environment overrides, helpers."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"


REPORT_DIR = ROOT / "report"  # Typst paper: ieee.typ reads results.json + assets/
RUNS_DIR = ROOT / "data" / "runs"

# USB-serial bridges found on ESP32 dev boards (vendor id, product id or None = any).
USB_BRIDGES = (
    (0x10C4, 0xEA60),  # Silicon Labs CP210x
    (0x1A86, 0x7523),  # WCH CH340
    (0x1A86, 0x55D4),  # WCH CH9102
    (0x0403, None),  # FTDI
    (0x303A, None),  # Espressif native USB
)


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Supports quotes, blank lines and `#` comments."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if value[:1] in "\"'" and value.count(value[0]) >= 2:
            value = value[1 : value.index(value[0], 1)]
        else:
            value = value.split(" #", 1)[0].strip()
        values[key.strip()] = value
    return values


@dataclass
class Settings:
    WIFI_SSID: str = ""
    WIFI_PASSWORD: str = ""
    HOST_IP: str = ""
    HTTP_PORT: int = 8080
    MQTT_PORT: int = 1883
    COAP_PORT: int = 5683
    MQTT_TOPIC: str = "benchmark/telemetry"
    BENCH_CYCLES: int = 100
    BENCH_BURST: int = 10
    BENCH_GAP_MS: int = 25
    BENCH_CYCLE_GAP_MS: int = 1000
    DEMO_INTERVAL_MS: int = 1000
    SERIAL_PORT: str = ""
    CAPTURE_IFACE: str = ""

    @property
    def samples_per_protocol(self) -> int:
        return self.BENCH_CYCLES * self.BENCH_BURST

    @property
    def expected_seconds(self) -> float:
        """Rough duration of one benchmark run (used to size timeouts)."""
        per_cycle = self.BENCH_BURST * self.BENCH_GAP_MS * 3 + self.BENCH_CYCLE_GAP_MS
        return self.BENCH_CYCLES * per_cycle / 1000

    def ports(self) -> dict[str, str]:
        """Protocol -> port, as strings (tshark fields and BPF filters)."""
        return {
            "HTTP": str(self.HTTP_PORT),
            "MQTT": str(self.MQTT_PORT),
            "CoAP": str(self.COAP_PORT),
        }

    def host_ip(self) -> str:
        return self.HOST_IP or lan_ip()

    def as_dict(self) -> dict[str, object]:
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data["WIFI_PASSWORD"] = "***" if self.WIFI_PASSWORD else ""
        return data


def load_settings(root: Path = ROOT, environ: dict[str, str] | None = None) -> Settings:
    """Defaults < .env.example < .env < environment variables."""
    merged: dict[str, str] = {}
    merged.update(parse_env_file(root / ".env.example"))
    merged.update(parse_env_file(root / ".env"))
    env = os.environ if environ is None else environ
    settings = Settings()
    for f in fields(Settings):
        raw = env.get(f.name, merged.get(f.name))
        if raw is None:
            continue
        default = getattr(settings, f.name)
        try:
            setattr(settings, f.name, int(raw) if isinstance(default, int) else raw)
        except ValueError:
            raise ValueError(f"{f.name} must be an integer, got {raw!r}") from None
    return settings


def lan_ip() -> str:
    """IPv4 address of this machine on the LAN (the one used to reach the internet)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def default_iface() -> str | None:
    """Interface of the default route. Linux: `ip route get`; macOS: `route get`.

    Windows has no reliable equivalent for dumpcap names, so return None; callers then
    require --iface / CAPTURE_IFACE (see `dumpcap -D`).
    """
    if IS_WINDOWS:
        return None
    cmd, key = (
        (["route", "-n", "get", "default"], "interface:")
        if IS_MACOS
        else (["ip", "route", "get", "1.1.1.1"], "dev")
    )
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    if key in out and out.index(key) + 1 < len(out):
        return out[out.index(key) + 1]
    return None


def find_tool(name: str) -> str | None:
    """Locate an external tool on PATH, falling back to the default Windows install dirs."""
    found = shutil.which(name)
    if found or not IS_WINDOWS:
        return found
    dirs = {
        "dumpcap": ["Wireshark"],
        "tshark": ["Wireshark"],
        "wireshark": ["Wireshark"],
        "mosquitto": ["mosquitto"],
        "typst": [],
    }.get(name, [])
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(var)
        for folder in dirs:
            if base:
                exe = Path(base) / folder / f"{name}.exe"
                if exe.is_file():
                    return str(exe)
    return None


def _list_ports() -> list:
    try:
        from serial.tools import list_ports
    except ImportError:  # pyserial missing: nothing to enumerate
        return []
    return list(list_ports.comports())


def _is_usb_serial(port) -> bool:
    vid, pid = port.vid, port.pid
    if vid is not None and any(vid == v and p in (None, pid) for v, p in USB_BRIDGES):
        return True
    text = f"{port.description} {port.manufacturer or ''}".lower()
    if any(k in text for k in ("cp210", "ch340", "ch910", "ftdi", "silicon labs", "usb")):
        return True
    return port.device.startswith(
        ("/dev/ttyUSB", "/dev/ttyACM", "/dev/cu.usbserial", "/dev/cu.SLAB", "/dev/cu.wchusb")
    )


def serial_candidates() -> list[str]:
    """Serial ports that look like an ESP32 USB bridge (via pyserial's port listing)."""
    ports = sorted(_list_ports(), key=lambda p: p.device)
    known = [p for p in ports if p.vid is not None and _is_usb_serial(p)]
    chosen = known or [p for p in ports if _is_usb_serial(p)]
    return [p.device for p in chosen]


def find_serial_port(preferred: str = "") -> str:
    """Return the configured port, or the only USB-serial device found."""
    if preferred:
        return preferred
    candidates = serial_candidates()
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise RuntimeError(
            "No ESP32 serial port found (looked for CP210x, CH340, FTDI and other USB serial "
            "devices). Plug in the board, install its USB driver, or set SERIAL_PORT in .env "
            "/ pass --port (e.g. COM3, /dev/ttyUSB0)."
        )
    raise RuntimeError(
        "Several serial ports found: " + ", ".join(candidates) + ". "
        "Choose one with SERIAL_PORT in .env or --port."
    )


def read_latest(runs_dir: Path = RUNS_DIR) -> Path | None:
    """Directory of the newest run: the `latest` symlink, else the LATEST text file."""
    link = runs_dir / "latest"
    if link.exists():
        return link.resolve()
    marker = runs_dir / "LATEST"
    if marker.is_file():
        target = runs_dir / marker.read_text(encoding="utf-8").strip()
        if target.is_dir():
            return target
    return None


def write_latest(runs_dir: Path, run_dir: Path) -> None:
    """Point `latest` at run_dir: symlink where possible, else a LATEST text file."""
    link = runs_dir / "latest"
    marker = runs_dir / "LATEST"
    if link.is_symlink() or link.exists():
        link.unlink()
    try:
        link.symlink_to(run_dir.name)
        marker.unlink(missing_ok=True)
    except (OSError, NotImplementedError):
        marker.write_text(run_dir.name + "\n", encoding="utf-8")


def wifi_name() -> str | None:
    """Name of the Wi-Fi network this computer is connected to, or None (Ethernet / unknown)."""
    if IS_WINDOWS:
        cmd = ["netsh", "wlan", "show", "interfaces"]
    elif IS_MACOS:
        cmd = ["networksetup", "-getairportnetwork", "en0"]
    else:
        cmd = ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        line = line.strip()
        if IS_WINDOWS and line.startswith("SSID") and not line.startswith("SSID name"):
            return line.split(":", 1)[1].strip() or None
        if IS_MACOS and "Network:" in line:
            return line.split("Network:", 1)[1].strip() or None
        if not IS_WINDOWS and not IS_MACOS and line.startswith("yes:"):
            return line[4:] or None
    return None


def describe_network(host_ip: str, iface: str | None) -> str:
    """One-line summary of the network the ESP32 must be on too."""
    subnet = host_ip.rsplit(".", 1)[0] + ".x"
    ssid = wifi_name()
    link = f"Wi-Fi '{ssid}'" if ssid else "wired/unknown link"
    return f"{host_ip} ({subnet}) via {iface or '?'}, {link}"
