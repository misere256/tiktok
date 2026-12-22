import { Download, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { setTrackedExports, TRACKED, trackedExports } from "../save";
import type { Clip } from "../types";

/** Sur téléphone : propose d'enregistrer les extraits lancés depuis cet appareil dès que le PC les a terminés */
export default function ReadyClips() {
  const { notify, saveClips } = useApp();
  const [ready, setReady] = useState<Clip[]>([]);
  const [waiting, setWaiting] = useState(() => trackedExports().length > 0);

  const check = useCallback(async () => {
    const ids = trackedExports();
    if (!ids.length) {
      setReady([]);
      setWaiting(false);
      return;
    }
    try {
      const mine = (await api.clips.list()).filter((c) => ids.includes(c.id));
      const failed = mine.filter((c) => c.status === "error");
      failed.forEach((c) => notify(`Échec de l'export : ${c.label || c.source_title}`, "error"));
      const keep = mine.filter((c) => c.status !== "error").map((c) => c.id);
      if (keep.length !== ids.length) setTrackedExports(keep);
      setReady(mine.filter((c) => c.status === "ready" && c.file_url));
      setWaiting(mine.some((c) => c.status === "pending" || c.status === "processing"));
    } catch {
      /* PC momentanément injoignable : on réessaie */
    }
  }, [notify]);

  useEffect(() => {
    check();
    window.addEventListener(TRACKED, check);
    return () => window.removeEventListener(TRACKED, check);
  }, [check]);

  useEffect(() => {
    if (!waiting) return;
    const id = window.setInterval(check, 2500);
    return () => window.clearInterval(id);
  }, [waiting, check]);

  if (!ready.length) return null;
  const done = () => setTrackedExports(trackedExports().filter((id) => !ready.some((c) => c.id === id)));
  return (
    <div className="ready-bar" role="status">
      <span className="grow">{ready.length > 1 ? `${ready.length} extraits prêts` : "Extrait prêt"}</span>
      <button
        className="btn primary"
        onClick={() => {
          saveClips(ready);
          done();
        }}
      >
        <Download size={15} /> Enregistrer
      </button>
      <button className="icon-btn" title="Plus tard (reste dans la bibliothèque)" onClick={done}><X size={16} /></button>
    </div>
  );
}
