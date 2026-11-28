// Entry point. Two modes, chosen at build time (platformio.ini):
//   bench (default): CYCLES x BURST samples, each sent over HTTP, MQTT and CoAP, then [DONE].
//   demo (-DDEMO_MODE=1): one sample every DEMO_INTERVAL_MS, forever.
// Protocol order is block-randomised: every 6 samples each of the 6 possible orders is used
// exactly once, in a shuffled sequence. So each protocol is first, second and third equally
// often AND has every other protocol as predecessor equally often (a plain rotation only
// covers 3 of the 6 orders). The shuffle uses its own seeded generator (ORDER_SEED), so runs
// are repeatable and the payload random() stream is untouched.
#include <Arduino.h>
#include <WiFi.h>
#include <time.h>

#include "main.h"
#include "payload.h"
#include "protocols.h"
#include "wifi_link.h"

using namespace iot_benchmark;

Config iot_benchmark::config;

static uint32_t sequence = 0;
#if DEMO_MODE
static uint32_t demo_samples = 0;
#else
static uint16_t cycle = 0;
static bool done = false;
#endif

void iot_benchmark::init_config() {
  static char http_url[64];
  snprintf(http_url, sizeof(http_url), "http://%s:%u/telemetry", HOST_IP,
           static_cast<unsigned>(HTTP_PORT));
  config.wifi_ssid = WIFI_SSID;
  config.wifi_password = WIFI_PASSWORD[0] ? WIFI_PASSWORD : nullptr;
  config.http_url = http_url;
  config.mqtt_host = HOST_IP;
  config.mqtt_port = MQTT_PORT;
  config.mqtt_topic = MQTT_TOPIC;
  if (!config.coap_host.fromString(HOST_IP)) {
    Serial.printf("[BOOT] invalid HOST_IP=%s\n", HOST_IP);
  }
  config.coap_port = COAP_PORT;
  config.coap_path = "telemetry";
  config.first_sequence = 1;
  config.cycles = BENCH_CYCLES;
  config.burst_size = BENCH_BURST;
  config.inter_packet_delay_ms = BENCH_GAP_MS;
  config.inter_burst_delay_ms = BENCH_CYCLE_GAP_MS;
  config.demo_interval_ms = DEMO_INTERVAL_MS;
}

#ifndef ORDER_SEED
#define ORDER_SEED 20261201u
#endif

// 0 = HTTP, 1 = MQTT, 2 = CoAP
static const uint8_t kOrders[6][3] = {{0, 1, 2}, {0, 2, 1}, {1, 0, 2},
                                      {1, 2, 0}, {2, 0, 1}, {2, 1, 0}};
static uint32_t order_state = ORDER_SEED;
static uint8_t block_order[6] = {0, 1, 2, 3, 4, 5};

static uint32_t next_random() {  // xorshift32
  order_state ^= order_state << 13;
  order_state ^= order_state >> 17;
  order_state ^= order_state << 5;
  return order_state;
}

static void shuffle_block() {  // Fisher-Yates over the 6 orders
  for (uint8_t i = 5; i > 0; --i) {
    const uint8_t j = next_random() % (i + 1);
    const uint8_t tmp = block_order[i];
    block_order[i] = block_order[j];
    block_order[j] = tmp;
  }
}

static void send_sample(uint32_t value) {
  char payload[96];
  size_t length = 0;
  if (!make_payload(value, payload, sizeof(payload), length)) return;
  const uint32_t index = value - config.first_sequence;
  if (index % 6 == 0) shuffle_block();
  const uint8_t* order = kOrders[block_order[index % 6]];
  for (uint8_t i = 0; i < 3; ++i) {
    switch (order[i]) {
      case 0: send_http(value, payload, length); break;
      case 1: send_mqtt(value, payload); break;
      case 2: send_coap(value, payload, length); break;
    }
  }
}

// Waits briefly for SNTP so payload timestamps are valid; never blocks long.
static void wait_for_time(uint32_t timeout_ms) {
  const uint32_t started = millis();
  while (time(nullptr) < 1577836800 && millis() - started < timeout_ms) {
    delay(50);
  }
}

void setup() {
  Serial.begin(115200);
  randomSeed(static_cast<uint32_t>(micros()));
  init_config();
  sequence = config.first_sequence;
  reset_payload();
  while (!connect_wifi()) delay(2000);
  configTime(0, 0, "pool.ntp.org");
#if DEMO_MODE
  Serial.printf("[BOOT] mode=demo fw=%s interval_ms=%lu host=%s\n",
                FIRMWARE_VERSION,
                static_cast<unsigned long>(config.demo_interval_ms), HOST_IP);
#else
  Serial.printf(
      "[BOOT] mode=bench fw=%s cycles=%u burst=%u gap_ms=%lu cycle_gap_ms=%lu "
      "host=%s order=block6 seed=%lu\n",
      FIRMWARE_VERSION, config.cycles, config.burst_size,
      static_cast<unsigned long>(config.inter_packet_delay_ms),
      static_cast<unsigned long>(config.inter_burst_delay_ms), HOST_IP,
      static_cast<unsigned long>(ORDER_SEED));
#endif
  print_wifi_characteristics();
  mqtt_setup();
  coap_setup();
  mqtt_wait_connected(5000);  // avoid a spurious MQTT failure on seq 1
  wait_for_time(2000);
}

void loop() {
#if DEMO_MODE
  if (!connect_wifi()) {
    delay(2000);
    return;
  }
  send_sample(sequence++);
  if (++demo_samples % 10 == 0) print_wifi_rssi();
  const uint32_t until = millis() + config.demo_interval_ms;
  while (static_cast<int32_t>(until - millis()) > 0) {
    coap_loop();
    delay(1);
  }
#else
  if (done) {
    delay(1000);
    return;
  }
  if (cycle >= config.cycles) {
    Serial.printf("[DONE] samples=%lu seq_first=%lu seq_last=%lu\n",
                  static_cast<unsigned long>(sequence - config.first_sequence),
                  static_cast<unsigned long>(config.first_sequence),
                  static_cast<unsigned long>(sequence - 1));
    done = true;
    return;
  }
  for (uint16_t index = 0; index < config.burst_size;) {
    // After a Wi-Fi drop, wait for the link; the sequence number is unchanged.
    if (!connect_wifi()) {
      delay(2000);
      continue;
    }
    send_sample(sequence++);
    ++index;
    delay(config.inter_packet_delay_ms);
    coap_loop();
  }
  ++cycle;
  print_wifi_rssi();
  delay(config.inter_burst_delay_ms);
#endif
}
