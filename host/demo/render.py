"""Rich renderables for the terminal dashboard. Pure functions of a state snapshot."""

from __future__ import annotations

import math
from typing import Any

from rich.console import Group, RenderableType
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

PROTOS = ("HTTP", "MQTT", "CoAP")
COLORS = {"HTTP": "#c0504d", "MQTT": "#4f81bd", "CoAP": "#9bbb59"}
SPARK = "▁▂▃▄▅▆▇█"
KEYS = "r reset   p pause   q quit"

_GLYPHS = {
    "0": ("███", "█ █", "█ █", "█ █", "███"),
    "1": (" █ ", "██ ", " █ ", " █ ", "███"),
    "2": ("███", "  █", "███", "█  ", "███"),
    "3": ("███", "  █", "███", "  █", "███"),
    "4": ("█ █", "█ █", "███", "  █", "  █"),
    "5": ("███", "█  ", "███", "  █", "███"),
    "6": ("███", "█  ", "███", "█ █", "███"),
    "7": ("███", "  █", "  █", "  █", "  █"),
    "8": ("███", "█ █", "███", "█ █", "███"),
    "9": ("███", "█ █", "███", "  █", "███"),
    ".": (" ", " ", " ", " ", "█"),
    "-": ("   ", "   ", "███", "   ", "   "),
}


def big_number(text: str, style: str) -> Text:
    """Render `text` (digits, '.', '-') in a 3x5 block font."""
    rows = [" ".join(_GLYPHS.get(c, _GLYPHS["-"])[r] for c in text) for r in range(5)]
    return Text("\n".join(rows), style=f"bold {style}")


def fmt_ms(v: float | None) -> str:
    if v is None:
        return "-"
    return f"{v:.0f}" if v >= 100 else f"{v:.1f}"


def fmt_time(seconds: float) -> str:
    s = int(max(seconds, 0))
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def sparkline(window: list, width: int, lo: float, hi: float, style: str) -> Text:
    """Log-scaled sparkline of the last `width` RTTs; failures are red crosses."""
    out = Text()
    span = math.log10(hi) - math.log10(lo) if hi > lo else 1.0
    for _seq, rtt in window[-width:]:
        if rtt is None:
            out.append("×", style="bold red")
            continue
        level = (math.log10(max(rtt, lo)) - math.log10(lo)) / span
        out.append(SPARK[min(7, max(0, int(level * 8)))], style=style)
    return out


def _range(snap: dict[str, Any]) -> tuple[float, float]:
    vals = [r for p in PROTOS for _s, r in snap["protocols"][p]["window"] if r]
    return (min(vals), max(vals)) if vals else (1.0, 10.0)


def signal_bar(rssi: int | None) -> Text:
    if rssi is None:
        return Text("····", style="dim")
    level = 4 if rssi >= -55 else 3 if rssi >= -67 else 2 if rssi >= -75 else 1
    color = "green" if level >= 3 else "yellow" if level == 2 else "red"
    bars = Text()
    for i, ch in enumerate("▂▄▆█"):
        bars.append(ch, style=color if i < level else "grey30")
    return bars


def badge(snap: dict[str, Any], paused: bool) -> Text:
    live = snap["mode"] == "live"
    if live:
        ok = snap["link"] == "connected"
        text, style = (
            (" ● LIVE ", "bold white on red")
            if ok
            else (" LIVE - no device ", "bold black on yellow")
        )
    else:
        text = " REPLAY - finished " if snap["link"] == "finished" else " ▶ REPLAY "
        style = "bold black on yellow"
    t = Text(text, style=style)
    if paused:
        t.append(" PAUSED ", style="bold black on white")
    return t


def header(snap: dict[str, Any], paused: bool, compact: bool = False) -> RenderableType:
    w = snap["wifi"]
    line = Text()
    line.append_text(badge(snap, paused))
    line.append(
        "  HTTP vs MQTT vs CoAP on ESP32" if not compact else "  ESP32 benchmark", style="bold"
    )
    line.append("   ")
    line.append_text(signal_bar(w["rssi"]))
    rssi = "-" if w["rssi"] is None else f"{w['rssi']} dBm"
    ssid = f"{w['ssid']} " if w.get("ssid") else ""
    line.append(f" {ssid}ch {w['channel'] or '-'} {rssi}")
    if w.get("ip"):
        line.append(f"  ESP {w['ip']}", style="dim")
    line.append(
        f"   seq {snap['seq']}   {fmt_time(snap['elapsed'])}   {snap['rate']:.1f}/s", style="bold"
    )
    return line if compact else Panel(line, style="none", padding=(0, 1))


def protocol_panel(name: str, snap: dict[str, Any], lo: float, hi: float, spark_w: int) -> Panel:
    d, color = snap["protocols"][name], COLORS[name]
    g = Table.grid(expand=True)
    g.add_column()
    g.add_row(big_number(fmt_ms(d["median"]), color))
    g.add_row(Text.assemble(("median RTT ms", "dim")))
    g.add_row(
        Text.assemble(
            ("p95 ", "dim"),
            (fmt_ms(d["p95"]), "bold"),
            ("   last ", "dim"),
            (fmt_ms(d["last"]), "bold"),
            ("   mean ", "dim"),
            (fmt_ms(d["mean"]), "bold"),
        )
    )
    pct = d["success_pct"]
    pstyle = (
        "dim"
        if pct is None
        else "bold green"
        if pct >= 99
        else "bold yellow"
        if pct >= 95
        else "bold red"
    )
    g.add_row(Text.assemble(("success ", "dim"), ("-" if pct is None else f"{pct:.1f}%", pstyle)))
    counts = Text.assemble(
        ("sent ", "dim"),
        (str(d["sent"]), "bold"),
        ("  ok ", "dim"),
        (str(d["ok"]), "bold"),
        ("  fail ", "dim"),
        (str(d["failed"]), "bold red" if d["failed"] else "bold"),
    )
    if snap["receivers"]:
        lost = d["ok"] - d["host_received"]
        counts.append("  host-rx ", style="dim")
        counts.append(str(d["host_received"]), style="bold red" if lost > 0 else "bold green")
        if lost > 0:
            counts.append(f" (-{lost})", style="red")
    g.add_row(counts)
    g.add_row(sparkline(d["window"], spark_w, lo, hi, color))
    return Panel(g, title=f"[bold {color}]{name}[/]", border_style=color, padding=(0, 1))


def bars_panel(snap: dict[str, Any], width: int) -> Panel:
    ref = snap["reference"]
    medians = {p: snap["protocols"][p]["median"] for p in PROTOS}
    barw = max(8, width - 24)
    parts: list[RenderableType] = []

    def block(title: str, values: dict[str, float | None], unit: str, fmt) -> None:
        t = Table.grid(padding=(0, 1))
        t.add_column(width=5)
        t.add_column(ratio=1)
        t.add_column(justify="right", width=11)
        top = max((v for v in values.values() if v), default=1)
        for p in PROTOS:
            v = values[p]
            n = 0 if not v else max(1, round(v / top * barw))
            t.add_row(
                Text(p, style=COLORS[p]),
                Text("█" * n, style=COLORS[p]),
                Text(f"{fmt(v)} {unit}", style="bold"),
            )
        parts.extend([Text(title, style="bold dim"), t])

    block("median RTT", medians, "ms", fmt_ms)
    block(f"wire bytes/msg ({ref['label']})", ref["bytes"], "B", lambda v: f"{v:.0f}")
    return Panel(Group(*parts), title="comparison", padding=(0, 1))


def rssi_panel(snap: dict[str, Any], width: int) -> Panel:
    hist = snap["rssi_history"]
    if hist:
        lo, hi = min(hist), max(hist)
        span = max(hi - lo, 1)
        spark = Text(
            "".join(SPARK[min(7, int((v - lo) / span * 8))] for v in hist[-width:]), style="green"
        )
        body: RenderableType = Group(spark, Text(f"{hist[-1]} dBm [{lo}..{hi}]", style="dim"))
    else:
        body = Text("waiting for [WIFI] lines...", style="dim")
    return Panel(body, title="Wi-Fi RSSI", padding=(0, 1))


def events_panel(snap: dict[str, Any], rows: int) -> Panel:
    styles = {
        "fail": "red",
        "wifi": "yellow",
        "warn": "yellow",
        "boot": "green",
        "done": "bold green",
    }
    lines = [
        Text.assemble((e["t"] + " ", "dim"), (e["text"], styles.get(e["kind"], "")))
        for e in snap["events"][-rows:][::-1]
    ]
    return Panel(
        Group(*lines) if lines else Text("no events yet", style="dim"),
        title="events",
        padding=(0, 1),
    )


def build(snap: dict[str, Any], width: int, height: int, paused: bool = False) -> RenderableType:
    """Pick the full or compact layout for the terminal size and render the snapshot."""
    lo, hi = _range(snap)
    if width < 100 or height < 30:
        return _compact(snap, width, height, paused, lo, hi)
    root = Layout()
    root.split_column(
        Layout(name="head", size=3),
        Layout(name="protos", size=13),
        Layout(name="bottom"),
        Layout(name="foot", size=1),
    )
    spark_w = max(10, width // 3 - 6)
    root["head"].update(header(snap, paused))
    root["protos"].split_row(*[Layout(protocol_panel(p, snap, lo, hi, spark_w)) for p in PROTOS])
    rows = max(3, height - 3 - 13 - 1 - 2)
    root["bottom"].split_row(
        Layout(bars_panel(snap, width * 2 // 5), ratio=2),
        Layout(rssi_panel(snap, width // 5 - 4), ratio=1),
        Layout(events_panel(snap, rows), ratio=2),
    )
    root["foot"].update(Text(KEYS, style="dim", justify="center"))
    return root


def _compact(
    snap: dict[str, Any], width: int, height: int, paused: bool, lo: float, hi: float
) -> RenderableType:
    t = Table(box=None, pad_edge=False, expand=True, header_style="dim")
    for col in ("", "med ms", "p95", "last", "ok%", "sent", "fail", "host"):
        t.add_column(col, justify="right" if col else "left")
    spark_w = max(0, width - 62)
    if spark_w >= 8:
        t.add_column("rtt")
    for p in PROTOS:
        d = snap["protocols"][p]
        pct = d["success_pct"]
        row = [
            Text(p, style=f"bold {COLORS[p]}"),
            Text(fmt_ms(d["median"]), style=f"bold {COLORS[p]}"),
            fmt_ms(d["p95"]),
            fmt_ms(d["last"]),
            "-" if pct is None else f"{pct:.1f}",
            str(d["sent"]),
            Text(str(d["failed"]), style="red" if d["failed"] else ""),
            str(d["host_received"]) if snap["receivers"] else "-",
        ]
        if spark_w >= 8:
            row.append(sparkline(d["window"], spark_w, lo, hi, COLORS[p]))
        t.add_row(*row)
    ref = snap["reference"]
    wire = "  ".join(f"{p} {ref['bytes'][p]:.0f}" for p in PROTOS)
    hist = snap["rssi_history"]
    parts: list[RenderableType] = [
        header(snap, paused, compact=True),
        t,
        Text(f"wire B/msg ({ref['label']}): {wire}", style="dim"),
    ]
    if hist:
        parts.append(
            Text.assemble(
                ("RSSI ", "dim"),
                (f"{hist[-1]} dBm ", "green"),
                "".join(SPARK[min(7, max(0, (v + 90) * 8 // 60))] for v in hist[-(width - 14) :]),
            )
        )
    room = max(1, height - 10)
    for e in snap["events"][-min(room, 5) :][::-1]:
        parts.append(
            Text(
                f"{e['t']} {e['text']}", style="red" if e["kind"] == "fail" else "dim", no_wrap=True
            )
        )
    parts.append(Text(KEYS, style="dim"))
    return Group(*parts)
