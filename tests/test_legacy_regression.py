"""The legacy data set must keep reproducing the numbers printed in the report.

The old report (report/archive-22-pages/constants.typ) used warm-up 0 (1000 samples each).
"""

import shutil

import pytest

from host.analyze_rtt import analyze
from host.analyze_wire import analyze_capture
from tests.conftest import LEGACY

pytestmark = pytest.mark.skipif(not (LEGACY / "serial.log").exists(), reason="legacy data missing")


def test_legacy_rtt(tmp_path):
    _, s = analyze(LEGACY / "serial.log", tmp_path, warmup=0, make_plots=False)
    assert s.loc["HTTP", "Mean"] == pytest.approx(169.52, abs=0.005)
    assert s.loc["HTTP", "Median"] == pytest.approx(109.75, abs=0.005)
    assert s.loc["HTTP", "Samples"] == 999 and s.loc["HTTP", "Sent"] == 1000
    assert s.loc["MQTT", "Samples"] == 1000
    assert s.loc["MQTT", "Mean"] == pytest.approx(2.54, abs=0.005)
    assert s.loc["CoAP", "Samples"] == 991 and s.loc["CoAP", "Failed"] == 9
    assert s.loc["CoAP", "Mean"] == pytest.approx(39.75, abs=0.005)


@pytest.mark.skipif(shutil.which("tshark") is None, reason="tshark not installed")
def test_legacy_wire(tmp_path):
    esp_ip, s = analyze_capture(LEGACY / "benchmark.pcapng", tmp_path, make_plots=False)
    assert esp_ip
    # The old report printed 1139.13 / 216.82 / 170.17. That analysis also counted frames of an
    # earlier ESP32 run still visible at the start of the capture (seq 59, 60 before the
    # restart to 1). They are excluded now, so the same data gives slightly smaller values.
    assert s.loc["HTTP", "Wire_B_per_msg"] == pytest.approx(1137.38, abs=0.01)
    assert s.loc["MQTT", "Wire_B_per_msg"] == pytest.approx(216.46, abs=0.01)
    assert s.loc["CoAP", "Wire_B_per_msg"] == pytest.approx(169.83, abs=0.01)
    assert s.loc["CoAP", "Missing"] == 9
    assert s.loc["HTTP", "Retransmitted_frames"] == 339
