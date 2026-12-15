// Architecture: a twisting tower. Every floor is a slab with four corner
// pillars that reach the next slab; the next floor turns by 'twist' degrees
// and shrinks a little. On top: a last slab and a golden dome.
#define twist 5 (float:0-15)
set maxdepth 80
set background #b9cfe0

{ color #9db4c0 } floor

rule floor md 26 > top {
  { s 6 0.3 6 } box::slab
  4 * { ry 90 } pillar
  { y 1.7 ry twist s 0.975 b 0.99 hue 2 } floor
}

// from the top of this slab (0.65) to the bottom of the next one (2.054)
rule pillar {
  { x 2.6 z 2.6 y 0.852 s 0.35 1.404 0.35 color #e9e4d8 } box::pillar
}

rule top {
  { s 6 0.3 6 } box::slab
  { y 1.65 s 3 color #d9b44a } sphere::dome
}
