import { AlertCircle, Check, Loader2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { studio } from "../studio/api";
import type { Job } from "../types";

const KIND_LABELS: Record<string, string> = {
  "clip.export": "Export",
  "moments.batch": "Extraction des pics",
  "example.import": "Analyse d'un exemple",
  "scene.render": "Rendu 3D",
  "scene.encode": "Assemblage de la scène",
  "montage.render": "Montage",
  "ai.run": "Claude",
};

/** Notifie le reste de l'app quand une tâche se termine (la bibliothèque se rafraîchit) */
export const JOBS_CHANGED = "clipdeck:jobs-changed";

export default function JobsPanel({ onRunning }: { onRunning?: (n: number) => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const finished = useRef(new Set<number>());

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const list = await api.jobs.active();
        if (!alive) return;
        setJobs(list);
        const newlyDone = list.filter((j) => j.status !== "queued" && j.status !== "running" && !finished.current.has(j.id));
        newlyDone.forEach((j) => finished.current.add(j.id));
        if (newlyDone.length) window.dispatchEvent(new Event(JOBS_CHANGED));
      } catch {
        /* serveur indisponible : on réessaie */
      }
    };
    tick();
    const id = window.setInterval(tick, 1500);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const running = jobs.filter((j) => j.status === "running" || j.status === "queued");
  useEffect(() => onRunning?.(running.length), [running.length, onRunning]);

  return (
    <div className="jobs">
      <div className="label">
        Tâches {running.length > 0 && <span className="count">{running.length}</span>}
      </div>
      {!jobs.length && <div className="hint">Aucune tâche en cours</div>}
      {jobs.map((j) => (
        <div key={j.id} className={`job job-${j.status}`} title={j.message}>
          <div className="job-head">
            {j.status === "done" ? (
              <Check size={13} className="ok" />
            ) : j.status === "error" ? (
              <AlertCircle size={13} className="err" />
            ) : j.status === "cancelled" ? (
              <X size={13} className="dim" />
            ) : (
              <Loader2 size={13} className="spin" />
            )}
            <span className="grow ellipsis">{KIND_LABELS[j.kind] ?? j.kind}</span>
            {j.status === "running" && <span className="mono dim">{Math.round(j.progress * 100)}%</span>}
            {j.status === "queued" && <span className="dim">en attente</span>}
            {(j.status === "running" || j.status === "queued") && (
              <button className="job-stop" title="Arrêter" onClick={() => studio.cancelJob(j.id).catch(() => {})}><X size={13} /></button>
            )}
          </div>
          {(j.status === "running" || j.status === "queued") && (
            <div className="progress">
              <div style={{ width: `${Math.round(j.progress * 100)}%` }} />
            </div>
          )}
          {j.message && j.status !== "queued" && <div className={`job-msg ${j.status === "error" ? "err" : "ellipsis"}`}>{j.message}</div>}
        </div>
      ))}
    </div>
  );
}
