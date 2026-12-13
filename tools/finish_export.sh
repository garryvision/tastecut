#!/bin/zsh
# Finition d'un projet HyperFrames : rendu (étalonnage compris), puis normalisation du son en deux passes
# (-14 LUFS intégrés, crête vraie -1,5 dB), image copiée sans réencodage, puis rapport de contrôle du fichier final.
# Usage : tools/finish_export.sh <dossier projet> <nom de sortie sans extension>
#   VOIX=1   prépare la voix avant loudnorm (passe-haut, débruitage léger, compression, limiteur) pour que la
#            normalisation reste linéaire et ne remonte pas le fond d'atelier ; sortie <nom>-voix-final.mp4.
#            Écoutée par le créateur le 31 octobre 2026 sur le vlog v04 : il préfère la version normale. Option gardée, désactivée.
#   REPRISE=1 réutilise renders/<nom>-etalonne.mp4 au lieu de refaire le rendu. Sans lui, un rendu à l'empreinte
#            identique (même HTML, mêmes fichiers, même version, mêmes options : tools/render_cache.py) est réutilisé.
#   RENDER_OPTS="..." options passées à hyperframes render ; défaut « --workers 2 » (le créateur, 13 décembre 2026, après
#            review/banc-rendu-2026-12-13.md). RENDER_OPTS="" pour le réglage automatique de HyperFrames.
#   LRA=16    plage de sonie visée (défaut 11) : un montage mixé à la main (tools/son_prepare.py) dont la plage dépasse 11
#            reste en linéaire au lieu d'être comprimé.
#   SON_DISCRET=1 pour un montage sans voix ni musique, ambiance seule : cible -32 LUFS au lieu de -14, pour ne pas remonter le souffle.
#   CIBLE_LUFS=-16.4 pour une autre cible, par exemple le niveau du rush quand la musique de la pièce est déjà forte et saturée
#            (danse-aerographe, 13 décembre 2026 : « le son me semble saturé et fort », version au niveau du rush choisie) ;
#            avec LRA=16, loudnorm reste linéaire. SON_DISCRET l'emporte.
# Moins de rendus (le créateur, 13 décembre 2026 : 47 rendus ce jour-là, dont 22 refaisaient une version déjà rendue) :
#   BROUILLON=1 rendu de travail, jamais montré au créateur : qualité draft à 15 images/s, sortie <nom>-brouillon-final.mp4,
#            pas d'ouverture dans l'application. Pour verify_edit.py --render et pour vérifier une correction.
#   PASSAGE=12,20 ne rend que ce passage (secondes du film), en draft : renders/<nom>-passage-12-20.mp4, sans
#            normalisation ni ouverture, pour regarder une coupe ou écouter un raccord.
#   SON_SEUL=renders/<rendu>-etalonne.mp4 : si seul le son a changé depuis ce rendu (tools/render_cache.py image), son
#            image est gardée et le son est rendu à 1 image/s, puis normalisé comme d'habitude. Sinon, rendu complet.
#   AVANT_RENDU=0 pour un ancien montage : sans lui, le rendu exige un contrôle à jour (tools/avant_rendu.py).
set -e
TARGET_LUFS=${CIBLE_LUFS:--14}
TRUE_PEAK=-1.5
LRA=${LRA:-11}          # plage de sonie visée par loudnorm ; au-delà de la plage mesurée il passe en dynamique et remonte le fond
                       # (a v02, 13 décembre 2026 : lieu calme et voix, 14,8 LU mesurés ; LRA=16 garde le mix tel quel)
PEAK_MARGIN=0.5        # crête mesurée tolérée au-dessus de la cible (l'AAC fait remonter les crêtes)
SILENT_LUFS=-50        # en dessous, la source est muette : on ne la remonte pas de 36 dB (-40 bloquait la révélation, calme mais valide)
if [[ $SON_DISCRET == 1 ]]; then TARGET_LUFS=-32; SILENT_LUFS=-70; fi
END_CHECK_S=0.4        # fin de boucle Instagram : pas de noir dans les dernières images
PRE_TARGET=-16         # sonie visée après préparation de la voix, 2 LU sous la cible : loudnorm finit en linéaire
VOICE_CHAIN="highpass=f=80:p=2,afftdn=nr=10:nf=-45:tn=1,equalizer=f=300:t=q:w=1:g=-2,equalizer=f=3000:t=q:w=1:g=2,acompressor=threshold=-24dB:ratio=3:attack=15:release=150:knee=4:makeup=2,deesser=i=0.4"
LIMIT_LINEAR=0.56      # alimiter à -5 dBFS : +2 LU de gain final et marge de crête vraie, loudnorm reste linéaire
project=$1; name=$2
tools_dir=${0:A:h}
hf_version=$(<$tools_dir/templates/hyperframes-version.txt)  # one pinned version for every tool
[[ -d $project && -n $name ]] || { echo "usage: $0 <projet> <nom>" >&2; exit 1; }
cd $project
mkdir -p renders
if [[ -f plan.json && ${AVANT_RENDU:-1} != 0 ]]; then  # tous les contrôles sans rendu, faits avant (tools/avant_rendu.py)
  python3 -I $tools_dir/avant_rendu.py plan.json --etat || { echo "$name : rendu bloqué, contrôle avant rendu à faire" >&2; exit 1; }
elif [[ -f plan.json ]]; then  # ancien montage : règles mesurables seules (tools/edit_lint.py)
  python3 -I $tools_dir/edit_lint.py plan.json || { echo "$name : rendu bloqué par la vérification du plan" >&2; exit 1; }
fi
render_opts=(${=RENDER_OPTS---workers 2})   # défaut choisi par le créateur le 13 décembre (banc d'essai : −30 % de mémoire, image identique) ; compté dans l'empreinte
if [[ -n ${PASSAGE:-} ]]; then  # un passage seul, pour regarder ou écouter : pas de normalisation, pas d'ouverture
  a=${PASSAGE%,*}; b=${PASSAGE#*,}; out=renders/$name-passage-$a-$b.mp4
  python3 -I $tools_dir/heavy.py --voie encodage --label "passage $name $a-$b s" -- npx --yes hyperframes@$hf_version render \
    $render_opts --quality draft --start $a --end $b -o $out >renders/$name-passage.log 2>&1 || {
    echo "$name : rendu du passage échoué ($project/renders/$name-passage.log)" >&2; exit 1; }
  echo "$name : passage $a-$b s rendu en brouillon, son non normalisé : $project/$out"; exit 0
fi
if [[ $BROUILLON == 1 ]]; then  # rendu de travail, jamais montré au créateur
  name=$name-brouillon; render_opts+=(--quality draft --fps 15); NO_OPEN=1
fi
log=renders/$name-render.log
render_out=renders/$name-etalonne.mp4
if [[ $REPRISE == 1 && -f $render_out ]]; then
  echo "$name : rendu existant réutilisé (REPRISE=1)"
elif python3 -I $tools_dir/render_cache.py chercher . $render_out --options "${render_opts[*]}"; then
  :   # même empreinte qu'un rendu déjà fait (tools/render_cache.py) : réutilisé, pas de nouveau rendu
elif [[ -n ${SON_SEUL:-} ]] && python3 -I $tools_dir/render_cache.py image . $SON_SEUL --options "${render_opts[*]}"; then
  son=renders/$name-son.mp4   # même mix que le rendu complet, à 1 image/s : presque rien à capturer
  python3 -I $tools_dir/heavy.py --voie encodage --label "son-seul $name" -- npx --yes hyperframes@$hf_version render \
    $render_opts --fps 1 --quality draft -o $son >$log 2>&1 || {
    echo "$name : rendu du son échoué, fin du journal ($project/$log) :" >&2; tail -20 $log >&2; exit 1; }
  dur=$(ffprobe -v error -select_streams v:0 -show_entries stream=duration -of csv=p=0 $SON_SEUL)
  ffmpeg -nostdin -hide_banner -loglevel error -y -i $SON_SEUL -i $son -map 0:v -map 1:a -c:v copy -c:a aac -b:a 320k \
    -af apad -t $dur $render_out
  rm -f $son
  python3 -I $tools_dir/render_cache.py noter . $render_out --options "${render_opts[*]}"
  echo "$name : image reprise de $SON_SEUL, son rendu à nouveau"
else
  python3 -I $tools_dir/heavy.py --label "rendu $name" -- npx --yes hyperframes@$hf_version render $render_opts -o $render_out >$log 2>&1 || {
    echo "$name : rendu échoué, fin du journal ($project/$log) :" >&2; tail -20 $log >&2; exit 1; }
  python3 -I $tools_dir/render_cache.py noter . $render_out --options "${render_opts[*]}"
fi

pre=anull; suffix=""
if [[ $VOIX == 1 ]]; then  # gain calculé sur la voix traitée, puis limiteur : loudnorm n'a plus à comprimer
  pre_i=$(ffmpeg -nostdin -hide_banner -i renders/$name-etalonne.mp4 -af "$VOICE_CHAIN,ebur128" -f null - 2>&1 | grep -E '^\s+I:' | tail -1 | awk '{print $2}')
  pre="$VOICE_CHAIN,volume=$(printf "%.1f" $(( PRE_TARGET - pre_i )))dB,alimiter=limit=${LIMIT_LINEAR}:level=disabled"
  suffix="-voix"
fi
m=$(ffmpeg -nostdin -hide_banner -i renders/$name-etalonne.mp4 -af "$pre,loudnorm=I=$TARGET_LUFS:TP=$TRUE_PEAK:LRA=$LRA:print_format=json" -f null - 2>&1 | sed -n '/{/,/}/p')
get() { echo "$m" | python3 -I -c "import json,sys; print(json.load(sys.stdin)['$1'])"; }
if (( $(get input_i) < SILENT_LUFS )); then
  echo "$name : son source à $(get input_i) LUFS, trop faible pour être normalisé ; vérifier data-has-audio et data-volume" >&2; exit 1
fi
final=renders/$name$suffix-final.mp4
normalize() {  # $1 = plafond de crête demandé à loudnorm, $2 = débit AAC
  mode=$(ffmpeg -nostdin -hide_banner -nostats -y -i renders/$name-etalonne.mp4 -c:v copy \
    -af "$pre,loudnorm=I=$TARGET_LUFS:TP=$1:LRA=$LRA:measured_I=$(get input_i):measured_TP=$(get input_tp):measured_LRA=$(get input_lra):measured_thresh=$(get input_thresh):offset=$(get target_offset):linear=true:print_format=json" \
    -c:a aac -b:a $2 -ar 48000 -shortest $final 2>&1 | grep -o '"normalization_type" : "[a-z]*"' | grep -oE '[a-z]+"$' | tr -d '"')
  stats=$(ffmpeg -nostdin -hide_banner -i $final -af ebur128=peak=true -f null - 2>&1)
  lufs=$(echo "$stats" | grep -E '^\s+I:' | tail -1 | awk '{print $2}')
  peak=$(echo "$stats" | grep -E '^\s+Peak:' | tail -1 | awk '{print $2}')
}
# L'AAC fait remonter les crêtes : si la crête finale dépasse, abaisser le plafond d'autant (recette de ffmpeg-skill), 2 essais au plus
ceiling=$TRUE_PEAK; bitrate=256k
normalize $ceiling $bitrate
for try in 1 2; do
  (( peak <= TRUE_PEAK + PEAK_MARGIN )) && break
  ceiling=$(( ceiling - (peak - TRUE_PEAK) )); bitrate=320k
  normalize $ceiling $bitrate
done
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 $final)
echo "$name : $(printf '%.2f' $dur) s, avant $(get input_i) LUFS, après $lufs LUFS, crête vraie $peak dBTP (plafond demandé $(printf '%.1f' $ceiling), AAC $bitrate)"
(( peak > TRUE_PEAK + PEAK_MARGIN )) && echo "  ATTENTION crête au-dessus de $TRUE_PEAK dBTP : baisser la cible ou le passage fort"
[[ $mode == dynamic ]] && echo "  note : loudnorm en mode dynamique (fond remonté dans les pauses) ; rendu préféré par le créateur le 31 octobre à la version VOIX=1"
# Fond dans les pauses et dynamique avant / après, trous d'ambiance aux coupes (mesurés avant normalisation)
python3 -I $tools_dir/loudness_report.py renders/$name-etalonne.mp4 $final | sed 's/^/  /' 

# Défauts visibles : noir, image gelée, silence long, noir en fin de boucle
defects=$(ffmpeg -nostdin -hide_banner -i $final -vf "blackdetect=d=0.1:pix_th=0.10,freezedetect=n=-60dB:d=1.5" \
  -af "silencedetect=noise=-50dB:d=1.5" -f null - 2>&1 | grep -oE '(black_start|freeze_start|silence_start): ?[0-9.]+' || true)
end_black=$(ffmpeg -nostdin -hide_banner -sseof -$END_CHECK_S -i $final -vf "blackdetect=d=0.03:pix_th=0.10" -an -f null - 2>&1 | grep -c black_start || true)
[[ -n $defects ]] && echo "  À regarder : $(echo $defects | tr '\n' ' ')"
(( end_black > 0 )) && echo "  ATTENTION noir dans les $END_CHECK_S dernières secondes (clignote à la boucle Instagram)"
echo "  contrôle terminé ($project/$log)"

# Règle du créateur (8 novembre 2026) : chaque vidéo finale s'ouvre dans l'application HyperFrames. NO_OPEN=1 pour s'en passer.
if [[ -z ${NO_OPEN:-} ]]; then
  (npx hyperframes open . >/dev/null 2>&1 || echo "  ATTENTION ouverture dans HyperFrames impossible") &!
  echo "  ouvert dans l'application HyperFrames"
fi

# Documentation tenue au fil du travail (règles : docs/explanation/the-loop.md). Ne bloque jamais.
python3 -I $tools_dir/doc_check.py || true
