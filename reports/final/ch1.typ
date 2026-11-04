#import "constants.typ": *

= Giới thiệu

== Bài toán
Các thiết bị IoT thường gửi những bản tin cảm biến nhỏ và đều đặn lên máy chủ. Với bản tin chỉ khoảng 50 byte, chi phí của giao thức tầng ứng dụng (header, bắt tay kết nối, xác nhận) có thể lớn hơn nhiều so với payload, đồng thời ảnh hưởng tới độ trễ và độ tin cậy khi kênh Wi-Fi không ổn định.

Ba giao thức được sử dụng phổ biến cho mục đích này là HTTP, MQTT và CoAP. Mỗi giao thức có cách tổ chức kết nối và định dạng bản tin khác nhau, vì vậy hiệu năng thực tế trên một thiết bị hạn chế tài nguyên như ESP32 cần được đo đạc cụ thể thay vì chỉ dựa vào lý thuyết.

== Mục tiêu và phạm vi của đề tài
Mục tiêu của đề tài là so sánh thực nghiệm ba giao thức trên cùng một thiết bị và cùng một mạng Wi-Fi theo bốn tiêu chí:
- *Độ trễ (RTT):* thời gian từ khi gửi bản tin đến khi nhận được phản hồi.
- *Chi phí đường truyền (overhead):* số byte thực tế trên đường truyền cho mỗi bản tin (so với payload).
- *Độ tin cậy:* tỉ lệ bản tin không tới được máy thu.
- *Độ ổn định:* mức biến động của độ trễ (độ lệch chuẩn, outlier).

Phạm vi thực hiện:
- Thiết bị: ESP32 DevKit #cite(<esp32>) (Arduino framework, PlatformIO), kết nối Wi-Fi 2.4 GHz ở chế độ STA.
- Máy thu: một máy tính chạy HTTP server, MQTT broker và CoAP server trong cùng mạng LAN.
- Không đánh giá bảo mật (TLS/DTLS) và không đo năng lượng tiêu thụ.
