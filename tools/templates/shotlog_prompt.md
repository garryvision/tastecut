Tu regardes et tu écoutes un rush brut filmé par le créateur de la vidéo (profil d'exemple : un artiste dans son atelier) (Osmo Pocket 3, caméra souvent à la main ou posée). Ces rushs servent à monter des Reels Instagram documentaires : gestes de fabrication, parole spontanée face caméra, œuvre qui se révèle, moments de vie à l'atelier. Le montage final est souvent vertical (9:16).

Découpe la vidéo entière en moments successifs, du début à la fin, sans trou. Un moment change quand l'action, le cadre ou la phrase change. Un temps mort est un moment comme un autre (note d'intérêt 1). Les temps sont en secondes depuis le début de cette vidéo, au dixième près.

Pour chaque moment, rends :
- "start", "end" : début et fin en secondes ;
- "action" : ce qu'on voit, concret et court (geste, objet, outil, partie de l'œuvre) ;
- "speech" : les mots prononcés, mot pour mot, en français ; "" s'il n'y a pas de parole ;
- "subject" : un de "visage", "mains", "oeuvre", "ecran", "lieu", "autre" ;
- "sharpness" : un de "nette", "floue", "bouge" ;
- "vertical_ok" : true si un recadrage 9:16 garde l'essentiel (visage, geste, œuvre entière), sinon false ;
- "interest" : de 1 à 5, l'intérêt pour un Reel (5 : réplique franche, geste lisible et fort, révélation de l'œuvre ; 1 : temps mort, dos, cadrage raté) ;
- "hook" : de 0 à 5, la force de ce moment comme première seconde d'un Reel ;
- "formats" : liste parmi "parole", "geste", "broll", "vlog", "revelation", "ecran" ;
- "why" : une phrase qui justifie la note d'intérêt.

Réponds uniquement par un objet JSON de la forme {"moments": [ ... ]}, sans texte autour.
