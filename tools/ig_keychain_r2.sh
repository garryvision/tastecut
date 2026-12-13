#!/bin/zsh
# Enregistre les trois identifiants Cloudflare R2 dans le trousseau, depuis le presse-papier.
# Rien n'est affiché ni écrit sur le disque.

set -u

readonly ACCOUNT="${TASTECUT_KEYCHAIN_ACCOUNT:-tastecut}"
readonly MIN_LENGTH=20

store_from_clipboard() {
  local service="$1" label="$2" value
  while true; do
    print ""
    print "➡️  Copie maintenant : $label"
    print "    Puis reviens ici et appuie sur Entrée (ou tape p puis Entrée pour passer)."
    read -r answer
    [[ "$answer" == "p" ]] && { print "Passé."; return 0; }

    value="$(pbpaste)"
    if [[ "$value" == *[[:space:]]* || ${#value} -lt $MIN_LENGTH ]]; then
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

store_from_clipboard "instagram-r2-account" "l'Account ID"
store_from_clipboard "instagram-r2-access-key" "l'Access Key ID"
store_from_clipboard "instagram-r2-secret" "la Secret Access Key"

print ""
print "Terminé. Tu peux dire « c'est fait » à Claude."
