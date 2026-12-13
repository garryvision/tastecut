#!/bin/zsh
# Enregistre le jeton Meta et la clé secrète de l'application dans le trousseau.
# Lit le presse-papier après que l'utilisateur a copié la valeur : rien n'est affiché ni écrit sur le disque.

set -u

readonly ACCOUNT="${TASTECUT_KEYCHAIN_ACCOUNT:-tastecut}"
readonly MIN_TOKEN_LENGTH=100
readonly MIN_SECRET_LENGTH=20

store_from_clipboard() {
  local service="$1" label="$2" min_length="$3" value
  while true; do
    print ""
    print "➡️  Copie maintenant : $label"
    print "    Puis reviens ici et appuie sur Entrée (ou tape p puis Entrée pour passer)."
    read -r answer
    [[ "$answer" == "p" ]] && { print "Passé."; return 0; }

    value="$(pbpaste)"
    if [[ "$value" == *[[:space:]]* || ${#value} -lt $min_length ]]; then
      print "❌ Le presse-papier ne contient pas $label (${#value} caractères). Recopie-le et réessaie."
      continue
    fi
    if security add-generic-password -a "$ACCOUNT" -s "$service" -U -w "$value"; then
      pbcopy </dev/null
      print "✅ $label enregistré (${#value} caractères). Presse-papier vidé."
      return 0
    fi
    print "❌ Le trousseau a refusé l'enregistrement. Réessaie."
  done
}

store_from_clipboard "instagram-api-token" "le jeton de l'Explorateur" "$MIN_TOKEN_LENGTH"
store_from_clipboard "instagram-app-secret" "la clé secrète de l'application" "$MIN_SECRET_LENGTH"

print ""
print "Terminé. Tu peux dire « c'est fait » à Claude."
