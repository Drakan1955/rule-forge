// Branching coral of spheres. Three versions of 'branch', chosen at random
// by weight: grow, fork in two, fork in three. 'minsize' ends the tips.
set maxdepth 70
set minsize 0.09
set maxobjects 120000
set background #10324a

{ color #ff7f50 } branch

rule branch w 4 {
  sphere
  { y 0.55 rx 9 rz 6 s 0.96 hue 1 } branch
}
rule branch w 0.8 {
  sphere
  { y 0.55 rz 32 s 0.86 hue 3 } branch
  { y 0.55 rz -32 ry 110 s 0.86 hue 3 } branch
}
rule branch w 0.2 {
  sphere
  { y 0.55 rx -38 ry 60 s 0.8 hue -4 } branch
  { y 0.55 rx 38 ry -60 s 0.8 hue -4 } branch
  { y 0.55 rz 38 s 0.8 hue -4 } branch
}
