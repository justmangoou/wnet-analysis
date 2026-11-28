// Wi-Fi station connection and link-quality logging.
#include "wifi_link.h"

#include <WiFi.h>

#include "main.h"

namespace iot_benchmark {
namespace {
bool was_connected = false;
}

bool connect_wifi() {
  if (WiFi.status() == WL_CONNECTED) {
    was_connected = true;
    return true;
  }
  if (was_connected) Serial.println("[WIFI] reconnecting");
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // power save would add tens of ms of latency jitter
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
  Serial.printf("[WIFI] channel=%d RSSI=%ld dBm ip=%s bssid=%s ssid=%s\n",
                static_cast<int>(WiFi.channel()), static_cast<long>(WiFi.RSSI()), WiFi.localIP().toString().c_str(),
                WiFi.BSSIDstr().c_str(), WiFi.SSID().c_str());
  // Most common setup mistake: the laptop is on another network, so every request fails.
  const IPAddress mask = WiFi.subnetMask();
  if ((WiFi.localIP() & mask) != (config.coap_host & mask)) {
    Serial.printf("[WIFI] WARNING host %s is not on my network (ip=%s mask=%s): "
                  "connect the laptop to the same Wi-Fi/router, or fix HOST_IP and reflash\n",
                  config.coap_host.toString().c_str(), WiFi.localIP().toString().c_str(),
                  mask.toString().c_str());
  }
}

void print_wifi_rssi() {
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("[WIFI] RSSI=%ld dBm\n", static_cast<long>(WiFi.RSSI()));
  }
}

}  // namespace iot_benchmark
