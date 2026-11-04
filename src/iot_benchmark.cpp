#include "iot_benchmark.h"

#include <coap-simple.h>
#include <HTTPClient.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClient.h>
#include <WiFiUdp.h>
#include <time.h>

namespace iot_benchmark {

Config config = {
    "UET-Wifi-T1 2.4Ghz", nullptr,
    "http://10.11.22.219:8080/telemetry", 
    "10.11.22.219", 1883, "benchmark/telemetry", 
    IPAddress(10, 11, 22, 219), 5683, "telemetry",
    1, 100, 10, 25, 1000
};

namespace {
WiFiClient http_client;
WiFiClient mqtt_client;
WiFiUDP coap_udp;
PubSubClient mqtt(mqtt_client);
Coap coap(coap_udp);
uint32_t sequence = 0;
uint16_t cycle = 0;
int temperature = 25;
int humidity = 60;
volatile bool coap_response_received = false;
uint32_t coap_request_started_us = 0;
uint32_t coap_rtt_us = 0;

bool connect_wifi();
void print_wifi_characteristics();
uint64_t epoch_ms();
bool make_payload(uint32_t value, char* buffer, size_t capacity,
                  size_t& length);
bool send_http(uint32_t sequence_number, const char* payload, size_t length);
bool send_mqtt(uint32_t sequence_number, const char* payload);
bool send_coap(uint32_t sequence_number, const char* payload, size_t length);
void send_sample(uint32_t value);
void handle_coap_response(CoapPacket& packet, IPAddress ip, int port);

}  // namespace

void setup() {
  Serial.begin(115200);
  randomSeed(static_cast<uint32_t>(micros()));
  sequence = config.first_sequence;
  temperature = 25;
  humidity = 60;
  connect_wifi();
  print_wifi_characteristics();
  configTime(0, 0, "pool.ntp.org");
  mqtt.setServer(config.mqtt_host, config.mqtt_port);
  coap.response(handle_coap_response);
  coap.start();
}

void loop() {
  if (cycle >= config.cycles) {
    delay(1000);
    return;
  }
  if (!connect_wifi()) {
    delay(2000);
    return;
  }
  for (uint16_t index = 0; index < config.burst_size; ++index) {
    send_sample(sequence++);
    delay(config.inter_packet_delay_ms);
    coap.loop();
  }
  ++cycle;
  delay(config.inter_burst_delay_ms);
}

namespace {

bool connect_wifi() {
  if (WiFi.status() == WL_CONNECTED) return true;
  WiFi.mode(WIFI_STA);
  WiFi.begin(config.wifi_ssid, config.wifi_password);

  for (uint8_t attempt = 0; attempt < 30 && WiFi.status() != WL_CONNECTED;
       ++attempt) {
    delay(500);
  }

  return WiFi.status() == WL_CONNECTED;
}

void print_wifi_characteristics() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] not connected");
    return;
  }
  Serial.printf("[WIFI] channel=%d RSSI=%d dBm\n", WiFi.channel(), WiFi.RSSI());
}

uint64_t epoch_ms() {
  const time_t seconds = time(nullptr);
  return seconds < 1577836800
             ? 0
             : static_cast<uint64_t>(seconds) * 1000ULL +
                   static_cast<uint64_t>(millis() % 1000);
}

bool make_payload(uint32_t value, char* buffer, size_t capacity, size_t& length) {
  temperature = constrain(temperature + random(-1, 2), 20, 35);
  humidity = constrain(humidity + random(-1, 2), 40, 80);
  const int written = snprintf(
      buffer, capacity,
      "{\"seq\":%lu,\"ts\":%llu,\"temp\":%d,\"humid\":%d}",
      static_cast<unsigned long>(value),
      static_cast<unsigned long long>(epoch_ms()), temperature, humidity);
  if (written < 0 || static_cast<size_t>(written) >= capacity) return false;
  length = static_cast<size_t>(written);
  return true;
}

bool send_http(uint32_t sequence_number, const char* payload, size_t length) {
  HTTPClient http;
  if (!http.begin(http_client, config.http_url)) {
    Serial.printf("[HTTP] begin failed: %s\n", config.http_url);
    return false;
  }

  http.addHeader("Content-Type", "application/json");
  const uint32_t started_us = micros();
  const int status =
      http.POST(reinterpret_cast<uint8_t*>(const_cast<char*>(payload)), length);
  const uint32_t rtt_us = micros() - started_us;
  http.end();
  const bool sent = status >= 200 && status < 300;

  // Debug
  Serial.printf("[HTTP] seq=%lu POST %s status=%d bytes=%u result=%s\n",
                static_cast<unsigned long>(sequence_number), config.http_url,
                status, static_cast<unsigned>(length),
                sent ? "ok" : "failed");
  Serial.printf("[HTTP] seq=%lu RTT=%lu us (%.3f ms)\n",
                static_cast<unsigned long>(sequence_number),
                static_cast<unsigned long>(rtt_us), rtt_us / 1000.0f);
    
  return sent;
}

bool send_mqtt(uint32_t sequence_number, const char* payload) {
  if (!mqtt.connected() && !mqtt.connect("esp32-network-benchmark")) {
    Serial.printf("[MQTT] seq=%lu connect failed host=%s:%u state=%d\n",
                  static_cast<unsigned long>(sequence_number), config.mqtt_host,
                  config.mqtt_port, mqtt.state());
    return false;
  }
  const uint32_t started_us = micros();
  const bool sent = mqtt.publish(config.mqtt_topic, payload);
  const uint32_t rtt_us = micros() - started_us;

  // Debug
  Serial.printf("[MQTT] seq=%lu PUBLISH %s:%u topic=%s bytes=%u result=%s\n",
                static_cast<unsigned long>(sequence_number), config.mqtt_host,
                config.mqtt_port, config.mqtt_topic,
                static_cast<unsigned>(strlen(payload)), sent ? "ok" : "failed");
  Serial.printf("[MQTT] seq=%lu publish-call latency=%lu us (%.3f ms); QoS 0 has no broker ACK\n",
                static_cast<unsigned long>(sequence_number),
                static_cast<unsigned long>(rtt_us), rtt_us / 1000.0f);
    
  return sent;
}

bool send_coap(uint32_t sequence_number, const char* payload, size_t length) {
  coap_response_received = false;
  coap_request_started_us = micros();
  const uint16_t message_id = coap.put(
    config.coap_host, config.coap_port, config.coap_path, 
    payload, length
  );

  // Debug 
  while (message_id != 0 && !coap_response_received &&
         micros() - coap_request_started_us < 2000000UL) {
    coap.loop();
    delay(1);
  }
  const uint32_t rtt_us = coap_response_received ? coap_rtt_us : 0;
  Serial.printf("[CoAP] seq=%lu PUT %s:%u/%s message_id=%u RTT=%lu us (%.3f ms)\n",
                static_cast<unsigned long>(sequence_number),
                config.coap_host.toString().c_str(), config.coap_port,
                config.coap_path, message_id, static_cast<unsigned long>(rtt_us),
                rtt_us / 1000.0f);
  
  return message_id != 0 && coap_response_received;
}

void handle_coap_response(CoapPacket& packet, IPAddress, int) {
  coap_response_received = true;
  coap_rtt_us = micros() - coap_request_started_us;
  Serial.printf("[CoAP] response code=%u\n", packet.code);
}

void send_sample(uint32_t value) {
  char payload[96];
  size_t length = 0;
  if (!make_payload(value, payload, sizeof(payload), length)) return;
  send_http(value, payload, length);
  send_mqtt(value, payload);
  send_coap(value, payload, length);
  mqtt.loop();
}

}  // namespace

}  // namespace iot_benchmark
