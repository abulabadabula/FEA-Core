#let doc = json("wall.json")
#let navy = rgb("16354a")
#let teal = rgb("006e70")
#let pale = rgb("eff5f7")
#let red = rgb("ad3021")
#let muted = rgb("496375")
#set document(title: doc.title, author: "FEA-Core")
#set text(font: ("Lato", "STIX Two Math"), size: 10pt, fill: navy, lang: "en")
#set par(leading: 0.5em, spacing: 7pt)
#set page(paper: "a4", margin: (x: 15mm, top: 21mm, bottom: 19mm),
  header: [
    #text(fill: teal, weight: "bold")[FEA-Core] #h(1fr) #text(size: 9pt)[#doc.title]
    #v(4pt)
    #line(length: 100%, stroke: .8pt + teal)
  ],
  footer: [
    #line(length: 100%, stroke: .5pt + muted)
    #v(3pt)
    #text(size: 8.5pt, fill: muted)[Calculation record  /  #doc.date #h(1fr) #context counter(page).display("1 / 1", both: true)]
  ])
#let field(key) = {
  if key in doc.labelKeys {
    let img = image(key + ".png", height: 14pt)
    layout(size => if measure(img).width > size.width { image(key + ".png", width: 100%) } else { img })
  } else { doc.at(key) }
}
#text(size: 21pt, weight: "bold", doc.title)
#block(width: 100%, inset: 10pt, fill: pale, stroke: (left: 2pt + teal))[
  #grid(columns: (1fr,1fr), gutter: 12pt,
    [#text(size: 8pt, fill: muted)[PROJECT] #linebreak() #field("project")],
    [#text(size: 8pt, fill: muted)[TARGET REFERENCE] #linebreak() #field("reference")])
]
#let sheet(b) = {
  let count = b.widths.len()
  set text(size: if count >= 12 { 7.5pt } else if count > 7 { 8.2pt } else { 9pt })
  let cells(rows, head) = rows.flatten().map(c => {
    let color = if head { white } else if c.warn { red } else if c.value == "OK" { teal } else { navy }
    table.cell(colspan: c.span, text(fill: color, weight: if head or c.emphasis or c.warn { "bold" } else { "regular" }, c.value))
  })
  table(
    columns: b.widths.map(w => (calc.sqrt(w) + 1) * 1fr),
    stroke: .3pt + rgb("dce5e9"),
    fill: (x,y) => if y < b.headers { navy } else if calc.even(y - b.headers) { pale },
    inset: (x: if count > 9 { 2pt } else { 4pt }, y: 4pt),
    ..if b.headers > 0 { (table.header(..cells(b.rows.slice(0,b.headers), true)),) } else { () },
    ..cells(b.rows.slice(b.headers), false),
  )
}
#for b in doc.blocks {
  if b.kind == "chapter" {
    block(sticky: true, above: 15pt, text(size: 17pt, weight: "bold", b.value))
  } else if b.kind == "heading" {
    block(sticky: true, above: 13pt, below: 6pt, text(size: 12pt, weight: "bold", fill: teal, b.value))
  } else if b.kind == "figure" {
    block(breakable: false, width: 100%)[
      #align(center)[
        #let img = image(b.file + ".svg", width: 100%)
        #layout(size => if measure(img, width: size.width).height > 105mm { image(b.file + ".svg", width: 100%, height: 105mm, fit: "contain") } else { img })
        #text(size: 8.5pt, fill: muted, b.caption)
      ]
    ]
  } else if b.kind == "legend" {
    block(above: 4pt, below: 5pt, text(size: 8.5pt, b.items.map(item => text(fill: rgb(item.color), item.value)).join([  ·  ])))
  } else if b.kind == "table" {
    sheet(b)
  } else {
    block(above: 4pt, below: 4pt, text(size: 9pt, fill: if b.kind == "warning" { red } else { muted }, b.value))
  }
}
