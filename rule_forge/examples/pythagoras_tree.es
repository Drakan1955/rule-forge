// Pythagoras tree in 3D: every box carries two smaller boxes, tilted
// left and right; each generation also turns by 90 degrees, so the tree
// fills space instead of a plane. After 'md' levels the branches end in leaves.
#define angle 38 (float:15-60)
#define shrink 0.74 (float:0.6-0.8)
set maxdepth 30
set background #eef2f0

{ color #6b4a2b s 1 1.4 1 } trunk

rule trunk md 11 > leaf {
  box
  { y 1 x -0.25 rz angle ry 90 s shrink hue 7 b 1.04 } trunk
  { y 1 x 0.25 rz -angle ry 90 s shrink hue 7 b 1.04 } trunk
}

rule leaf {
  { s 1.6 color #5d9c45 } sphere
}
