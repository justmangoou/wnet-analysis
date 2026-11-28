"""Live terminal dashboard.

python -m host.demo --serial            # live ESP32 (auto-detect port) + host receivers
python -m host.demo --replay            # no hardware: replay the legacy benchmark log
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.text import Text

from host.demo import sources
from host.demo.render import COLORS, build, fmt_ms
from host.demo.state import DemoState, load_reference
from host.logformat import Sample

REFRESH_HZ = 8
ROOT = Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m host.demo",
        description="Full-screen terminal dashboard: HTTP vs MQTT vs CoAP on ESP32 "
        "(keys: r reset, p pause, q quit).",
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--serial",
        nargs="?",
        const="auto",
        metavar="PORT",
        help="read the live ESP32 on PORT (omit PORT to auto-detect)",
    )
    src.add_argument(
        "--replay",
        nargs="?",
        const="default",
        metavar="FILE",
        help="replay a saved serial log (default: data/legacy-2026-11-20/serial.log)",
    )
    p.add_argument(
        "--speed",
        type=float,
        default=sources.DEFAULT_SPEED,
        help="replay speed factor; 1 = real time (default 20: 1000 samples in ~60 s)",
    )
    p.add_argument("--loop", action="store_true", help="restart the replay when it ends")
    p.add_argument(
        "--receivers",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="start HTTP/MQTT/CoAP receivers in-process (default: on for --serial)",
    )
    p.add_argument(
        "--plain",
        action="store_true",
        help="no dashboard: print one colored line per sample (small terminals, recordings)",
    )
    p.add_argument(
        "--log",
        metavar="FILE",
        help="tee raw serial lines to FILE (default in --serial: data/runs/demo-<time>.log)",
    )
    return p


def resolve_port(arg: str) -> str:
    from host.config import find_serial_port, load_settings

    try:
        return find_serial_port("" if arg == "auto" else arg or load_settings().SERIAL_PORT)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


def start_receivers(state: DemoState):
    try:
        from host.config import load_settings
        from host.receivers import ReceiverError
        from host.receivers import start_receivers as start
    except ImportError as exc:
        raise SystemExit(f"Receivers unavailable ({exc}); run with --no-receivers.") from exc
    cfg = load_settings()
    try:
        return start(
            http_port=cfg.HTTP_PORT,
            mqtt_port=cfg.MQTT_PORT,
            mqtt_topic=cfg.MQTT_TOPIC,
            coap_port=cfg.COAP_PORT,
            on_message=lambda protocol, _payload: state.host_received(protocol),
        )
    except ReceiverError as exc:
        raise SystemExit(f"{exc}\n(use --no-receivers to run without them)") from exc


def print_plain(console: Console, event: object) -> None:
    if not isinstance(event, Sample):
        return
    color = COLORS[event.protocol]
    line = Text(time.strftime("%H:%M:%S "), style="dim")
    line.append(f"{event.protocol:<5}", style=f"bold {color}")
    line.append(f" seq {event.seq:<5}")
    if event.ok:
        line.append(f"{fmt_ms(event.rtt_ms):>8} ms", style=color)
    else:
        line.append("  FAILED", style="bold red")
    console.print(line, highlight=False)


class Keys:
    """Non-blocking single-key reader; a no-op without a tty.

    POSIX uses cbreak mode (termios); Windows polls the console with msvcrt.
    """

    def __init__(self) -> None:
        self.windows = sys.platform == "win32"
        interactive = sys.stdin is not None and sys.stdin.isatty()
        self.fd = sys.stdin.fileno() if interactive and not self.windows else None
        self.enabled = interactive
        self.saved = None

    def __enter__(self) -> Keys:
        if self.fd is not None:
            try:
                import termios
                import tty

                self.saved = termios.tcgetattr(self.fd)
                tty.setcbreak(self.fd)
            except (ImportError, OSError):
                self.fd = None
                self.enabled = False
        return self

    def __exit__(self, *exc: object) -> None:
        if self.fd is not None and self.saved is not None:
            import termios

            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)

    def poll(self) -> str:
        if not self.enabled:
            return ""
        keys = ""
        if self.windows:
            import msvcrt

            while msvcrt.kbhit():
                char = msvcrt.getwch()
                if char in ("\x00", "\xe0"):  # arrow/function key prefix: skip its 2nd code
                    msvcrt.getwch()
                    continue
                keys += char
            return keys.lower()
        import select

        while select.select([self.fd], [], [], 0)[0]:
            keys += os.read(self.fd, 32).decode(errors="ignore")
        return keys.lower()


def run_dashboard(console: Console, state: DemoState, stop: threading.Event) -> None:
    paused, frozen = False, None
    with Keys() as keys, Live(console=console, screen=True, auto_refresh=False) as live:
        while not stop.is_set():
            for key in keys.poll():
                if key == "q":
                    return
                if key == "r":
                    state.reset()
                    frozen = state.snapshot() if paused else None
                elif key == "p":
                    paused = not paused
                    frozen = state.snapshot() if paused else None
            snap = frozen or state.snapshot()
            size = console.size
            live.update(build(snap, size.width, size.height, paused), refresh=True)
            stop.wait(1 / REFRESH_HZ)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    live = args.serial is not None
    use_receivers = live if args.receivers is None else args.receivers
    stop = threading.Event()

    if live:
        port = resolve_port(args.serial)
        sources.open_check(port)
        source_name = port
    else:
        replay_file = (
            Path(args.replay)
            if args.replay not in (None, "default")
            else sources.default_replay_file(ROOT)
        )
        if not replay_file.is_file():
            raise SystemExit(f"Replay file not found: {replay_file}")
        source_name = replay_file.name

    state = DemoState(
        "live" if live else "replay", source_name, use_receivers or not live, load_reference(ROOT)
    )
    log_path = args.log or (
        ROOT / f"data/runs/demo-{time.strftime('%Y%m%d-%H%M%S')}.log" if live else None
    )
    log_file = None
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        log_file = open(log_path, "a", encoding="utf-8")  # noqa: SIM115 - closed in finally

    receivers = start_receivers(state) if use_receivers else None
    feeder = sources.Feeder(state, simulate_host=not live, log_file=log_file)
    if live:
        worker = threading.Thread(
            target=sources.run_serial,
            name="serial",
            daemon=True,
            args=(feeder, lambda: resolve_port(args.serial), stop),
        )
    else:
        worker = threading.Thread(
            target=sources.run_replay,
            name="replay",
            daemon=True,
            args=(feeder, replay_file, args.speed, args.loop, stop),
        )
    console = Console()
    plain = args.plain or not console.is_terminal
    if plain:
        feeder.listeners.append(lambda ev: print_plain(console, ev))
    try:
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    except (ValueError, OSError):  # not the main thread / unsupported platform
        pass
    worker.start()
    try:
        if plain:
            while worker.is_alive():
                worker.join(0.2)
        else:
            run_dashboard(console, state, stop)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if receivers is not None:
            receivers.stop()
        worker.join(timeout=2)
        if log_file is not None:
            log_file.close()
    if log_path:
        print(f"Raw serial log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
