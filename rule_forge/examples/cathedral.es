// Architecture: a nave of twelve bays. Each bay has a floor, two pillars
// (two boxes, the second turned by 45 degrees: an octagon) with capitals,
// a round arch of 19 stones and the ribs of the vault towards the next bay.
// Only forms that Structure Synth also accepts (loops only, no cylinders).
set background #d9d3c7
set maxdepth 10

12 * { z 3 } bay

rule bay {
  { y -0.6 z 1 s 11 0.2 3 color #8c8378 } box::floor
  { x -4 } pillar
  { x 4 } pillar
  { y 5.9 } arch
}

// pillar from y 0 to 6, capital from 6 to 6.4
rule pillar {
  { y 2.5 s 0.9 6 0.9 color #cfc8bb } box::column
  { y 2.5 ry 45 s 0.9 6 0.9 color #cfc8bb } box::column
  { y 5.7 s 1.4 0.4 1.4 color #bdb5a7 } box::capital
}

// the arch turns about the top centre of the capitals, radius 4
rule arch {
  1 * { rz -10 } 19 * { rz 10 } stone
  1 * { rz -18 } 11 * { rz 18 } rib
}
rule stone { { x 4 s 0.6 0.9 0.9 color #e3ddd0 } box::arch }
rule rib { { x 4 z 1.5 s 0.3 0.3 2.2 color #c9bfae } box::rib }
