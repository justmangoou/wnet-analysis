import asyncio
import json
import socket
import threading
import urllib.request

import aiocoap
import pytest

from host.receivers import ReceiverError, start_receivers


def free_port(kind: int) -> int:
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def receivers():
    got: list[tuple[str, dict]] = []
    event = threading.Event()

    def on_message(protocol: str, payload: dict) -> None:
        got.append((protocol, payload))
        event.set()

    coap_port = free_port(socket.SOCK_DGRAM)
    rx = start_receivers(
        http_port=free_port(socket.SOCK_STREAM),
        mqtt_host=None,
        coap_host="127.0.0.1",
        coap_port=coap_port,
        on_message=on_message,
    )
    yield rx, got, event, coap_port
    rx.stop()


def test_http_post(receivers):
    rx, got, event, _ = receivers
    req = urllib.request.Request(
        f"http://127.0.0.1:{rx.http_port}/telemetry",
        data=json.dumps({"seq": 7}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        assert resp.status == 204
    assert event.wait(5)
    assert got == [("HTTP", {"seq": 7})]
    assert rx.counts["HTTP"] == 1


def test_coap_put(receivers):
    _, got, event, coap_port = receivers

    async def put() -> aiocoap.Message:
        ctx = await aiocoap.Context.create_client_context()
        try:
            req = aiocoap.Message(
                code=aiocoap.PUT,
                uri=f"coap://127.0.0.1:{coap_port}/telemetry",
                payload=b'{"seq": 3}',
            )
            return await ctx.request(req).response
        finally:
            await ctx.shutdown()

    response = asyncio.run(put())
    assert response.code == aiocoap.CHANGED
    assert event.wait(5)
    assert got == [("CoAP", {"seq": 3})]


def test_unreachable_broker_does_not_block_startup():
    rx = start_receivers(
        http_port=free_port(socket.SOCK_STREAM),
        mqtt_host="127.0.0.1",
        mqtt_port=free_port(socket.SOCK_STREAM),
        coap_host="127.0.0.1",
        coap_port=free_port(socket.SOCK_DGRAM),
    )
    try:
        assert not rx.mqtt_connected.is_set()
    finally:
        rx.stop()


def test_port_in_use_gives_clear_error():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("0.0.0.0", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        with pytest.raises(ReceiverError, match=str(port)):
            start_receivers(
                http_port=port,
                mqtt_host=None,
                coap_host="127.0.0.1",
                coap_port=free_port(socket.SOCK_DGRAM),
            )


def test_http_keepalive_uses_one_connection():
    import http.client

    rx = start_receivers(http_port=0, mqtt_host=None, coap_host="127.0.0.1", coap_port=0)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", rx.http_port, timeout=2)
        for seq in (1, 2, 3):
            conn.request(
                "POST",
                "/telemetry",
                body=f'{{"seq":{seq},"ts":0,"temp":25,"humid":60}}',
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            response.read()
            assert response.status == 204
        conn.close()
        assert rx.counts["HTTP"] == 3
        assert rx.http_connections == 1
    finally:
        rx.stop()
