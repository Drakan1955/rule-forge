// Sierpinski pyramid: every block is replaced by four blocks of half size
// (three at the base, one on top). After 7 levels: 4^7 = 16,384 boxes.
set maxdepth 20
set background #202428

{ s 16 color #e8c547 } pyramid

rule pyramid md 7 > block {
  { x -0.25 z -0.25 s 0.5 } pyramid
  { x 0.25 z -0.25 s 0.5 hue 12 } pyramid
  { z 0.25 s 0.5 hue 24 } pyramid
  { y 0.4 s 0.5 hue -12 } pyramid
}

rule block { { s 1 0.9 1 } box }
