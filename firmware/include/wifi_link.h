// Wi-Fi station helpers: (re)connect and print link-quality log lines.
#pragma once

namespace iot_benchmark {

// Returns true when connected; reconnects (logging "[WIFI] reconnecting") if the link dropped.
bool connect_wifi();
// "[WIFI] channel=.. RSSI=.. dBm ip=.. bssid=.. ssid=.." (ssid last, it may contain spaces).
void print_wifi_characteristics();
// "[WIFI] RSSI=.. dBm"
void print_wifi_rssi();

}  // namespace iot_benchmark
