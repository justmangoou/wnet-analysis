// Protocol senders. Each send_* logs its result and RTT in the serial format
// parsed by host/logformat.py and returns true on success.
#pragma once

#include <Arduino.h>

namespace iot_benchmark {

bool send_http(uint32_t sequence_number, const char* payload, size_t length);
bool send_mqtt(uint32_t sequence_number, const char* payload);

void mqtt_setup();
// Blocks up to timeout_ms for the broker session; true if connected.
bool mqtt_wait_connected(uint32_t timeout_ms);

bool send_coap(uint32_t sequence_number, const char* payload, size_t length);
void coap_setup();
void coap_loop();

}  // namespace iot_benchmark
