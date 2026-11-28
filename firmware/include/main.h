// Shared configuration for the ESP32 network benchmark.
// Every value can be overridden at build time with -D flags; firmware/pio_env.py
// generates them from .env. The defaults below let the code build without it.
#pragma once

#include <Arduino.h>
#include <IPAddress.h>

#ifndef WIFI_SSID
#define WIFI_SSID "UET-Wifi-T1 2.4Ghz"
#endif
#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD ""  // empty = open network
#endif
#ifndef HOST_IP
#define HOST_IP "192.168.1.100"
#endif
#ifndef HTTP_PORT
#define HTTP_PORT 8080
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#ifndef COAP_PORT
#define COAP_PORT 5683
#endif
// CoAP retransmission (RFC 7252 4.2, shortened to fit the 2 s per-sample budget):
// resend after 250 ms, 500 ms, 1000 ms -> at most 3 retransmissions.
#ifndef COAP_ACK_TIMEOUT_MS
#define COAP_ACK_TIMEOUT_MS 250
#endif
#ifndef COAP_MAX_RETRANSMIT
#define COAP_MAX_RETRANSMIT 3
#endif
#ifndef MQTT_TOPIC
#define MQTT_TOPIC "benchmark/telemetry"
#endif
#ifndef BENCH_CYCLES
#define BENCH_CYCLES 100
#endif
#ifndef BENCH_BURST
#define BENCH_BURST 10
#endif
#ifndef BENCH_GAP_MS
#define BENCH_GAP_MS 25
#endif
#ifndef BENCH_CYCLE_GAP_MS
#define BENCH_CYCLE_GAP_MS 1000
#endif
#ifndef DEMO_INTERVAL_MS
#define DEMO_INTERVAL_MS 1000
#endif
#ifndef DEMO_MODE
#define DEMO_MODE 0  // 1 = endless demo, 0 = fixed benchmark
#endif

#define FIRMWARE_VERSION "2.0"

namespace iot_benchmark {

struct Config {
  const char* wifi_ssid;
  const char* wifi_password;  // nullptr for an open network
  const char* http_url;
  const char* mqtt_host;
  uint16_t mqtt_port;
  const char* mqtt_topic;
  IPAddress coap_host;
  uint16_t coap_port;
  const char* coap_path;
  uint32_t first_sequence;
  uint16_t cycles;
  uint16_t burst_size;
  uint32_t inter_packet_delay_ms;
  uint32_t inter_burst_delay_ms;
  uint32_t demo_interval_ms;
};

// Defined in main.cpp; filled from the macros above by init_config().
extern Config config;
void init_config();

}  // namespace iot_benchmark
