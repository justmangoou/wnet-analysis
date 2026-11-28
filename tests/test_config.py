from host.config import load_settings, parse_env_file


def test_parse_env_file_quotes_and_comments(tmp_path):
    f = tmp_path / ".env"
    f.write_text('# c\nWIFI_SSID="UET Wifi 2.4"\nHTTP_PORT=9090  # x\nEMPTY=""\n')
    assert parse_env_file(f) == {"WIFI_SSID": "UET Wifi 2.4", "HTTP_PORT": "9090", "EMPTY": ""}


def test_env_overrides_file(tmp_path):
    (tmp_path / ".env").write_text("HTTP_PORT=9090\nBENCH_CYCLES=5\n")
    s = load_settings(tmp_path, environ={"HTTP_PORT": "7000"})
    assert s.HTTP_PORT == 7000 and s.BENCH_CYCLES == 5 and s.MQTT_PORT == 1883
    assert s.samples_per_protocol == 5 * s.BENCH_BURST
