"""Environment check: `python -m host doctor`.

Read-only. Prints one line per check (ok / warn / fail) with a fix hint and returns the
number of failures (warnings do not count), so it can be used as an exit code.
"""

from __future__ import annotations

import importlib
import os
import socket
import subprocess
import sys
from pathlib import Path

from host.config import (
    IS_MACOS,
    IS_WINDOWS,
    ROOT,
    default_iface,
    find_tool,
    lan_ip,
    load_settings,
    serial_candidates,
)

RUN = "run.bat" if IS_WINDOWS else "./run.sh"

REQUIRED_MODULES = (
    "pandas",
    "matplotlib",
    "seaborn",
    "serial",
    "aiocoap",
    "paho.mqtt.client",
    "rich",
)


class Report:
    def __init__(self) -> None:
        color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        self.c = (
            {
                "ok": "\033[32m",
                "warn": "\033[33m",
                "fail": "\033[31m",
                "dim": "\033[2m",
                "bold": "\033[1m",
                "end": "\033[0m",
            }
            if color
            else dict.fromkeys(("ok", "warn", "fail", "dim", "bold", "end"), "")
        )
        self.fails = 0
        self.warns = 0

    def _line(self, kind: str, mark: str, name: str, detail: str, hint: str) -> None:
        c = self.c
        print(f"  {c[kind]}{mark}{c['end']} {name:<22} {detail}")
        if hint:
            print(f"      {c['dim']}-> {hint}{c['end']}")

    def ok(self, name: str, detail: str = "") -> None:
        self._line("ok", "✓", name, detail, "")

    def warn(self, name: str, detail: str = "", hint: str = "") -> None:
        self.warns += 1
        self._line("warn", "⚠", name, detail, hint)

    def fail(self, name: str, detail: str = "", hint: str = "") -> None:
        self.fails += 1
        self._line("fail", "✗", name, detail, hint)

    def section(self, title: str) -> None:
        print(f"\n{self.c['bold']}{title}{self.c['end']}")


def install_hint(linux: str, macos: str, windows: str) -> str:
    if IS_WINDOWS:
        return windows
    if IS_MACOS:
        return macos
    return linux


def tcp_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def can_bind(kind: int, port: int) -> bool:
    with socket.socket(socket.AF_INET, kind) as probe:
        if not IS_WINDOWS:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def version_of(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


def linux_groups() -> tuple[set[str], set[str]]:
    """(groups the user belongs to, groups that exist on this system)."""
    import grp

    mine = {grp.getgrgid(g).gr_name for g in os.getgroups() if _has_gid(grp, g)}
    existing = {g.gr_name for g in grp.getgrall()}
    return mine, existing


def _has_gid(grp, gid: int) -> bool:
    try:
        grp.getgrgid(gid)
        return True
    except KeyError:
        return False


def check_python(r: Report) -> None:
    r.section("Python")
    version = sys.version.split()[0]
    if sys.version_info >= (3, 11):  # noqa: UP036
        r.ok("interpreter", f"{version} ({sys.executable})")
    else:
        r.fail("interpreter", f"{version} is too old", "install Python 3.11 or newer")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if not in_venv:
        r.warn("virtualenv", "not running inside .venv", "run ./setup.sh (setup.bat on Windows)")
    missing = []
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - any import problem counts as missing
            missing.append(name)
    if missing:
        r.fail("imports", "missing: " + " ".join(missing), f"{RUN} setup")
    else:
        r.ok("imports", "pandas matplotlib seaborn pyserial aiocoap paho-mqtt rich")
    pio = Path(sys.executable).parent / ("pio.exe" if IS_WINDOWS else "pio")
    if pio.is_file():
        r.ok("PlatformIO", str(pio))
    elif find_tool("pio"):
        r.ok("PlatformIO", str(find_tool("pio")))
    else:
        r.fail("PlatformIO", "pio not found", f"{RUN} setup  (installs platformio)")


def check_config(r: Report, cfg) -> None:
    r.section("Configuration")
    env = ROOT / ".env"
    if not env.is_file():
        r.fail(".env", "not found", f"{RUN} setup  (copies .env.example), then set WIFI_SSID")
    elif not cfg.WIFI_SSID:
        r.fail(".env", "WIFI_SSID is empty", "edit .env and set WIFI_SSID / WIFI_PASSWORD")
    else:
        r.ok(".env", f'WIFI_SSID="{cfg.WIFI_SSID}"')


def check_broker(r: Report, cfg) -> None:
    r.section("MQTT broker")
    exe = find_tool("mosquitto")
    if exe:
        r.ok("mosquitto", exe)
    else:
        r.fail(
            "mosquitto",
            "not installed",
            install_hint(
                "sudo pacman -S mosquitto  |  sudo apt install mosquitto",
                "brew install mosquitto",
                "winget install EclipseFoundation.Mosquitto",
            ),
        )
    if tcp_open("127.0.0.1", cfg.MQTT_PORT):
        r.ok(f"port {cfg.MQTT_PORT} (MQTT)", "a broker accepts connections")
    else:
        r.warn(f"port {cfg.MQTT_PORT} (MQTT)", "nothing listening", f"start it: {RUN} broker")


def check_capture(r: Report) -> None:
    r.section("Capture")
    hint = install_hint(
        "sudo pacman -S wireshark-cli  |  sudo apt install tshark",
        "brew install wireshark",
        "winget install WiresharkFoundation.Wireshark",
    )
    tshark = find_tool("tshark")
    r.ok("tshark", tshark) if tshark else r.fail("tshark", "not installed", hint)
    dumpcap = find_tool("dumpcap")
    if not dumpcap:
        r.fail("dumpcap", "not installed", hint)
        return
    try:
        out = subprocess.run([dumpcap, "-D"], capture_output=True, text=True, timeout=10)
        works = out.returncode == 0 and bool(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        works = False
    if works:
        # Listing interfaces works without privileges; capturing needs CAP_NET_RAW or the group.
        probe = subprocess.run(
            [
                dumpcap,
                "-i",
                load_settings().CAPTURE_IFACE or default_iface() or "1",
                "-a",
                "duration:1",
                "-w",
                os.devnull,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if probe.returncode != 0 and "permission" in (probe.stdout + probe.stderr).lower():
            r.fail(
                "dumpcap",
                "lists interfaces but is not allowed to capture",
                install_hint(
                    "sudo usermod -aG wireshark $USER (log out and in) or "
                    "sudo setcap cap_net_raw,cap_net_admin=ep $(command -v dumpcap)",
                    "install ChmodBPF from the Wireshark installer, then log out and in",
                    "reinstall Wireshark and tick Npcap",
                ),
            )
        else:
            r.ok("dumpcap", "can capture")
    else:
        r.fail(
            "dumpcap",
            "cannot list interfaces",
            install_hint(
                "sudo usermod -aG wireshark $USER, then log out and in",
                "install ChmodBPF from the Wireshark installer, then log out and in",
                "reinstall Wireshark and tick Npcap",
            ),
        )


def check_serial(r: Report, cfg) -> None:
    r.section("Serial (ESP32)")
    ports = [cfg.SERIAL_PORT] if cfg.SERIAL_PORT else serial_candidates()
    if not ports:
        r.warn(
            "ESP32 port",
            "not detected",
            "plug in the board (ok if not running the experiment); Windows/macOS may need the "
            "CP210x or CH340 USB driver",
        )
    elif len(ports) > 1:
        r.warn("ESP32 port", "several: " + ", ".join(ports), "set SERIAL_PORT in .env")
    else:
        port = ports[0]
        if IS_WINDOWS or os.access(port, os.R_OK | os.W_OK):
            r.ok("ESP32 port", port)
        else:
            r.fail("ESP32 port", f"{port} is not readable/writable", "see the group check below")
    if sys.platform.startswith("linux"):
        try:
            mine, existing = linux_groups()
        except ImportError:
            return
        serial_groups = [g for g in ("uucp", "dialout") if g in existing]
        if serial_groups and not mine.intersection(serial_groups):
            r.warn(
                "serial group",
                f"not in {'/'.join(serial_groups)}",
                f"sudo usermod -aG {serial_groups[0]} $USER, then log out and in",
            )
        elif serial_groups:
            r.ok("serial group", sorted(mine.intersection(serial_groups))[0])
        if "wireshark" in existing:
            if "wireshark" in mine:
                r.ok("wireshark group", "member")
            else:
                r.warn(
                    "wireshark group",
                    "not a member",
                    "sudo usermod -aG wireshark $USER, then log out and in",
                )


def check_tools(r: Report) -> None:
    r.section("Report tools")
    typst = find_tool("typst")
    if typst:
        r.ok("typst", version_of([typst, "--version"]) or typst)
    else:
        r.warn(
            "typst",
            "not installed (only needed to build the PDF)",
            install_hint(
                "cargo install --locked typst-cli  |  sudo pacman -S typst",
                "brew install typst",
                "winget install Typst.Typst",
            ),
        )


def check_firewall(r: Report, cfg, ip: str) -> None:
    """Warn when a host firewall that blocks inbound traffic by default is running."""
    if IS_WINDOWS or IS_MACOS:
        r.warn(
            "firewall",
            "cannot check",
            "allow inbound TCP "
            f"{cfg.HTTP_PORT}, {cfg.MQTT_PORT} and UDP {cfg.COAP_PORT} for python/mosquitto "
            "(Windows: Defender Firewall, Private network)",
        )
        return
    for unit in ("ufw", "firewalld"):
        try:
            active = (
                subprocess.run(
                    ["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5
                ).stdout.strip()
                == "active"
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if active:
            net = ip.rsplit(".", 1)[0] + ".0/24"
            hint = (
                f"sudo ufw allow from {net} to any port {cfg.HTTP_PORT} proto tcp; "
                f"sudo ufw allow from {net} to any port {cfg.MQTT_PORT} proto tcp; "
                f"sudo ufw allow from {net} to any port {cfg.COAP_PORT} proto udp"
                if unit == "ufw"
                else f"sudo firewall-cmd --add-port={cfg.HTTP_PORT}/tcp "
                f"--add-port={cfg.MQTT_PORT}/tcp --add-port={cfg.COAP_PORT}/udp"
            )
            r.warn("firewall", f"{unit} is active: it may block the ESP32", hint)
            return
    r.ok("firewall", "no ufw/firewalld running")


def check_network(r: Report, cfg) -> None:
    r.section("Network")
    ip = lan_ip()
    if ip == "127.0.0.1":
        r.fail("host LAN IP", "not detected", "connect to Wi-Fi/Ethernet, or set HOST_IP in .env")
    elif cfg.HOST_IP and cfg.HOST_IP != ip:
        r.warn("host LAN IP", ip, f"HOST_IP in .env is {cfg.HOST_IP}; the ESP32 will use that")
    else:
        r.ok("host LAN IP", ip)
    iface = default_iface()
    if iface:
        r.ok("capture interface", iface)
    elif IS_WINDOWS and not cfg.CAPTURE_IFACE:
        r.warn(
            "capture interface",
            "cannot auto-detect on Windows",
            "run `dumpcap -D`, then set CAPTURE_IFACE in .env (name or number)",
        )
    check_firewall(r, cfg, ip)
    for kind, port, label in (
        (socket.SOCK_STREAM, cfg.HTTP_PORT, "HTTP receiver"),
        (socket.SOCK_DGRAM, cfg.COAP_PORT, "CoAP receiver"),
    ):
        name = f"port {port} ({label})"
        if can_bind(kind, port):
            r.ok(name, "free")
        else:
            r.warn(name, "already in use", "stop the other process (maybe a stale run)")


def run() -> int:
    r = Report()
    system = "Windows" if IS_WINDOWS else "macOS" if IS_MACOS else "Linux"
    print(f"{r.c['bold']}wnet-analysis doctor{r.c['end']}  ({system})")
    cfg = load_settings()
    for step in (
        check_python,
        check_config,
        check_broker,
        check_capture,
        check_serial,
        check_tools,
        check_network,
    ):
        args = {check_python: (), check_capture: (), check_tools: ()}.get(step, (cfg,))
        step(r, *args)
    print()
    if r.fails == 0 and r.warns == 0:
        print(f"{r.c['ok']}All checks passed.{r.c['end']}")
    else:
        print(f"{r.c['bold']}{r.fails} failed, {r.warns} warning(s).{r.c['end']}")
    return r.fails
