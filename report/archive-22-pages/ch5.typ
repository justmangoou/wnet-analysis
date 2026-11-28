#import "constants.typ": *

= Kết luận

Thực nghiệm với 1 000 bản tin JSON (≈ 51 byte) cho mỗi giao thức trên cùng một ESP32 và cùng mạng Wi-Fi (kênh 6, RSSI −61 dBm) cho thấy:
- *Độ trễ:* CoAP (trung vị 33,8 ms) nhanh hơn HTTP (109,8 ms) khoảng 3 lần; HTTP còn có các đỉnh tới ≈ 3 s do truyền lại TCP. MQTT chỉ đo được thời gian gọi publish (≈ 2,3 ms) nên không so sánh trực tiếp.
- *Chi phí đường truyền:* CoAP rẻ nhất (170 byte/bản tin), MQTT 217 byte, trong khi HTTP lên tới 1 139 byte (≈ 21 lần payload) vì phải bắt tay và đóng kết nối TCP cho mỗi bản tin.
- *Độ tin cậy:* HTTP và MQTT (TCP) không mất bản tin nào nhưng phải truyền lại gói; CoAP (UDP) mất 0,9 % bản tin.

Với dữ liệu cảm biến nhỏ và gửi liên tục, *MQTT* là lựa chọn cân bằng nhất (không mất bản tin, overhead thấp, độ trễ ổn định); *CoAP* phù hợp khi ưu tiên tiết kiệm băng thông và chấp nhận mất một phần nhỏ bản tin; *HTTP* chỉ nên dùng khi cần tích hợp với hệ thống web có sẵn.
