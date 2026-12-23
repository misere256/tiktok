"""Version minimale de macOS exigée par un exécutable (lue dans le fichier, sans l'exécuter)."""
import struct
from pathlib import Path

# Doit rester en phase avec les outils choisis dans fetch_binaries.py
MIN_MACOS = {"x86_64": "10.15", "arm64": "12.0"}
_CPU = {"x86_64": 0x01000007, "arm64": 0x0100000C}


def required_macos(path: Path, arch: str) -> tuple[int, int] | None:
    data = path.read_bytes()
    base = 0
    if data[:4] == b"\xca\xfe\xba\xbe":  # binaire universel : prend la partie de la bonne architecture
        for i in range(struct.unpack(">I", data[4:8])[0]):
            cpu, _, offset, _, _ = struct.unpack(">5I", data[8 + i * 20:28 + i * 20])
            if cpu == _CPU[arch]:
                base = offset
    if data[base:base + 4] != b"\xcf\xfa\xed\xfe":
        return None
    pos = base + 32
    for _ in range(struct.unpack("<I", data[base + 16:base + 20])[0]):
        cmd, size = struct.unpack("<II", data[pos:pos + 8])
        if cmd in (0x32, 0x24):  # LC_BUILD_VERSION, LC_VERSION_MIN_MACOSX
            v = struct.unpack("<I", data[pos + (12 if cmd == 0x32 else 8):][:4])[0]
            return v >> 16, v >> 8 & 0xFF
        pos += size
    return None


def check(folder: Path, arch: str) -> None:
    """Arrête le build si un outil embarqué exige un macOS plus récent que celui annoncé."""
    allowed = tuple(int(n) for n in MIN_MACOS[arch].split("."))
    for p in sorted(folder.iterdir()):
        need = required_macos(p, arch)
        if need is None or need > allowed:
            raise SystemExit(f"{p.name} exige macOS {need}, l'app annonce {MIN_MACOS[arch]}")
        print(f"  ✓ {p.name} : macOS {need[0]}.{need[1]} ou plus")
