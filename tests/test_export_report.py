import json

from host import analyze_rtt
from host.export_report import export


def make_run(fixture_log, tmp_path):
    run = tmp_path / "20261201-101500"
    run.mkdir()
    (run / "serial.log").write_text(fixture_log.read_text())
    analyze_rtt.analyze(run / "serial.log", run, warmup=1)
    (run / "meta.json").write_text(
        json.dumps(
            {
                "id": run.name,
                "esp_ip": "192.168.1.77",
                "host_ip": "192.168.1.5",
                "wifi": {"channel": 6, "rssi_dbm": -61, "ssid": "My Net"},
                "config": {
                    "cycles": 2,
                    "burst": 2,
                    "gap_ms": 25,
                    "cycle_gap_ms": 1000,
                    "warmup": 1,
                },
            }
        )
    )
    return run


def test_results_schema(fixture_log, tmp_path):
    run = make_run(fixture_log, tmp_path)
    path = export(run)
    results = json.loads(path.read_text())
    assert set(results) == {"run", "protocols"}
    assert results["run"]["date"] == "2026-12-01"
    assert results["run"]["samples_per_protocol"] == 4
    assert results["run"]["wifi"]["channel"] == 6
    assert set(results["protocols"]) == {"HTTP", "MQTT", "CoAP"}
    http = results["protocols"]["HTTP"]
    assert set(http["rtt_ms"]) == {"mean", "median", "p95", "p99", "min", "max", "std", "n"}
    assert {"esp_sent", "esp_ok", "esp_failed", "wire"} <= set(http)
    assert http["wire"] is None
    assert http["esp_failed"] == 1


def test_to_report_copies_files(fixture_log, tmp_path):
    run = make_run(fixture_log, tmp_path)
    report = tmp_path / "report"
    export(run, to_report=True, report_dir=report)
    assert (report / "results.json").is_file()
    assert (report / "assets" / "rtt_mean.png").is_file()
