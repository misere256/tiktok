"""Construit l'app Clipdeck installable pour la machine courante.

    python desktop/build.py                  build complet
    python desktop/build.py --skip-binaries  réutilise build/bin (ffmpeg, deno) déjà téléchargés
    python desktop/build.py --frontend PATH  utilise une interface déjà compilée (dossier dist)

Résultat dans desktop/release/ :
    Windows : Clipdeck-<v>-Windows-Setup.exe (si Inno Setup est installé) + Clipdeck-<v>-Windows-portable.zip
    macOS   : Clipdeck-<v>-macOS-<arch>.dmg
    Linux   : Clipdeck-<v>-Linux.tar.gz
"""
import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = HERE / "build"
DIST = HERE / "dist"
RELEASE = HERE / "release"
VERSION = (HERE / "VERSION").read_text().strip()


def run(cmd: list[str], **kw) -> None:
    print("$", " ".join(map(str, cmd)), flush=True)
    subprocess.run(cmd, check=True, **kw)


def build_frontend(prebuilt: str | None) -> None:
    dst = BUILD / "frontend_dist"
    if dst.exists():
        shutil.rmtree(dst)
    if prebuilt:
        shutil.copytree(prebuilt, dst)
        return
    web = ROOT / "frontend"
    npm = shutil.which("npm")
    if not npm:
        if not shutil.which("docker"):
            sys.exit("Ni npm ni Docker : installe Node.js, ou passe --frontend <dossier dist>")
        # Interface compilée dans un conteneur Node jetable (rien à installer sur la machine)
        out = BUILD / "web"
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        run(["docker", "run", "--rm", "-v", f"{web}:/src:ro", "-v", f"{out}:/out", "node:22-alpine", "sh", "-c",
             "cp -r /src /w && cd /w && rm -rf node_modules dist && npm install --no-audit --no-fund --silent "
             "&& npm run build && cp -r dist/. /out/"])
        shutil.copytree(out, dst)
        return
    run([npm, "ci" if (web / "package-lock.json").exists() else "install", "--no-audit", "--no-fund"], cwd=web)
    run([npm, "run", "build"], cwd=web)
    shutil.copytree(web / "dist", dst)


def windows_version_file() -> None:
    nums = (VERSION.split(".") + ["0", "0", "0"])[:4]
    tup = ", ".join(n if n.isdigit() else "0" for n in nums)
    (BUILD / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup})),
  kids=[StringFileInfo([StringTable('040C04B0', [
    StringStruct('CompanyName', 'Clipdeck'),
    StringStruct('FileDescription', 'Clipdeck'),
    StringStruct('FileVersion', '{VERSION}'),
    StringStruct('ProductName', 'Clipdeck'),
    StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])]
)
""", encoding="utf-8")


def package() -> list[Path]:
    RELEASE.mkdir(exist_ok=True)
    out: list[Path] = []
    if sys.platform == "win32":
        base = RELEASE / f"Clipdeck-{VERSION}-Windows-portable"
        out.append(Path(shutil.make_archive(str(base), "zip", DIST, "Clipdeck")))
        iscc = shutil.which("iscc") or next(
            (str(p) for p in (Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"), Path(r"C:\Program Files\Inno Setup 6\ISCC.exe")) if p.exists()),
            None,
        )
        if iscc:
            run([iscc, f"/DAppVersion={VERSION}", f"/DSourceDir={DIST / 'Clipdeck'}", f"/DOutputDir={RELEASE}",
                 str(HERE / "windows" / "installer.iss")])
            out.append(RELEASE / f"Clipdeck-{VERSION}-Windows-Setup.exe")
        else:
            print("Inno Setup absent : seul le zip portable est produit.")
    elif sys.platform == "darwin":
        arch = "AppleSilicon" if platform.machine() == "arm64" else "Intel"
        stage = BUILD / "dmg"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        run(["ditto", str(DIST / "Clipdeck.app"), str(stage / "Clipdeck.app")])
        (stage / "Applications").symlink_to("/Applications")
        dmg = RELEASE / f"Clipdeck-{VERSION}-macOS-{arch}.dmg"
        dmg.unlink(missing_ok=True)
        run(["hdiutil", "create", "-volname", "Clipdeck", "-srcfolder", str(stage), "-ov", "-format", "UDZO", str(dmg)])
        out.append(dmg)
    else:
        base = RELEASE / f"Clipdeck-{VERSION}-Linux"
        out.append(Path(shutil.make_archive(str(base), "gztar", DIST, "Clipdeck")))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-binaries", action="store_true")
    ap.add_argument("--frontend", help="dossier dist déjà compilé")
    ap.add_argument("--no-package", action="store_true")
    args = ap.parse_args()

    BUILD.mkdir(exist_ok=True)
    build_frontend(args.frontend)
    run([sys.executable, str(HERE / "make_icons.py"), str(BUILD / "icons")])
    if not args.skip_binaries or not (BUILD / "bin").exists():
        run([sys.executable, str(HERE / "fetch_binaries.py")])
    if sys.platform == "win32":
        windows_version_file()
    run([sys.executable, "-m", "PyInstaller", str(HERE / "clipdeck.spec"), "--noconfirm", "--clean",
         "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller")])
    if not args.no_package:
        for p in package():
            print(f"✓ {p}")


if __name__ == "__main__":
    main()
