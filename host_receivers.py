#!/usr/bin/env python3
"""Run HTTP and CoAP receivers and subscribe to the MQTT benchmark topic."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import aiocoap
import aiocoap.resource
import paho.mqtt.client as mqtt


class HttpReceiver(BaseHTTPRequestHandler):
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
        print(f"[HTTP RX] seq={payload.get('seq')} payload={payload}", flush=True)
        self.send_response(204)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


class CoapReceiver(aiocoap.resource.Resource):
    async def render_put(self, request: aiocoap.Message) -> aiocoap.Message:
        try:
            payload = json.loads(request.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return aiocoap.Message(code=aiocoap.CONTENT, payload=b"invalid JSON")
        print(f"[CoAP RX] seq={payload.get('seq')} payload={payload}", flush=True)
        return aiocoap.Message(code=aiocoap.CHANGED, payload=b"ok")


def start_http(port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("0.0.0.0", port), HttpReceiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[HTTP] listening on 0.0.0.0:{port}/telemetry", flush=True)
    return server


def start_mqtt(host: str, port: int, topic: str) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id="benchmark-host-subscriber")

    def on_connect(client: mqtt.Client, userdata: object, flags: dict, reason_code: object,
                   properties: object = None) -> None:
        print(f"[MQTT] connected to {host}:{port}", flush=True)
        client.subscribe(topic, qos=0)

    def on_message(client: mqtt.Client, userdata: object, message: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            print("[MQTT RX] invalid JSON", flush=True)
            return
        print(f"[MQTT RX] seq={payload.get('seq')} payload={payload}", flush=True)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=60)
    client.loop_start()
    return client


def lan_ip() -> str:
    # aiocoap's simple UDP transport cannot bind 0.0.0.0, so bind the LAN address.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]


async def start_coap(host: str, port: int) -> aiocoap.protocol.Context:
    site = aiocoap.resource.Site()
    site.add_resource(["telemetry"], CoapReceiver())
    context = await aiocoap.Context.create_server_context(site, bind=(host, port))
    print(f"[CoAP] listening on coap://{host}:{port}/telemetry", flush=True)
    return context


async def run(args: argparse.Namespace) -> None:
    http = start_http(args.http_port)
    mqtt_client = start_mqtt(args.mqtt_host, args.mqtt_port, args.mqtt_topic)
    coap = await start_coap(args.coap_host or lan_ip(), args.coap_port)
    try:
        await asyncio.Event().wait()
    finally:
        http.shutdown()
        mqtt_client.loop_stop()
        mqtt_client.disconnect()
        await coap.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-port", type=int, default=8080)
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=1883)
    parser.add_argument("--mqtt-topic", default="benchmark/telemetry")
    parser.add_argument("--coap-host", help="CoAP bind address (default: LAN IP)")
    parser.add_argument("--coap-port", type=int, default=5683)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
