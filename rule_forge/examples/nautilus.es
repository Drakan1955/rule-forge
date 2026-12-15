// Rule Forge - example by the author of the add-on (Drakan)
// Esempio dell'autore dell'addon (Drakan)
// =====================================================================
//  Nautilus di lame e fiori  -  script EisenScript per Structure Synth
//  Sei bracci a spirale conica, coperti di lame, con fiori ricorsivi
//  che si chiudono in boccioli, e un anello di colonne alla base.
//  Autore: Drakan
// =====================================================================

// ------ Fotocamera (vista frontale; regolare con il mouse se serve)
set translation [0 0 -20]
set rotation [1 0 0 0 1 0 0 0 1]
set pivot [0 0 0]
set scale 0.3

// ------ Impostazioni generali
set background #101820
set maxdepth 90          // limite globale di ricorsione
set maxobjects 20000     // rete di sicurezza sul numero di oggetti
set minsize 0.02         // i rami troppo piccoli si fermano da soli
set seed 7               // cambiare il numero per un'altra variante

// ------ Regola di partenza
r0

rule r0 {
   6 * { rz 60 } 1 * { color #ffb347 } braccio
   1 * { s 1.4 color white } sphere::lucida
   1 * { z -3 } base
}

// ------ Il braccio: due versioni della stessa regola, scelte a caso.
//  Quella con peso 5 aggiunge una lama, quella con peso 1 un fiore.
//  Tutte e due proseguono la spirale (rz 7 e ry 3 la avvolgono in 3D).
rule braccio w 5 {
   { x 0.9 rz 7 ry 3 s 0.975 hue 3 } braccio
   { s 0.9 0.35 0.35 } box
}

rule braccio w 1 {
   { x 0.9 rz 7 ry 3 s 0.975 hue 3 } braccio
   { s 0.9 0.35 0.35 } box
   3 * { rz 120 } 1 * { y 0.5 s 0.5 } fiore
}

// ------ Il fiore: quattro petali a croce
rule fiore {
   4 * { rz 90 } 1 * { rx 20 } petalo
}

// ------ Il petalo: catena di sfere che si rimpiccioliscono.
//  Dopo 6 livelli (md 6) la regola viene sostituita da "bocciolo".
rule petalo md 6 > bocciolo {
   { y 0.35 rx 12 s 0.9 hue 12 } petalo
   { s 0.35 } sphere
}

rule bocciolo {
   { s 0.5 color white } sphere::lucida
}

// ------ Anello di colonne alla base
rule base {
   36 * { rz 10 } 1 * { x 7 } colonna
}

rule colonna {
   8 * { z 0.5 s 0.97 hue 6 } 1 * { s 0.25 0.25 0.5 color #8899aa } box
}

// ------ Impostazioni del raytracer interno
set raytracer::shadows false
set raytracer::samples 6
set raytracer::ambient-occlusion-samples 2
set raytracer::phong [0.5,0.7,0.2]

// materiale per le sfere con etichetta "lucida"
set raytracer::lucida::reflection 0.35
set raytracer::lucida::phong [0.5,0.7,0.6]
