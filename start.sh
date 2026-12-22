#!/bin/sh
# Démarre Clipdeck (Mac / Linux). Détecte l'IP du Mac sur le réseau local pour l'envoi sur mobile.
#   ./start.sh            démarre
#   ./start.sh --build    reconstruit puis démarre (après une mise à jour du code)
cd "$(dirname "$0")" || exit 1

ip=""
if command -v ipconfig >/dev/null 2>&1; then  # macOS
  iface=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
  [ -n "$iface" ] && ip=$(ipconfig getifaddr "$iface" 2>/dev/null)
  [ -z "$ip" ] && ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)
elif command -v ip >/dev/null 2>&1; then      # Linux
  ip=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')
fi
export CLIPDECK_LAN_IP="$ip"

if [ "$1" = "--build" ]; then docker compose up -d --build; else docker compose up -d; fi
echo
echo "Clipdeck : http://localhost:8765"
if [ -n "$ip" ]; then echo "IP locale pour l'envoi sur mobile : $ip"; else echo "IP locale non détectée : elle pourra être saisie dans l'app."; fi
