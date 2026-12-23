import { AlertCircle, Clock, Download, ExternalLink, Film, FolderOpen, Loader2, Play, RotateCw, Smartphone, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { JOBS_CHANGED } from "../components/JobsPanel";
import ProjectSelect from "../components/ProjectSelect";
import Select from "../components/Select";
import ShareDialog, { type ShareTarget } from "../components/ShareDialog";
import { useApp } from "../context";
import { navigate } from "../router";
import { useCompact, useSystem } from "../system";
import type { Clip } from "../types";
import { fmtTime } from "../utils";

type Filter = number | "none" | null;
type FormatFilter = "all" | "original" | "9:16";

export default function LibraryPage({ filter }: { filter: Filter }) {
  const { projects, reloadProjects, notify, confirm, saveClips } = useApp();
  const [clips, setClips] = useState<Clip[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [format, setFormat] = useState<FormatFilter>("all");
  const [playing, setPlaying] = useState<number | null>(null);
  const [shareTarget, setShareTarget] = useState<ShareTarget | null>(null);
  const sys = useSystem();
  const compact = useCompact();
  const reveal = (clipId?: number) => api.system.reveal(clipId).catch((e: Error) => notify(e.message, "error"));

  const load = useCallback(async () => {
    try {
      setClips(await api.clips.list(filter === "none" ? { unassigned: true } : { projectId: filter }));
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setLoaded(true);
    }
  }, [filter, notify]);

  useEffect(() => {
    load();
    window.addEventListener(JOBS_CHANGED, load);
    return () => window.removeEventListener(JOBS_CHANGED, load);
  }, [load]);

  const inProgress = clips.some((c) => c.status === "pending" || c.status === "processing");
  useEffect(() => {
    if (!inProgress) return;
    const id = window.setInterval(load, 3000);
    return () => window.clearInterval(id);
  }, [inProgress, load]);

  const assign = async (clip: Clip, pid: number | null) => {
    await api.clips.update(clip.id, pid ? { project_id: pid } : { detach_project: true });
    await Promise.all([load(), reloadProjects()]);
  };

  const remove = async (clip: Clip) => {
    if (!(await confirm("Supprimer l'extrait ?", "Le fichier vidéo sera supprimé du disque.", true))) return;
    await api.clips.remove(clip.id);
    await Promise.all([load(), reloadProjects()]);
  };

  const retry = async (clip: Clip) => {
    await api.clips.retry(clip.id);
    notify("Export relancé");
    await load();
  };

  const visible = clips.filter((c) => format === "all" || c.aspect === format);
  const readyClips = visible.filter((c) => c.status === "ready");
  const readyIds = readyClips.map((c) => c.id);

  return (
    <div className="page">
      <div className="page-head library-head">
        <h1>Bibliothèque</h1>
        <span className="dim">{visible.length} extrait{visible.length > 1 ? "s" : ""}</span>
        <div className="spacer" />
        <div className="segmented">
          {(["all", "original", "9:16"] as const).map((f) => (
            <button key={f} className={format === f ? "active" : ""} onClick={() => setFormat(f)}>
              {f === "all" ? (compact ? "Tous" : "Tous formats") : f === "original" ? "16:9" : "9:16"}
            </button>
          ))}
        </div>
        <Select<string>
          className="filter-select"
          value={filter === null ? "" : String(filter)}
          onChange={(v) => navigate(v ? `/library?project=${v}` : "/library")}
          options={[
            { value: "", label: "Tous les projets" },
            { value: "none", label: "Sans projet" },
            ...projects.map((p) => ({ value: String(p.id), label: p.title })),
          ]}
        />
        {sys.desktop && (
          <button className="btn" title={sys.media_dir ?? ""} onClick={() => reveal()}>
            <FolderOpen size={14} /> Ouvrir le dossier
          </button>
        )}
        <button
          className="btn"
          disabled={!readyIds.length}
          title={sys.remote ? "Enregistrer les extraits affichés sur ce téléphone" : "Envoyer les extraits affichés sur un téléphone"}
          onClick={() => (sys.remote ? saveClips(readyClips) : setShareTarget({ clipIds: readyIds }))}
        >
          {sys.remote ? <Download size={14} /> : <Smartphone size={14} />} {sys.remote ? "Tout enregistrer" : "Envoyer sur mobile"}
        </button>
      </div>

      {loaded && !visible.length && (
        <div className="empty">
          <Film size={28} />
          <strong>Aucun extrait</strong>
          <span>Ouvre une vidéo depuis la recherche pour créer tes premiers extraits.</span>
        </div>
      )}

      <div className="grid">
        {visible.map((c) => (
          <div key={c.id} className={`card clip-card ${playing === c.id ? "playing" : ""}`}>
            <div className={`thumb ${c.aspect === "9:16" ? "contain" : ""}`}>
              {c.status === "ready" && c.file_url ? (
                playing === c.id ? (
                  <video src={c.file_url} autoPlay controls playsInline onEnded={() => setPlaying(null)} />
                ) : (
                  <div onClick={() => setPlaying(c.id)} style={{ height: "100%" }}>
                    {c.thumb_url && <img src={c.thumb_url} alt="" loading="lazy" />}
                    <div className="play-hint"><Play size={28} fill="#fff" /></div>
                  </div>
                )
              ) : (
                <div className="clip-state">
                  {c.status === "error" ? (
                    <><AlertCircle size={20} className="err" /> Échec de l'export</>
                  ) : c.status === "processing" ? (
                    <><Loader2 size={20} className="spin" /> Export en cours</>
                  ) : (
                    <><Clock size={20} /> En attente</>
                  )}
                </div>
              )}
              {playing !== c.id && (
                <div className="tags">
                  {c.aspect === "9:16" && <span className="badge">9:16</span>}
                  {c.origin === "heatmap" && <span className="badge">Pic</span>}
                </div>
              )}
              {playing !== c.id && <span className="duration">{(c.end - c.start).toFixed(1)} s</span>}
            </div>
            <div className="card-body">
              <div className="card-title ellipsis" title={c.source_title}>{c.source_title}</div>
              <div className="card-meta ellipsis">
                {c.label && <>{c.label} · </>}
                <span className="mono">{fmtTime(c.start)} → {fmtTime(c.end)}</span>
              </div>
              {c.error && <div className="clip-error">{c.error}</div>}
              <ProjectSelect className="clip-project" value={c.project_id} onChange={(pid) => assign(c, pid)} emptyLabel="Sans projet" />
              <div className="clip-actions">
                <span className="grow" />
                {c.status === "ready" && !sys.remote && (
                  <button className="icon-btn" title="Envoyer sur mobile" onClick={() => setShareTarget({ clipIds: [c.id] })}>
                    <Smartphone size={15} />
                  </button>
                )}
                {c.file_url &&
                  (sys.remote ? (
                    c.status === "ready" && (
                      <button className="btn sm save-btn" onClick={() => saveClips([c])}>
                        <Download size={14} /> Enregistrer
                      </button>
                    )
                  ) : sys.desktop ? (
                    <button className="icon-btn" title="Afficher dans le dossier" onClick={() => reveal(c.id)}>
                      <FolderOpen size={15} />
                    </button>
                  ) : (
                    <a className="icon-btn" href={c.file_url} download title="Télécharger">
                      <Download size={15} />
                    </a>
                  ))}
                <a className="icon-btn" href={`#/video/${c.provider}/${c.source_id}`} title="Ouvrir la source dans l'éditeur">
                  <ExternalLink size={15} />
                </a>
                {(c.status === "error" || c.status === "ready") && (
                  <button className="icon-btn" title={c.status === "error" ? "Réessayer" : "Ré-exporter"} onClick={() => retry(c)}>
                    <RotateCw size={15} />
                  </button>
                )}
                <button className="icon-btn danger" title="Supprimer" onClick={() => remove(c)}>
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
      {shareTarget && <ShareDialog target={shareTarget} onClose={() => setShareTarget(null)} />}
    </div>
  );
}
