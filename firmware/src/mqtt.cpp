// MQTT sender (QoS 1 via ESP-IDF esp-mqtt).
#include <mqtt_client.h>

#include "main.h"
#include "protocols.h"

// QoS 1 via ESP-IDF's esp-mqtt: the PUBACK makes this a real round trip,
// comparable to the HTTP response and the CoAP confirmable ACK.
namespace iot_benchmark {
namespace {
esp_mqtt_client_handle_t client = nullptr;
volatile bool connected = false;
volatile int acked_msg_id = -1;
volatile uint32_t acked_at_us = 0;

void on_event(void*, esp_event_base_t, int32_t id, void* data) {
  if (id == MQTT_EVENT_CONNECTED) {
    connected = true;
    Serial.println("[MQTT] connected");
  } else if (id == MQTT_EVENT_DISCONNECTED) {
    connected = false;
    Serial.println("[MQTT] disconnected");
  } else if (id == MQTT_EVENT_PUBLISHED) {
    acked_at_us = micros();
    acked_msg_id = static_cast<esp_mqtt_event_handle_t>(data)->msg_id;
  }
}
}  // namespace

void mqtt_setup() {
  static char uri[64];
  snprintf(uri, sizeof(uri), "mqtt://%s:%u", config.mqtt_host, config.mqtt_port);
  esp_mqtt_client_config_t cfg = {};
  cfg.broker.address.uri = uri;
  cfg.credentials.client_id = "esp32-network-benchmark";
  client = esp_mqtt_client_init(&cfg);
  esp_mqtt_client_register_event(client, MQTT_EVENT_ANY, on_event, nullptr);
  esp_mqtt_client_start(client);
}

bool mqtt_wait_connected(uint32_t timeout_ms) {
  const uint32_t started = millis();
  while (!connected && millis() - started < timeout_ms) delay(10);
  return connected;
}

bool send_mqtt(uint32_t sequence_number, const char* payload) {
  if (!connected) {
    Serial.printf("[MQTT] seq=%lu not connected host=%s:%u\n",
                  static_cast<unsigned long>(sequence_number), config.mqtt_host,
                  config.mqtt_port);
    return false;
  }
  acked_msg_id = -1;
  const uint32_t started_us = micros();
  const int msg_id = esp_mqtt_client_publish(client, config.mqtt_topic, payload,
                                             0, 1, 0);
  while (msg_id > 0 && acked_msg_id != msg_id && connected &&
         micros() - started_us < 2000000UL) {
    yield();
  }
  const bool sent = msg_id > 0 && acked_msg_id == msg_id;
  const uint32_t rtt_us = sent ? acked_at_us - started_us : 0;

  Serial.printf("[MQTT] seq=%lu PUBLISH %s:%u topic=%s bytes=%u result=%s\n",
                static_cast<unsigned long>(sequence_number), config.mqtt_host,
                config.mqtt_port, config.mqtt_topic,
                static_cast<unsigned>(strlen(payload)), sent ? "ok" : "failed");
  Serial.printf("[MQTT] seq=%lu RTT=%lu us (%.3f ms) PUBACK\n",
                static_cast<unsigned long>(sequence_number),
                static_cast<unsigned long>(rtt_us), rtt_us / 1000.0f);
  return sent;
}

}  // namespace iot_benchmark
