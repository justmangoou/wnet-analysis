// Cover page. Sizes are explicit so it looks the same whatever the document's body size is.
#set align(center)
#set par(first-line-indent: 0pt, justify: false, leading: 0.9em, spacing: 1em)
#let ink = rgb("#0b3d6e")  // matches the logo blue

#rect(width: 100%, height: 100%, stroke: 2.5pt + ink, inset: 5pt)[
  #rect(width: 100%, height: 100%, stroke: 0.8pt + ink, inset: (x: 18mm, y: 14mm))[
    #set text(size: 13pt)

    #text(size: 14pt, weight: "bold")[ĐẠI HỌC QUỐC GIA HÀ NỘI] \
    #text(size: 15pt, weight: "bold", fill: ink)[TRƯỜNG ĐẠI HỌC CÔNG NGHỆ]

    #v(1fr)
    #image("assets/logo-huet.svg", width: 120pt)
    #v(1fr)

    #text(size: 13pt, tracking: 0.12em)[BÁO CÁO CUỐI KỲ] \
    #text(size: 13pt, tracking: 0.04em)[Học phần: *Mạng không dây*]

    #v(8mm)
    #line(length: 40%, stroke: 0.8pt + ink)
    #v(6mm)
    #text(size: 24pt, weight: "bold", fill: ink)[Đánh giá hiệu năng \ HTTP, MQTT và CoAP] \
    #v(2mm)
    #text(size: 17pt)[trên ESP32 qua Wi-Fi]
    #v(6mm)
    #line(length: 40%, stroke: 0.8pt + ink)

    #v(1fr)
    #block(width: 118mm)[
      #set align(left)
      #set text(size: 13pt)
      #grid(columns: (42mm, 1fr), row-gutter: 18pt, column-gutter: 6mm,
        text(weight: "bold")[Giảng viên:],
        [Lâm Sinh Công \ Cấn Quang Trường],
        text(weight: "bold")[Sinh viên:],
        [Nguyễn Hoàng Tuấn \ Đào Hải Vinh \ Trịnh Thị Kim Oanh],
        text(weight: "bold")[Lớp học phần:],
        [Mạng không dây (ELT3295 1)],
      )
    ]

    #v(1fr)
    #text(size: 13pt, weight: "bold")[Hà Nội, 2026]
  ]
]
