// IEEE two-column report following "Bao cao.pdf".
// Compile from this directory: typst compile ieee.typ ieee.pdf
// TODO markers: fill in after re-running the benchmark with the new firmware.
#set document(title: "Đánh giá hiệu năng HTTP, MQTT và CoAP trên ESP32 qua Wi-Fi", author: "Nguyễn Hoàng Tuấn")
#set page(paper: "a4", margin: (top: 20mm, bottom: 20mm, left: 15mm, right: 15mm))
#set text(font: "Times New Roman", 10pt, lang: "vi")
#set par(justify: true, leading: 0.55em, spacing: 0.65em, first-line-indent: 1em)
#set heading(numbering: "I.A.")
#show heading.where(level: 1): it => {
  set text(size: 10pt, weight: "regular")
  set par(first-line-indent: 0pt)
  v(0.8em, weak: true)
  align(center, upper(it))
  v(0.4em, weak: true)
}
#show heading.where(level: 2): it => {
  set text(size: 10pt, weight: "regular", style: "italic")
  set par(first-line-indent: 0pt)
  v(0.5em, weak: true)
  it
  v(0.2em, weak: true)
}
#show figure.caption: set text(size: 9pt)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.where(kind: table): set figure(supplement: [Bảng])
#show figure.where(kind: image): set figure(supplement: [Hình])
#set table(inset: 4pt, stroke: 0.5pt, align: center + horizon)
#show table: set text(size: 8.5pt)
#show table: set par(justify: false, first-line-indent: 0pt)
#show raw: set text(font: "Menlo", size: 8pt)
#show cite: super

#let placeholder(label, height: 40mm) = block(width: 100%, height: height,
  fill: luma(247), stroke: (dash: "dashed", paint: luma(130), thickness: 0.8pt),
  align(center + horizon, text(size: 9pt, fill: luma(100))[\[ #label \]]))
#let todo = text(fill: luma(130))[—]

// ===== Data: written by `./run.sh report` (host/export_report.py). "protocols": null = not measured yet.
#let R = json("results.json")
#let have = R.at("protocols", default: none) != none
#let P = ("HTTP", "MQTT", "CoAP")
#let num(v, d: 2, u: "") = if v == none { todo } else {
  let t = str(calc.round(float(v), digits: d)).replace(".", ",")
  [#t#u]
}
#let cell(p, ..path) = if not have { todo } else {
  let v = R.protocols.at(p)
  for k in path.pos() { v = if v == none { none } else { v.at(k, default: none) } }
  v
}
#let row(label, d: 2, u: "", ..path) = (label, ..P.map(p => {
  let v = cell(p, ..path)
  if type(v) == content { v } else { num(v, d: d, u: u) }
}))
#let chart(file, label, height: 50mm) = if have { image("assets/" + file, width: 100%) } else { placeholder(label, height: height) }

// ===== Cover (page 1) =====
#include "cover.typ"
#pagebreak()
#set page(columns: 2)
#set align(left)
#set par(first-line-indent: 1em)

// ===== Title (spans both columns) =====
#place(top + center, scope: "parent", float: true)[
  #set par(first-line-indent: 0pt)
  #text(size: 18pt)[Đánh giá hiệu năng HTTP, MQTT và CoAP \ trên ESP32 qua Wi-Fi]
  #v(0.6em)
  #grid(columns: (1fr, 1fr, 1fr), gutter: 8pt,
    [Nguyễn Hoàng Tuấn \ _Mã SV, tỉ lệ đóng góp_],
    [Đào Hải Vinh \ _Mã SV, tỉ lệ đóng góp_],
    [Trịnh Thị Kim Oanh \ _Mã SV, tỉ lệ đóng góp_],
  )
  #v(0.8em)
]

#text(style: "italic", weight: "bold")[Tóm tắt—]
#text(style: "italic")[
  Bài báo so sánh thực nghiệm ba giao thức tầng ứng dụng thường dùng trong IoT là HTTP, MQTT và CoAP trên cùng một thiết bị ESP32 và cùng một mạng Wi-Fi 2.4 GHz. Mỗi mẫu cảm biến (JSON khoảng 51 byte) được gửi lần lượt qua cả ba giao thức, với thứ tự luân phiên và cấu hình công bằng: HTTP dùng keep-alive, MQTT dùng QoS 1 có PUBACK, CoAP dùng bản tin Confirmable, tắt chế độ tiết kiệm năng lượng Wi-Fi. Ba chỉ số được đánh giá là độ trễ (RTT) đo trên ESP32, chi phí byte trên đường truyền và tỉ lệ mất bản tin, tính từ file bắt gói. Kết quả: TODO — điền sau khi đo lại.
]

= Giới thiệu
Các thiết bị IoT thường gửi những bản tin cảm biến nhỏ và đều đặn lên máy chủ. Với bản tin chỉ khoảng 50 byte, chi phí của giao thức tầng ứng dụng (header, bắt tay kết nối, xác nhận) có thể lớn hơn nhiều so với payload, đồng thời ảnh hưởng tới độ trễ và độ tin cậy khi kênh Wi-Fi không ổn định.

HTTP #cite(<rfc9110>), MQTT #cite(<mqtt311>) và CoAP #cite(<rfc7252>) là ba giao thức phổ biến cho mục đích này, nhưng mỗi giao thức tổ chức kết nối và định dạng bản tin khác nhau. Vì vậy hiệu năng trên thiết bị hạn chế tài nguyên như ESP32 #cite(<esp32>) cần được đo cụ thể. Bài báo đo ba chỉ số: độ trễ RTT, số byte trên đường truyền cho mỗi bản tin và tỉ lệ mất bản tin. Phạm vi không gồm bảo mật (TLS/DTLS) và năng lượng tiêu thụ.

= Mô hình hệ thống
== Kiến trúc
ESP32 (Arduino framework, PlatformIO) kết nối Wi-Fi 2.4 GHz ở chế độ STA và gửi *cùng một bản tin* lần lượt qua ba giao thức trong mỗi lượt đo, nên điều kiện kênh là như nhau. Một máy tính trong cùng mạng LAN chạy HTTP server, CoAP server (`aiocoap`) và broker MQTT Mosquitto; Wireshark bắt gói trên giao diện Wi-Fi của máy tính.

#let node(body, fill: luma(240)) = box(fill: fill, stroke: 0.6pt, radius: 2pt, inset: 4pt,
  align(center, text(size: 8pt, body)))
#let arrow(l) = align(center + horizon, text(size: 7pt)[#l \ #sym.arrow.r.long])
#figure(
  grid(columns: (1fr, auto, auto, auto, 1.25fr), column-gutter: 2pt, align: horizon,
    node[*ESP32* \ STA 2.4 GHz \ HTTP · MQTT \ CoAP],
    arrow[Wi-Fi],
    node[*AP*],
    arrow[LAN],
    node(fill: luma(250))[*Máy tính* \ HTTP :8080 \ MQTT :1883 \ CoAP :5683 \ dumpcap],
  ),
  caption: [Mô hình thí nghiệm])

Bản tin là chuỗi JSON mô phỏng nhiệt độ (20–35 °C) và độ ẩm (40–80 %):
```json
{"seq":1,"ts":1730700000000,"temp":25,"humid":60}
```

== Các giao thức
- *HTTP:* `POST /telemetry` trên TCP, máy chủ trả `204`. Dùng HTTP/1.1 keep-alive: một kết nối TCP duy trì cho cả lượt đo (đã kiểm tra: 1 kết nối cho 1 000 bản tin). Firmware tự ghép yêu cầu và gửi trong một lần ghi (một gói TCP), vì thư viện `HTTPClient` gửi header và body thành hai gói, khiến ACK trễ ~40 ms của máy chủ cộng thêm vào RTT.
- *MQTT:* publish topic `benchmark/telemetry` với *QoS 1* qua `esp-mqtt`; kết nối TCP duy trì lâu dài, broker trả PUBACK.
- *CoAP:* `PUT telemetry` loại CON trên UDP, máy chủ trả 2.04. Thư viện `coap-simple` không tự truyền lại nên firmware gửi lại cùng message ID sau 250, 500 và 1 000 ms (tối đa 3 lần, theo RFC 7252 §4.2) trong ngân sách 2 s; RTT tính từ lần gửi đầu tiên.

Cả ba đều có xác nhận từ phía nhận, nên RTT của chúng so sánh được với nhau.

#figure(
  table(columns: (1fr, 1fr, 1fr, 1fr),
    [Đặc điểm], [HTTP], [MQTT], [CoAP],
    [Tầng giao vận], [TCP], [TCP], [UDP],
    [Mô hình], [Yêu cầu/đáp ứng], [Pub/Sub], [Yêu cầu/đáp ứng],
    [Header tối thiểu], [Văn bản, \~100–200 B], [2 B + topic], [4 B],
    [Độ tin cậy], [TCP], [TCP + QoS 1], [CON + ACK],
    [Kết nối], [Keep-alive], [Dài hạn], [Không kết nối],
  ),
  caption: [Đặc điểm của ba giao thức được so sánh],
)

== Chỉ số và phương pháp đo
- *RTT:* đo bằng `micros()` trên ESP32, từ lúc gửi đến lúc nhận phản hồi (mã trạng thái HTTP, PUBACK, hoặc 2.04). Quá 2 s hoặc lỗi tính là thất bại, không đưa vào thống kê RTT.
- *Byte trên đường truyền:* tổng độ dài khung Ethernet của giao thức (hai chiều, gồm handshake, ACK, phản hồi, truyền lại) chia cho số bản tin tới máy thu; overhead là phần vượt quá payload.
- *Tỉ lệ mất:* số `seq` không xuất hiện trong file pcap chia cho số đã gửi.

== Biện pháp bảo đảm công bằng
Thứ tự gửi HTTP/MQTT/CoAP xoay vòng theo `seq` để không giao thức nào luôn đứng đầu hoặc cuối; tắt Wi-Fi modem sleep; vòng chờ CoAP không dùng `delay(1)` để tránh làm tròn RTT; mẫu đầu tiên (gồm TCP connect, ARP) bị loại khỏi thống kê (`--warmup 1`).

= Kết quả mô phỏng và thảo luận
== Thông số thí nghiệm
Cấu hình đo được tóm tắt trong @tab-params. Mỗi giao thức gửi 1 000 mẫu (100 chu kỳ × 10 mẫu), cách nhau 25 ms trong chu kỳ và 1 000 ms giữa các chu kỳ, đủ để các gói trước đó hoàn tất mà vẫn tạo được tải liên tục. Kênh Wi-Fi: #if have [kênh #R.run.wifi.channel, RSSI #R.run.wifi.rssi_dbm dBm] else [TODO (kênh, RSSI)].

#figure(
  table(columns: (1.3fr, 1fr),
    [Tham số], [Giá trị],
    [Phần cứng], [ESP32, Arduino/PlatformIO],
    [Mạng], [Wi-Fi 2.4 GHz, STA, tắt modem sleep],
    [Số mẫu / giao thức], [1 000 (100 × 10)],
    [Khoảng cách mẫu], [25 ms; 1 000 ms giữa chu kỳ],
    [Payload JSON], [\~51 byte],
    [Thời gian chờ tối đa], [2 s],
    [Mẫu bị loại], [Mẫu đầu tiên (warm-up)],
  ),
  caption: [Thông số thí nghiệm],
) <tab-params>

#figure(
  table(columns: (1.4fr, 1fr, 1fr, 1fr),
    [Chỉ số], [HTTP], [MQTT], [CoAP],
    ..row([RTT trung bình (ms)], "rtt_ms", "mean"),
    ..row([RTT trung vị (ms)], "rtt_ms", "median"),
    ..row([RTT P95 (ms)], "rtt_ms", "p95"),
    ..row([Độ lệch chuẩn (ms)], "rtt_ms", "std"),
    ..row([Byte trên đường truyền / bản tin], d: 0, "wire", "wire_b_per_msg"),
    ..row([Overhead (lần payload)], d: 1, u: "×", "wire", "overhead_x"),
    ..row([Tỉ lệ mất (%)], "wire", "loss_pct"),
  ),
  caption: [Kết quả đo (#if have [lượt đo #R.run.id] else [chưa có dữ liệu])],
)

== Độ trễ
#figure(chart("rtt_mean.png", "biểu đồ RTT trung bình"),
  caption: [RTT trung bình của ba giao thức])
#figure(chart("rtt_distribution.png", "biểu đồ phân bố RTT (boxplot, thang log)"),
  caption: [Phân bố RTT])
#place(bottom + center, scope: "parent", float: true,
  figure(chart("rtt_by_sequence.png", "biểu đồ RTT theo số thứ tự bản tin", height: 55mm), caption: [RTT theo số thứ tự bản tin]))
TODO: nhận xét RTT, các đỉnh do truyền lại, ảnh hưởng của keep-alive đối với HTTP và của PUBACK đối với MQTT.

== Chi phí đường truyền
#figure(chart("wire_bytes_per_message.png", "biểu đồ byte trên đường truyền mỗi bản tin"),
  caption: [Số byte trên đường truyền cho mỗi bản tin])
#figure(chart("frames_per_message.png", "biểu đồ số khung mạng mỗi bản tin"),
  caption: [Số khung mạng trung bình cho mỗi bản tin])
TODO: giải thích theo header và số khung trên mỗi bản tin của từng giao thức.

== Độ tin cậy
#figure(chart("packet_drop_rate.png", "biểu đồ tỉ lệ mất bản tin"),
  caption: [Tỉ lệ bản tin không tới máy thu])
TODO: biện luận tỉ lệ mất, khung truyền lại, cơ chế CON của CoAP so với TCP.

== Hạn chế
Ba máy thu là ba phần mềm khác nhau (`http.server`, `aiocoap`, Mosquitto) nên một phần chênh lệch đến từ phía máy chủ; kết quả thuộc một mạng Wi-Fi cụ thể và không đo năng lượng.

= Kết luận
TODO: tóm tắt giao thức tốt nhất theo từng chỉ số. Hướng phát triển: thêm TLS/DTLS, đo năng lượng tiêu thụ, thử với mạng nhiều thiết bị và tỉ lệ mất gói cao hơn.

#bibliography("list_of_citations.yml", title: "Tài liệu tham khảo", style: "ieee")
