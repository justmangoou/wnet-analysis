from host.logformat import Boot, Done, LogParser, Sample, WifiInfo, parse_line, parse_lines


def test_http_rtt_line():
    s = parse_line("[HTTP] seq=12 RTT=48211 us (48.211 ms)", 7)
    assert s == Sample("HTTP", 12, 48.211, True, 7)


def test_mqtt_puback_line():
    s = parse_line("[MQTT] seq=12 RTT=3120 us (3.120 ms) PUBACK")
    assert (s.protocol, s.seq, s.rtt_ms, s.ok) == ("MQTT", 12, 3.12, True)


def test_coap_line():
    s = parse_line(
        "[CoAP] seq=12 PUT 192.168.1.5:5683/telemetry message_id=123 RTT=15213 us (15.213 ms)"
    )
    assert (s.protocol, s.seq, s.rtt_ms) == ("CoAP", 12, 15.213)


def test_zero_rtt_is_failure():
    s = parse_line("[CoAP] seq=5 PUT x message_id=1 RTT=0 us (0.000 ms)")
    assert s.ok is False and s.rtt_ms is None


def test_mqtt_not_connected_is_failure():
    s = parse_line("[MQTT] seq=9 not connected host=192.168.1.5:1883")
    assert (s.protocol, s.seq, s.ok) == ("MQTT", 9, False)


def test_legacy_latency_line():
    s = parse_line("[MQTT] seq=3 publish-call latency=2226 us (2.226 ms); QoS 0 has no broker ACK")
    assert (s.protocol, s.seq, s.rtt_ms, s.ok) == ("MQTT", 3, 2.226, True)


def test_http_post_line_alone_is_not_a_sample():
    assert (
        parse_line("[HTTP] seq=1 POST http://h:8080/telemetry status=204 bytes=51 result=ok")
        is None
    )


def test_http_failed_is_folded_into_one_sample():
    events = parse_lines(
        [
            "[HTTP] seq=2 POST http://h:8080/telemetry status=0 bytes=51 result=failed",
            "[HTTP] seq=2 RTT=5000000 us (5000.000 ms)",
            "[HTTP] seq=3 POST http://h:8080/telemetry status=204 bytes=51 result=ok",
            "[HTTP] seq=3 RTT=1000 us (1.000 ms)",
        ]
    )
    assert [(e.seq, e.ok) for e in events] == [(2, False), (3, True)]
    assert events[0].rtt_ms is None


def test_parser_reports_line_numbers():
    parser = LogParser()
    parser.feed("noise")
    (event,) = parser.feed("[MQTT] seq=1 RTT=1000 us (1.000 ms) PUBACK")
    assert event.line_no == 2


def test_wifi_with_ssid_containing_spaces_and_bssid():
    w = parse_line(
        "[WIFI] channel=6 RSSI=-61 dBm ip=192.168.1.77 bssid=AA:BB:CC:DD:EE:FF "
        "ssid=UET-Wifi-T1 2.4Ghz"
    )
    assert w == WifiInfo(-61, 6, "192.168.1.77", "AA:BB:CC:DD:EE:FF", "UET-Wifi-T1 2.4Ghz")


def test_wifi_rssi_only_and_legacy_form():
    assert parse_line("[WIFI] RSSI=-63 dBm") == WifiInfo(rssi_dbm=-63)
    assert parse_line("[WIFI] channel=6 RSSI=-61 dBm") == WifiInfo(rssi_dbm=-61, channel=6)


def test_bssid_not_confused_with_ssid():
    w = parse_line("[WIFI] channel=1 RSSI=-50 dBm ip=10.0.0.2 bssid=11:22:33:44:55:66 ssid=Lab")
    assert w.ssid == "Lab" and w.bssid == "11:22:33:44:55:66"


def test_boot_lines():
    b = parse_line(
        "[BOOT] mode=bench fw=2.0 cycles=100 burst=10 gap_ms=25 cycle_gap_ms=1000 host=1.2.3.4"
    )
    assert isinstance(b, Boot) and b.mode == "bench"
    assert b.fields["cycles"] == "100" and b.fields["host"] == "1.2.3.4"
    d = parse_line("[BOOT] mode=demo fw=2.0 interval_ms=1000 host=1.2.3.4")
    assert d.mode == "demo" and d.fields["interval_ms"] == "1000"


def test_done_line():
    assert parse_line("[DONE] samples=1000 seq_first=1 seq_last=1000") == Done(1000)


def test_unrelated_lines_ignored():
    assert parse_line("load:0x3fff0030,len:1184") is None
    assert parse_line("[CoAP] response code=68") is None
    assert parse_line("") is None


def test_coap_line_with_retransmit_count():
    line = (
        "[CoAP] seq=7 PUT 10.0.0.2:5683/telemetry message_id=123 RTT=265000 us (265.000 ms) retx=1"
    )
    event = parse_line(line)
    assert isinstance(event, Sample)
    assert (event.protocol, event.seq, event.ok) == ("CoAP", 7, True)
    assert event.rtt_ms == 265.0
