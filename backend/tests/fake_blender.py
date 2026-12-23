#!/usr/bin/env python3
"""Se fait passer pour Blender : mêmes arguments, mêmes messages, images unies écrites sans aucun calcul 3D."""
import json
import os
import struct
import sys
import time
import zlib

if "--version" in sys.argv:
    print("Blender 4.5.1 LTS\n\tbuild date: 2025")
    sys.exit(0)

job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))


def png(path, w, h, rgb):
    row = b"\0" + bytes(rgb) * w
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(row * h, 1)) + chunk(b"IEND", b""))


print("CLIPDECK STEP Préparation de la scène", flush=True)
if job["spec"]["objects"][0]["name"] == "panne":
    print("CLIPDECK ERROR Mémoire insuffisante", flush=True)
    sys.exit(1)
slow = job["spec"]["objects"][0]["name"] == "lent"
print("CLIPDECK DEVICE factice", flush=True)
for f in range(1, job["frames"] + 1):
    path = os.path.join(job["frames_dir"], f"f_{f:04d}.png")
    if os.path.exists(path):
        continue
    png(path, job["width"], job["height"], (200, 40 + f % 100, 60))
    print("CLIPDECK FRAME", f, flush=True)
    if slow:
        time.sleep(0.15)
print("CLIPDECK DONE", flush=True)
