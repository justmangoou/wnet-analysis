// Builds the ~51-byte JSON sensor sample ({"seq","ts","temp","humid"}) sent over every protocol.
#pragma once

#include <Arduino.h>

namespace iot_benchmark {

void reset_payload();
bool make_payload(uint32_t value, char* buffer, size_t capacity, size_t& length);

}  // namespace iot_benchmark
