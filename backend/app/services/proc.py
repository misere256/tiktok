"""Lancement de programmes longs : sortie lue en direct, arrêt propre."""
import os
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable

from ..jobs import Cancelled


def background() -> dict:
    if sys.platform == "win32":
        # Pas de priorité basse ici : Windows ne donne alors presque plus rien au programme dès que le PC est occupé
        # (jeu, compilation), au point de paraître figé. Blender laisse plutôt des cœurs libres (voir spare_threads).
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {"preexec_fn": lambda: os.nice(10)}


def spare_threads() -> int:
    """Cœurs utilisables par un long calcul en laissant le PC réactif."""
    return max(1, (os.cpu_count() or 4) - 2)


def stop(proc: subprocess.Popen) -> None:
    """Arrête le programme. Sous Windows, aussi ceux qu'il a lancés : un lanceur (blender-launcher.exe) laisserait tourner le vrai."""
    if proc.poll() is None:
        if sys.platform == "win32":
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, stdin=subprocess.DEVNULL, timeout=20, **background())
            except (OSError, subprocess.TimeoutExpired):
                pass
        else:
            proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run(args: list[str], cancel: threading.Event | None = None, on_line: Callable[[str], None] | None = None, cwd: str | None = None) -> tuple[int, str]:
    """(code de sortie, dernières lignes). Lève Cancelled si l'arrêt est demandé."""
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", cwd=cwd, **background())
    finished = threading.Event()

    def watch() -> None:
        while not finished.wait(0.3):
            if cancel is not None and cancel.is_set():
                stop(proc)
                return

    threading.Thread(target=watch, daemon=True, name="proc-watch").start()
    tail: deque[str] = deque(maxlen=40)
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                tail.append(line)
                if on_line:
                    on_line(line)
        code = proc.wait()
    except BaseException:
        stop(proc)
        proc.wait()
        raise
    finally:
        finished.set()
        if proc.stdout:
            proc.stdout.close()
    if cancel is not None and cancel.is_set():
        raise Cancelled("Arrêté")
    return code, "\n".join(tail)
