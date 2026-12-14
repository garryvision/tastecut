# tastecut : guide de démarrage

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/hero-fr-dark.svg">
  <img alt="tastecut, un monteur IA qui apprend ton goût : une journée de rushes devient une vidéo verticale sous-titrée, et ta remarque devient une règle, puis un contrôle" src="docs/diagrams/hero-fr-light.svg">
</picture>

Un monteur IA qui apprend ton goût à partir de tes retours. Ce guide t'emmène de l'installation à ta première vidéo montée, en une heure environ. Si tu le veux, la chaîne va jusqu'au bout : les versions que tu valides partent sur Instagram en Reels d'essai, même Mac éteint, et leurs statistiques reviennent chaque jour dire quelles ouvertures, quels formats et quelles musiques ont retenu le public.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/overview-fr-dark.svg">
  <img alt="tastecut d'un coup d'œil : deux entrées, une usine de nuit, le montage, deux contrôles, ta revue, et deux boucles qui apprennent, de toi et de ton public" src="docs/diagrams/overview-fr-light.svg">
</picture>

## Ce que le système sait faire

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/capabilities-fr-dark.svg">
  <img alt="Ce dont tastecut part, deux entrées, et ce qu'il sait faire, en douze familles" src="docs/diagrams/capabilities-fr-light.svg">
</picture>

- **Regarder une journée de rushes sans les abîmer** : planches du jour, proxys légers pour ne jamais faire lire la 4K à l'agent (chaque note renvoie à la seconde exacte du fichier 4K), courbe de mouvement de chaque rush pour trouver l'action sans ouvrir une image, repérage des plans d'illustration, et recherche dans tes rushes avec des mots (« le moment où je soulève la toile »), en local.
- **Entendre ce qui est dit** : détection de la voix d'abord, Whisper seulement sur la parole (sinon il invente du texte sur le silence et la musique), mots horodatés, ton vocabulaire appris (chaque erreur signalée est corrigée pour toujours), ratés de parole repérés, musique séparée de la voix.
- **Partir de ta vision et de ce qui marche** : tes références (vidéos, images) et ce que tu veux, en quelques mots de vibes ou en texte explicatif, gardés dans `profile/VISION.md` et lus avant chaque brief ; la veille dans ta niche et autour, par l'API Meta ; des Reels de référence démontés plan par plan puis reliés à tes propres rushes ; les phrases-accroches dites pendant le tournage ; un catalogue de tes rushes et une réserve des meilleurs moments pas encore utilisés.
- **Décider quoi monter** : des types de vidéos déclenchés par ce qui a été filmé (14 dans le profil d'exemple), les chapitres de la journée, une fiche de faits vérifiée par le lint, un brief d'une page par vidéo.
- **Choisir et cadrer** : tableau des plans retenus et rejetés avec leurs raisons, extraits tirés de la 4K pour qu'un recadrage vertical reste net, recadrage 9:16 proposé plan par plan, déclinaison verticale automatique d'un montage horizontal, accélérés tirés directement de la 4K, analyse et stabilisation des plans à la main.
- **Monter** : sous-titres mot à mot, coupes en L et en J, fondus, zooms très lents, cartes de citation, légendes de carnet, titres, mots chocs, images incrustées, cadre, brûlures de pellicule, et plusieurs mises en page verticales.
- **Étalonner** : correction mesurée par séance, look (roues, grain, LUT), conversion des rushes log (D-Log M et autres) avec le LUT officiel, et tes propres LUT.
- **Travailler le son** : niveaux, enveloppes et fondus par plan, voix isolée du vent ou de la route, chaque voix et ambiance mise au même niveau, master à −14 LUFS en deux passes, chaîne voix, mode discret, rapports de son et sauts de niveau aux coupes.
- **Vérifier avant que tu regardes** : une trentaine de contrôles mesurables (coupe dans un mot, parole sans sous-titres, texte sous l'interface Instagram, plan final trop long, silence non justifié, musique non choisie…), une planche de validation, et un Claude neuf qui cherche les raisons de refuser.
- **Apprendre** : revues chronométrées avec verdicts, mémos vocaux transcrits, familles de retours, registre (part de premières versions publiables), tests d'ouverture.
- **Publier et mesurer** (facultatif) : une page de revue par journée (vidéos, quatre couvertures, propositions de description, valider, corriger ou rejeter), des descriptions qui apprennent ta façon d'écrire à partir de ce que tu publies vraiment, la publication par l'API officielle de Meta en deux temps (rien ne part sans ton « publie » sur la version exacte), des Reels d'essai planifiés même Mac éteint, des statistiques relevées chaque jour et gardées pour toujours, chaque Reel jugé sur l'indicateur de son étage du funnel, des tests A/B pensés pour les petits comptes, et la veille des comptes que tu suis. Mise en place : [docs/how-to/publish-to-instagram.md](docs/how-to/publish-to-instagram.md) ; la recherche derrière chaque choix : [docs/explanation/publishing-research.md](docs/explanation/publishing-research.md).
- **Tourner sur un ordinateur portable** : une usine de nuit (tu branches une journée le soir, elle est prête au réveil : proxys, transcription, planches, description de chaque rush par un modèle vidéo, fiche de faits, catalogue et réserve des meilleurs moments ; seulement sur secteur, jusqu'à une heure fixe), une seule étape lourde à la fois avec une file et une garde mémoire, rien n'est calculé deux fois, réglages de rendu mesurés sur ta machine.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/publish-fr-dark.svg">
  <img alt="Du disque dur à Instagram, et retour : les vidéos validées sont publiées, mesurées, et leurs chiffres nourrissent le montage suivant" src="docs/diagrams/publish-fr-light.svg">
</picture>

## Le système en détail

Deux entrées passent avant les rushes : ta vision, et la veille de ta niche.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/inputs-fr-dark.svg">
  <img alt="Deux entrées passent avant les rushes : la vision que tu donnes, et une veille de ta niche dont les références sont démontées puis reliées à tes rushes ; les deux sont lues avant chaque brief" src="docs/diagrams/inputs-fr-light.svg">
</picture>

La nuit, l'usine prépare la journée que tu as branchée le soir.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/night-factory-fr-dark.svg">
  <img alt="L'usine de nuit : une journée branchée le soir est prête au réveil, proxys, mots, notes de plans, planches, fiche de faits et catalogue faits pendant ton sommeil" src="docs/diagrams/night-factory-fr-light.svg">
</picture>

Puis chaque vidéo suit la même chaîne, avec tes règles lues avant chaque brief et chaque plan.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/edit-chain-fr-dark.svg">
  <img alt="La chaîne d'une vidéo : regarder, chapitres, brief, sélection, plan, rendu, avec tes règles lues avant chaque brief et chaque plan" src="docs/diagrams/edit-chain-fr-light.svg">
</picture>

Avant que tu regardes, trois contrôles ; le vérificateur est lui-même rejoué sur tes anciens verdicts.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/verification-fr-dark.svg">
  <img alt="Vérifier avant de regarder : le lint, une planche de validation et un Claude neuf passent avant le rendu, et le vérificateur est lui-même rejoué sur des versions que tu as déjà jugées" src="docs/diagrams/verification-fr-light.svg">
</picture>

## Tu peux donner ton avis sur tout

Dis-le avec tes mots, l'agent le range au bon endroit : un plan qui saute, un temps mort, un son trop fort ou une voix noyée, un mot mal transcrit, une toile coupée, une musique que tu n'aimes pas, un accéléré qui te fait ressembler à Charlie Chaplin, une description que tu réécris avant de la publier. Une remarque qui revient devient une règle, une règle mesurable devient un contrôle automatique. Détail : [docs/how-to/give-feedback.md](docs/how-to/give-feedback.md).

## Tu peux tout adapter

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/taste-loop-fr-dark.svg">
  <img alt="La boucle du goût : tes mots exacts sont gardés, une remarque dite deux fois devient une règle, une règle mesurable devient un contrôle, et le montage suivant lit ton profil de goût avant de commencer" src="docs/diagrams/taste-loop-fr-light.svg">
</picture>

Ta vision (`profile/VISION.md`), tes règles (`profile/RULES.md`), tes types de vidéos (`tools/templates/presets.json`), ton look et tes LUT, tes niveaux sonores, ton vocabulaire, le style des sous-titres, les contrôles automatiques et ce que cherche le vérificateur. Pas besoin de toucher aux fichiers : dis à l'agent ce que tu veux, il les adapte avec toi. Guides : [docs/README.md](docs/README.md).

## Avec quel agent

Claude Code (recommandé), Codex, Gemini CLI, Cursor ou tout agent qui lit `AGENTS.md`. Ce qui compte, c'est le modèle : il doit **lire les images** et tenir un long travail, donc un modèle de premier rang, par exemple Claude Opus ou l'équivalent chez ton fournisseur. Hors Claude Code, au lieu de `/first-video`, demande à l'agent de suivre `.claude/commands/first-video.md`.

## Ce qu'il te faut

- Un Mac avec une puce Apple (M1 ou plus récent).
- Un agent de code avec un modèle de premier rang qui lit les images : [Claude Code](https://claude.com/claude-code) (recommandé), Codex, Gemini CLI…
- [Homebrew](https://brew.sh). Le script d'installation se charge du reste.
- Quelques rushes : 3 à 10 vidéos d'une même journée, filmées au téléphone ou à la caméra, dans un dossier.
- Pour publier et mesurer (facultatif) : un compte Instagram professionnel relié à une Page Facebook, une app Meta gratuite et un compte Cloudflare gratuit.

## 1. Installer (10 à 15 minutes, surtout du téléchargement)

```bash
git clone https://github.com/garryvision/tastecut.git
cd tastecut
./setup.sh
```

Le script installe ffmpeg, Node, Python et whisper.cpp, puis télécharge les modèles de transcription (environ 1,6 Go). Il ne touche pas à tes vidéos. numpy et OpenCV sont optionnels : ils ajoutent le contrôle d'ouverture et l'analyse de stabilité des plans à la main. `./setup.sh --check` dit ce qui manque sans rien installer.

## 2. Monter ta première vidéo

Ouvre ton agent dans le dossier (ici Claude Code), puis lance la commande avec le chemin de tes rushes :

```bash
claude
```

```
/first-video ~/Movies/ma-journee
```

Voici ce qui se passe :

1. **Ta vision**, une fois : quelques références (vidéos, images) et ce que tu veux, en vibes ou en texte explicatif, gardées dans `profile/VISION.md`.
2. **Trois questions** sur la vidéo que tu veux : pour qui, ce qu'on doit ressentir, et de quelle référence elle se rapproche.
3. **Planche de la journée** : une vignette par rush, les sons, la parole transcrite. Tes fichiers sont lus, jamais modifiés.
4. **Un angle et un brief** d'une page. Tu valides ou tu corriges.
5. **Le montage** : l'agent choisit les plans et note pourquoi dans `edits/<nom>/REVIEW.md`, écrit `plan.json`, construit la composition HyperFrames et la vérifie avec les règles.
6. **Une vérification adverse** : un Claude neuf, qui n'a pas fait le montage, cherche les raisons de le refuser.
7. **Le rendu** : un MP4 dans `edits/<nom>/renders/`.
8. **Ton retour**, dit avec tes mots. Il est noté mot pour mot. C'est là que le système commence à apprendre.

## 3. Après le premier retour

- **Une remarque qui revient** devient une règle dans `profile/RULES.md`. Le vérificateur la lit à chaque montage.
- **Une règle mesurable** (une coupe au milieu d'un mot, un plan fixe trop long) devient un contrôle automatique de `tools/edit_lint.py`.
- **Trois versions refusées** : on arrête de corriger et on revient à l'angle.
- `python3 -I tools/registre.py` met à jour `ROADMAP.md` : la part de premières versions publiables, et le nombre de versions par vidéo validée. C'est la mesure qui dit si le système apprend ton goût.

## Le profil fourni

Le dépôt arrive avec le profil « documentaire d'atelier » de son créateur : gestes en vitesse réelle, objet toujours entier dans le cadre, sous-titres mot à mot, pas de musique sans ton choix. C'est un point de départ. Garde-le, plie-le ou remplace-le : [docs/how-to/make-your-profile.md](docs/how-to/make-your-profile.md).

## En cas de souci

- **« whisper-cli introuvable » ou modèle absent** : relance `./setup.sh`.
- **Une vidéo de téléphone ne s'importe pas** : dis-le à Claude dans la conversation, avec le message d'erreur.
- **La couleur** : le look documentaire marche tel quel ; son LUT d'origine, payant, n'est pas fourni. Pour ajouter le tien : `tools/templates/luts/README.md`.
- **La publication** : la musique de la bibliothèque Instagram ne passe pas par l'API, la planification ne publie que des Reels d'essai, et les dates sont lues à l'heure de Paris tant que tu ne changes pas le fuseau. Dépannage : [docs/how-to/publish-to-instagram.md](docs/how-to/publish-to-instagram.md#when-something-goes-wrong).
- **Un bug ou une idée** : ouvre une issue sur GitHub. Le système est partagé tel quel, sans support garanti.
