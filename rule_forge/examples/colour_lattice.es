// Colour lattice: three nested repetitions, one colour channel per axis.
// 12 x 12 x 12 = 1728 cells, each with a box frame (grid) and a sphere.
set background #202020

12 * { x 1.2 hue 30 } 12 * { y 1.2 sat 0.92 } 12 * { z 1.2 b 0.93 } cell

rule cell {
  { s 0.95 } grid
  { s 0.55 } sphere
}
