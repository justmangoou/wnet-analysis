#pragma once

#include <Arduino.h>
#include <IPAddress.h>

namespace iot_benchmark {

struct Config {
  const char* wifi_ssid;
  const char* wifi_password;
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
};

// Configure these values before calling setup().
extern Config config;

void setup();
void loop();

}  // namespace iot_benchmark
