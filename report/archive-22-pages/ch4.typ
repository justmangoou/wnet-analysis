#import "constants.typ": *

= Kết quả và đánh giá

== Tổng quan kết quả
Bảng 4.1 tóm tắt các kết quả chính; chi tiết từng chỉ số ở các mục sau.

#figure(
  [#table(columns: (1fr, 1fr, 1fr, 1fr), align: dc,
    [Chỉ số], [HTTP], [MQTT], [CoAP],
    [RTT trung vị], fmt(data.HTTP.median, unit: " ms"), [#fmt(data.MQTT.median, unit: " ms")\*], fmt(data.CoAP.median, unit: " ms"),
    [Byte trên đường truyền / bản tin], fmt(data.HTTP.wire, digits: 0, unit: " B"), fmt(data.MQTT.wire, digits: 0, unit: " B"), fmt(data.CoAP.wire, digits: 0, unit: " B"),
    [Số khung / bản tin], fmt(data.HTTP.frames, digits: 1), fmt(data.MQTT.frames, digits: 1), fmt(data.CoAP.frames, digits: 1),
    [Bản tin không tới máy thu], fmt(loss("HTTP"), unit: " %"), fmt(loss("MQTT"), unit: " %"), fmt(loss("CoAP"), unit: " %"),
  )
  #align(left)[#text(size: 0.9em)[\* MQTT chỉ là thời gian gọi publish.]]],
  caption: [Tóm tắt kết quả (1 000 bản tin mỗi giao thức)],
)

== Độ trễ (RTT)
Bảng 4.2 thống kê RTT của các mẫu thành công; các mẫu thất bại (HTTP không nhận được mã 2xx, CoAP không có phản hồi trong 2 s) bị loại khỏi thống kê và được tính ở mục độ tin cậy.

#figure(
  table(columns: (22mm, 1fr, 1fr, 1fr, 1fr, 1fr), align: dc,
    [Giao thức], [Trung bình], [Trung vị], [Nhỏ nhất], [Lớn nhất], [Độ lệch chuẩn],
    ..protos.map(p => {
      let d = data.at(p)
      (p, fmt(d.mean, unit: " ms"), fmt(d.median, unit: " ms"), fmt(d.min, unit: " ms"), fmt(d.max, unit: " ms"), fmt(d.std, unit: " ms"))
    }).flatten(),
  ),
  caption: [Thống kê RTT],
)

#fig(image("assets/rtt_mean.png", width: 78%), [RTT trung bình theo giao thức])

#fig(image("assets/rtt_distribution.png", width: 80%), [Phân bố RTT (boxplot, thang logarit)])

#fig(image("assets/rtt_by_sequence.png", width: 100%), [RTT theo số thứ tự bản tin (thang logarit)])

Các biểu đồ phân bố và theo số thứ tự dùng thang logarit vì RTT của ba giao thức chênh nhau tới hai bậc độ lớn (từ vài ms đến hàng nghìn ms); nếu dùng thang tuyến tính, hộp của MQTT sẽ bị nén thành một đường phẳng sát 0.

#nhan-xet
- *HTTP chậm nhất và biến động mạnh nhất.*
  - RTT trung bình 169,5 ms nhưng trung vị chỉ 109,8 ms, tức phân bố lệch phải.
  - Có 22 mẫu vượt 500 ms, cực đại 3 126 ms (seq 289); các đỉnh gần 3 s tập trung ở seq 732–796.
  - Nguyên nhân: mỗi bản tin phải mở một kết nối TCP mới (three-way handshake). Khi gói SYN/ACK bị mất, phải chờ truyền lại (RTO khởi đầu ≈ 3 s), khớp với các đỉnh ≈ 3 s.
  - Vì vậy nên mô tả HTTP bằng trung vị (109,8 ms) và phân vị 95 % (203 ms).
- *CoAP nhanh hơn HTTP khoảng 3–4 lần* (trung vị 33,8 ms; p95 = 79 ms; p99 = 117 ms). CoAP chạy trên UDP, không có handshake, và bản tin CON chỉ cần một vòng yêu cầu/phản hồi.
- *MQTT thấp nhất (2,5 ms) và ổn định nhất* (độ lệch chuẩn 0,6 ms).
  - Đây chỉ là thời gian lệnh `publish` ghi vào socket TCP đã mở sẵn.
  - Giá trị này *không* phải RTT đầu-cuối nên không thể so sánh trực tiếp với hai giao thức còn lại.

== Chi phí trên đường truyền (overhead)
Chi phí được tính trên toàn bộ khung Ethernet của mỗi giao thức trong file bắt gói (hai chiều, gồm bắt tay TCP, ACK, phản hồi, đóng kết nối và truyền lại), chia cho số bản tin tới máy thu (Bảng 4.3).

#figure(
  table(columns: (22mm, 1fr, 1fr, 1fr, 1fr, 1fr), align: dc,
    [Giao thức], [Payload (byte)], [Byte trên đường truyền / bản tin], [Overhead (byte)], [Overhead / payload], [Số khung / bản tin],
    ..protos.map(p => {
      let d = data.at(p)
      (p, fmt(d.payload, digits: 1), fmt(d.wire, digits: 0), fmt(d.overhead, digits: 0), fmt(d.overhead-x, digits: 1, unit: "×"), fmt(d.frames, digits: 1))
    }).flatten(),
  ),
  caption: [Chi phí đường truyền trung bình cho mỗi bản tin],
)

#fig(image("assets/wire_bytes_per_message.png", width: 82%), [Byte trên đường truyền cho mỗi bản tin (xanh: payload; xám: overhead)])

#fig(image("assets/frames_per_message.png", width: 72%), [Số khung mạng trung bình để chuyển một bản tin])

#nhan-xet
- *HTTP tốn nhất — 1 139 byte cho 50,8 byte dữ liệu (≈ 21 lần).* Mỗi bản tin phải mở một kết nối TCP mới (SYN, SYN-ACK, ACK), gửi header HTTP dạng văn bản và body, nhận phản hồi `204`, rồi đóng kết nối (FIN/ACK): trung bình *13,3 khung* cho một bản tin. Ngoài ra có 340 khung bị truyền lại (2,6 % tổng số khung) cũng được tính vào chi phí.
- *MQTT: 217 byte (≈ 3,3 lần), chỉ 2,6 khung/bản tin.* Kết nối TCP được giữ lâu dài nên bắt tay chỉ xảy ra một lần; mỗi bản tin chỉ gồm gói PUBLISH và ACK của TCP.
- *CoAP rẻ nhất: 170 byte (≈ 2,3 lần), đúng 2 khung/bản tin* (một yêu cầu PUT và một phản hồi), nhờ UDP không có bắt tay và header CoAP chỉ 4 byte.
- HTTP tốn gấp khoảng 6,7 lần CoAP và 5,3 lần MQTT trên đường truyền với cùng một lượng dữ liệu; với thiết bị chạy pin hoặc mạng băng thông thấp, đây là khác biệt rất đáng kể.

== Độ tin cậy (mất bản tin)
Bản tin có số thứ tự `seq` từ 1 đến 1 000 nhưng không bao giờ xuất hiện trong gói tin ESP32 gửi tới máy thu được coi là bị mất (Bảng 4.4).

#figure(
  table(columns: (22mm, 1fr, 1fr, 1fr, 1fr, 1fr), align: dc,
    [Giao thức], [Đã gửi], [Tới máy thu], [Mất], [Tỉ lệ mất], [Khung truyền lại (TCP)],
    ..protos.map(p => {
      let d = data.at(p)
      (p, fmt(d.sent, digits: 0), fmt(d.recv, digits: 0), fmt(d.sent - d.recv, digits: 0),
       fmt(loss(p), unit: " %"), if p == "CoAP" { text(fill: luma(110))[không áp dụng (UDP)] } else { fmt(d.retx, digits: 0) })
    }).flatten(),
  ),
  caption: [Số bản tin gửi và số bản tin tới máy thu (theo file bắt gói)],
)

#fig(image("assets/packet_drop_rate.png", width: 72%), [Tỉ lệ bản tin không tới máy thu])

#nhan-xet
- *HTTP và MQTT không mất bản tin nào* (1 000/1 000) vì chạy trên TCP: gói bị mất được truyền lại. Cái giá phải trả là độ trễ, thể hiện ở các đỉnh RTT ≈ 3 s của HTTP và 340 khung HTTP / 7 khung MQTT bị truyền lại.
- *CoAP mất 9/1 000 bản tin (0,9 %)*: chạy trên UDP nên gói rơi trên đường truyền Wi-Fi (RSSI −61 dBm) không được phục hồi. Con số này khớp với log ESP32, nơi cũng có đúng 9 yêu cầu CoAP không nhận được phản hồi trong 2 s (seq 105, 207, 248, 280, 736, 791, 809, 907, 913).
- Log ESP32 ghi 1 lần HTTP thất bại (seq 782, trạng thái −11 = hết thời gian chờ phản hồi) nhưng bản tin này *vẫn tới máy thu* trong file bắt gói, tức là máy thu nhận được nhưng phản hồi tới quá muộn. Vì vậy số HTTP "thành công" theo ESP32 là 999/1 000, còn theo máy thu là 1 000/1 000.
- Có 3 bản tin HTTP, 2 MQTT và 2 CoAP xuất hiện hai lần trong file bắt gói (bản sao do truyền lại); các bản này chỉ được tính một lần.

== Bằng chứng thực nghiệm
#fig(placeholder("Serial Monitor — log RTT của ESP32", height: 60mm), [Log Serial của ESP32: RTT từng bản tin])
#fig(placeholder("Wireshark — gói HTTP / MQTT / CoAP", height: 60mm), [Ảnh bắt gói Wireshark])

== So sánh tổng hợp và khuyến nghị
Từ các kết quả trên, Bảng 4.5 đề xuất giao thức phù hợp cho từng tình huống ứng dụng.

#figure(
  table(columns: (1fr, 24mm, 1.6fr),
    [Tình huống ứng dụng], [Nên dùng], [Lý do],
    [Tích hợp dịch vụ web/REST có sẵn], [HTTP], [Tương thích rộng, dễ gỡ lỗi; chấp nhận overhead và độ trễ cao.],
    [Cảm biến gửi liên tục, nhiều bên cùng nhận], [MQTT], [Không mất bản tin, kết nối bền, header nhỏ, mô hình pub/sub.],
    [Thiết bị hạn chế tài nguyên, ưu tiên tiết kiệm băng thông], [CoAP], [Chạy trên UDP, rẻ nhất trên đường truyền, chấp nhận mất một phần nhỏ bản tin.],
  ),
  caption: [Khuyến nghị lựa chọn giao thức],
)

== Hạn chế
- Mới đo trong mạng LAN Wi-Fi, một vị trí; chưa khảo sát khoảng cách, nhiễu hoặc mạng nghẽn.
- RTT của MQTT QoS 0 không phải độ trễ đầu-cuối thật (xem lưu ý ở mục 3.4).
- Thời gian trên ESP32 đo bằng `micros()`, bao gồm cả độ trễ xử lý của thư viện.
- Chưa dùng TLS/DTLS; kết quả sẽ khác khi bật mã hóa.
- File bắt gói được ghi tại máy thu nên "mất" nghĩa là bản tin không tới được máy thu; chi phí đường truyền của HTTP và MQTT đã bao gồm các khung TCP truyền lại, do đó phụ thuộc chất lượng kênh tại thời điểm đo.
- HTTP mở kết nối mới cho mỗi bản tin (cấu hình mặc định của `HTTPClient`); nếu bật keep-alive, chi phí và độ trễ của HTTP sẽ giảm đáng kể.
