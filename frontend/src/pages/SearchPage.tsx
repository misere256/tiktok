import { Check, Flame, Loader2, RectangleHorizontal, RectangleVertical, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent, type MouseEvent } from "react";
import { api } from "../api";
import ProjectSelect from "../components/ProjectSelect";
import Select from "../components/Select";
import { useApp } from "../context";
import { navigate } from "../router";
import type { Aspect, VideoSummary } from "../types";
import { fmtTime, fmtViews } from "../utils";

const cache = new Map<string, VideoSummary[]>();

export default function SearchPage({ query }: { query: string }) {
  const { activeProjectId, notify } = useApp();
  const [input, setInput] = useState(query);
  const [results, setResults] = useState<VideoSummary[]>(() => cache.get(query) ?? []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<Map<string, VideoSummary>>(new Map());
  const [perVideo, setPerVideo] = useState(3);
  const [aspect, setAspect] = useState<Aspect>("original");
  const [projectId, setProjectId] = useState<number | null>(activeProjectId);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => setProjectId(activeProjectId), [activeProjectId]);

  useEffect(() => {
    setInput(query);
    if (!query) return setResults([]);
    const hit = cache.get(query);
    if (hit) return setResults(hit);
    let alive = true;
    setLoading(true);
    setError(null);
    api.videos
      .search(query)
      .then((r) => {
        cache.set(query, r);
        if (alive) setResults(r);
      })
      .catch((e: Error) => alive && setError(e.message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [query]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const q = input.trim();
    if (!q) return;
    cache.delete(q);
    navigate(`/search?q=${encodeURIComponent(q)}`);
  };

  const toggle = (v: VideoSummary) =>
    setSelected((s) => {
      const n = new Map(s);
      if (n.has(v.id)) n.delete(v.id);
      else n.set(v.id, v);
      return n;
    });

  const onCardClick = (e: MouseEvent, v: VideoSummary) => {
    // En mode sélection, un clic sélectionne au lieu d'ouvrir
    if (selected.size > 0 || e.shiftKey || e.metaKey || e.ctrlKey) {
      e.preventDefault();
      toggle(v);
    }
  };

  const allSelected = results.length > 0 && results.every((v) => selected.has(v.id));
  const selectAll = () =>
    setSelected((s) => {
      const n = new Map(s);
      if (allSelected) results.forEach((v) => n.delete(v.id));
      else results.forEach((v) => n.set(v.id, v));
      return n;
    });

  const launch = async () => {
    setSubmitting(true);
    try {
      const videos = [...selected.values()].map((v) => ({ provider: v.provider, id: v.id, title: v.title }));
      await api.batch.moments({ videos, project_id: projectId, aspect, max_moments: perVideo });
      notify(`Extraction des pics lancée sur ${videos.length} vidéo(s). Suivi dans « Tâches ».`, "success");
      setSelected(new Map());
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page">
      <div className="page-head">
        <form className="search-bar" onSubmit={submit}>
          <Search size={15} />
          <input
            autoFocus
            placeholder="Rechercher sur YouTube ou coller un lien…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
        </form>
        <button className="btn primary" onClick={submit} disabled={loading}>
          {loading ? <Loader2 size={14} className="spin" /> : <Search size={14} />} Rechercher
        </button>
      </div>

      {error && <div className="toast toast-error" style={{ marginBottom: 12 }}>{error}</div>}

      {!query && !results.length && (
        <div className="empty">
          <Search size={28} />
          <strong>Trouve une vidéo source</strong>
          <span>Recherche par mots-clés ou colle un lien YouTube. Sélectionne plusieurs résultats pour extraire leurs pics de revisionnage en une fois.</span>
        </div>
      )}

      {results.length > 0 && (
        <div className="results-toolbar">
          <span>{results.length} résultats</span>
          <button className="btn ghost sm" onClick={selectAll}>
            {allSelected ? "Désélectionner tout" : "Tout sélectionner"}
          </button>
          {selected.size === 0 && <span className="dim">Astuce : coche des vidéos pour extraire leurs pics en lot</span>}
        </div>
      )}

      <div className={`grid ${selected.size ? "selecting" : ""}`}>
        {results.map((v) => {
          const isSel = selected.has(v.id);
          return (
            <div key={v.id} className={`card ${isSel ? "selected" : ""}`}>
              <button className="select-box" onClick={() => toggle(v)} aria-label="Sélectionner">
                {isSel && <Check size={14} strokeWidth={3} />}
              </button>
              <a href={`#/video/${v.provider}/${v.id}`} onClick={(e) => onCardClick(e, v)}>
                <div className="thumb">
                  <img src={v.thumbnail} alt="" loading="lazy" />
                  {v.duration != null && <span className="duration">{fmtTime(v.duration)}</span>}
                </div>
                <div className="card-body">
                  <div className="card-title clamp-2">{v.title}</div>
                  <div className="card-meta ellipsis">
                    {v.channel}
                    {v.view_count != null && ` · ${fmtViews(v.view_count)}`}
                  </div>
                </div>
              </a>
            </div>
          );
        })}
      </div>

      {selected.size > 0 && (
        <div className="action-bar-wrap">
          <div className="action-bar">
            <strong>{selected.size} vidéo{selected.size > 1 ? "s" : ""}</strong>
            <div className="sep" />
            <div className="row muted">
              Pics / vidéo
              <Select<number>
                size="sm"
                className="num-select"
                value={perVideo}
                onChange={setPerVideo}
                options={[1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }))}
              />
            </div>
            <div className="segmented">
              <button className={aspect === "original" ? "active" : ""} onClick={() => setAspect("original")}>
                <RectangleHorizontal size={14} /> 16:9
              </button>
              <button className={aspect === "9:16" ? "active" : ""} onClick={() => setAspect("9:16")}>
                <RectangleVertical size={14} /> 9:16
              </button>
            </div>
            <ProjectSelect value={projectId} onChange={setProjectId} />
            <div className="sep" />
            <button className="icon-btn" title="Annuler la sélection" onClick={() => setSelected(new Map())}>
              <X size={16} />
            </button>
            <button className="btn primary" disabled={submitting} onClick={launch}>
              {submitting ? <Loader2 size={14} className="spin" /> : <Flame size={14} />} Extraire les pics
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
