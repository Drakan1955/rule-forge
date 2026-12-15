// Spiral of flattened boxes and small spheres; every step turns,
// shrinks a little and shifts the hue.
// The #define lines with a range become sliders in the panel.
#define turn 9 (float:0-30)
#define climb 1.5 (float:0-10)
#define shrink 0.996 (float:0.98-1)
set maxdepth 600
set background #101018

{ color #ff5050 } spiral

rule spiral {
  { s 1 0.25 1.8 } box
  { y 1.2 s 0.35 } sphere
  { x 0.45 rz turn ry climb s shrink hue 0.9 } spiral
}
