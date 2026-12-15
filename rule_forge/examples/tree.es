// Random tree: three versions of the same rule, chosen at random by weight.
// The branches stop when they become smaller than 'minsize'.
// Each branch turns about the top centre of the one below
// ('y 0.5' + rotation), is scaled there ('s'), then moved up by half
// its height ('y 0.5'), so that it starts exactly where the parent ends.
set maxdepth 80
set minsize 0.02
set maxobjects 150000
set background #e8eef2

{ color #6b4a2b s 0.6 4 0.6 } trunk

rule trunk {
  box
  { y 0.5 s 0.6 0.24 0.6 y 0.5 } branch
}

// grow straight on, twisting a little
rule branch w 5 {
  { s 0.2 1 0.2 } box
  { y 0.5 rz 4 ry 37 s 0.95 y 0.5 b 1.02 } branch
}

// split in two
rule branch w 2.2 {
  { s 0.2 1 0.2 } box
  { y 0.5 rz 28 s 0.85 y 0.5 hue 6 } branch
  { y 0.5 ry 120 rz -32 s 0.82 y 0.5 hue 6 } branch
}

// a leaf
rule branch w 0.1 {
  { s 0.7 y -0.21 color #4f9a3a hue 40 b 1.1 } sphere::leaf
}
