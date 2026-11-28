import pytest

from host.analyze_rtt import analyze, load_log


def test_load_log_extracts_metadata(fixture_log):
    data = load_log(fixture_log)
    assert data.boot.mode == "bench"
    assert data.done.samples == 4
    assert data.first_wifi.ssid == "My Net 2.4Ghz"
    assert len(data.samples) == 12


def test_summary_without_warmup(fixture_log, tmp_path):
    _, s = analyze(fixture_log, tmp_path / "out", warmup=0, make_plots=False)
    assert s.loc["HTTP", "Sent"] == 4 and s.loc["HTTP", "Samples"] == 3
    assert s.loc["HTTP", "Mean"] == pytest.approx(200.0)
    assert s.loc["HTTP", "Median"] == pytest.approx(200.0)
    assert s.loc["MQTT", "Failed"] == 1
    assert s.loc["CoAP", "Failed"] == 1
    assert s.loc["CoAP", "Loss_Pct"] == pytest.approx(25.0)
    assert s.loc["MQTT", "Max"] == pytest.approx(6.0)
    assert {"P95", "P99", "Standard_Deviation"} <= set(s.columns)


def test_warmup_drops_leading_sequences(fixture_log, tmp_path):
    _, s = analyze(fixture_log, tmp_path / "out", warmup=1, make_plots=False)
    assert s.loc["HTTP", "Sent"] == 3
    assert s.loc["MQTT", "Min"] == pytest.approx(4.0)


def test_outputs_written(fixture_log, tmp_path):
    out = tmp_path / "out"
    analyze(fixture_log, out, warmup=1)
    assert (out / "rtt_audit.csv").is_file() and (out / "rtt_summary.csv").is_file()
    for name in ("rtt_mean", "rtt_distribution", "rtt_by_sequence"):
        assert (out / "figures" / f"{name}.png").is_file()


def test_empty_log_is_an_error(tmp_path):
    empty = tmp_path / "x.log"
    empty.write_text("nothing here\n")
    with pytest.raises(ValueError, match="No RTT lines"):
        load_log(empty)
