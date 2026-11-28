"""Host-side receivers for the benchmark: HTTP server, MQTT subscriber, CoAP server.

Library use::

    rx = start_receivers(on_message=lambda proto, payload: print(proto, payload))
    ...
    rx.stop()

CLI: ``python -m host.receivers [--log FILE]`` prints one ``[<proto> RX]`` line per sample.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import aiocoap
import aiocoap.resource
import paho.mqtt.client as mqtt

from host.config import lan_ip, load_settings

log = logging.getLogger("receivers")
OnMessage = Callable[[str, dict], None]


class ReceiverError(RuntimeError):
    """A receiver could not start (port in use, ...). The message is user-facing."""


def _port_in_use(what: str, port: int, exc: OSError) -> ReceiverError:
    return ReceiverError(
        f"Cannot listen on {what} port {port}: {exc.strerror or exc}. "
        "Another process (an earlier benchmark, `python -m host receivers`?) is probably using it."
    )


def _make_http_handler(
    emit: OnMessage, on_connection: Callable[[], None] = lambda: None
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keep-alive; HTTP/1.0 closes every request

        def setup(self) -> None:
            super().setup()
            on_connection()  # one call per TCP connection, not per request

        def do_POST(self) -> None:
            if self.path != "/telemetry":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                self.send_error(400, "invalid JSON")
                return
            emit("HTTP", payload)
            self.send_response(204)
            self.send_header("Content-Length", "0")  # tells the client there is no body
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


class _CoapResource(aiocoap.resource.Resource):
    def __init__(self, emit: OnMessage) -> None:
        super().__init__()
        self._emit = emit

    async def render_put(self, request: aiocoap.Message) -> aiocoap.Message:
        try:
            payload = json.loads(request.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return aiocoap.Message(code=aiocoap.BAD_REQUEST, payload=b"invalid JSON")
        self._emit("CoAP", payload)
        return aiocoap.Message(code=aiocoap.CHANGED, payload=b"ok")

    render_post = render_put


class _CoapThread:
    """aiocoap server running in a private event loop thread."""

    def __init__(self, host: str, port: int, emit: OnMessage) -> None:
        self._host, self._port, self._emit = host, port, emit
        # aiocoap needs add_reader(), which Windows' default Proactor loop lacks.
        if sys.platform == "win32":
            self._loop = asyncio.SelectorEventLoop()
        else:
            self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._stop: asyncio.Event | None = None
        self._thread = threading.Thread(target=self._run, name="coap", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(10)
        if self._error is not None:
            if isinstance(self._error, OSError):
                raise _port_in_use("CoAP/UDP", self._port, self._error)
            raise ReceiverError(f"CoAP server failed to start: {self._error}")

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except BaseException as exc:  # noqa: BLE001 - reported to start()
            self._error = exc
            self._ready.set()
        finally:
            self._loop.close()

    async def _serve(self) -> None:
        site = aiocoap.resource.Site()
        site.add_resource(["telemetry"], _CoapResource(self._emit))
        context = await aiocoap.Context.create_server_context(site, bind=(self._host, self._port))
        self._stop = asyncio.Event()
        self._ready.set()
        try:
            await self._stop.wait()
        finally:
            await context.shutdown()

    def stop(self) -> None:
        if self._stop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(timeout=5)


class Receivers:
    """Handle for the running receivers. Thread-safe; `counts` is per-protocol samples."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.http_connections = 0  # TCP connections accepted; ~1 when keep-alive works
        self.http_port: int | None = None
        self.mqtt_connected = threading.Event()
        self._http: ThreadingHTTPServer | None = None
        self._coap: _CoapThread | None = None
        self._mqtt: mqtt.Client | None = None

    def stop(self) -> None:
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
        if self._mqtt is not None:
            self._mqtt.loop_stop()
            self._mqtt.disconnect()
        if self._coap is not None:
            self._coap.stop()


def _start_mqtt(rx: Receivers, host: str, port: int, topic: str, emit: OnMessage) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="benchmark-host-subscriber")
    warned = False

    def on_connect(c: mqtt.Client, userdata: object, flags: object, reason: object, props=None):
        rx.mqtt_connected.set()
        log.info("MQTT connected to %s:%d", host, port)
        c.subscribe(topic, qos=1)

    def on_disconnect(c: mqtt.Client, userdata: object, flags: object, reason: object, props=None):
        nonlocal warned
        rx.mqtt_connected.clear()
        if not warned:
            warned = True
            log.warning("MQTT broker %s:%d not reachable; retrying in background", host, port)

    def on_message(c: mqtt.Client, userdata: object, message: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            log.warning("MQTT: invalid JSON payload ignored")
            return
        emit("MQTT", payload)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=5)
    try:
        client.connect(host, port, keepalive=60)
    except OSError:
        on_disconnect(client, None, None, None)
        client.connect_async(host, port, keepalive=60)
    client.loop_start()
    return client


def start_receivers(
    http_port: int = 8080,
    mqtt_host: str | None = "127.0.0.1",
    mqtt_port: int = 1883,
    mqtt_topic: str = "benchmark/telemetry",
    coap_host: str | None = None,
    coap_port: int = 5683,
    on_message: OnMessage | None = None,
) -> Receivers:
    """Start HTTP, MQTT and CoAP receivers. Pass `mqtt_host=None` to skip MQTT.

    `on_message(protocol, payload_dict)` is called from worker threads for each sample.
    Raises ReceiverError with an actionable message when a port is taken.
    """
    rx = Receivers()

    def emit(protocol: str, payload: dict) -> None:
        rx.counts[protocol] += 1
        if on_message is not None:
            try:
                on_message(protocol, payload)
            except Exception:  # a broken callback must not break the receiver
                log.exception("on_message callback failed")

    try:
        rx._http = ThreadingHTTPServer(
            ("0.0.0.0", http_port),
            _make_http_handler(
                emit, lambda: setattr(rx, "http_connections", rx.http_connections + 1)
            ),
        )
    except OSError as exc:
        raise _port_in_use("HTTP/TCP", http_port, exc) from exc
    rx.http_port = rx._http.server_address[1]
    threading.Thread(target=rx._http.serve_forever, name="http", daemon=True).start()
    try:
        # aiocoap's simple UDP transport cannot bind 0.0.0.0, so bind the LAN address.
        rx._coap = _CoapThread(coap_host or lan_ip(), coap_port, emit)
        rx._coap.start()
        if mqtt_host:
            rx._mqtt = _start_mqtt(rx, mqtt_host, mqtt_port, mqtt_topic, emit)
    except BaseException:
        rx.stop()
        raise
    return rx


def main() -> None:
    cfg = load_settings()
    parser = argparse.ArgumentParser(
        prog="python -m host.receivers",
        description="Run the HTTP, MQTT and CoAP receivers and print every sample received.",
    )
    parser.add_argument("--http-port", type=int, default=cfg.HTTP_PORT)
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=cfg.MQTT_PORT)
    parser.add_argument("--mqtt-topic", default=cfg.MQTT_TOPIC)
    parser.add_argument("--coap-host", help="CoAP bind address (default: LAN IP)")
    parser.add_argument("--coap-port", type=int, default=cfg.COAP_PORT)
    parser.add_argument("--log", type=Path, help="append every sample as JSON lines to this file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")

    sink = args.log.open("a", encoding="utf-8") if args.log else None
    lock = threading.Lock()

    def show(protocol: str, payload: dict) -> None:
        with lock:
            print(f"[{protocol} RX] seq={payload.get('seq')} payload={payload}", flush=True)
            if sink:
                record = {
                    "ts": datetime.now().isoformat(timespec="milliseconds"),
                    "protocol": protocol,
                    "payload": payload,
                }
                sink.write(json.dumps(record) + "\n")
                sink.flush()

    try:
        rx = start_receivers(
            args.http_port,
            args.mqtt_host,
            args.mqtt_port,
            args.mqtt_topic,
            args.coap_host,
            args.coap_port,
            show,
        )
    except ReceiverError as exc:
        sys.exit(f"error: {exc}")
    print(
        f"listening: HTTP :{args.http_port}/telemetry, CoAP :{args.coap_port}/telemetry, "
        f"MQTT {args.mqtt_host}:{args.mqtt_port} {args.mqtt_topic} (Ctrl+C to stop)",
        flush=True,
    )
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        rx.stop()
        if sink:
            sink.close()


if __name__ == "__main__":
    main()
