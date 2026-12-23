import { Loader2, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { fmtTime } from "../utils";
import type { ResolvedScene } from "./spec";
import type { Viewer } from "./viewer";

interface Props {
  scene: ResolvedScene;
  modelUrl: (assetId: number) => string | null;
  /** Met l'aperçu en pause (rendu en cours dans la page) */
  paused?: boolean;
}

/** Aperçu animé d'une scène. Ne calcule une image que si quelque chose change ou si la lecture tourne. */
export default function ScenePreview({ scene, modelUrl, paused = false }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<Viewer | null>(null);
  const time = useRef(0);
  const [ready, setReady] = useState(false);
  const [shown, setShown] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(true);
  const [t, setT] = useState(0);
  const url = useRef(modelUrl);
  url.current = modelUrl;

  useEffect(() => {
    let alive = true;
    let observer: ResizeObserver | null = null;
    // Nouveau canvas à chaque montage : un contexte 3D fermé ne peut pas être rouvert sur le même
    const holder = box.current!;
    const canvas = document.createElement("canvas");
    holder.appendChild(canvas);
    import("./viewer")
      .then((m) => {
        if (!alive) return;
        const v = new m.Viewer(canvas);
        viewer.current = v;
        const fit = () => {
          const { clientWidth: w, clientHeight: h } = holder;
          if (!w || !h) return;
          v.resize(w, h, Math.min(window.devicePixelRatio || 1, 1.5));
          v.render(time.current);
        };
        fit();
        if (typeof ResizeObserver === "function") (observer = new ResizeObserver(fit)).observe(holder);
        setReady(true);
      })
      .catch(() => alive && setError("Cet appareil ne peut pas afficher l'aperçu 3D."));
    return () => {
      alive = false;
      observer?.disconnect();
      viewer.current?.dispose();
      viewer.current = null;
      canvas.remove();
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    let alive = true;
    viewer.current!.load(scene, url.current).then(
      (applied) => {
        if (!alive || !applied) return;
        time.current = Math.min(time.current, scene.duration);
        viewer.current?.render(time.current);
        setError(null);
        setShown(true);
      },
      (e: Error) => alive && setError(e.message),
    );
    return () => { alive = false; };
  }, [ready, scene]);

  const run = playing && !paused && shown;
  useEffect(() => {
    if (!run) return;
    let id = 0, last = performance.now(), told = 0;
    const tick = (now: number) => {
      time.current = (time.current + Math.min((now - last) / 1000, 0.1)) % scene.duration;
      last = now;
      viewer.current?.render(time.current);
      if (now - told > 100) {
        told = now;
        setT(time.current);
      }
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [run, scene.duration]);

  const ratio = scene.width / scene.height;
  return (
    <div className="scene-preview">
      <div className="scene-stage" style={{ width: `min(100%, ${(62 * ratio).toFixed(2)}vh)` }}>
        <div className="scene-size" style={{ paddingTop: `${100 / ratio}%` }} />
        <div ref={box} className="scene-canvas" />
        {!shown && !error && <div className="stage-msg"><Loader2 size={20} className="spin" /></div>}
        {error && <div className="stage-msg">{error}</div>}
      </div>
      <div className="scene-transport">
        <button className="icon-btn" title={playing ? "Pause" : "Lire"} onClick={() => setPlaying(!playing)}>{playing ? <Pause size={16} /> : <Play size={16} />}</button>
        <input
          type="range" aria-label="Instant de la scène" min={0} max={scene.duration} step={1 / scene.fps} value={Math.min(t, scene.duration)}
          onChange={(e) => {
            setPlaying(false);
            time.current = Number(e.target.value);
            setT(time.current);
            viewer.current?.render(time.current);
          }}
        />
        <span className="timecode">{fmtTime(t, true)} / {fmtTime(scene.duration, true)}</span>
      </div>
    </div>
  );
}
