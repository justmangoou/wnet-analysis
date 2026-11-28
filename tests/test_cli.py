"""The `python -m host` task runner: help, dispatch and argument splitting."""

import subprocess
import sys

import pytest

from host import cli
from host.config import ROOT


def test_help_lists_every_command(capsys):
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    for command in cli.COMMANDS:
        assert command.usage in out
    for group in cli.GROUPS:
        assert f"{group}:" in out


def test_every_command_is_in_a_known_group():
    assert {c.group for c in cli.COMMANDS} <= set(cli.GROUPS)
    assert len(cli.BY_NAME) == len(cli.COMMANDS)


def test_unknown_command_exits_with_2(capsys):
    assert cli.main(["frobnicate"]) == 2
    assert "unknown command" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["-h", "--help", "help"])
def test_help_flags(flag, capsys):
    assert cli.main([flag]) == 0
    assert "Usage:" in capsys.readouterr().out


def test_split_command_keeps_passthrough_args():
    assert cli.split_command([]) == (None, [])
    assert cli.split_command(["bench", "--label", "x y", "--no-capture"]) == (
        "bench",
        ["--label", "x y", "--no-capture"],
    )


def test_passthrough_reaches_underlying_tool(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run", lambda cmd, cwd=ROOT: calls.append([str(c) for c in cmd]) or 0)
    assert cli.main(["bench", "--label", "x", "--no-capture"]) == 0
    assert calls[-1][1:] == ["-m", "host.run_benchmark", "--label", "x", "--no-capture"]
    assert cli.main(["test", "-k", "logformat"]) == 0
    assert calls[-1][1:] == ["-m", "pytest", "-k", "logformat"]


def test_demo_adds_serial_unless_a_source_is_given(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run", lambda cmd, cwd=ROOT: calls.append([str(c) for c in cmd]) or 0)
    cli.main(["demo", "--plain"])
    assert calls[-1][3:] == ["--serial", "--plain"]
    cli.main(["demo", "--replay", "x.log"])
    assert calls[-1][3:] == ["--replay", "x.log"]


def test_demo_replay_defaults(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run", lambda cmd, cwd=ROOT: calls.append([str(c) for c in cmd]) or 0)
    cli.main(["demo-replay"])
    assert calls[-1][3:] == ["--replay", "--speed", "20", "--loop"]
    cli.main(["demo-replay", "a.log", "--speed", "5"])
    assert calls[-1][3:] == ["--replay", "a.log", "--speed", "5", "--loop"]


def test_build_rejects_unknown_env(capsys):
    assert cli.main(["build", "nonsense"]) == 2


def test_bench_legacy_uses_legacy_data(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run", lambda cmd, cwd=ROOT: calls.append([str(c) for c in cmd]) or 0)
    cli.main(["bench-legacy"])
    joined = " ".join(calls[-1])
    assert "--from-log" in joined and "legacy-2026-11-20" in joined and "--warmup 0" in joined


def test_doctor_returns_an_int(capsys):
    code = cli.main(["doctor"])
    assert isinstance(code, int) and code >= 0
    assert "wnet-analysis doctor" in capsys.readouterr().out


def test_module_entry_point_prints_help():
    out = subprocess.run(
        [sys.executable, "-m", "host"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert "Experiment:" in out.stdout


def test_progress_stops_at_count():
    from host.run_benchmark import Progress

    progress = Progress(total=2)
    lines = []
    for seq in (1, 2):
        lines += [
            f"[HTTP] seq={seq} RTT=1000 us (1.000 ms)",
            f"[MQTT] seq={seq} RTT=1000 us (1.000 ms) PUBACK",
            f"[CoAP] seq={seq} PUT h:5683/t message_id=1 RTT=1000 us (1.000 ms) retx=0",
        ]
    results = [progress.feed(line) for line in lines]
    assert results[:-1] == [False] * (len(lines) - 1)
    assert results[-1] is True


def test_wire_ignores_leftovers_and_extra_messages():
    """A capture may start with an earlier run's frames and end after the requested count."""
    import json

    import pandas as pd

    from host.analyze_wire import analyze

    esp = "10.0.0.2"

    def row(no, t, src, n_bytes, seq=None):
        body = (
            json.dumps(
                {"seq": seq, "ts": 0, "temp": 25, "humid": 60}, separators=(",", ":")
            ).encode()
            if seq
            else b""
        )
        return {
            "no": no, "src": src, "tsp": "", "tdp": "", "usp": "", "udp": "5683", "len": n_bytes,
            "time": str(t), "retx": "", "tpay": "", "upay": body.hex(), "protocol": "CoAP",
        }  # fmt: skip

    rows, no = [], 0
    for t, seq in ((0.0, 90), (0.1, 91), (10.0, 1), (10.1, 2), (10.2, 3)):  # 90/91 = old run
        for src in (esp, "10.0.0.1"):  # request then its ACK
            no += 1
            rows.append(row(no, t, src, 100, seq if src == esp else None))
    result = analyze(pd.DataFrame(rows), esp, first=1, count=2)  # 3 is beyond --count
    coap = result.loc["CoAP"]
    assert coap.Delivered == 2 and coap.Missing == 0 and coap.Duplicates == 0
    assert coap.Frames_per_msg == 2.0  # 4 frames for 2 messages, nothing from 90/91 or seq 3
