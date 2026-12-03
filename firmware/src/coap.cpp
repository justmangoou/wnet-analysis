// CoAP sender: confirmable PUT (coap-simple); RTT = first transmission until the ACK response.
// coap-simple never retransmits, so we do it here as RFC 7252 section 4.2 describes:
// resend the SAME message ID with exponential backoff (timeout doubles each time) until
// the ACK arrives, the retransmit limit is reached, or the 2 s budget shared with HTTP
// and MQTT runs out. The server de-duplicates by message ID. RTT includes the waiting,
// like TCP's retransmission delay is part of HTTP's and MQTT's RTT.
#include <WiFiUdp.h>
#include <coap-simple.h>

#include "main.h"
#include "protocols.h"

namespace iot_benchmark {
namespace {
WiFiUDP coap_udp;
Coap coap(coap_udp);
volatile bool coap_response_received = false;
uint32_t coap_request_started_us = 0;
uint32_t coap_rtt_us = 0;
volatile uint16_t coap_pending_message_id = 0;  // ignore late ACKs of earlier samples

void handle_coap_response(CoapPacket& packet, IPAddress, int) {
  if (packet.messageid != coap_pending_message_id) return;
  coap_response_received = true;
  coap_rtt_us = micros() - coap_request_started_us;
  Serial.printf("[CoAP] response code=%u\n", packet.code);
}
}  // namespace

void coap_setup() {
  coap.response(handle_coap_response);
  coap.start();
}

void coap_loop() { coap.loop(); }

bool send_coap(uint32_t sequence_number, const char* payload, size_t length) {
  coap_response_received = false;
  coap_request_started_us = micros();
  // coap-simple picks random message IDs, which repeat within one run; the
  // server then drops the sample as a duplicate (RFC 7252 section 4.5).
  static uint16_t next_message_id = static_cast<uint16_t>(esp_random());
  if (++next_message_id == 0) ++next_message_id;  // 0 means "send failed"
  const uint16_t message_id = coap.send(
      config.coap_host, config.coap_port, config.coap_path, COAP_CON, COAP_PUT,
      nullptr, 0, reinterpret_cast<const uint8_t*>(payload), length, COAP_NONE,
      next_message_id);

  coap_pending_message_id = message_id;
  uint8_t retransmits = 0;
  uint32_t timeout_ms = COAP_ACK_TIMEOUT_MS;
  uint32_t next_retransmit_us = coap_request_started_us + timeout_ms * 1000UL;
  while (message_id != 0 && !coap_response_received &&
         micros() - coap_request_started_us < 2000000UL) {
    coap.loop();
    if (retransmits < COAP_MAX_RETRANSMIT &&
        static_cast<int32_t>(micros() - next_retransmit_us) >= 0) {
      coap.send(config.coap_host, config.coap_port, config.coap_path, COAP_CON,
                COAP_PUT, nullptr, 0, reinterpret_cast<const uint8_t*>(payload),
                length, COAP_NONE, message_id);
      ++retransmits;
      timeout_ms *= 2;
      next_retransmit_us += timeout_ms * 1000UL;
    }
    yield();  // no delay(1): its 1 ms granularity would inflate CoAP RTT
  }
  const uint32_t rtt_us = coap_response_received ? coap_rtt_us : 0;
  Serial.printf("[CoAP] seq=%lu PUT %s:%u/%s message_id=%u RTT=%lu us (%.3f ms) retx=%u\n",
                static_cast<unsigned long>(sequence_number),
                config.coap_host.toString().c_str(), config.coap_port,
                config.coap_path, message_id, static_cast<unsigned long>(rtt_us),
                rtt_us / 1000.0f, retransmits);

  return message_id != 0 && coap_response_received;
}

}  // namespace iot_benchmark
