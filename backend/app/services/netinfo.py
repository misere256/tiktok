"""Adresse IP de la machine sur le réseau local (celle que le téléphone doit appeler)."""
import ipaddress
import socket


def detect_lan_ip() -> str | None:
    # Connexion UDP « fictive » : aucun paquet n'est envoyé, l'OS choisit juste l'interface de sortie
    for probe in ("192.168.0.1", "10.0.0.1", "8.8.8.8"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))
                ip = s.getsockname()[0]
            addr = ipaddress.ip_address(ip)
            if addr.is_private and not addr.is_loopback:
                return ip
        except OSError:
            continue
    return None
