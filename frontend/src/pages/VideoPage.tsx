import {
  ArrowLeft,
  Check,
  ExternalLink,
  Flame,
  Loader2,
  Pause,
  Play,
  RectangleHorizontal,
  RectangleVertical,
  Repeat,
  Scissors,
  VideoOff,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import ExportDialog, { type ExportItem } from "../components/ExportDialog";
import LocalPlayer from "../components/LocalPlayer";
import TimeInput from "../components/TimeInput";
import Timeline from "../components/Timeline";
import YouTubePlayer, { type PlayerHandle } from "../components/YouTubePlayer";
import { useApp } from "../context";
import { setTrackedExports, trackedExports } from "../save";
import { isTouch, useCompact, useSystem } from "../system";
import type { Aspect, ClipRequest, Range, VideoDetails } from "../types";
import { clamp, fmtTime, fmtViews } from "../utils";

const CROP_RATIO = 9 / 16 / (16 / 9); // largeur d'une fenêtre 9:16 dans une image 16:9

/** Sur téléphone, un extrait de 20 s dans une vidéo d'une heure serait invisible : on cadre autour de lui */
function frame(r: Range, duration: number): Range {
  const pad = Math.max(8, (r.end - r.start) * 1.2);
  return { start: clamp(r.start - pad, 0, duration), end: clamp(r.end + pad, 0, duration) };
}

interface PendingExport {
  items: ExportItem[];
  origin: "manual" | "heatmap";
}

export default function VideoPage({ provider, videoId }: { provider: string; videoId: string }) {
  const { activeProjectId, notify } = useApp();
  const sys = useSystem();
  const [touch] = useState(isTouch);
  const compact = useCompact();
  const [peaksOpen, setPeaksOpen] = useState(false); // téléphone : volet de la liste des pics
  // Les téléphones exigent que la toute première lecture vienne d'un toucher dans le lecteur YouTube lui-même
  const [started, setStarted] = useState(false);
  const player = useRef<PlayerHandle>(null);
  const previewEnd = useRef<number | null>(null);

  const [video, setVideo] = useState<VideoDetails | null>(null);
  const [error, setError] = useState<string | null>(null);
  // YouTube refuse la lecture hors de son site : l'app utilise son propre lecteur (et, s'il échoue, le dit)
  const [local, setLocal] = useState(false);
  const [embedError, setEmbedError] = useState(false);
  const wantPlay = useRef(false);
  const playingNow = useRef(false);
  const [current, setCurrent] = useState(0);
  const [playing, setPlaying] = useState(false);
  playingNow.current = playing;
  const [sel, setSel] = useState<Range>({ start: 0, end: 10 });
  const [view, setView] = useState<Range>({ start: 0, end: 1 });

  const [aspect, setAspect] = useState<Aspect>("original");
  const [cropX, setCropX] = useState(0.5);
  const [projectId, setProjectId] = useState<number | null>(activeProjectId);
  const [label, setLabel] = useState("");
  const [checked, setChecked] = useState<Set<number>>(new Set());
  const [pending, setPending] = useState<PendingExport | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.videos
      .details(provider, videoId)
      .then((v) => {
        setVideo(v);
        setLocal(!v.embeddable);
        const dur = v.duration ?? 0;
        const first = v.moments[0] ? { start: v.moments[0].start, end: v.moments[0].end } : { start: 0, end: Math.min(10, dur || 10) };
        setSel(first);
        setView(touch && dur ? frame(first, dur) : { start: 0, end: dur || 1 });
        if (touch) setCurrent(first.start); // la lecture partira du pic
      })
      .catch((e: Error) => setError(e.message));
  }, [provider, videoId, touch]);

  useEffect(() => {
    if (!playing || started) return;
    const id = window.setTimeout(() => setStarted(true), 800); // une lecture refusée retombe avant
    return () => window.clearTimeout(id);
  }, [playing, started]);

  const duration = video?.duration ?? 0;

  // ---- Lecture ----
  const onTime = useCallback((t: number) => {
    setCurrent(t);
    if (previewEnd.current != null && t >= previewEnd.current) {
      previewEnd.current = null;
      player.current?.pause();
    }
  }, []);

  const seek = useCallback(
    (t: number, play = false) => {
      previewEnd.current = null;
      player.current?.seek(clamp(t, 0, duration || t), play);
    },
    [duration],
  );

  const hintTouch = useCallback(() => {
    if (!touch || started || local) return;
    window.setTimeout(() => {
      if (!playingNow.current) notify("Touche d'abord la vidéo pour lancer la lecture");
    }, 1500);
  }, [touch, started, local, notify]);

  const playRange = useCallback((r: Range) => {
    wantPlay.current = true;
    player.current?.seek(r.start, true);
    previewEnd.current = r.end;
    hintTouch();
  }, [hintTouch]);

  const pickMoment = useCallback(
    (m: Range) => {
      setSel({ start: m.start, end: m.end });
      if (touch) setView(frame(m, duration));
      seek(m.start);
    },
    [touch, duration, seek],
  );

  const togglePlay = useCallback(() => {
    previewEnd.current = null;
    wantPlay.current = true;
    player.current?.toggle();
    hintTouch();
  }, [hintTouch]);

  // La timeline suit la tête de lecture pendant la lecture
  useEffect(() => {
    if (!playing) return;
    const len = view.end - view.start;
    if (current > view.end || current < view.start) {
      const s = clamp(current - len * 0.1, 0, Math.max(0, duration - len));
      setView({ start: s, end: s + len });
    }
  }, [current, playing, view, duration]);

  // ---- Bornes ----
  const setIn = useCallback(
    (t: number) => setSel((s) => ({ start: clamp(t, 0, duration), end: s.end > t + 0.2 ? s.end : clamp(t + 10, 0, duration) })),
    [duration],
  );
  const setOut = useCallback(
    (t: number) => setSel((s) => ({ start: s.start < t - 0.2 ? s.start : clamp(t - 10, 0, duration), end: clamp(t, 0, duration) })),
    [duration],
  );

  // ---- Export ----
  const openExport = useCallback((p: PendingExport) => {
    setPeaksOpen(false);
    player.current?.pause();
    setPending(p);
  }, []);

  const runExport = useCallback(
    async (p: PendingExport) => {
      if (!video || busy) return;
      const base = label.trim();
      const reqs: ClipRequest[] = p.items.map((r) => ({
        project_id: projectId,
        provider: video.provider,
        source_id: video.id,
        source_url: video.url,
        source_title: video.title,
        source_channel: video.channel,
        start: Math.round(r.start * 100) / 100,
        end: Math.round(r.end * 100) / 100,
        aspect,
        crop_x: cropX,
        label: r.name ? (base ? `${base} · ${r.name}` : r.name) : base,
        tags: [],
        origin: p.origin,
      }));
      setBusy(true);
      try {
        const made = reqs.length === 1 ? [await api.clips.create(reqs[0])] : await api.clips.createMany(reqs);
        if (sys.remote) setTrackedExports([...trackedExports(), ...made.map((c) => c.id)]);
        notify(
          reqs.length === 1
            ? `Extrait ${fmtTime(reqs[0].start)} → ${fmtTime(reqs[0].end)} ajouté à la file d'export`
            : `${reqs.length} extraits ajoutés à la file d'export`,
          "success",
        );
        if (p.origin === "heatmap") setChecked(new Set());
        setPending(null);
      } catch (e) {
        notify((e as Error).message, "error");
      } finally {
        setBusy(false);
      }
    },
    [video, busy, label, projectId, aspect, cropX, notify, sys.remote],
  );

  const cutExport = useCallback((): PendingExport => ({ items: [{ ...sel }], origin: "manual" }), [sel]);

  // ---- Raccourcis clavier ----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (pending || el.closest("input, textarea, .select-menu") || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = player.current?.getTime() ?? current;
      switch (e.key.toLowerCase()) {
        case " ":
          e.preventDefault();
          if (el.tagName === "BUTTON") el.blur(); // évite de re-cliquer le bouton qui a le focus
          togglePlay();
          break;
        case "i":
          setIn(t);
          break;
        case "o":
          setOut(t);
          break;
        case "p":
          playRange(sel);
          break;
        case "e":
          // E : confirmation · Maj+E : export direct avec les derniers réglages
          e.preventDefault(); // sinon la touche atterrit dans le champ « Nom » de la modale
          if (e.shiftKey) runExport(cutExport());
          else openExport(cutExport());
          break;
        case "arrowleft":
          e.preventDefault();
          seek(t - (e.shiftKey ? 0.1 : 1));
          break;
        case "arrowright":
          e.preventDefault();
          seek(t + (e.shiftKey ? 0.1 : 1));
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, pending, sel, togglePlay, setIn, setOut, playRange, seek, openExport, runExport, cutExport]);

  if (error)
    return (
      <div className="page">
        <div className="empty">
          <VideoOff size={28} />
          <strong>Impossible de charger la vidéo</strong>
          <span>{error}</span>
          <a className="btn" href="#/search">Retour à la recherche</a>
        </div>
      </div>
    );

  if (!video)
    return (
      <div className="page">
        <div className="empty">
          <Loader2 size={22} className="spin" />
          Chargement de la vidéo…
          {compact && <button className="btn ghost" onClick={() => history.back()}>Retour</button>}
        </div>
      </div>
    );

  const len = sel.end - sel.start;
  const moments = video.moments;
  const allChecked = moments.length > 0 && checked.size === moments.length;
  const toggleChecked = (i: number) =>
    setChecked((s) => {
      const n = new Set(s);
      if (n.has(i)) n.delete(i);
      else n.add(i);
      return n;
    });
  const peakItem = (i: number): ExportItem => ({ start: moments[i].start, end: moments[i].end, name: `Pic ${i + 1}` });

  const isActive = (m: Range) => Math.abs(sel.start - m.start) < 0.05 && Math.abs(sel.end - m.end) < 0.05;
  const now = () => player.current?.getTime() || current;
  // Réglage fin d'une borne : la vidéo montre l'image correspondante
  const trimIn = (t: number) => {
    const v = clamp(t, 0, sel.end - 0.2);
    setSel({ ...sel, start: v });
    seek(v);
  };
  const trimOut = (t: number) => {
    const v = clamp(t, sel.start + 0.2, duration);
    setSel({ ...sel, end: v });
    seek(v);
  };
  const timeline = (
          <Timeline
            duration={duration}
            heatmap={video.heatmap}
            moments={moments}
            chapters={video.chapters}
            current={current}
            sel={sel}
            view={view}
            onSelChange={setSel}
            onSeek={(t) => seek(t)}
            onViewChange={setView}
            onPickMoment={pickMoment}
            compact={compact}
            onPlaySelection={() => playRange(sel)}
          />
  );
  const formatToggle = (
            <div className="segmented" title="Format de l'export">
              <button className={aspect === "original" ? "active" : ""} onClick={() => setAspect("original")} title="Format d'origine (16:9)">
                <RectangleHorizontal size={14} /> 16:9
              </button>
              <button className={aspect === "9:16" ? "active" : ""} onClick={() => setAspect("9:16")} title="Vertical : glisse le cadre sur la vidéo">
                <RectangleVertical size={14} /> 9:16
              </button>
            </div>
  );

  return (
    <div className="page">
      <div className="editor-head">
        <button className="icon-btn lg" title="Retour" onClick={() => history.back()}>
          <ArrowLeft size={18} />
        </button>
        <div className="grow">
          <h1 className="clamp-2">{video.title}</h1>
          <div className="card-meta">
            {video.channel}
            {video.view_count != null && ` · ${fmtViews(video.view_count)}`} · {fmtTime(video.duration)}
          </div>
        </div>
        <a className="btn ghost" href={`${video.url}&t=${Math.floor(current)}s`} target="_blank" rel="noreferrer">
          <ExternalLink size={14} /> YouTube
        </a>
      </div>

      <div className="editor">
        <div className="editor-main">
          {/* ---- Lecteur ---- */}
          <div className="stage">
            {local ? (
              <LocalPlayer
                ref={player}
                src={api.videos.previewUrl(video.provider, video.id)}
                startAt={current}
                autoPlay={wantPlay.current}
                onTime={onTime}
                onPlayingChange={setPlaying}
                onError={() => setEmbedError(true)}
              />
            ) : (
              <YouTubePlayer
                ref={player}
                videoId={video.id}
                onTime={onTime}
                onPlayingChange={setPlaying}
                startAt={touch ? sel.start : 0}
                onError={() => {
                  setPlaying(false);
                  setLocal(true);
                }}
              />
            )}
            <div className={`stage-overlay ${touch && !started && !local ? "passthrough" : ""}`} onClick={togglePlay}>
              {aspect === "9:16" && <CropFrame cropX={cropX} onChange={setCropX} />}
              {!playing && !embedError && (started || local || !touch) && (
                <div className="stage-paused">
                  <Play size={22} fill="currentColor" />
                </div>
              )}
            </div>
            {compact && <span className="stage-time">{fmtTime(current, true)} / {fmtTime(duration)}</span>}
            {local && !embedError && <span className="stage-note">{compact ? "Aperçu 360p" : "Aperçu 360p · export en pleine qualité"}</span>}
            {embedError && (
              <div className="stage-msg">
                <VideoOff size={24} />
                <strong>Aperçu indisponible pour cette vidéo</strong>
                <span className="hint">La timeline et l'export fonctionnent quand même.</span>
              </div>
            )}
          </div>

          {/* ---- Commandes : version téléphone ---- */}
          {compact && (
            <>
              <div className="m-transport">
                <button className="m-set" onClick={() => setIn(now())}>Début ici</button>
                <button className="icon-btn" aria-label="Reculer d'une seconde" onClick={() => seek(now() - 1)}>−1 s</button>
                <button className="m-play" aria-label={playing ? "Pause" : "Lecture"} onClick={togglePlay}>
                  {playing ? <Pause size={20} fill="currentColor" /> : <Play size={20} fill="currentColor" />}
                </button>
                <button className="icon-btn" aria-label="Avancer d'une seconde" onClick={() => seek(now() + 1)}>+1 s</button>
                <button className="m-set" onClick={() => setOut(now())}>Fin ici</button>
              </div>
              {timeline}
              <div className="m-trim">
                <TrimField label="Début" value={sel.start} onChange={trimIn} />
                <TrimField label="Fin" value={sel.end} onChange={trimOut} />
              </div>
              {moments.length > 0 ? (
                <div className="m-peaks">
                  <button className="m-peaks-all" onClick={() => setPeaksOpen(true)}>
                    <Flame size={14} /> Pics
                    <span className="badge">{checked.size ? `${checked.size}/${moments.length}` : moments.length}</span>
                  </button>
                  <div className="m-peaks-strip">
                    {moments.map((m, i) => (
                      <button
                        key={i}
                        className={`m-peak ${isActive(m) ? "active" : ""}`}
                        onClick={() => {
                          pickMoment(m);
                          if (started || local) playRange(m);
                        }}
                      >
                        <b>{i + 1}</b> {fmtTime(m.start)}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="hint">Pas de pics de revisionnage pour cette vidéo.</div>
              )}
              <div className="m-bar">
                {formatToggle}
                <button className="btn primary" disabled={len <= 0} onClick={() => openExport(cutExport())}>
                  <Scissors size={15} /> Exporter le cut
                </button>
              </div>
            </>
          )}

          {/* ---- Transport ---- */}
          {!compact && <div className="transport">
            <button className="icon-btn lg" title="Lecture / pause (Espace)" onClick={togglePlay}>
              {playing ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" />}
            </button>
            <span className="timecode" title={`Durée totale ${fmtTime(duration)}`}>
              <strong>{fmtTime(current, true)}</strong>
            </span>
            <div className="sep" />
            <label className="mark" title="Point d'entrée (touche I : à la tête de lecture)">
              <span className="mark-tag">{touch ? "Début" : "IN"}</span>
              <TimeInput value={sel.start} onChange={(t) => t < sel.end - 0.2 && setSel({ ...sel, start: clamp(t, 0, duration) })} />
            </label>
            <label className="mark" title="Point de sortie (touche O : à la tête de lecture)">
              <span className="mark-tag">{touch ? "Fin" : "OUT"}</span>
              <TimeInput value={sel.end} onChange={(t) => t > sel.start + 0.2 && setSel({ ...sel, end: clamp(t, 0, duration) })} />
            </label>
            <button className="sel-len" title="Lire la sélection (P)" onClick={() => playRange(sel)}>
              <Repeat size={12} /> {len < 60 ? `${len.toFixed(1)} s` : fmtTime(len)}
            </button>
            <div className="transport-end">
            {formatToggle}
            <button className="btn primary" disabled={len <= 0} onClick={() => openExport(cutExport())} title="Exporter la sélection (E)">
              <Scissors size={14} /> Exporter le cut
            </button>
            </div>
          </div>}

          {touch && !compact && (
            <div className="touch-tools">
              <button className="btn" onClick={() => setIn(player.current?.getTime() || current)}>Début ici</button>
              <button className="btn" aria-label="Reculer d'une seconde" onClick={() => seek(current - 1)}>−1 s</button>
              <button className="btn" aria-label="Avancer d'une seconde" onClick={() => seek(current + 1)}>+1 s</button>
              <button className="btn" onClick={() => setOut(player.current?.getTime() || current)}>Fin ici</button>
            </div>
          )}

          {!compact && timeline}
          <div className="shortcuts">
            <span><kbd className="kbd">Espace</kbd> lecture</span>
            <span><kbd className="kbd">I</kbd> <kbd className="kbd">O</kbd> entrée / sortie à la tête de lecture</span>
            <span><kbd className="kbd">←</kbd> <kbd className="kbd">→</kbd> ±1 s (Maj ±0,1 s)</span>
            <span><kbd className="kbd">P</kbd> lire la sélection</span>
            <span><kbd className="kbd">E</kbd> exporter · <kbd className="kbd">Maj</kbd>+<kbd className="kbd">E</kbd> export direct</span>
            <span>Molette : zoom · Maj + molette : défiler</span>
          </div>
        </div>

        {/* ---- Pics de revisionnage ---- */}
        {peaksOpen && <div className="sheet-backdrop peaks-backdrop" onClick={() => setPeaksOpen(false)} />}
        <aside className={`panel peaks ${peaksOpen ? "open" : ""}`}>
          <div className="panel-head">
            <span className="row">
              <Flame size={14} className="err" /> Pics de revisionnage
              {moments.length > 0 && <span className="badge">{moments.length}</span>}
            </span>
            {compact && (
              <button className="icon-btn" aria-label="Fermer" onClick={() => setPeaksOpen(false)}>
                <X size={18} />
              </button>
            )}
          </div>
          {!moments.length ? (
            <div className="panel-body hint">YouTube ne fournit pas de données de revisionnage pour cette vidéo (souvent : trop récente ou peu vue).</div>
          ) : (
            <>
              <button className="peaks-toggle" onClick={() => setChecked(allChecked ? new Set() : new Set(moments.map((_, i) => i)))}>
                <span className={`check ${allChecked ? "on" : checked.size ? "partial" : ""}`}>
                  {allChecked ? <Check size={11} strokeWidth={3} /> : checked.size ? <span className="dash" /> : null}
                </span>
                {allChecked ? "Tout décocher" : "Tout cocher"}
                <span className="grow" />
                <span className="dim">triés par intensité</span>
              </button>
              <div className="peak-list">
                {moments.map((m, i) => {
                  const active = isActive(m);
                  const on = checked.has(i);
                  return (
                    <div
                      key={i}
                      className={`peak ${active ? "active" : ""} ${on ? "checked" : ""}`}
                      onClick={() => {
                        pickMoment(m);
                        setPeaksOpen(false);
                      }}
                      title="Clic : charger ce pic dans la timeline"
                    >
                      <button
                        className={`check ${on ? "on" : ""}`}
                        title={on ? "Décocher" : "Cocher pour l'export groupé"}
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleChecked(i);
                        }}
                      >
                        {on && <Check size={11} strokeWidth={3} />}
                      </button>
                      <span className="peak-rank">{i + 1}</span>
                      <div className="grow">
                        <div className="peak-time">
                          {fmtTime(m.start)} <span className="dim">→</span> {fmtTime(m.end)}
                        </div>
                        <div className="peak-meta">
                          <div className="score" title={`Intensité ${Math.round(m.score * 100)} %`}>
                            <div style={{ width: `${m.score * 100}%` }} />
                          </div>
                          <span>{(m.end - m.start).toFixed(0)} s</span>
                        </div>
                      </div>
                      <div className="peak-actions">
                        <button
                          className="icon-btn"
                          title="Lire ce pic"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSel({ start: m.start, end: m.end });
                            playRange(m);
                          }}
                        >
                          <Play size={13} />
                        </button>
                        <button
                          className="icon-btn"
                          title="Exporter ce pic"
                          onClick={(e) => {
                            e.stopPropagation();
                            openExport({ items: [peakItem(i)], origin: "heatmap" });
                          }}
                        >
                          <Scissors size={13} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="peaks-foot">
                <button
                  className={`btn block ${checked.size ? "primary" : ""}`}
                  disabled={!checked.size}
                  onClick={() => openExport({ items: [...checked].map(peakItem).sort((a, b) => a.start - b.start), origin: "heatmap" })}
                >
                  <Scissors size={14} />
                  {checked.size ? `Exporter ${checked.size} pic${checked.size > 1 ? "s" : ""}` : "Coche des pics à exporter"}
                </button>
              </div>
            </>
          )}
        </aside>
      </div>

      {pending && (
        <ExportDialog
          video={video}
          items={pending.items}
          aspect={aspect}
          cropX={cropX}
          projectId={projectId}
          label={label}
          busy={busy}
          onAspect={setAspect}
          onProject={setProjectId}
          onLabel={setLabel}
          onSubmit={() => runExport(pending)}
          onClose={() => setPending(null)}
        />
      )}
    </div>
  );
}

/** Cadre 9:16 déplaçable directement sur l'image */
function CropFrame({ cropX, onChange }: { cropX: number; onChange: (x: number) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; cx: number } | null>(null);
  const moved = useRef(false);

  return (
    <div
      ref={ref}
      className="crop-frame"
      title="Glisse pour recadrer"
      style={{ left: `${(1 - CROP_RATIO) * cropX * 100}%` }}
      onPointerDown={(e) => {
        e.stopPropagation();
        drag.current = { x: e.clientX, cx: cropX };
        moved.current = false;
        ref.current!.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!drag.current) return;
        const dx = e.clientX - drag.current.x;
        if (Math.abs(dx) > 3) moved.current = true;
        const width = ref.current!.parentElement!.getBoundingClientRect().width;
        onChange(clamp(drag.current.cx + dx / (width * (1 - CROP_RATIO)), 0, 1));
      }}
      onPointerUp={() => (drag.current = null)}
      onClick={(e) => moved.current && e.stopPropagation()}
    />
  );
}

/** Borne réglable au dixième de seconde (téléphone) */
function TrimField({ label, value, onChange }: { label: string; value: number; onChange: (t: number) => void }) {
  return (
    <div className="m-field">
      <button aria-label={`${label} : reculer de 0,1 s`} onClick={() => onChange(value - 0.1)}>−</button>
      <label>
        <span>{label}</span>
        <TimeInput value={value} onChange={onChange} />
      </label>
      <button aria-label={`${label} : avancer de 0,1 s`} onClick={() => onChange(value + 0.1)}>+</button>
    </div>
  );
}
