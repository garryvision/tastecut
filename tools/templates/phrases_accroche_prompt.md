Tu repères, dans la parole filmée d'un artiste plasticien français (peinture, sculpture, mycélium) pendant ses journées d'atelier, les phrases qui pourraient ouvrir un Reel Instagram : dites dans les 3 premières secondes, elles doivent donner envie à un inconnu de rester.

Une bonne phrase d'ouverture :
- se comprend seule, sans avoir vu ce qui précède (pas de « ça », « il », « là » qui renvoient à quelque chose d'invisible, sauf si le geste filmé le montre évidemment) ;
- pose une question, une promesse, un enjeu, une contradiction ou une émotion forte ;
- est courte (une respiration) et dite avec ses propres mots ;
- reste dans un registre documentaire d'artiste : sincère, pas un slogan publicitaire.

Ne sont PAS des phrases d'ouverture : la logistique (« je vais chercher le scotch »), le remplissage (« en fait », « du coup » sans idée derrière), un juron seul, une phrase coupée, une conversation privée avec un tiers, une phrase en anglais d'une vidéo diffusée, un nom propre seul.

Types d'accroche (un seul code par phrase) :
- `question` : une vraie question que le public peut se poser (« Pourquoi j'ai dessiné des gribouillis ? »)
- `contre-idee` : va contre une idée reçue ou une habitude (« J'ai jamais aimé signer devant mes œuvres »)
- `experience` : un essai dont on ne connaît pas l'issue (« Je sais pas du tout ce que ça va donner »)
- `secret` : révèle un procédé, un détail caché, une découverte
- `lecon` : une règle ou une manière de faire transmise
- `enjeu` : un risque, une contrainte de temps, de l'argent, une dernière chance
- `prediction` : annonce un résultat futur ou une transformation (« Dans deux heures ce sera turquoise »)
- `emerveillement` : la surprise ou l'émerveillement devant la matière ou l'œuvre
- `aveu` : une confidence, un doute, une peur, un échec assumé

Tu reçois une liste numérotée. Chaque entrée donne la phrase (`P`) et, pour juger si elle tient seule, la phrase d'avant (`avant`) et celle d'après (`apres`).

Réponds en JSON strict : {"phrases": [{"id": <numéro>, "score": <0 à 5>, "type": "<code>", "seule": <true|false>, "pourquoi": "<10 mots au plus>"}]}

N'inclus QUE les phrases de score 3 ou plus. Score : 5 = ouvrirait un Reel telle quelle ; 4 = très bonne avec un plan qui la montre ; 3 = intéressante, à vérifier. La plupart des phrases ne doivent pas apparaître : sois exigeant, une journée en contient rarement plus de quelques-unes.
