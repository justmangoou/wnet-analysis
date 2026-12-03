"""Task runner: `python -m host <command> [args]` (stdlib only; Linux, macOS and Windows).

Every command runs the real tool as a subprocess of this interpreter (`sys.executable -m ...`)
so Ctrl+C reaches it directly and its exit code becomes ours. Arguments after the command
are passed through to the underlying tool unchanged.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from host.config import (
    IS_WINDOWS,
    REPORT_DIR,
    ROOT,
    RUNS_DIR,
    find_tool,
    read_latest,
)

PY = sys.executable
FIRMWARE = ROOT / "firmware"
LEGACY = ROOT / "data" / "legacy-2026-11-20"
ENVS = ("bench", "demo")
LINT_PATHS = ["host", "tests"]


# ------------------------------------------------------------------ helpers


def say(msg: str = "") -> None:
    print(msg, flush=True)


def run(cmd: Sequence[str | Path], cwd: Path = ROOT) -> int:
    """Run a command in the foreground and return its exit code (130 on Ctrl+C)."""
    cmd = [str(c) for c in cmd]
    say("$ " + " ".join(cmd))
    try:
        proc = subprocess.Popen(cmd, cwd=cwd)
    except OSError as exc:
        say(f"error: cannot run {cmd[0]}: {exc}")
        return 127
    while True:
        try:
            return proc.wait()
        except KeyboardInterrupt:
            # The child got the same Ctrl+C; give it time to shut down cleanly.
            try:
                return proc.wait(timeout=15) or 130
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                proc.kill()
                return 130


def py(module: str, *args: str | Path) -> int:
    return run([PY, "-m", module, *args])


def pio_path() -> Path | None:
    venv_pio = Path(PY).parent / ("pio.exe" if IS_WINDOWS else "pio")
    if venv_pio.is_file():
        return venv_pio
    found = shutil.which("pio")
    return Path(found) if found else None


def pio(*args: str) -> int:
    exe = pio_path()
    if exe is None:
        say("error: PlatformIO not found. Run `python -m host setup` first.")
        return 1
    return run([exe, *args])


def typst_compile() -> int:
    typst = find_tool("typst")
    if typst is None:
        say("error: typst not found - the PDF needs it.")
        say(
            "  install: winget install Typst.Typst | brew install typst | cargo install --locked typst-cli"
        )
        return 1
    return run([typst, "compile", REPORT_DIR / "ieee.typ", REPORT_DIR / "ieee.pdf"])


def env_parser(prog: str, help_: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"python -m host {prog}", description=help_)
    return p


def env_choice(prog: str, help_: str, args: list[str]) -> str:
    p = env_parser(prog, help_)
    p.add_argument("env", nargs="?", choices=ENVS, default="bench", help="bench (default) or demo")
    return p.parse_args(args).env


# ------------------------------------------------------------------ commands


def cmd_setup(args: list[str]) -> int:
    env_parser("setup", "").parse_args(args)
    code = run([PY, "-m", "pip", "install", "-r", ROOT / "requirements-dev.txt"])
    if code:
        return code
    env, example = ROOT / ".env", ROOT / ".env.example"
    if not env.exists() and example.exists():
        shutil.copyfile(example, env)
        say("Created .env from .env.example")
    say("\nNext steps:")
    say("  1. Edit .env: set WIFI_SSID and WIFI_PASSWORD (the 2.4 GHz network the ESP32 joins)")
    say("  2. python -m host doctor     check tools, drivers and permissions")
    say("  3. python -m host flash      build and upload the firmware")
    say("  4. python -m host broker     (second terminal) then python -m host bench")
    return 0


def cmd_doctor(args: list[str]) -> int:
    env_parser("doctor", "").parse_args(args)
    from host import doctor

    try:
        return doctor.run()
    except ValueError as exc:  # bad value in .env
        say(f"error: {exc}")
        return 1


def cmd_build(args: list[str]) -> int:
    return pio("run", "-d", "firmware", "-e", env_choice("build", "", args))


def cmd_flash(args: list[str]) -> int:
    env = env_choice("flash", "", args)
    return pio("run", "-d", "firmware", "-e", env, "-t", "upload")


def cmd_monitor(args: list[str]) -> int:
    return pio("device", "monitor", "-d", "firmware", *args)


def cmd_broker(args: list[str]) -> int:
    exe = find_tool("mosquitto")
    if exe is None:
        say("error: mosquitto not found. Windows: winget install EclipseFoundation.Mosquitto;")
        say(
            "  macOS: brew install mosquitto; Linux: sudo apt install mosquitto / pacman -S mosquitto"
        )
        return 1
    return run([exe, "-c", ROOT / "config" / "mosquitto.conf", *args])


def cmd_receivers(args: list[str]) -> int:
    return py("host.receivers", *args)


def cmd_bench(args: list[str]) -> int:
    return py("host.run_benchmark", *args)


def cmd_bench_legacy(args: list[str]) -> int:
    return py(
        "host.run_benchmark",
        "--from-log", LEGACY / "serial.log",
        "--pcap", LEGACY / "benchmark.pcapng",
        "--label", "legacy",
        "--warmup", "0",
        "--http-port", "8080",  # the legacy run used 8080 whatever .env says now
        *args,
    )  # fmt: skip


def resolve_run(arg: str | None) -> Path | None:
    if arg:
        path = Path(arg)
        return path if path.is_absolute() else Path.cwd() / path
    return read_latest(RUNS_DIR)


def cmd_report(args: list[str]) -> int:
    p = env_parser("report", "")
    p.add_argument("run_dir", nargs="?")
    ns = p.parse_args(args)
    run_dir = resolve_run(ns.run_dir)
    if run_dir is None or not run_dir.is_dir():
        say("error: no run directory. Run `python -m host bench` (or `bench-legacy`) first,")
        say("  or pass one: python -m host report data/runs/<id>")
        return 1
    code = py("host.export_report", run_dir, "--to-report")
    if code:
        return code
    if find_tool("typst") is None:
        say("\nResults exported, but typst is not installed so the PDF was not built.")
        say(
            "  install: winget install Typst.Typst | brew install typst | cargo install --locked typst-cli"
        )
        say("  then: python -m host pdf")
        return 0
    return typst_compile()


def cmd_pdf(args: list[str]) -> int:
    env_parser("pdf", "").parse_args(args)
    return typst_compile()


def cmd_demo(args: list[str]) -> int:
    if not any(a.split("=")[0] in ("--serial", "--replay") for a in args):
        args = ["--serial", *args]
    return py("host.demo", *args)


def cmd_demo_replay(args: list[str]) -> int:
    p = env_parser("demo-replay", "")
    p.add_argument("file", nargs="?", help="serial log (default: the legacy run)")
    p.add_argument("--speed", default="20", help="replay speed factor (default 20)")
    ns, extra = p.parse_known_args(args)
    cmd = ["--replay", *([ns.file] if ns.file else []), "--speed", ns.speed, "--loop", *extra]
    return py("host.demo", *cmd)


def cmd_showcase(args: list[str]) -> int:
    return py("host.showcase", *args)


def cmd_test(args: list[str]) -> int:
    return py("pytest", *args)


def cmd_lint(args: list[str]) -> int:
    return py("ruff", "check", *(args or LINT_PATHS))


def cmd_fmt(args: list[str]) -> int:
    return py("ruff", "format", *(args or LINT_PATHS))


def cmd_check(args: list[str]) -> int:
    env_parser("check", "").parse_args(args)
    steps: list[tuple[str, Callable[[], int]]] = [
        ("lint", lambda: cmd_lint([])),
        ("test", lambda: cmd_test([])),
        ("build bench", lambda: cmd_build(["bench"])),
        ("build demo", lambda: cmd_build(["demo"])),
        ("pdf", lambda: cmd_pdf([])),
    ]
    results = []
    for name, step in steps:
        say(f"\n== {name} ==")
        results.append((name, step()))
    say("\nSummary")
    for name, code in results:
        say(f"  {'ok  ' if code == 0 else 'FAIL'} {name}")
    return 0 if all(code == 0 for _, code in results) else 1


def cmd_clean(args: list[str]) -> int:
    env_parser("clean", "").parse_args(args)
    targets = [FIRMWARE / ".pio" / "build", ROOT / ".pytest_cache", ROOT / ".ruff_cache"]
    for top in ("host", "tests", "firmware"):
        targets += [d for d in (ROOT / top).rglob("__pycache__") if ".pio" not in d.parts]
    removed = 0
    for target in targets:
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            removed += 1
    say(f"Removed {removed} build/cache directories (data/ is never touched).")
    return 0


# ------------------------------------------------------------------ registry


@dataclass(frozen=True)
class Command:
    name: str
    usage: str
    help: str
    group: str
    fn: Callable[[list[str]], int]


COMMANDS: tuple[Command, ...] = (
    Command("setup", "setup", "Install Python dependencies and create .env", "Setup", cmd_setup),
    Command("doctor", "doctor", "Check tools, drivers, ports and configuration", "Setup", cmd_doctor),
    Command("build", "build [bench|demo]", "Compile the firmware (default: bench)", "Firmware", cmd_build),
    Command("flash", "flash [bench|demo]", "Build and upload the firmware to the ESP32", "Firmware", cmd_flash),
    Command("monitor", "monitor", "Open the ESP32 serial monitor", "Firmware", cmd_monitor),
    Command("broker", "broker", "Run the Mosquitto MQTT broker in the foreground", "Experiment", cmd_broker),
    Command("receivers", "receivers [args]", "Run the HTTP, MQTT and CoAP receivers alone", "Experiment", cmd_receivers),
    Command("bench", "bench [args]", "Run a full benchmark: capture, serial, analysis, export", "Experiment", cmd_bench),
    Command("bench-legacy", "bench-legacy", "Re-analyse the saved 2026-11-20 run (no hardware)", "Experiment", cmd_bench_legacy),
    Command("report", "report [RUN_DIR]", "Export a run into the report and build the PDF", "Experiment", cmd_report),
    Command("pdf", "pdf", "Compile the Typst report to PDF", "Experiment", cmd_pdf),
    Command("demo", "demo [args]", "Live terminal dashboard from the ESP32 (flash demo first)", "Demo", cmd_demo),
    Command("demo-replay", "demo-replay [FILE] [--speed N]", "Dashboard from a saved log, no hardware (default speed 20)", "Demo", cmd_demo_replay),
    Command("showcase", "showcase [--replay]", "Multi-window live demo: Wireshark, tshark, receivers, RTT", "Demo", cmd_showcase),
    Command("test", "test [args]", "Run the pytest suite", "Quality", cmd_test),
    Command("lint", "lint", "Check the Python code with ruff", "Quality", cmd_lint),
    Command("fmt", "fmt", "Format the Python code with ruff", "Quality", cmd_fmt),
    Command("check", "check", "Lint, test, build both firmwares and the PDF", "Quality", cmd_check),
    Command("clean", "clean", "Remove build outputs and caches (never data)", "Quality", cmd_clean),
)  # fmt: skip
BY_NAME = {c.name: c for c in COMMANDS}
GROUPS = ("Setup", "Firmware", "Experiment", "Demo", "Quality")


def help_text() -> str:
    width = max(len(c.usage) for c in COMMANDS) + 2
    lines = [
        "wnet-analysis: ESP32 HTTP vs MQTT vs CoAP benchmark",
        "",
        "Usage: python -m host <command> [args]   (or ./run.sh, run.bat)",
    ]
    for group in GROUPS:
        lines += ["", f"{group}:"]
        lines += [f"  {c.usage:<{width}}{c.help}" for c in COMMANDS if c.group == group]
    lines += ["", "Arguments after a command are passed to the underlying tool, e.g.:",
              "  python -m host bench --label 'channel 11' --no-capture",
              "  python -m host test -k logformat"]  # fmt: skip
    return "\n".join(lines)


def split_command(argv: Sequence[str]) -> tuple[str | None, list[str]]:
    """Split argv into (command name, pass-through args)."""
    if not argv:
        return None, []
    return argv[0], list(argv[1:])


def main(argv: Sequence[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    name, rest = split_command(argv)
    if name in (None, "-h", "--help", "help"):
        say(help_text())
        return 0
    command = BY_NAME.get(name)
    if command is None:
        say(f"error: unknown command {name!r}\n")
        say(help_text())
        return 2
    try:
        return command.fn(rest)
    except SystemExit as exc:  # argparse errors / -h inside a command
        return exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
    except KeyboardInterrupt:
        return 130
