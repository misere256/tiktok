"""Pont vers les fonctions natives, renseigné par le lanceur desktop (vide en mode Docker)."""
from collections.abc import Callable
from pathlib import Path

# Partage AirDrop (macOS) : reçoit la liste des fichiers. None si indisponible.
airdrop: Callable[[list[Path]], None] | None = None
