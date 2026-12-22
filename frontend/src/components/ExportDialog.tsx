import { Loader2, RectangleHorizontal, RectangleVertical, Scissors, X } from "lucide-react";
import { useEffect, useRef, type FormEvent } from "react";
import { useApp } from "../context";
import { isTouch } from "../system";
import type { Aspect, Range, VideoDetails } from "../types";
import { fmtTime } from "../utils";
import ProjectSelect from "./ProjectSelect";

export interface ExportItem extends Range {
  /** Libellé affiché dans le récap (ex. « Pic 2 ») */
  name?: string;
}

interface Props {
  video: VideoDetails;
  items: ExportItem[];
  aspect: Aspect;
  cropX: number;
  projectId: number | null;
  label: string;
  busy: boolean;
  onAspect: (a: Aspect) => void;
  onProject: (id: number | null) => void;
  onLabel: (l: string) => void;
  onSubmit: () => void;
  onClose: () => void;
}

const FORMATS: { value: Aspect; title: string; size: string; icon: typeof RectangleHorizontal }[] = [
  { value: "original", title: "Original", size: "16:9 · format source", icon: RectangleHorizontal },
  { value: "9:16", title: "Vertical", size: "9:16 · 1080×1920", icon: RectangleVertical },
];

/** Confirmation d'export : réglages à gauche, récapitulatif du ou des extraits à droite */
export default function ExportDialog(p: Props) {
  const { projects } = useApp();
  const labelRef = useRef<HTMLInputElement>(null);
  const multi = p.items.length > 1;
  const total = p.items.reduce((s, r) => s + (r.end - r.start), 0);
  const duration = p.video.duration || Math.max(...p.items.map((r) => r.end));
  const projectName = projects.find((x) => x.id === p.projectId)?.title ?? "Aucun projet";

  useEffect(() => {
    if (!isTouch()) labelRef.current?.focus(); // sur téléphone, le clavier masquerait la fenêtre
    const onKey = (e: KeyboardEvent) => {
      // Une autre boîte (ex. « Nouveau projet ») ou un menu ouvert par-dessus garde la main
      if (e.key !== "Escape" || document.querySelectorAll(".dialog-backdrop").length > 1 || document.querySelector(".select-menu")) return;
      p.onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!p.busy) p.onSubmit();
  };

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && p.onClose()}>
      <form className="dialog export-dialog" onSubmit={submit}>
        <div className="export-head">
          <div>
            <div className="dialog-title">{multi ? `Exporter ${p.items.length} extraits` : "Exporter l'extrait"}</div>
            <div className="hint">Le fichier rejoint la file d'export et apparaît dans la bibliothèque.</div>
          </div>
          <button type="button" className="icon-btn" title="Fermer (Échap)" onClick={p.onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="export-body">
          {/* ---- Réglages ---- */}
          <div className="export-form">
            <label className="field">
              <span>Projet</span>
              <ProjectSelect value={p.projectId} onChange={p.onProject} />
            </label>
            <label className="field">
              <span>{multi ? "Préfixe du nom" : "Nom"} <em className="dim">(optionnel)</em></span>
              <input ref={labelRef} value={p.label} onChange={(e) => p.onLabel(e.target.value)} placeholder="ex. refrain, punchline…" />
            </label>
            <div className="field">
              <span>Format</span>
              <div className="format-cards">
                {FORMATS.map((f) => (
                  <button
                    key={f.value}
                    type="button"
                    className={`format-card ${p.aspect === f.value ? "active" : ""}`}
                    onClick={() => p.onAspect(f.value)}
                  >
                    <f.icon size={18} />
                    <span className="grow">
                      <b>{f.title}</b>
                      <small>{f.size}</small>
                    </span>
                  </button>
                ))}
              </div>
              {p.aspect === "9:16" && <span className="hint">Le cadrage se règle en glissant le cadre sur la vidéo.</span>}
            </div>
          </div>

          {/* ---- Récapitulatif ---- */}
          <div className="export-recap">
            <div className={`recap-preview ${p.aspect === "9:16" ? "vertical" : ""}`}>
              <div
                className="recap-img"
                style={{
                  backgroundImage: `url(${p.video.thumbnail})`,
                  backgroundPosition: p.aspect === "9:16" ? `${p.cropX * 100}% center` : "center",
                }}
              />
            </div>
            <div className="recap-title clamp-2" title={p.video.title}>{p.video.title}</div>

            <div className="recap-bar" title="Position dans la vidéo">
              {p.items.map((r, i) => (
                <div key={i} style={{ left: `${(r.start / duration) * 100}%`, width: `${Math.max(0.6, ((r.end - r.start) / duration) * 100)}%` }} />
              ))}
            </div>

            {multi ? (
              <div className="recap-list">
                {p.items.map((r, i) => (
                  <div key={i}>
                    <span>{r.name ?? `Extrait ${i + 1}`}</span>
                    <b>{fmtTime(r.start)} → {fmtTime(r.end)}</b>
                  </div>
                ))}
              </div>
            ) : (
              <dl className="recap-grid">
                <dt>Entrée</dt><dd>{fmtTime(p.items[0].start, true)}</dd>
                <dt>Sortie</dt><dd>{fmtTime(p.items[0].end, true)}</dd>
              </dl>
            )}
            <dl className="recap-grid">
              <dt>Durée{multi ? " totale" : ""}</dt><dd>{total < 60 ? `${total.toFixed(1)} s` : fmtTime(total)}</dd>
              <dt>Format</dt><dd>{p.aspect === "9:16" ? "Vertical 1080×1920" : "Original"}</dd>
              <dt>Projet</dt><dd className="ellipsis">{projectName}</dd>
            </dl>
          </div>
        </div>

        <div className="dialog-actions export-actions">
          <span className="hint grow">
            <kbd className="kbd">Entrée</kbd> exporter · <kbd className="kbd">Échap</kbd> annuler
          </span>
          <button type="button" className="btn ghost" onClick={p.onClose}>
            Annuler
          </button>
          <button className="btn primary" disabled={p.busy}>
            {p.busy ? <Loader2 size={14} className="spin" /> : <Scissors size={14} />}
            {multi ? `Exporter ${p.items.length} extraits` : "Exporter"}
          </button>
        </div>
      </form>
    </div>
  );
}
