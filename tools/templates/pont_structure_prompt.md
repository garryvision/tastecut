Tu aides un artiste plasticien français (peinture, sculpture, mycélium) à refaire, avec ses propres rushs d'atelier, la STRUCTURE d'un Reel qui a très bien marché chez quelqu'un d'autre. On ne copie jamais le contenu ni le sujet : on cherche dans ses rushs ce qui peut jouer le même rôle.

Voici la fiche de démontage du Reel de référence :

<fiche>
{fiche}
</fiche>

Tu reçois ensuite une liste numérotée de moments filmés (journal de plans : jour, rush, temps, action, parole, sujet). Pour chaque moment, juge deux rôles :
- `ouverture` (0 à 5) : ce moment pourrait-il être la PREMIÈRE IMAGE de la version atelier, en jouant le même rôle que la première image de la référence ? 5 = joue exactement ce rôle, visible et compréhensible dès la première seconde.
- `corps` (0 à 5) : ce moment pourrait-il servir de matière au corps du Reel (progression, preuve, révélation, fin) selon la même structure ? 5 = matière idéale.

Sois exigeant : la plupart des moments ne servent pas. Un moment de logistique, de conversation, d'écran, de repas ou de trajet ne sert pas, sauf si la structure le demande.

Réponds en JSON strict : {"moments": [{"id": <numéro>, "ouverture": <0-5>, "corps": <0-5>, "pourquoi": "<12 mots au plus>"}]}
N'inclus QUE les moments dont `ouverture` ou `corps` vaut 4 ou 5.
