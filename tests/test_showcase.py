"""Showcase command construction and the live byte tally (no hardware, no tshark needed)."""

from pathlib import Path

from host.config import Settings
from host.showcase import layout
from host.showcase.live_bytes import Tally

PORTS = Settings().ports()


def line(tsp="", tdp="", usp="", udp="", length="100", tpay="", upay=""):
    return "\t".join([tsp, tdp, usp, udp, length, tpay, upay])


def test_tally_counts_frames_bytes_and_unique_messages():
    t = Tally(PORTS)
    payload = b'{"seq":7,"ts":1,"temp":2,"humid":3}'.hex()
    assert t.feed(line(tsp="50000", tdp="8080", length="120", tpay=payload)) == "HTTP"
    assert t.feed(line(tsp="8080", tdp="50000", length="60")) == "HTTP"
    assert t.feed(line(tsp="50000", tdp="8080", length="120", tpay=payload)) == "HTTP"  # retx
    assert t.feed(line(usp="40000", udp="5683", length="90", upay=payload)) == "CoAP"
    assert t.feed(line(tsp="1", tdp="2", length="50")) is None
    http = t.stats["HTTP"]
    assert (http.frames, http.bytes, http.messages) == (3, 300, 1)
    assert http.bytes_per_msg == 300
    assert t.stats["MQTT"].bytes_per_msg is None


def test_tally_ignores_garbage_lines():
    t = Tally(PORTS)
    assert t.feed("Running as user root") is None
    assert t.feed("") is None


def test_panes_replay_need_no_hardware():
    panes = layout.build_panes(
        Settings(), iface=None, port=None, out_dir=Path("x"), replay=True, broker_running=True
    )
    assert all("REPLAY" in p.title for p in panes)
    assert not any("serial" in p.title for p in panes)


def test_panes_live_skip_broker_when_running_and_split_serial_readers():
    kwargs = dict(iface="eth0", port="COM3", out_dir=Path("x"), replay=False)
    with_broker = layout.build_panes(Settings(), broker_running=False, **kwargs)
    without = layout.build_panes(Settings(), broker_running=True, **kwargs)
    assert len(with_broker) == len(without) + 1
    dash = next(p for p in without if p.title.startswith("dashboard"))
    assert "--no-receivers" in dash.argv and "COM3" in dash.argv  # one serial owner only


def test_wt_args_structure():
    panes = layout.build_panes(
        Settings(), iface=None, port=None, out_dir=Path("x"), replay=True, broker_running=True
    )
    args = layout.wt_args(panes)
    assert args[:3] == ["wt", "-w", "new"]
    assert args.count(";") == len(panes) - 1
