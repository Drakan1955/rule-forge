// Every primitive of Structure Synth on a base plate, with material tags.
// box, sphere, grid, line, dot, triangle; the last box is mirrored (fx).
set background #303030

{ x 5 y -0.6 s 12 0.2 2 color #555555 } box::base
{ color #e05050 } box::red
{ x 1.5 color #50a0e0 } sphere::glass
{ x 3 color #50c050 } grid
{ x 4.5 y -0.5 color white } line
{ x 6 color orange } dot
{ x 7.5 color #e0c050 } triangle[0,0,0;1,0,0;0.5,1,0]
{ x 9 fx color violet } box
