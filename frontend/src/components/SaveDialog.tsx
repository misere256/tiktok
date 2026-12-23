import { Download, Loader2, Share, X } from "lucide-react";
import { useEffect, useState } from "react";
import { canSaveToPhotos, clipFileName, startDownload } from "../save";
import type { Saveable } from "../types";
import { fmtTime } from "../utils";

const MAX_BYTES = 400 * 1_048_576; // au-delà, la mémoire du téléphone ne suit pas

/**
 * Enregistrement sur le téléphone. iPhone : les vidéos sont d'abord reçues, puis proposées à la feuille de
 * partage (« Enregistrer la vidéo » → Photos), qui doit s'ouvrir juste après un toucher.
 * Ailleurs, ou si c'est trop lourd : téléchargement fichier par fichier.
 */
export default function SaveDialog({ clips, onClose }: { clips: Saveable[]; onClose: () => void }) {
  const [files, setFiles] = useState<File[] | null>(null);
  const [progress, setProgress] = useState(0);
  const [failed, setFailed] = useState(!canSaveToPhotos());

  useEffect(() => {
    if (!canSaveToPhotos()) return;
    const ctrl = new AbortController();
    (async () => {
      const out: File[] = [];
      let bytes = 0;
      for (const [i, c] of clips.entries()) {
        const res = await fetch(c.file_url!, { signal: ctrl.signal });
        if (!res.ok || !res.body) throw new Error("indisponible");
        const total = Number(res.headers.get("Content-Length")) || 0;
        if (bytes + total > MAX_BYTES) throw new Error("trop lourd");
        const parts: BlobPart[] = [];
        let got = 0;
        const reader = res.body.getReader();
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          parts.push(value as BlobPart);
          got += value.length;
          if (total) setProgress((i + got / total) / clips.length);
        }
        bytes += got;
        out.push(new File(parts, clipFileName(c), { type: "video/mp4" }));
      }
      if (!navigator.canShare({ files: out })) throw new Error("partage refusé");
      setFiles(out);
    })().catch(() => !ctrl.signal.aborted && setFailed(true));
    return () => ctrl.abort();
  }, [clips]);

  const share = async () => {
    if (!files) return;
    try {
      await navigator.share({ files });
      onClose();
    } catch (e) {
      if ((e as Error).name !== "AbortError") setFailed(true);
    }
  };

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog save-dialog" role="dialog" aria-label="Enregistrer sur le téléphone">
        <div className="row">
          <div className="dialog-title grow">
            Enregistrer {clips.length > 1 ? `${clips.length} extraits` : "l'extrait"}
          </div>
          <button className="icon-btn" title="Fermer" onClick={onClose}><X size={16} /></button>
        </div>
        {failed ? (
          <div className="save-list">
            {clips.map((c) => (
              <button key={c.id} className="btn" onClick={() => startDownload(c)}>
                <Download size={15} />
                <span className="grow ellipsis">{c.label || c.source_title}</span>
                <span className="mono dim">{fmtTime(c.start)}</span>
              </button>
            ))}
          </div>
        ) : files ? (
          <>
            <p className="dialog-message">Choisis <b>Enregistrer la vidéo</b> pour la mettre dans Photos.</p>
            <button className="btn primary block" onClick={share}><Share size={15} /> Enregistrer ou partager</button>
          </>
        ) : (
          <>
            <p className="dialog-message row"><Loader2 size={15} className="spin" /> Réception depuis le PC… {Math.round(progress * 100)} %</p>
            <div className="progress"><div style={{ width: `${progress * 100}%` }} /></div>
          </>
        )}
      </div>
    </div>
  );
}
