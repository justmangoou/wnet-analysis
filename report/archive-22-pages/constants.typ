#let data = (
  HTTP: (sent: 1000, recv: 1000, mean: 169.52, median: 109.75, min: 52.58, max: 3126.46, std: 364.98,
         esp-ok: 999, payload: 50.83, wire: 1139.13, overhead: 1088.30, overhead-x: 21.41,
         frames: 13.25, retx: 340, dup: 3),
  MQTT: (sent: 1000, recv: 1000, mean: 2.54, median: 2.26, min: 1.00, max: 6.84, std: 0.63,
         esp-ok: 1000, payload: 50.83, wire: 216.82, overhead: 165.99, overhead-x: 3.27,
         frames: 2.59, retx: 7, dup: 2),
  CoAP: (sent: 1000, recv: 991, mean: 39.75, median: 33.82, min: 11.54, max: 291.96, std: 22.72,
         esp-ok: 991, payload: 50.83, wire: 170.17, overhead: 119.34, overhead-x: 2.35,
         frames: 2.00, retx: 0, dup: 2),
)
#let protos = ("HTTP", "MQTT", "CoAP")
#let fmt(v, digits: 2, unit: "") = if v == none { text(fill: luma(150))[—] } else {
  // Số thập phân kiểu Việt Nam: dấu phẩy, đủ số chữ số sau dấu phẩy.
  let text-value = str(calc.round(v, digits: digits))
  let parts = text-value.split(".")
  let frac = if parts.len() > 1 { parts.at(1) } else { "" }
  while frac.len() < digits { frac += "0" }
  [#parts.at(0)#if digits > 0 [,#frac]#unit]
}
#let loss(p) = {
  let d = data.at(p)
  if d.recv == none { none } else { (d.sent - d.recv) / d.sent * 100 }
}

#let dc = (x, y) => if x == 0 { left + horizon } else { center + horizon }

#let note(body) = block(width: 100%, stroke: 0.6pt + black, inset: 9pt, {
  set par(first-line-indent: 0pt)
  body
})
#let placeholder(label, height: 55mm) = block(width: 100%, height: height,
  fill: luma(247), stroke: (dash: "dashed", paint: luma(130), thickness: 0.8pt),
  align(center + horizon, text(size: 11pt, fill: luma(100))[\[ Chèn ảnh: #label \]]))
#let fig(body, caption) = figure(body, caption: caption, kind: image, supplement: [Hình])
#let nhan-xet = block(sticky: true, above: 12pt, below: 6pt)[#set par(first-line-indent: 0pt); *Nhận xét:*]
