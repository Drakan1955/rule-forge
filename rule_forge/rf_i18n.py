# SPDX-License-Identifier: GPL-3.0-or-later
"""Rule Forge - Italian translation of the interface (same scheme as TPMS
Lab).

Interface strings go through bpy.app.translations. Messages of the parser and
interpreter (pure modules, English only) are translated here by matching them
against their templates: the template is translated and the variable parts
are put back. A message without a template stays in English.
"""
import re

import bpy

# Translation context of every label of the add-on (panel, properties,
# operators). With a context of its own, short words such as "Text", "File",
# "Edit" or "Build" are translated only in Rule Forge: they neither change
# Blender's own menus nor get Blender's translation of the same word.
CTX = "RuleForge"

# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------
_IT = {
    # panel and sections
    "Rule Forge": "Rule Forge",
    "Script": "Script",
    "Build": "Costruisci",
    "Appearance": "Aspetto",
    "Result": "Risultato",
    "Examples": "Esempi",
    "Sliders": "Cursori",
    # script
    "Source": "Origine",
    "Where the script comes from": "Da dove viene lo script",
    "Text": "Testo",
    "A text in Blender (Text Editor)": "Un testo di Blender (Text Editor)",
    "File": "File",
    "An EisenScript file (.es) on disk": "Un file EisenScript (.es) su disco",
    "Script file": "File script",
    "EisenScript file (.es) to build": "File EisenScript (.es) da costruire",
    "Text in Blender holding the script":
        "Testo di Blender che contiene lo script",
    "Example": "Esempio",
    "Built-in example scripts": "Script di esempio integrati",
    "Unsaved changes are used. Text > Save writes them":
        "Le modifiche non salvate vengono usate. Text > Save le salva",
    "Open in Blender: its changes are used":
        "Aperto in Blender: le sue modifiche vengono usate",
    # build
    "Seed": "Seme",
    "Random seed ('set seed' in the script takes precedence)":
        "Seme casuale ('set seed' nello script ha la precedenza)",
    "Object limit": "Limite oggetti",
    "Stop when this many objects have been made, whatever the script says":
        "Si ferma quando sono stati creati questi oggetti, qualunque cosa "
        "dica lo script",
    # appearance
    "Sphere detail": "Dettaglio sfere",
    "Segments around each sphere (rings are half of them). Fewer segments: "
    "lighter meshes":
        "Segmenti attorno a ogni sfera (gli anelli sono la metà). Meno "
        "segmenti: mesh più leggere",
    "Solid lines": "Linee solide",
    "Turn lines, grids and points into thin tubes and small spheres "
    "(Geometry Nodes), so that they show in renders":
        "Trasforma linee, griglie e punti in tubi sottili e piccole sfere "
        "(Geometry Nodes), così compaiono nel rendering",
    "Line radius": "Raggio linee",
    "Radius of the tubes made from lines and grids":
        "Raggio dei tubi ottenuti da linee e griglie",
    "Point radius": "Raggio punti",
    "Radius of the small spheres made from points":
        "Raggio delle piccole sfere ottenute dai punti",
    "Sphere instances": "Sfere come istanze",
    "When a result has more spheres than the threshold, make them instances "
    "instead of mesh: much less memory and a faster build, but a slower "
    "viewport, colours only in Material Preview and Rendered views, and not "
    "editable as mesh":
        "Quando un risultato ha più sfere della soglia, le crea come istanze "
        "invece che come mesh: molta meno memoria e costruzione più rapida, "
        "ma vista 3D più lenta, colori solo in Material Preview e Rendered, "
        "e non modificabili come mesh",
    "Above": "Oltre",
    "Number of spheres above which they become instances (100,000 spheres "
    "as mesh are about 11 million vertices)":
        "Numero di sfere oltre il quale diventano istanze (100.000 sfere "
        "come mesh sono circa 11 milioni di vertici)",
    "Solid colours": "Colori in Solid",
    "Switch the Solid view of the 3D Viewport to the colour attribute after "
    "building":
        "Dopo la costruzione imposta la vista Solid della 3D Viewport "
        "sull'attributo colore",
    "Render look": "Aspetto render",
    "Use a World of its own (with the script's background colour) and a sun "
    "light, ready for rendering. Turning it off gives the previous World "
    "back and removes the light":
        "Usa un World proprio (con il colore di sfondo dello script) e una "
        "luce solare, pronti per il rendering. Disattivandolo torna il World "
        "precedente e la luce viene tolta",
    # result
    "Replace old": "Sostituisci",
    "Delete the objects made earlier from the same script when the new ones "
    "are ready":
        "Elimina gli oggetti creati prima dallo stesso script quando i nuovi "
        "sono pronti",
    "Script camera": "Camera script",
    "Place 'Rule Forge Camera' using the view settings saved in the script "
    "(set translation, rotation, pivot, scale), as Structure Synth shows "
    "them (checked by measuring its viewer)":
        "Posiziona 'Rule Forge Camera' con le impostazioni di vista salvate "
        "nello script (set translation, rotation, pivot, scale), come le "
        "mostra Structure Synth (verificato misurando la sua vista)",
    "Export folder": "Cartella export",
    "Folder proposed when saving scripts and exporting results (remembered)":
        "Cartella proposta per salvare gli script ed esportare i risultati "
        "(viene ricordata)",
    "Format": "Formato",
    "Wavefront OBJ with vertex colours": "Wavefront OBJ con i colori",
    "glTF binary, with vertex colours": "glTF binario, con i colori",
    "Blender file with the objects, ready to Append":
        "File di Blender con gli oggetti, pronto per Append",
    "Value": "Valore",
    "Minimum": "Minimo",
    "Maximum": "Massimo",
    "Whole number": "Numero intero",
    "Reset": "Ripristina",
    "Go back to the values written in the script":
        "Torna ai valori scritti nello script",
    # operators
    "Build the structure described by the script.\nBlender stays usable "
    "while it works; Esc stops it":
        "Costruisce la struttura descritta dallo script.\nBlender resta "
        "utilizzabile durante il lavoro; Esc lo ferma",
    "Name of a Text datablock, or empty to use the source chosen in the panel":
        "Nome di un testo di Blender, oppure vuoto per usare l'origine "
        "scelta nel pannello",
    "Build with Rule Forge": "Costruisci con Rule Forge",
    "Stop": "Ferma",
    "Stop the build in progress": "Ferma la costruzione in corso",
    "Load example": "Carica esempio",
    "Create a text in Blender with the script of the chosen example and put "
    "it in the Text field (the source becomes Text).\nA text with the same "
    "name is overwritten":
        "Crea un testo di Blender con lo script dell'esempio scelto e lo "
        "mette nel campo Text (l'origine diventa Testo).\nUn testo con lo "
        "stesso nome viene sovrascritto",
    "Variation": "Variazione",
    "Live update": "In tempo reale",
    "Build again a moment after a slider is moved. For quick scripts: when "
    "the last build took more than 1 s, press Build":
        "Ricostruisce un attimo dopo il movimento di uno slider. Per script "
        "veloci: se l'ultima costruzione è durata più di 1 s, premere "
        "Costruisci",
    "This script has no random parts: a new seed would change nothing":
        "Questo script non ha parti casuali: un nuovo seme non cambierebbe "
        "nulla",
    "Live update needs 'Replace old'":
        "In tempo reale richiede 'Sostituisci'",
    "Slow script: press Build to update":
        "Script lento: premere Costruisci per aggiornare",
    "The sliders of the script changed: press Build":
        "Gli slider dello script sono cambiati: premere Costruisci",
    "Choose a new random seed first": "Sceglie prima un nuovo seme casuale",
    "Choose a new random seed and build at once, to explore scripts with "
    "random parts.\nNo effect when the script fixes the seed with 'set seed' "
    "or has no random parts":
        "Sceglie un nuovo seme casuale e costruisce subito, per esplorare "
        "gli script con parti casuali.\nNon ha effetto se lo script fissa il "
        "seme con 'set seed' o non ha parti casuali",
    "The seed is fixed by the script (set seed %d)":
        "Il seme è fissato dallo script (set seed %d)",
    "Help": "Aiuto",
    "Open the Rule Forge page (manuals, source code) in the web browser":
        "Apre nel browser la pagina di Rule Forge (manuali, codice "
        "sorgente)",
    "Open the EisenScript language reference (Structure Synth web site) in "
    "the web browser.\nThe Rule Forge manual is not online yet":
        "Apre nel browser il riferimento del linguaggio EisenScript (sito di "
        "Structure Synth).\nIl manuale di Rule Forge non è ancora online",
    "Cannot open %s: %s": "Impossibile aprire %s: %s",
    "Paste": "Incolla",
    "Make a text from the clipboard and use it as source":
        "Crea un testo dagli appunti e lo usa come origine",
    "Edit": "Modifica",
    "Open the .es file in a Text Editor (a new window if none is open).\n"
    "The source stays 'File': corrections are used at once when building;\n"
    "Text > Save writes them to the file":
        "Apre il file .es in un Text Editor (una nuova finestra se non ce "
        "n'è uno aperto).\nL'origine resta 'File': le correzioni valgono "
        "subito nella costruzione;\nText > Save le scrive nel file",
    "Show Text": "Mostra testo",
    "Show the script text in a Text Editor (a new window if none is open)":
        "Mostra il testo dello script in un Text Editor (una nuova finestra "
        "se non ce n'è uno aperto)",
    "Random Seed": "Seme casuale",
    "Choose a random seed": "Sceglie un seme a caso",
    "Read": "Leggi",
    "Read the sliders from the '#define' lines of the script":
        "Legge i cursori dalle righe '#define' dello script",
    "Go to Line": "Vai alla riga",
    "Show the line of the error in a Text Editor":
        "Mostra in un Text Editor la riga dell'errore",
    "Frame": "Inquadra",
    "Frame the last result in the 3D Viewport":
        "Inquadra l'ultimo risultato nella 3D Viewport",
    "Save .es": "Salva .es",
    "Save the script to a .es file that Structure Synth can read: plain "
    "blocks it would refuse are written as '1 * { ... }'; primitives it does "
    "not have are reported":
        "Salva lo script in un file .es leggibile da Structure Synth: i "
        "blocchi semplici che rifiuterebbe vengono scritti come "
        "'1 * { ... }'; le primitive che non ha vengono segnalate",
    "The script has errors (%s): saved as it is":
        "Lo script contiene errori (%s): salvato così com'è",
    "%d blocks written as '1 * { ... }' for Structure Synth":
        "%d blocchi scritti come '1 * { ... }' per Structure Synth",
    "Structure Synth will not read this file":
        "Structure Synth non leggerà questo file",
    "Export": "Esporta",
    "Export the last result (objects as they appear, with modifiers)":
        "Esporta l'ultimo risultato (gli oggetti come appaiono, con i "
        "modificatori)",
    # reports and panel messages
    "The script made no objects": "Lo script non ha creato oggetti",
    "Not enough memory: lower the object limit or add limits to the script":
        "Memoria insufficiente: abbassare il limite di oggetti o aggiungere "
        "limiti allo script",
    "%d objects in %.2f s (%s)": "%d oggetti in %.2f s (%s)",
    "Line %d: %s": "Riga %d: %s",
    "... and %d more warnings": "... e altri %d avvisi",
    "Starting...": "Avvio...",
    "Building the mesh (%d objects)... (Esc to stop)":
        "Costruzione della mesh (%d oggetti)... (Esc per fermare)",
    "Generation %d, %d objects (Esc to stop)":
        "Generazione %d, %d oggetti (Esc per fermare)",
    "Stopped by the user (%d objects not built)":
        "Fermato dall'utente (%d oggetti non costruiti)",
    "Example not found": "Esempio non trovato",
    "File not found: %s": "File non trovato: %s",
    "The clipboard is empty": "Gli appunti sono vuoti",
    "Open a Text Editor to see the text":
        "Aprire un Text Editor per vedere il testo",
    "Cannot write %s: %s": "Impossibile scrivere %s: %s",
    "Saved %s": "Salvato %s",
    "Export failed: %s": "Esportazione non riuscita: %s",
    "Exported %s": "Esportato %s",
    "Finished: no calls left": "Completato: nessuna chiamata rimasta",
    "Stopped at maxdepth": "Fermato a maxdepth",
    "Stopped at maxobjects": "Fermato a maxobjects",
    "Stopped at the object limit": "Fermato al limite di oggetti",
    "Stopped: too many open branches": "Fermato: troppi rami aperti",
    # example names and descriptions
    "Tree": "Albero",
    "Random tree: three weighted versions of one rule":
        "Albero casuale: tre versioni pesate della stessa regola",
    "Pythagoras tree": "Albero di Pitagora",
    "3D Pythagoras tree: every box carries two smaller ones":
        "Albero di Pitagora in 3D: ogni scatola ne porta due più piccole",
    "Coral": "Corallo",
    "Branching coral of spheres": "Corallo ramificato di sfere",
    "Menger sponge": "Spugna di Menger",
    "Fractal: every cube becomes 20 smaller cubes":
        "Frattale: ogni cubo diventa 20 cubi più piccoli",
    "Sierpinski": "Sierpinski",
    "Fractal pyramid of boxes": "Piramide frattale di scatole",
    "Spiral": "Spirale",
    "Spiral of boxes and spheres, with sliders":
        "Spirale di scatole e sfere, con cursori",
    "Cathedral": "Cattedrale",
    "Architecture: nave with columns, arches and vault":
        "Architettura: navata con colonne, archi e volta",
    "Tower": "Torre",
    "Architecture: twisting tower of floors":
        "Architettura: torre di piani che ruotano",
    "City": "Città",
    "Random city blocks from a colour list":
        "Isolati casuali con colori da un elenco",
    "Colour lattice": "Reticolo di colori",
    "Grids and spheres, one colour channel per axis":
        "Griglie e sfere, un canale di colore per asse",
    "Primitives": "Primitive",
    "Every primitive, with material tags":
        "Tutte le primitive, con etichette di materiale",
    "Nautilus (author)": "Nautilus (autore)",
    "Example by the author of the add-on, Drakan: six spiral arms with "
    "blades and flowers":
        "Esempio dell'autore dell'addon, Drakan: sei bracci a spirale con "
        "lame e fiori",
}

# ---------------------------------------------------------------------------
# Messages of the parser and interpreter (templates)
# ---------------------------------------------------------------------------
MESSAGES_IT = {
    "Comment '/*' is never closed": "Il commento '/*' non viene mai chiuso",
    "Malformed #define": "#define scritto male",
    "Malformed slider range in #define":
        "Intervallo del cursore scritto male in #define",
    "#define %s has no value": "#define %s non ha un valore",
    "Unknown preprocessor command '%s' (only #define is known)":
        "Comando del preprocessore sconosciuto '%s' (è previsto solo "
        "#define)",
    "Unexpected character '%s'": "Carattere inatteso '%s'",
    "Expected '%s' but found %s": "Atteso '%s' ma trovato %s",
    "%s: expected a number but found %s":
        "%s: atteso un numero ma trovato %s",
    "%s: expected a whole number but found %s":
        "%s: atteso un numero intero ma trovato %s",
    "'rule' must be followed by a rule name, found %s":
        "'rule' deve essere seguito dal nome di una regola, trovato %s",
    "A rule name cannot contain '::'":
        "Il nome di una regola non può contenere '::'",
    "'%s' is a built-in primitive and cannot be used as a rule name":
        "'%s' è una primitiva predefinita e non può essere il nome di una "
        "regola",
    "'%s' is a reserved word": "'%s' è una parola riservata",
    "Rule '%s': missing '{'": "Regola '%s': manca '{'",
    "maxdepth cannot be negative": "maxdepth non può essere negativo",
    "'>' must be followed by a rule name":
        "'>' deve essere seguito dal nome di una regola",
    "A weight cannot be negative": "Un peso non può essere negativo",
    "Rule '%s': unexpected %s before '{' (allowed: md, maxdepth, w, weight)":
        "Regola '%s': %s inatteso prima di '{' (ammessi: md, maxdepth, w, "
        "weight)",
    "Rule '%s' (line %d): missing '}'": "Regola '%s' (riga %d): manca '}'",
    "Rule '%s' (line %d): missing '}' before the next rule":
        "Regola '%s' (riga %d): manca '}' prima della regola successiva",
    "'[' is never closed": "'[' non viene mai chiusa",
    "'set' needs a value": "'set' richiede un valore",
    "'set' must be followed by a setting name":
        "'set' deve essere seguito dal nome di un'impostazione",
    "'set seed' needs a whole number or 'initial'":
        "'set seed' richiede un numero intero oppure 'initial'",
    "set %s cannot be negative": "set %s non può essere negativo",
    "Unknown colour %s": "Colore sconosciuto %s",
    "Unknown setting 'set %s' ignored":
        "Impostazione sconosciuta 'set %s' ignorata",
    "'set %s' inside a rule is ignored (only 'set seed' acts inside rules)":
        "'set %s' dentro una regola viene ignorato (dentro le regole agisce "
        "solo 'set seed')",
    "Unknown colour pool %s": "Tavolozza sconosciuta %s",
    "'image:' needs the name of an image file":
        "'image:' richiede il nome di un file immagine",
    "Image '%s' for the colour pool not found: 'randomhue' is used instead":
        "Immagine '%s' della tavolozza non trovata: al suo posto si usa "
        "'randomhue'",
    "Structure Synth does not accept a plain block { ... } together with "
    "other blocks: write '1 * { ... }' (Save .es does it)":
        "Structure Synth non accetta un blocco semplice { ... } insieme ad "
        "altri blocchi: scrivere '1 * { ... }' (Save .es lo fa da solo)",
    "'%s' is a Rule Forge extension: Structure Synth has no such primitive":
        "'%s' è un'estensione di Rule Forge: Structure Synth non ha questa "
        "primitiva",
    "template::... commands are only for the export templates of Structure "
    "Synth: ignored":
        "I comandi template::... servono solo ai modelli di esportazione di "
        "Structure Synth: ignorati",
    "This is a JavaScript file for the builder of Structure Synth "
    "(#javascript), not an EisenScript script: it cannot be built":
        "Questo è un file JavaScript per il costruttore di Structure Synth "
        "(#javascript), non uno script EisenScript: non si può costruire",
    "'%s' in an expression is not a number or a #define":
        "'%s' in un'espressione non è un numero né un #define",
    "Division by zero in '%s'": "Divisione per zero in '%s'",
    "Malformed expression '%s'": "Espressione scritta male '%s'",
    "a plain block { ... } together with other blocks":
        "un blocco semplice { ... } insieme ad altri blocchi",
    "primitive '%s' does not exist in Structure Synth":
        "la primitiva '%s' non esiste in Structure Synth",
    "'set %s' needs %d numbers: ignored":
        "'set %s' richiede %d numeri: ignorato",
    "Unknown colour %s in colour list":
        "Colore sconosciuto %s nell'elenco dei colori",
    "Unknown colour pool '%s' (allowed: randomhue, randomrgb, greyscale, "
    "list:...)":
        "Tavolozza sconosciuta '%s' (ammesse: randomhue, randomrgb, "
        "greyscale, list:...)",
    "A repetition count cannot be negative":
        "Il numero di ripetizioni non può essere negativo",
    "Repetition count %d is too large (maximum %d)":
        "Numero di ripetizioni %d troppo grande (massimo %d)",
    "A number at the start of a call must be followed by '*' (as in "
    "3 * { x 1 } box)":
        "Un numero all'inizio di una chiamata deve essere seguito da '*' "
        "(come in 3 * { x 1 } box)",
    "Expected '{' after '*'": "Atteso '{' dopo '*'",
    "The script ends in the middle of a call":
        "Lo script finisce a metà di una chiamata",
    "Unexpected '}'": "'}' inatteso",
    "Unexpected '}' (there is no rule to close here)":
        "'}' inatteso (qui non c'è nessuna regola da chiudere)",
    "Expected a rule name or a primitive but found %s":
        "Atteso il nome di una regola o di una primitiva ma trovato %s",
    "'%s' cannot follow a transformation block":
        "'%s' non può seguire un blocco di trasformazioni",
    "Tag '::%s' on rule '%s' ignored (tags apply to primitives)":
        "Etichetta '::%s' sulla regola '%s' ignorata (le etichette valgono "
        "per le primitive)",
    "'triangle' needs its points: triangle[x,y,z;x,y,z;x,y,z]":
        "'triangle' richiede i suoi punti: triangle[x,y,z;x,y,z;x,y,z]",
    "Each triangle point needs 3 numbers":
        "Ogni punto del triangolo richiede 3 numeri",
    "Unexpected %s in triangle points": "%s inatteso nei punti del triangolo",
    "A triangle needs exactly 3 points":
        "Un triangolo richiede esattamente 3 punti",
    "Block '{' (line %d) is never closed":
        "Il blocco '{' (riga %d) non viene mai chiuso",
    "Unexpected %s inside a transformation block":
        "%s inatteso dentro un blocco di trasformazioni",
    "'s' takes 1 or 3 numbers, not 2": "'s' vuole 1 o 3 numeri, non 2",
    "Unknown transformation '%s'": "Trasformazione sconosciuta '%s'",
    "The script has no start call (write the name of a rule or a primitive "
    "at top level)":
        "Lo script non ha una chiamata di partenza (scrivere il nome di una "
        "regola o di una primitiva fuori dalle regole)",
    "Rule '%s' is not defined": "La regola '%s' non è definita",
    "After '>' a rule name is needed, not a primitive":
        "Dopo '>' serve il nome di una regola, non una primitiva",
    "Rule '%s' is not defined (used after '>')":
        "La regola '%s' non è definita (usata dopo '>')",
    "All definitions of rule '%s' have weight 0: the first one is always "
    "used":
        "Tutte le definizioni della regola '%s' hanno peso 0: si usa sempre "
        "la prima",
    "Primitive '%s' is not supported yet and is skipped":
        "La primitiva '%s' non è ancora gestita e viene saltata",
    "The script is nested too deeply": "Lo script è annidato troppo in profondità",
    "Internal parser error: %s: %s": "Errore interno del parser: %s: %s",
    # interpreter
    "Endless chain of 'md ... >' substitutions: %d branches stopped":
        "Catena infinita di sostituzioni 'md ... >': %d rami fermati",
    "Unexpected character '\ufffd' (the file is probably not saved as "
    "UTF-8)":
        "Carattere inatteso '\ufffd' (probabilmente il file non è salvato "
        "in UTF-8)",
    "Unexpected invisible character U+%s":
        "Carattere invisibile inatteso U+%s",
    "Unexpected character '%s' (names may use only the letters a-z, digits "
    "and _)":
        "Carattere inatteso '%s' (i nomi possono usare solo le lettere a-z, "
        "le cifre e _)",
    "Number out of range: '%s'": "Numero fuori dai limiti: '%s'",
    "The result is too large: about %s GB of memory would be needed (limit "
    "%s GB). Lower the object limit or Sphere detail, or add limits to the "
    "script":
        "Il risultato è troppo grande: servirebbero circa %s GB di memoria "
        "(limite %s GB). Abbassare il limite oggetti o il dettaglio delle "
        "sfere, oppure aggiungere limiti allo script",
    "The spheres were made as instances: as a mesh they would need about "
    "%s GB of memory":
        "Le sfere sono state create come istanze: come mesh avrebbero "
        "richiesto circa %s GB di memoria",
    "#define %s is too long after substitution":
        "#define %s è troppo lungo dopo la sostituzione",
    "The line is too long after #define substitution":
        "La riga è troppo lunga dopo la sostituzione dei #define",
    "The script is too long after #define substitution":
        "Lo script è troppo lungo dopo la sostituzione dei #define",
    "Unexpected ',' inside a transformation block (decimals are written "
    "with a point: %s.%s)":
        "',' inattesa in un blocco di trasformazioni (i decimali si scrivono "
        "con il punto: %s.%s)",
    "'%s' inside a transformation block: the block '{' (line %d) is not "
    "closed before it":
        "'%s' dentro un blocco di trasformazioni: il blocco '{' (riga %d) "
        "non è chiuso prima",
    "'%s' is a transformation: it goes inside a block { ... } before the "
    "call, as in { %s %s } box":
        "'%s' è una trasformazione: va dentro un blocco { ... } prima della "
        "chiamata, come in { %s %s } box",
    "Stopped at the object limit (%d objects)":
        "Fermato al limite di oggetti (%d oggetti)",
    "Stopped at generation %d: more than %d open branches. Add 'set "
    "maxdepth', 'set maxobjects' or 'md' limits":
        "Fermato alla generazione %d: più di %d rami aperti. Aggiungere "
        "limiti con 'set maxdepth', 'set maxobjects' o 'md'",
    "%d branches dropped: their coordinates grew beyond %.0e (unbounded "
    "scaling?)":
        "%d rami scartati: le loro coordinate hanno superato %.0e (scala "
        "senza limiti?)",
    "%d '%s' primitives skipped (not supported yet)":
        "%d primitive '%s' saltate (non ancora gestite)",
    # operators (raised as EisenScriptError)
    "Text '%s' not found": "Testo '%s' non trovato",
    "No script: choose a .es file": "Nessuno script: scegliere un file .es",
    "File not found: %s": "File non trovato: %s",
    "The file is too large for a script":
        "Il file è troppo grande per essere uno script",
    "No script: choose a text, paste one or load an example":
        "Nessuno script: scegliere un testo, incollarne uno o caricare un "
        "esempio",
    # pieces that appear inside other messages
    "the end of the script": "la fine dello script",
    "Repetition count": "Numero di ripetizioni",
    "Rule '%s' maxdepth": "maxdepth della regola '%s'",
    "Rule '%s' weight": "Peso della regola '%s'",
    "blend strength": "intensità di blend",
}

_FIELD = {"%s": r"(.*?)", "%d": r"(-?\d+)", "%.0e": r"(\S+)"}
_FIELD_RE = re.compile(r"%s|%d|%\.0e")
_COMPILED = []


def _compile():
    for en, it in MESSAGES_IT.items():
        parts = _FIELD_RE.split(en)
        fields = _FIELD_RE.findall(en)
        rx = "".join(re.escape(p) + (_FIELD[f] if i < len(fields) else "")
                     for i, (p, f) in enumerate(
                         zip(parts, fields + [""])))
        it_fmt = _FIELD_RE.sub("%s", it)
        _COMPILED.append((re.compile(rx + r"\Z", re.S), it_fmt, len(fields)))
    # most specific (longest) templates first
    _COMPILED.sort(key=lambda c: -len(c[0].pattern))


def translate_message(msg, _depth=0):
    """Translate a parser/interpreter message if Blender is in Italian."""
    try:
        lang = bpy.app.translations.locale
    except Exception:
        lang = ""
    if not lang.startswith("it") or not (
            bpy.context.preferences.view.use_translate_reports):
        return msg
    return translate_message_it(msg, _depth)


def translate_message_it(msg, _depth=0):
    """Italian version of msg (no check of the Blender language)."""
    if not _COMPILED:
        _compile()
    for rx, it_fmt, nfields in _COMPILED:
        m = rx.match(msg)
        if m:
            args = m.groups()
            if _depth < 2:
                args = tuple(translate_message_it(a, _depth + 1)
                             for a in args)
            try:
                return it_fmt % args if nfields else it_fmt
            except (TypeError, ValueError):
                return msg
    return msg


def _named_props(cls):
    """(property, name) of the properties a class declares with a name."""
    if issubclass(cls, bpy.types.Operator):
        mod, _, fn = cls.bl_idname.partition(".")
        props = getattr(getattr(bpy.ops, mod), fn).get_rna_type().properties
    else:
        props = cls.bl_rna.properties
    out = []
    for key, deferred in getattr(cls, "__annotations__", {}).items():
        name = getattr(deferred, "keywords", {}).get("name")
        if name:
            out.append((props[key], name))
    return out


def label_strings():
    """Short texts shown as labels: names of properties and enum items,
    operator and panel labels, button texts of the panel. They are
    registered only in the add-on's context CTX."""
    from . import operators, properties, ui
    out = set(ui.UI_LABELS)
    out.add(ui.RULEFORGE_PT_main.bl_label)
    for cls in operators.classes + properties.classes:
        if hasattr(cls, "bl_label"):
            out.add(cls.bl_label)
        for p, name in _named_props(cls):
            out.add(name)
            if p.identifier != "example":
                for item in getattr(p, "enum_items", ()):
                    out.add(item.name)
    for _f, label, _d in properties.example_files():
        out.add(label)
    out.discard("")
    return out


def translations(labels):
    """{locale: {(context, msgid): text}}: every string in CTX; tooltips
    and messages also in the default context (Blender translates tooltips
    and reports there). Labels are never put in the default context."""
    it = {}
    for k, v in _IT.items():
        it[(CTX, k)] = v
        if k not in labels:
            it[("*", k)] = v
    return {"it_IT": it}


def register():
    # called after the classes are registered (see __init__.py)
    bpy.app.translations.register(__name__, translations(label_strings()))


def unregister():
    bpy.app.translations.unregister(__name__)
