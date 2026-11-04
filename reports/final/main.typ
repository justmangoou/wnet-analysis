// Compile from this directory: typst compile main.typ report.pdf
#set document(title: "Báo cáo cuối kỳ — Đánh giá hiệu năng HTTP, MQTT và CoAP trên ESP32", author: "Nguyễn Hoàng Tuấn")
#set text(font: "Times New Roman", 13pt, lang: "vi")
#set list(indent: 2em)

#set page(
  numbering: "1",
  number-align: right,
  paper: "a4",
  margin: (top: 25mm, bottom: 25mm, left: 30mm, right: 20mm),
  footer: context {
    set align(center)

    let p = counter(page).get().at(0)
    if p > 1 { counter(page).display() }
  },
)

#set par(
  justify: true,
  leading: 0.8em,
  spacing: 0.9em,
  first-line-indent: (amount: 2em, all: true),
)
#show list: set par(first-line-indent: 0pt)
#show enum: set par(first-line-indent: 0pt)
#show outline: set par(first-line-indent: 0pt)

// ===== Heading ======
#set heading(numbering: "1.")

#show heading.where(level: 1): it => {
  let front_matter_text = ([COVER], [Mục lục], [Danh mục hình], [Danh mục bảng], [Danh mục ký hiệu và từ viết tắt], [Tài liệu tham khảo], [Phụ lục])

  set par(first-line-indent: 0pt)
  if front_matter_text.contains(it.body) {
    set align(center)
    it.body
    v(0.5em)
  } else {
    counter(figure.where(kind: image)).update(0)
    counter(figure.where(kind: table)).update(0)
    counter(figure.where(kind: raw)).update(0)

    [
      CHƯƠNG #context { counter(heading).display("1") }:
      #text(upper(it.body))
      #v(0.5em)
    ]
  }
}

#show heading.where(level: 2): it => [ #set par(first-line-indent: 0pt); #it #v(0.1em) ]
#show heading.where(level: 3): it => [ #set par(first-line-indent: 0pt); #it #v(0.2em) ]
#show heading.where(level: 4): it => [ #set par(first-line-indent: 0pt); #it #v(0.2em) ]

// ===== Figure =====
#show figure.caption: it => {
  set par(first-line-indent: 0pt)
  context {
    let loc = it.location()
    let ch = counter(heading).at(loc).at(0)

    let num = counter(figure.where(kind: it.kind)).at(loc).at(0)
    let fig_num = numbering("1.1", ch, num)

    if it.kind == image {
      [#emph[Hình #fig_num: #it.body]]
    } else if it.kind == raw {
      [Đoạn mã #fig_num: #it.body]
    } else if it.kind == table {
      [#emph[Bảng #fig_num: #it.body]]
    }
  }
}

#set ref(supplement: it => {
  if it.func() == figure {
    emph[Hình]
  } else if it.func() == heading {
    if (it.level == 1) { emph[Chương] }
    else { emph[Mục] }
  } else {
    it.supplement
  }
})

#show figure.where(kind: table).or(figure.where(kind: raw)): it => [
  #set align(center)
  #set par(first-line-indent: 0pt)
  #v(it.gap)
  #block(sticky: true, it.caption)
  #it.body
]

// ===== Table & code style =====
#set table(
  inset: 6pt,
  stroke: 0.6pt + black,
  align: left + horizon,
  fill: (x, y) => if y == 0 { luma(232) },
)
#show table.cell.where(y: 0): set text(weight: "bold")
#show table.cell: set par(first-line-indent: 0pt, justify: false)

#show raw.where(block: false): set text(font: "Menlo", size: 10pt)
#show raw.where(block: true): set text(font: "Menlo", size: 9pt)
#show raw.where(block: true): it => block(breakable: false, fill: luma(245), stroke: 0.5pt + luma(190), inset: 9pt, width: 100%, it)

// ===== Citation =====
#show cite: super

// ===== Outline =====
#show outline.entry: it => {
  let element = it.element
  let loc = element.location()
  let prefix = it.prefix()

  if it.element.func() == figure {
    let ch = counter(heading).at(loc).at(0)
    let num = counter(figure.where(kind: element.kind)).at(loc).at(0)

    if (element.kind == image) { prefix = [Hình #ch.#num] }
    else if (element.kind == raw) { prefix = [Đoạn mã #ch.#num] }
    else if (element.kind == table) { prefix = [Bảng #ch.#num] }
  }

  link(loc, it.indented(prefix, it.inner()))
}

// ===== Cover =====
#include "cover.typ"
#pagebreak()

#outline(title: [Mục lục])
#pagebreak()

#heading(numbering: none)[Danh mục hình]
#outline(
  title: none,
  target: figure.where(kind: image),
)
#pagebreak()

#heading(numbering: none)[Danh mục bảng]
#outline(
  title: none,
  target: figure.where(kind: table),
)
#pagebreak()

#heading(numbering: none)[Danh mục ký hiệu và từ viết tắt]
#include "list_of_abbreviations.typ"
#pagebreak()

// Reset heading counter at the beginning of main content
#counter(heading).update(0)
#show link: underline

// ===== Main Content =====
#include "ch1.typ"
#pagebreak()
#include "ch2.typ"
#pagebreak()
#include "ch3.typ"
#pagebreak()
#include "ch4.typ"
#pagebreak()
#include "ch5.typ"
#pagebreak()

#bibliography(
  "list_of_citations.yml",
  title: "Tài liệu tham khảo", full: true,
)
#pagebreak()

#heading(numbering: none)[Phụ lục]
#include "appendix.typ"
