# -*- mode: python ; coding: utf-8 -*-
# PyInstaller : app Clipdeck autonome (Python + backend + interface + ffmpeg + deno).
# Lancer via build.py, qui prépare build/frontend_dist, build/bin et build/icons.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = Path(SPECPATH)
sys.path.insert(0, str(HERE))
import platform

from macho import MIN_MACOS

ROOT = HERE.parent
BUILD = HERE / "build"
VERSION = (HERE / "VERSION").read_text().strip()
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

datas = [(str(BUILD / "frontend_dist"), "frontend_dist")]
datas += collect_data_files("certifi")
datas += collect_data_files("yt_dlp_ejs")
# Lus comme fichiers : polices, skills, extension Claude, et les deux scripts exécutés par Blender
datas += [(str(ROOT / "backend" / "app" / "assets"), "app/assets")]
datas += [(str(ROOT / "backend" / "app" / "services" / f), "app/services") for f in ("blender_runner.py", "scene_eval.py")]
binaries = [(str(p), "bin") for p in sorted((BUILD / "bin").glob("*")) if p.is_file()]

hiddenimports = (
    [m for m in collect_submodules("app") if not m.endswith("blender_runner")]  # n'existe que pour Blender
    + collect_submodules("uvicorn")
    + collect_submodules("sqlalchemy.dialects.sqlite")
    + ["yt_dlp_ejs", "segno", "certifi", "anthropic"]
)

a = Analysis(
    [str(HERE / "clipdeck_desktop.py")],
    pathex=[str(ROOT / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
    # yt-dlp en fichiers .py classiques : une version plus récente téléchargée par l'app peut ainsi passer devant
    module_collection_mode={"yt_dlp": "py"},
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = None
if IS_WIN:
    icon = str(BUILD / "icons" / "icon.ico")
elif IS_MAC:
    icon = str(BUILD / "icons" / "icon.icns")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Clipdeck",
    console=not (IS_WIN or IS_MAC),  # fenêtre seule sur Windows/macOS
    icon=icon,
    version=str(BUILD / "version_info.txt") if IS_WIN else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Clipdeck", upx=False)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="Clipdeck.app",
        icon=icon,
        bundle_identifier="app.clipdeck.desktop",
        version=VERSION,
        info_plist={
            "CFBundleName": "Clipdeck",
            "CFBundleDisplayName": "Clipdeck",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": MIN_MACOS.get(platform.machine(), "10.15"),
            "NSRequiresAquaSystemAppearance": False,
            "LSApplicationCategoryType": "public.app-category.video",
            "NSLocalNetworkUsageDescription": "Clipdeck envoie tes extraits vers ton téléphone et peut être contrôlé depuis celui-ci sur le même Wi-Fi.",
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSAllowsArbitraryLoadsInWebContent": True},
        },
    )
