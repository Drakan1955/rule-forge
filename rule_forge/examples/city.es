// Random city: a ground plate with 40 x 40 lots. Every lot gets one of four
// kinds of building, chosen at random by weight. Every piece stands on the
// one below (the unit cube goes from 0 to 1 and 's' scales about its centre,
// so each block is moved by half of what the scale takes away).
set maxobjects 60000
set seed 7
set colorpool list:#d9d4c7,#b8b0a0,#8c8577,#c9a77c,#d9d4c7
set background #87a9c4

{ x 21.5 y -0.6 z 21.5 s 45 0.2 45 color #6f6a60 } box::ground
40 * { x 1.1 } 40 * { z 1.1 } lot

// low block: height 0.3, from y 0 to 0.3
rule lot w 4 { { y -0.35 s 1 0.3 1 color random } box::house }

// house: height 2, roof slab from 2 to 2.2
rule lot w 2 {
  { y 0.5 s 0.8 2 0.8 color random } box::house
  { y 1.6 s 0.9 0.2 0.9 color #7a3b2e } box::roof
}

// tower: height 4, roof slab from 4 to 4.2
rule lot w 1 {
  { y 1.5 s 0.6 4 0.6 color random } box::house
  { y 3.6 s 0.7 0.2 0.7 color #7a3b2e } box::roof
}

// small park: lawn from 0 to 0.1, a round tree standing on it
rule lot w 0.3 {
  { y -0.45 s 0.9 0.1 0.9 color #3d7a3d } box::park
  { y -0.2 s 0.4 color #2f6b2f } sphere::tree
}
