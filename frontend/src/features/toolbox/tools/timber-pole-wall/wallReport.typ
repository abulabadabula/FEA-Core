#let data = json("wall.json")
#let i = data.input
#let d = data.derived
#let sel = data.selected
#let s = sel.pass2.S
#let e = sel.pass2.E
#let r = sel.rails
#let c = data.rail
#let pole = data.pole
#let navy = rgb("16354a")
#let teal = rgb("006e70")
#let mute = rgb("496375")
#let pale = rgb("eff5f7")
#let amber = rgb("975000")
#let red = rgb("b52d23")
#let n(x, places: 3) = str(calc.round(x, digits: places))
#let status(x) = text(weight: "bold", fill: if x in ("OK", "ALL OK") { teal } else if x == "NG" { red } else { amber }, x)
#let field(key) = {
  let value = data.header.at(key)
  if key in data.labelKeys {
    let img = image(key + ".png", height: 1.35em)
    layout(size => if measure(img).width > size.width { image(key + ".png", width: 100%) } else { img })
  } else if value.trim() == "" { [—] } else { value }
}
#let label(body) = text(size: 8pt, weight: "bold", fill: mute, tracking: 0.5pt, body)
#let note(body) = block(width: 100%, above: 5pt, below: 5pt)[#text(size: 9pt, fill: mute, body)]
#let title(num, body) = block(above: 0pt, below: 11pt)[
  #text(size: 20pt, weight: "bold")[#text(fill: teal)[#num] #h(4pt) #body]
]
#let sub(body) = block(above: 15pt, below: 8pt)[#text(size: 12pt, weight: "bold", fill: teal, body)]
#let band(body) = block(width: 100%, fill: pale, inset: 11pt, stroke: (left: 2pt + teal), body)
#let tab(head, rows, widths: none, pad: 5.6pt) = {
  set text(size: 9.5pt)
  table(
    columns: if widths == none { (1fr,) + (auto,) * (head.len() - 1) } else { widths },
    inset: (x: 6pt, y: pad),
    stroke: none,
    align: (x, y) => if x == 0 { left } else { right },
    fill: (x, y) => if y == 0 { navy } else if calc.even(y) { pale },
    table.header(..head.map(h => text(fill: white, weight: "bold", h))),
    ..rows.flatten().map(x => if type(x) in (int, float) { n(x) } else { x }),
  )
}
#let keyval(key, val) = [#label(key) #linebreak() #text(size: 12pt, weight: "bold", val)]
#let legend = [#text(fill: rgb("1f4e79"), weight: "bold")[— Static] #h(10pt) #text(fill: rgb("c00000"), weight: "bold")[— Seismic]]
#set document(title: "Timber pole retaining wall – " + data.header.project, author: "FEA-Core")
#set text(font: "Lato", size: 10pt, fill: navy, lang: "en")
#show math.equation: set text(font: "STIX Two Math")
#show math.equation.where(block: true): set text(size: 11.5pt)
#set par(leading: 0.55em, spacing: 7pt)
#set page(
  paper: "a4", margin: (x: 17mm, top: 21mm, bottom: 20mm),
  header: [
    #text(weight: "bold", size: 11pt, fill: teal)[FEA-Core] #h(9pt) #label[STRUCTURAL CALCULATIONS]
    #h(1fr) #label[TIMBER POLE RETAINING WALL]
    #v(4pt)
    #line(length: 100%, stroke: 0.8pt + teal)
  ],
  footer: [
    #line(length: 100%, stroke: 0.5pt + rgb("aac2c9"))
    #v(3pt)
    #text(size: 8.5pt, fill: mute)[Selected height  #n(sel.H) m    /    #i.section #h(1fr) Calculation record #h(14pt) #context counter(page).display("1 / 1", both: true)]
  ],
)

#title("01", [Timber pole retaining wall])
#grid(columns: (2.5fr, 1fr, 1.35fr, 0.55fr), column-gutter: 10pt,
  keyval("PROJECT", field("project")), keyval("JOB NO.", field("jobNo")),
  keyval("DATE", field("date")), keyval("REV", field("rev")))
#v(5pt)
#band[
  #grid(columns: (1fr, 1fr, 1fr, 1fr),
    keyval("RETAINED HEIGHT", [#n(sel.H) m]),
    keyval("UTILISATION", [#n(sel.uGov, places: 5)]),
    keyval("SIZING", status(sel.status)),
    keyval("GUIDE SCOPE", status(data.scope.overall)))
]
#sub[Selected dimensions and checks]
#tab(("Item", "Size", "Check", "Utilisation"), (
  (if d.square { "Square post at ground level" } else { "Round pole at ground level" },
   if sel.poleMin == none { status("NG") } else if d.square { [#sel.poleMin × #sel.poleMin mm] } else { [Ø#sel.poleMin mm] }, "Timber bending", sel.uBend),
  ("Concrete hole", [Ø#(sel.holeMin) mm], "Timber shear", sel.uShear),
  ("Lowest rail (mm)", r.label, "Rail envelope", sel.uRails),
))
#note[Total timber length *#n(sel.poleLength) m*  ·  Hole depth *#n(sel.Le) m*  ·  Pole spacing *#n(i.Sp) m*  ·  #i.soil founding soil]
#if data.scope.overall == "REVIEW" [#text(fill: amber, weight: "bold")[Guide limits exceeded. Review the scope checks in section 06.]]
#if sel.poleMin == none or r.noSolution or not sel.solverOk or not sel.pass2.consistent or sel.status != "OK" [
  #text(fill: red, weight: "bold")[For review only. #if sel.poleMin == none [No listed timber size passes. ] #if r.noSolution [No rail option passes. ] #if not sel.solverOk [Equilibrium check failed. ] #if not sel.pass2.consistent [Hole size changed on the second pass. ]Do not adopt the trial sizes.]
]
#sub[Wall section #h(1fr) #text(size: 9pt)[#legend]]
#align(center, image("section.svg", width: 100%, height: 114mm, fit: "contain"))
#note[Ground level (GL) separates the retained height from the embedment. Purple shading shows static active pressure. Dashed lines mark rotation depths and dots mark peak moments below GL.]
#sub[Controlling check]
#let control = if sel.uGov == sel.uBend { "Timber bending" } else if sel.uGov == sel.uShear { "Timber shear" } else { "Lowest rail" }
#band[*#control* governs at the selected height. The largest design shear at ground level is *#n(sel.Vmax) kN*. Design moments are *#n(sel.MstarS) kN·m* (static) and *#n(sel.MstarE) kN·m* (seismic).]
#note[#data.badHeights of #data.rows.len() scheduled heights returned NG or CHECK. See sections 05 and 06 for sizes and scope limits. The selected height is checked separately.]

#pagebreak()
#title("02", [Design inputs and coefficients])
#sub[Geometry and loading]
#tab(("Parameter", "Value", "Parameter", "Value"), (
  ("Pole spacing (m)", i.Sp, "Retained height (m)", i.hSel),
  ("Back lean (°)", i.omegaW, "Backfill slope (°)", i.omegaRet),
  ("Dead surcharge (kPa)", i.wD, "Live surcharge (kPa)", i.wL),
  ("Seismic coefficient", i.kh, "Water table", i.water),
  ("Water height / H, input", i.hwRatio, "Water weight (kN/m³)", i.gammaW),
  ("Ineffective depth (m)", i.Zt, "Concrete annulus (mm)", i.annulus),
), widths: (1fr, auto, 1fr, auto))
#sub[Ground model]
#tab(("Soil", "Friction (°)", "Interface (°)", "Weight (kN/m³)", "c′ (kPa)", "su (kPa)"), (
  ([Founding · #i.soil], i.phiF, i.deltaF, i.gammaF, i.cEff, i.su),
  ("Retained fill", i.phiBf, i.deltaBf, i.gammaBf, "—", "—"),
))
#tab(("Derived quantity", "Static", "Seismic"), (
  ("Founding model", d.S.type, d.E.type),
  ("Backfill active coefficient", d.S.Ka1, d.E.Ka1),
  ("Surcharge coefficient", d.S.Kaq, d.E.Kaq),
  ("Passive coefficient", d.S.Kp, d.E.Kp),
  ("Surcharge after load combination (kPa)", d.S.omega, d.E.omega),
  ("Water height (m)", s.hw, e.hw),
  ("Effective pressure width (m)", s.EPW, e.EPW),
))
#sub[Timber and size search]
#tab(("Property", "Input"), (
  ("Section / effective taper below GL", [#i.section / #d.taperEff mm per m]),
  ("Bending / shear strength (MPa)", [#i.fbp / #i.fsp]),
  ("Composite factor below GL", i.Cc),
  ("Timber search · first size + increment (mm)", if d.square { [#i.sqFirst + #i.sqInc] } else { [#i.poleFirst + #i.poleInc] }),
  ("Hole search · first size + increment (mm)", [#i.holeFirst + #i.holeInc]),
  ("Round rail search · first size + increment (mm)", [#i.railRoundFirst + #i.railRoundInc]),
  ("Schedule · first height + increment (m)", [#i.hStart + #i.hInc]),
))
#note[The tool tests 13 timber sizes. It first solves at the base hole diameter of #d.Dc1 mm, then repeats the analysis with the sized hole of #sel.holeMin mm. The selected-height checks use this second pass.]
#sub[Static shear at ground level]
#band[
  $ V_"GL" = alpha_a F_a + alpha_q F_q + alpha_w F_w
     = #d.S.aa times #n(s.Fact) + #d.S.aq times #n(s.Fsur) + #d.S.aw times #n(s.Fwat) = #n(s.Vgl) "kN" $
]
#note[The three terms represent active soil, surcharge and water forces per pole. Formula inputs are shown rounded. The checks use the original calculation precision.]

#pagebreak()
#title("03", [Embedment and timber actions])
#sub[Shear and bending moment #h(1fr) #text(size: 9pt)[#legend]]
#image("actions.svg", width: 100%)
#tab(("Second pass at H = " + n(sel.H) + " m", "Static", "Seismic", "Unit"), (
  ("Rotation depth, Zo", s.Zo, e.Zo, "m"),
  ("Depth below rotation point, Z₂", s.Z2, e.Z2, "m"),
  ("Equilibrium embedment, Le", s.Le, e.Le, "m"),
  ("Depth of zero shear, Zbm", s.Zbm, e.Zbm, "m"),
  ("Shear at GL", s.Vgl, e.Vgl, "kN"),
  ("Moment at GL", s.Mgl, e.Mgl, "kN·m"),
  ("Moment at zero shear", s.Mpz, e.Mpz, "kN·m"),
  ("Governing moment", sel.MstarS, sel.MstarE, "kN·m"),
  ("GL bending capacity at trial size", pole.MnS, pole.MnE, "kN·m"),
  ("GL shear capacity at trial size", pole.VnS, pole.VnE, "kN"),
  ("Equilibrium solution", status(if s.ok {"OK"} else {"CHECK"}), status(if e.ok {"OK"} else {"CHECK"}), "—"),
))
#sub[Adopted embedment]
#band[
  $ L_(e, "req") = max(Z_(o,S) + Z_(2,S), Z_(o,E) + Z_(2,E), #d.S.minEmbed H)
    = max(#n(s.Le), #n(e.Le), #n(sel.embed.minRule)) = #n(sel.embed.LeAdopted) "m" $
  #align(center)[Hole depth *#n(sel.Le) m* #h(14pt) $L = H + L_e = #n(sel.H) + #n(sel.Le) = #n(sel.poleLength) "m"$]
]
#note[The tool rounds required embedment to four decimals, then up to 0.1 m. Allow separately for any concrete base. Bending checks use the #sel.pass2.pole mm trial section at GL, with effective taper and the composite factor applied below GL. Capacities in the table apply at GL only.]
#sub[Overall utilisation]
#band[
  $ eta_"max" = max(eta_M, eta_V, eta_"rail") = max(#n(sel.uBend), #n(sel.uShear), #n(sel.uRails)) = #n(sel.uGov) $
]

#pagebreak()
#title("04", [Lowest rail check])
#grid(columns: (1fr, 1fr), gutter: 8pt,
  [#sub[Elevation] #image("elevation.svg", width: 100%)],
  [#sub[Plan] #image("plan.svg", width: 100%)])
#band[
  #grid(columns: (1fr, 1.5fr, 1fr, auto),
    keyval("SIZE (mm)", r.label), keyval("SPAN CONDITION", i.span),
    keyval("TRIBUTARY", [#n(r.trib) m]), keyval("RAIL STATUS", status(r.status)))
]
#sub[Design actions and total capacities]
#tab(("Quantity", "Static", "Seismic", "Unit"), (
  ("Factored pressure at base", r.pS, r.pE, "kPa"),
  ("Bending demand", r.Ms, r.Me, "kN·m"),
  ("Bending capacity", r.MnS, r.MnE, "kN·m"),
  ("Bending utilisation", r.uBendS, r.uBendE, "—"),
  ("Shear demand", r.Vs, r.Ve, "kN"),
  ("Shear capacity", r.VnS, r.VnE, "kN"),
))
#sub[Static case and long-term deflection]
#note[Pressure p acts over a tributary height t and span L equal to the pole spacing. The span coefficients are #c.cM for bending and #c.cV for shear.]
#band[
  $ M = (p t L^2) / c_M = (#n(r.pS) times #n(r.trib) times #i.Sp^2) / #c.cM = #n(r.Ms) "kN·m" $
  $ V = c_V p t L = #c.cV times #n(r.pS) times #n(r.trib) times #i.Sp = #n(r.Vs) "kN" $
  $ delta = (c_D p_D t L_"mm"^4) / (E I) (1 + j_2) = #n(r.delta) "mm" quad delta_"lim" = L_"mm" / #i.deflLimit = #n(c.limit) "mm" $
]
#note[Service pressure #n(r.pD) kPa · creep factor #i.j2 · deflection coefficient #n(c.cD, places: 6) · E = #if i.roundRails == "Yes" [#i.railERound MPa. Round rails use the pole strength factors.] else [#i.railE MPa. Sawn rail strengths (bending / shear) = #i.railFb / #i.railFs MPa, capacity factor #i.railPhi and other factors #i.railK.]]
#tab(("Utilisation", "Static bending", "Seismic bending", "Shear", "Deflection", "Governing"), (
  ("Lowest rail", r.uBendS, r.uBendE, r.uShear, r.uDefl, r.uRail),
))
#if r.noSolution [#text(fill: red, weight: "bold")[No rail option passes. The drawing shows the trial arrangement only.]]

#pagebreak()
#title("05", [Sizing by retained height])
#tab(("H (m)", if d.square { "Post b" } else { "Pole Ø" }, "Hole Ø", "Depth (m)", "Length (m)", "Lowest rail", "Util.", "Status"),
  data.rows.map(row => (
    n(row.H, places: 5), if row.poleMin == none { status("NG") } else { row.poleMin }, row.holeMin,
    row.Le, row.poleLength, row.rails, n(row.uGov, places: 5), status(row.status)
  )), widths: (auto, auto, auto, auto, auto, 1fr, auto, auto), pad: 5pt)
#note[Section, hole and rail sizes are in mm. Length includes embedment. The selected height of #n(sel.H) m is analysed independently and may fall between schedule rows.]
#sub[Size and length trends]
#image("sizes.svg", width: 100%)
#note[*Upper plot*  Brown shows timber size, grey shows hole diameter and red flags a failed or unresolved row. #linebreak()
*Lower plot*  Blue shows embedment and green shows total timber length.]
#band[*#data.badHeights of #data.rows.len() rows need review.* NG indicates a failed size or capacity check. CHECK indicates an unresolved equilibrium or hole-size check. Neither is suitable for selection.]

#pagebreak()
#title("06", [Scope and design factors])
#sub[Guide scope #h(1fr) #status(data.scope.overall)]
#tab(("SESOC guide · section 3", "Result"), data.scope.checks.map(check => (check.label, status(check.status))), pad: 5pt)
#sub[Factors used in the calculation]
#grid(columns: (1fr, 1fr), gutter: 12pt,
  tab(("Action / resistance", "Static", "Seismic"), (
    ("Active soil", ..i.aa), ("Surcharge", ..i.aq), ("Dead load", ..i.aD), ("Live load", ..i.aL),
    ("Water", ..i.aw), ("Passive · drained", ..i.phiPd), ("Passive · cohesive", ..i.phiPc),
    ("Timber strength", ..i.phiT), ("Duration", ..i.k1),
  )),
  [
    #tab(("Timber modifier", "Bending", "Shear"), (
      ("Peeling, k21", ..i.k21), ("Seasoning, k22", ..i.k22), ("Steaming, k23", ..i.k23),
    ))
    #v(4pt)
    #tab(("Passive model", "λ5", "PRM6"), (
      ("Cohesionless", i.lam5.at(0), i.prm6.at(0)),
      ("Drained cohesive", i.lam5.at(1), i.prm6.at(1)),
      ("Undrained", i.lam5.at(2), i.prm6.at(2)),
    ))
  ])
#sub[Design basis and limitations]
#note[SESOC Design Guide v1.2 (July 2025) · NZS 1720.1:2022 · NZBC B1/VM1 · AS/NZS 1170.0 and NZS 1170.5. This tool assumes an unanchored cantilever on good ground with homogeneous soils. Water is included only in the static case when enabled.]
#band[Review every CHECK and NOTE, even when sizing is OK. Confirm soil properties, global stability, liquefaction, movement, drainage, durability and rail detailing separately. Verify material properties with the supplier. This calculation aid requires engineering review.]
