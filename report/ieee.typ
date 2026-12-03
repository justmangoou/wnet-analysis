// IEEE two-column report following "Bao cao.pdf".
// Compile from this directory: typst compile ieee.typ ieee.pdf
// TODO markers: fill in after re-running the benchmark with the new firmware.
#set document(title: "Đánh giá hiệu năng HTTP, MQTT và CoAP trên ESP32 qua Wi-Fi", author: "Nguyễn Hoàng Tuấn")
#set page(paper: "a4", margin: (top: 20mm, bottom: 20mm, left: 15mm, right: 15mm))
#set text(font: "Times New Roman", 10pt, lang: "vi")
#set par(justify: true, leading: 0.55em, spacing: 0.65em, first-line-indent: 1em)
#set heading(numbering: "I.A.")
// Spacing is set on the heading block: weak v() inside the show rule collapsed to 0.2em
// and left the body text touching the heading.
#show heading: set block(above: 1.2em, below: 0.8em, sticky: true)
#show heading.where(level: 1): set align(center)
#show heading.where(level: 1): set text(size: 10pt, weight: "regular")
#show heading.where(level: 1): it => { set par(first-line-indent: 0pt); upper(it) }
#show heading.where(level: 2): set text(size: 10pt, weight: "regular", style: "italic")
#show heading.where(level: 2): set par(first-line-indent: 0pt)
#show figure: set block(above: 1em, below: 1.2em)
#set math.equation(numbering: "(1)", supplement: none)
#show math.equation.where(block: true): set block(above: 0.9em, below: 0.9em)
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
#let val(p, d: 1, ..path) = { let x = cell(p, ..path); if type(x) == content { x } else { num(x, d: d) } }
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
  HTTP, MQTT và CoAP đều được dùng để gửi dữ liệu cảm biến trong IoT. Nhóm muốn biết trên một ESP32 thật thì chúng khác nhau đến đâu. ESP32 gửi cùng một bản tin JSON khoảng 51 byte qua cả ba giao thức, trong cùng một mạng Wi-Fi 2.4 GHz. Nhóm đo độ trễ khứ hồi (RTT), số byte thực tế trên đường truyền và tỉ lệ mất bản tin. RTT trung vị của HTTP, MQTT và CoAP là #val("HTTP", "rtt_ms", "median"), #val("MQTT", "rtt_ms", "median") và #val("CoAP", "rtt_ms", "median") ms, tức chỉ hơn kém nhau vài mili giây. Số byte cho mỗi bản tin thì khác hẳn: #val("HTTP", d: 0, "wire", "wire_b_per_msg"), #val("MQTT", d: 0, "wire", "wire_b_per_msg") và #val("CoAP", d: 0, "wire", "wire_b_per_msg") byte.
]

= Giới thiệu
Một cảm biến IoT thường chỉ gửi vài chục byte mỗi lần, nhưng gửi đều đặn. Khi dữ liệu nhỏ như vậy, phần giao thức thêm vào (header, bắt tay, xác nhận) có thể còn lớn hơn chính dữ liệu cần gửi. Điều này tốn băng thông và có thể làm tăng độ trễ, nhất là khi Wi-Fi không ổn định.

Ba giao thức hay được chọn là HTTP #cite(<rfc9110>), MQTT #cite(<mqtt311>) và CoAP #cite(<rfc7252>). Thangavel và cộng sự đã so sánh MQTT với CoAP qua một middleware chung #cite(<thangavel2014>). Naik so sánh MQTT, CoAP, AMQP và HTTP về mặt đặc tính #cite(<naik2017>). Ở đây nhóm đo trực tiếp trên ESP32 #cite(<esp32>), cho cả ba giao thức gửi cùng một dữ liệu trong cùng điều kiện.

Ba chỉ số được đo là RTT, số byte trên đường truyền cho mỗi bản tin và tỉ lệ mất bản tin. Bảo mật (TLS/DTLS) và năng lượng tiêu thụ nằm ngoài phạm vi.

= Mô hình hệ thống
== Kiến trúc
ESP32 được lập trình bằng Arduino trên PlatformIO và kết nối Wi-Fi 2.4 GHz. Ở mỗi lượt, nó gửi *cùng một bản tin* lần lượt qua ba giao thức, nên cả ba gặp điều kiện kênh gần như nhau. Máy tính nhận dữ liệu chạy HTTP server, CoAP server (`aiocoap`) và MQTT broker Mosquitto. Công cụ `dumpcap` của Wireshark ghi lại mọi gói tin trên card Wi-Fi của máy tính.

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

// Photo of the real setup: save it as assets/setup.jpg, then replace the placeholder(...)
// call below with image("assets/setup.jpg", width: 100%).
#figure(placeholder([TODO: ảnh chụp thực tế bộ thí nghiệm (ESP32, router, máy tính)], height: 50mm),
  kind: image, caption: [Bố trí thí nghiệm thực tế])

Dữ liệu gửi đi là một chuỗi JSON giả lập cảm biến, với nhiệt độ 20–35 °C và độ ẩm 40–80 %:
```json
{"seq":1,"ts":1730700000000,"temp":25,"humid":60}
```

== Các giao thức
- *HTTP:* ESP32 gửi `POST /telemetry`, máy chủ trả `204`. Kết nối TCP được giữ nguyên suốt lượt đo (keep-alive). Header và nội dung được gửi chung một lần. Nếu dùng thư viện `HTTPClient`, chúng bị tách làm hai gói và RTT bị cộng thêm khoảng 40 ms do máy chủ trễ ACK.
- *MQTT:* ESP32 publish lên topic `benchmark/telemetry` với *QoS 1*, nghĩa là broker phải trả lời bằng PUBACK. Kết nối TCP cũng được giữ lâu dài.
- *CoAP:* ESP32 gửi `PUT telemetry` dạng Confirmable (CON) qua UDP, máy chủ trả mã 2.04. Thư viện `coap-simple` không tự gửi lại, nên nhóm viết thêm phần này theo RFC 7252. Tính từ lần gửi đầu, lần gửi lại thứ $n$ diễn ra tại:
  $ t_n = T_0 (2^n - 1), quad T_0 = 250 "ms", quad n = 1, 2, 3 $ <eq-coap>
  tức sau 250, 750 và 1 750 ms. Quá 2 s mà không có phản hồi thì tính là thất bại.

Cả ba cách gửi đều chờ phía nhận trả lời, nên so sánh RTT của chúng với nhau là hợp lý.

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
*Độ trễ* là thời gian từ lúc ESP32 gửi bản tin thứ $i$ đến lúc nhận được trả lời, đo bằng hàm `micros()`:
$ "RTT"_i = t_(i,"phản hồi") - t_(i,"gửi") $ <eq-rtt>
Trả lời ở đây là mã trạng thái HTTP, PUBACK của MQTT hoặc mã 2.04 của CoAP. Bản tin bị lỗi hoặc quá 2 s được tính là thất bại và không đưa vào thống kê RTT.

*Chi phí đường truyền* là số byte trung bình để đưa được một bản tin tới máy thu. Nhóm cộng độ dài $L_k$ của mọi khung thuộc giao thức, theo cả hai chiều, rồi chia cho số bản tin nhận được $N_"nhận"$:
$ B = 1 / N_"nhận" sum_(k=1)^K L_k $ <eq-bytes>
Gọi $P$ là độ dài trung bình của dữ liệu JSON. Phần tốn thêm so với dữ liệu là:
$ eta = (B - P) / P $ <eq-overhead>

*Tỉ lệ mất* là phần bản tin đã gửi $N_"gửi"$ mà không thấy trong file bắt gói:
$ p_"mất" = (N_"gửi" - N_"nhận") / N_"gửi" times 100% $ <eq-loss>

== Biện pháp bảo đảm công bằng
Giao thức nào gửi trước có thể gặp điều kiện khác giao thức gửi sau, nên thứ tự gửi được thay đổi liên tục. Ba giao thức có số cách sắp thứ tự là:
$ |Pi| = 3! = 6 $ <eq-order>
Cứ 6 bản tin, mỗi cách sắp được dùng đúng một lần, theo thứ tự ngẫu nhiên nhưng lặp lại được. Ngoài ra:
- Chế độ tiết kiệm điện của Wi-Fi được tắt.
- Mỗi bản tin CoAP có một message ID mới, để máy chủ không bỏ nhầm vì tưởng là bản gửi lại.
- Vòng chờ phản hồi CoAP không dùng `delay`, tránh làm sai RTT.
- Bản tin đầu tiên không được tính vào thống kê RTT, vì còn phải thiết lập kết nối.

== Lưu đồ đo
#let step(body) = box(width: 90%, stroke: 0.6pt, radius: 2pt, inset: 4pt, fill: luma(245),
  align(center, par(first-line-indent: 0pt, text(size: 8pt, body))))
#let down = text(size: 8pt, sym.arrow.b)
#figure(
  stack(spacing: 3pt,
    step[Khởi động, kết nối Wi-Fi, MQTT, CoAP],
    down,
    step[Tạo bản tin JSON với `seq` mới],
    down,
    step[Lấy hoán vị tiếp theo trong khối 6 hoán vị],
    down,
    step[Lần lượt với từng giao thức: ghi `micros()`, gửi, chờ phản hồi (tối đa 2 s), ghi RTT hoặc thất bại],
    down,
    step[Chờ 25 ms; sau 10 mẫu chờ thêm 1 000 ms],
    down,
    step[Đủ 100 chu kỳ? Chưa: quay lại bước tạo bản tin. Rồi: in `[DONE]`],
  ),
  kind: image, caption: [Lưu đồ thuật toán đo trên ESP32])

= Kết quả mô phỏng và thảo luận
== Thông số thí nghiệm
@tab-params tóm tắt cấu hình đo. Mỗi giao thức gửi số bản tin là:
$ N = N_"chu kỳ" times N_"mẫu/chu kỳ" = 100 times 10 = 1000 $ <eq-n>
Bản tin được gửi theo từng đợt 10 cái, cách nhau 25 ms, giữa hai đợt nghỉ 1 giây. Kênh Wi-Fi: #if have [kênh #R.run.wifi.channel, RSSI #R.run.wifi.rssi_dbm dBm] else [TODO (kênh, RSSI)].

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

Các tham số được chọn vì:
- 1 000 bản tin đủ để trung vị và P95 ổn định.
- 51 byte gần với một mẫu cảm biến thật, và ở cỡ này phần tốn thêm của giao thức thể hiện rõ.
- 2 s dài hơn nhiều so với RTT bình thường trong mạng nội bộ.
- Gửi theo đợt giống cách nhiều thiết bị IoT hoạt động.

#figure(placeholder([TODO: ảnh chụp terminal khi chạy `./run.sh bench`], height: 40mm),
  kind: image, caption: [Quá trình đo trên máy tính])

== Độ trễ
#figure(chart("rtt_mean.png", "biểu đồ RTT trung bình"),
  caption: [RTT trung bình của ba giao thức])
#figure(chart("rtt_distribution.png", "biểu đồ phân bố RTT (boxplot, thang log)"),
  caption: [Phân bố RTT])
#figure(chart("rtt_by_sequence.png", "biểu đồ RTT theo số thứ tự bản tin"),
  caption: [RTT theo số thứ tự bản tin])
RTT trung vị của CoAP, HTTP và MQTT lần lượt là #val("CoAP", "rtt_ms", "median"), #val("HTTP", "rtt_ms", "median") và #val("MQTT", "rtt_ms", "median") ms. Ở mức P95 là #val("CoAP", "rtt_ms", "p95"), #val("HTTP", "rtt_ms", "p95") và #val("MQTT", "rtt_ms", "p95") ms.

Ba con số này khá gần nhau. Nhóm cho rằng lý do là cả ba chỉ cần một lượt gửi và trả lời trên đường truyền đã sẵn sàng, nên phần lớn thời gian nằm ở Wi-Fi. Ba máy chủ cũng là ba phần mềm khác nhau, nên chênh vài mili giây chưa đủ để nói giao thức nào nhanh hơn. Thỉnh thoảng có bản tin chậm hơn trung vị nhiều lần. Có thể do Wi-Fi phải truyền lại, nhưng nhóm chưa đo để khẳng định.

== Chi phí đường truyền
#figure(chart("wire_bytes_per_message.png", "biểu đồ byte trên đường truyền mỗi bản tin"),
  caption: [Số byte trên đường truyền cho mỗi bản tin])
#figure(chart("frames_per_message.png", "biểu đồ số khung mạng mỗi bản tin"),
  caption: [Số khung mạng trung bình cho mỗi bản tin])
Đây là chỗ ba giao thức khác nhau rõ nhất. Một bản tin tốn #val("HTTP", d: 0, "wire", "wire_b_per_msg") byte với HTTP, #val("MQTT", d: 0, "wire", "wire_b_per_msg") byte với MQTT và #val("CoAP", d: 0, "wire", "wire_b_per_msg") byte với CoAP, tương ứng #val("HTTP", d: 2, "wire", "frames_per_msg"), #val("MQTT", d: 2, "wire", "frames_per_msg") và #val("CoAP", d: 2, "wire", "frames_per_msg") khung mỗi bản tin.

Mỗi khung gồm header của các tầng dưới và phần $M$ của tầng ứng dụng (header giao thức cộng dữ liệu):
$ L &= underbrace(14, "Ethernet") + underbrace(20, "IPv4") + H_4 + M \
  H_4 &= cases(20 "byte (TCP)", 8 "byte (UDP)") $ <eq-frame>
Vậy khung nào cũng tốn sẵn 54 byte nếu dùng TCP, hoặc 42 byte nếu dùng UDP. @tab-frames cho thấy số byte nằm ở loại khung nào.

// Measured from run 20261128-230646; NOT refreshed by `./run.sh report`.
#figure(
  table(columns: (1.6fr, 1fr, 1fr, 1fr),
    [Byte trung bình / bản tin], [HTTP], [MQTT], [CoAP],
    [Khung gửi dữ liệu], [235,9 \ (POST)], [129,9 \ (PUBLISH)], [123,9 \ (CON PUT)],
    [Khung phản hồi], [169,0 \ (204)], [58,0 \ (PUBACK)], [49,0 \ (ACK 2.04)],
    [ACK TCP của máy thu], [54,0], [54,1], [0],
    [ACK TCP của ESP32], [24,5], [21,4], [0],
    [Thiết lập kết nối], [0,1], [0,4], [0],
    [*Tổng*], [*483,5*], [*263,8*], [*172,9*],
  ),
  caption: [Phân rã byte trên đường truyền (lượt đo 20261128-230646)],
) <tab-frames>

- *HTTP* tốn nhất vì header viết dạng chữ. Yêu cầu có khoảng 131 byte header cho 50,9 byte dữ liệu. Phản hồi `204` không có nội dung mà vẫn dài 115 byte.
- *MQTT* chỉ thêm 25 byte vào PUBLISH, còn PUBACK dài 4 byte. Phần tốn là ở TCP: máy thu gửi ACK TCP thành khung riêng, tách khỏi PUBACK, và ESP32 cũng gửi ACK cho khoảng 40% bản tin.
- *CoAP* chỉ cần hai khung. Yêu cầu thêm khoảng 31 byte, phản hồi dài 7 byte và đóng luôn vai trò xác nhận.

== Độ tin cậy
#figure(chart("packet_drop_rate.png", "biểu đồ tỉ lệ mất bản tin"),
  caption: [Tỉ lệ bản tin không tới máy thu])
Tỉ lệ mất của HTTP, MQTT và CoAP là #val("HTTP", d: 2, "wire", "loss_pct")%, #val("MQTT", d: 2, "wire", "loss_pct")% và #val("CoAP", d: 2, "wire", "loss_pct")%. Số khung TCP phải truyền lại là #val("HTTP", d: 0, "wire", "retx_frames") với HTTP và #val("MQTT", d: 0, "wire", "retx_frames") với MQTT.

Tín hiệu trong lượt đo này tốt nên cơ chế chống mất gói của TCP và CoAP hầu như không phải làm việc. Vì thế nhóm chưa kết luận được giao thức nào tin cậy hơn khi sóng yếu.

== Hạn chế
Ba máy chủ là ba phần mềm khác nhau (`http.server`, `aiocoap`, Mosquitto), nên một phần chênh lệch có thể đến từ chúng. Kết quả chỉ đúng với mạng Wi-Fi đã đo, và nhóm chưa đo năng lượng.

= Kết luận
Trong mạng đã đo, CoAP tốn ít byte nhất, sau đó đến MQTT, tốn nhất là HTTP. Khi HTTP giữ kết nối, độ trễ của ba giao thức không chênh nhau nhiều.

Nếu cần tiết kiệm băng thông thì CoAP là lựa chọn tốt. MQTT hợp khi nhiều bên cùng nhận dữ liệu theo kiểu publish/subscribe. HTTP tiện khi phải làm việc với dịch vụ web có sẵn.

Hướng làm tiếp là đo khi sóng yếu, thêm TLS/DTLS, đo năng lượng và thử với nhiều thiết bị cùng lúc.

#bibliography("list_of_citations.yml", title: "Tài liệu tham khảo", style: "ieee")
