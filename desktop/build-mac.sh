#!/bin/sh
# Construit l'app macOS (Clipdeck.app dans un .dmg) pour l'architecture du Mac courant.
# Rien n'est installé sur la machine : Python et les outils de build vont dans desktop/.toolchain.
# L'interface est compilée avec npm si présent, sinon via Docker.
#   sh desktop/build-mac.sh
set -e
here=$(cd "$(dirname "$0")" && pwd)
tc="$here/.toolchain"
mkdir -p "$tc"
if [ ! -x "$tc/uv" ]; then
  echo "Téléchargement de uv (gestionnaire Python autonome)..."
  case "$(uname -m)" in arm64) arch=aarch64 ;; *) arch=x86_64 ;; esac
  curl -fsSL "https://github.com/astral-sh/uv/releases/latest/download/uv-$arch-apple-darwin.tar.gz" | tar -xz -C "$tc" --strip-components 1
fi
export UV_PYTHON_INSTALL_DIR="$tc/python" UV_CACHE_DIR="$tc/cache"
[ -x "$tc/venv/bin/python" ] || "$tc/uv" venv --python 3.12 --managed-python "$tc/venv"
"$tc/uv" pip install --python "$tc/venv/bin/python" -r "$here/requirements.txt"
"$tc/venv/bin/python" "$here/build.py" "$@"
"$tc/venv/bin/python" "$here/smoke_test.py"
echo
echo "Terminé : voir desktop/release/"
