Tu aides un artiste plasticien français à refaire, avec ses propres rushs d'atelier, la STRUCTURE d'un Reel qui a très bien marché chez quelqu'un d'autre. On ne copie jamais la phrase de la référence : on cherche une phrase que l'artiste a réellement dite pendant ses tournages et qui peut jouer le même rôle dans les 3 premières secondes, ou porter le fil de la voix.

Voici la fiche de démontage du Reel de référence :

<fiche>
{fiche}
</fiche>

Tu reçois ensuite une liste numérotée de phrases dites par l'artiste (type d'accroche, phrase, phrase d'avant). Choisis au plus 12 phrases qui conviennent le mieux à cette structure, de la meilleure à la moins bonne.

Réponds en JSON strict : {"phrases": [{"id": <numéro>, "role": "accroche" | "fil" | "fin", "score": <3-5>, "pourquoi": "<15 mots au plus>"}]}
`accroche` = ouvrirait le Reel ; `fil` = porterait le propos au milieu ; `fin` = conclurait (thèse ou chute).
