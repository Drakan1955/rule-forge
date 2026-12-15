// Menger sponge - a classic fractal.
// Each cube is replaced by 20 smaller cubes; after 4 levels the rule
// retires and draws a box instead (md 4 > solid): 20^4 = 160,000 boxes.
#define t 0.333333333
set maxdepth 10
set background #1c1c22

{ s 9 color #d9a441 } menger

rule menger md 4 > solid {
  { x -t y -t z -t s t } menger
  { x -t y -t z 0 s t } menger
  { x -t y -t z t s t } menger
  { x -t y 0 z -t s t } menger
  { x -t y 0 z t s t } menger
  { x -t y t z -t s t } menger
  { x -t y t z 0 s t } menger
  { x -t y t z t s t } menger
  { x 0 y -t z -t s t } menger
  { x 0 y -t z t s t } menger
  { x 0 y t z -t s t } menger
  { x 0 y t z t s t } menger
  { x t y -t z -t s t } menger
  { x t y -t z 0 s t } menger
  { x t y -t z t s t } menger
  { x t y 0 z -t s t } menger
  { x t y 0 z t s t } menger
  { x t y t z -t s t } menger
  { x t y t z 0 s t } menger
  { x t y t z t s t } menger
}

rule solid {
  { hue 12 b 0.95 } box
}
