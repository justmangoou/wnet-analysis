// Random-walk temperature/humidity sample as compact JSON with a Unix-ms timestamp.
#include "payload.h"

#include <time.h>

namespace iot_benchmark {
namespace {
int temperature = 25;
int humidity = 60;

uint64_t epoch_ms() {
  const time_t seconds = time(nullptr);
  return seconds < 1577836800
             ? 0
             : static_cast<uint64_t>(seconds) * 1000ULL +
                   static_cast<uint64_t>(millis() % 1000);
}
}  // namespace

void reset_payload() {
  temperature = 25;
  humidity = 60;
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

}  // namespace iot_benchmark
