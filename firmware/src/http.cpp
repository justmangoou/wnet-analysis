// HTTP sender: JSON POST over ONE persistent TCP connection (HTTP/1.1 keep-alive).
// RTT = write of the request until the status line of the response is read.
//
// Why not the Arduino HTTPClient? Measured on the real board:
//  1. A local `HTTPClient http;` per call closes the socket in its destructor, so every
//     message paid a TCP handshake and teardown (303 connections for 303 messages).
//  2. HTTPClient writes the headers and the body as two TCP segments. On a long-lived
//     connection the server's delayed ACK (about 40 ms on Linux) holds the second one back,
//     which added about 40 ms to every RTT. MQTT and CoAP send one packet per message, so
//     HTTP gets the same treatment here: headers + body go out in a single write.
#include <WiFiClient.h>

#include "main.h"
#include "protocols.h"

namespace iot_benchmark {
namespace {
WiFiClient client;
constexpr uint32_t kBudgetMs = 2000;  // same failure budget as MQTT and CoAP

bool ensure_connected() {
  if (client.connected()) return true;
  client.stop();
  if (!client.connect(config.coap_host, HTTP_PORT, kBudgetMs)) return false;
  client.setNoDelay(true);
  return true;
}

// Reads the status line and headers; returns the status code, or -1 on timeout/garbage.
// Discards a response body if there is one (the server sends 204, so normally none).
int read_response() {
  const uint32_t start_ms = millis();
  char line[96];
  int status = -1;
  long content_length = 0;
  bool first = true;
  while (millis() - start_ms < kBudgetMs) {
    if (!client.available()) {
      if (!client.connected()) return -1;
      yield();
      continue;
    }
    const size_t n = client.readBytesUntil('\n', line, sizeof(line) - 1);
    line[n] = '\0';
    if (first) {  // "HTTP/1.1 204 No Content"
      first = false;
      if (strncmp(line, "HTTP/1.", 7) != 0) return -1;
      status = atoi(line + 9);
    } else if (n == 0 || line[0] == '\r') {  // blank line: end of headers
      while (content_length-- > 0 && client.connected() &&
             millis() - start_ms < kBudgetMs) {
        if (client.available()) client.read();
      }
      return status;
    } else if (strncasecmp(line, "Content-Length:", 15) == 0) {
      content_length = atol(line + 15);
    }
  }
  return -1;
}
}  // namespace

bool send_http(uint32_t sequence_number, const char* payload, size_t length) {
  char request[320];
  const int header_len = snprintf(
      request, sizeof(request),
      "POST /telemetry HTTP/1.1\r\nHost: %s:%u\r\n"
      "Content-Type: application/json\r\nContent-Length: %u\r\n"
      "Connection: keep-alive\r\n\r\n",
      config.coap_host.toString().c_str(), static_cast<unsigned>(HTTP_PORT),
      static_cast<unsigned>(length));
  int status = -1;
  uint32_t rtt_us = 0;
  if (header_len > 0 && static_cast<size_t>(header_len) + length < sizeof(request) &&
      ensure_connected()) {
    memcpy(request + header_len, payload, length);
    const uint32_t started_us = micros();
    client.write(reinterpret_cast<const uint8_t*>(request), header_len + length);
    status = read_response();
    rtt_us = micros() - started_us;
    if (status < 0) client.stop();  // do not reuse a connection in an unknown state
  }
  const bool sent = status >= 200 && status < 300;

  Serial.printf("[HTTP] seq=%lu POST %s status=%d bytes=%u result=%s\n",
                static_cast<unsigned long>(sequence_number), config.http_url,
                status, static_cast<unsigned>(length), sent ? "ok" : "failed");
  Serial.printf("[HTTP] seq=%lu RTT=%lu us (%.3f ms)\n",
                static_cast<unsigned long>(sequence_number),
                static_cast<unsigned long>(rtt_us), rtt_us / 1000.0f);
  return sent;
}

}  // namespace iot_benchmark
