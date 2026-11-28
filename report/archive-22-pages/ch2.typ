#import "constants.typ": *

= Cơ sở lý thuyết

== Giao thức HTTP
HTTP là giao thức theo mô hình yêu cầu/phản hồi, chạy trên TCP #cite(<rfc9110>). Trong thí nghiệm, ESP32 gửi bản tin bằng phương thức `POST` tới đường dẫn `/telemetry`, máy chủ trả về mã `204 No Content`. Phần header của HTTP là văn bản thuần nên có kích thước lớn (hàng trăm byte). Ngoài ra, thư viện `HTTPClient` mặc định mở một kết nối TCP mới cho mỗi yêu cầu (three-way handshake khi mở kết nối, trao đổi FIN/ACK khi đóng kết nối).

== Giao thức MQTT
MQTT là giao thức publish/subscribe chạy trên TCP #cite(<mqtt311>), trong đó các thiết bị giao tiếp với nhau thông qua một broker. Header cố định chỉ có 2 byte; kết nối TCP được duy trì liên tục nên handshake chỉ diễn ra một lần. Thí nghiệm dùng QoS 0 (gửi tối đa một lần, broker không xác nhận) với topic `benchmark/telemetry`.

== Giao thức CoAP
CoAP là giao thức theo mô hình REST, được thiết kế cho các thiết bị có tài nguyên hạn chế #cite(<rfc7252>) và chạy trên UDP với header cố định 4 byte. Thí nghiệm dùng bản tin loại CON (Confirmable) với phương thức `PUT`; máy chủ phản hồi bằng mã 2.04 Changed. Do UDP không có handshake và không tự retransmit gói tin, việc đảm bảo độ tin cậy do chính tầng CoAP đảm nhận.

== Bảng so sánh các giao thức

#figure(
  table(columns: (34mm, 1fr, 1fr, 1fr),
    align: (x, y) => if x == 0 { left + horizon } else { center + horizon },
    [Đặc điểm], [HTTP], [MQTT], [CoAP],
    [Tầng giao vận], [TCP], [TCP], [UDP],
    [Mô hình], [Yêu cầu/Phản hồi], [Publish/Subscribe], [Yêu cầu/Phản hồi (REST)],
    [Header tối thiểu], [Hàng trăm byte (văn bản)], [2 byte], [4 byte],
    [Handshake kết nối], [Mỗi bản tin], [Một lần, duy trì kết nối], [Không],
    [Độ tin cậy], [TCP], [TCP + QoS 0/1/2], [CON + retransmit],
  ),
  caption: [So sánh đặc điểm lý thuyết của ba giao thức],
)

#pagebreak()

== Các chỉ số đánh giá
- *RTT:* thời gian đo trên ESP32 bằng `micros()`, tính từ lúc gửi đến lúc nhận được phản hồi. Riêng với MQTT QoS 0, broker không gửi phản hồi nên giá trị đo chỉ là thời gian thực thi lệnh `publish`.
- *Số byte trên đường truyền cho mỗi bản tin:* tổng độ dài của mọi khung Ethernet thuộc giao thức (cả hai chiều, gồm handshake, ACK, phản hồi và truyền lại) chia cho số bản tin đến được máy thu; phần overhead là phần vượt quá payload JSON.
- *Tỷ lệ mất bản tin:* số bản tin có số thứ tự `seq` không xuất hiện trong file bắt gói (pcap) tại máy thu, chia cho tổng số bản tin đã gửi.
