#import "constants.typ": *

= Thiết kế và triển khai hệ thống

== Kiến trúc hệ thống
ESP32 gửi *cùng một bản tin* lần lượt qua ba giao thức trong mỗi lượt đo, nhờ đó điều kiện kênh truyền là như nhau và kết quả có thể so sánh trực tiếp. Máy tính thu bản tin, đồng thời Wireshark bắt gói trên giao diện Wi-Fi của máy tính để tính overhead và số bản tin mất.

#fig(
  placeholder("sơ đồ kiến trúc: ESP32 → Wi-Fi AP → Máy tính (HTTP / MQTT broker / CoAP) + Wireshark", height: 60mm),
  [Sơ đồ kiến trúc thí nghiệm],
)

== Bản tin và tham số thí nghiệm
Mỗi bản tin là một chuỗi JSON mô phỏng dữ liệu cảm biến nhiệt độ/độ ẩm (nhiệt độ ngẫu nhiên trong khoảng 20–35 °C, độ ẩm 40–80 %), dài trung bình khoảng 51 byte:

```json
{"seq":1,"ts":1730700000000,"temp":25,"humid":60}
```

Trong lần đo, ESP32 kết nối Wi-Fi 2.4 GHz kênh 6 với RSSI −61 dBm. Các tham số chính của chương trình được trình bày trong Bảng 3.1.

#figure(
  table(columns: (1fr, 38mm, 1.6fr),
    [Tham số], [Giá trị], [Ý nghĩa],
    [`cycles`], [100], [Số chu kỳ đo],
    [`burst_size`], [10], [Số mẫu mỗi chu kỳ],
    [`inter_packet_delay_ms`], [25 ms], [Khoảng nghỉ giữa hai mẫu],
    [`inter_burst_delay_ms`], [1000 ms], [Khoảng nghỉ giữa hai chu kỳ],
    [Tổng số mẫu / giao thức], [1 000], [100 chu kỳ × 10 mẫu],
    [Địa chỉ máy thu], [10.11.22.219], [IP LAN của máy tính chạy các máy chủ],
    [Cổng HTTP / MQTT / CoAP], [8080 / 1883 / 5683], [`/telemetry`; topic `benchmark/telemetry`; đường dẫn `telemetry`],
  ),
  caption: [Tham số cấu hình thí nghiệm],
)

== Cài đặt phần mềm
- *Firmware ESP32* (`iot_benchmark.cpp`): sử dụng `HTTPClient`, `PubSubClient` và thư viện CoAP-simple; mỗi mẫu được gửi lần lượt qua HTTP, MQTT, CoAP và ghi log RTT ra cổng Serial 115200 baud.
- *Máy thu* (`host_receivers.py`): HTTP server cổng 8080, CoAP server (`aiocoap`) cổng 5683 và một client đăng ký topic MQTT trên broker Mosquitto cổng 1883, in ra mọi bản tin nhận được.
- *Phân tích:* `analyze_serial.py` đọc trực tiếp cổng Serial và tính thống kê RTT (loại các mẫu thất bại); `analyze_wire.py` đọc file bắt gói bằng tshark để tính byte/khung trên mỗi bản tin, bản tin mất, bản sao và khung truyền lại.

== Phương pháp đo
Bảng 3.2 mô tả điểm đo RTT của từng giao thức.

#figure(
  table(columns: (24mm, 1fr, 1fr),
    [Giao thức], [Cách thực hiện], [Điểm đo RTT],
    [HTTP], [`HTTPClient.POST` tới `/telemetry`; máy chủ trả 204.], [Từ lúc gọi POST đến khi nhận mã trạng thái (gồm cả kết nối TCP).],
    [MQTT], [`PubSubClient.publish`, QoS 0, kết nối giữ lâu dài.], [Thời gian thực thi lệnh publish; không có ACK từ broker nên *không phải RTT thật*.],
    [CoAP], [`coap.put` bản tin CON tới `telemetry`; máy chủ trả 2.04.], [Từ lúc gửi PUT đến lúc nhận phản hồi; quá 2 s tính là thất bại.],
  ),
  caption: [Cách đo RTT cho từng giao thức],
)

#note[*Lưu ý khi diễn giải:* giá trị "độ trễ" của MQTT chỉ phản ánh thời gian ghi dữ liệu vào socket, nhỏ hơn đáng kể so với RTT đầy đủ của HTTP và CoAP. Vì vậy, khi so sánh cần đối chiếu thêm chi phí đường truyền và tỉ lệ mất bản tin thay vì chỉ nhìn RTT.]

== Quy trình thực hiện
+ Khởi động Mosquitto và `host_receivers.py` trên máy tính.
+ Bắt đầu bắt gói bằng Wireshark/tshark trên giao diện Wi-Fi, lọc `tcp port 8080 or tcp port 1883 or udp port 5683`.
+ Nạp firmware, khởi động lại ESP32 để bắt đầu từ `seq` = 1; chạy `analyze_serial.py --port` để đọc log Serial cho đến khi đủ 1 000 mẫu.
+ Dừng bắt gói, chạy `analyze_wire.py` trên file `.pcapng`.
+ Tổng hợp số liệu và biểu đồ vào báo cáo.
