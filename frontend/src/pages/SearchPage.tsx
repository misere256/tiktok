import { Check, ChevronDown, Flame, Loader2, RectangleHorizontal, RectangleVertical, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent, type MouseEvent } from "react";
import { api } from "../api";
import ProjectSelect from "../components/ProjectSelect";
import Select from "../components/Select";
import { useApp } from "../context";
import { isTouch } from "../system";
import { navigate } from "../router";
import type { Aspect, VideoSummary } from "../types";
import { fmtTime, fmtViews } from "../utils";

// Résultats déjà chargés par recherche (retour arrière sans recharger), avec le curseur de la suite
type Loaded = { items: VideoSummary[]; next: string | null };
const cache = new Map<string, Loaded>();

export default function SearchPage({ query }: { query: string }) {
  const { activeProjectId, notify } = useApp();
  const [input, setInput] = useState(query);
  const [results, setResults] = useState<VideoSummary[]>(() => cache.get(query)?.items ?? []);
  const [next, setNext] = useState<string | null>(() => cache.get(query)?.next ?? null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<Map<string, VideoSummary>>(new Map());
  const [perVideo, setPerVideo] = useState(3);
  const [aspect, setAspect] = useState<Aspect>("original");
  const [projectId, setProjectId] = useState<number | null>(activeProjectId);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => setProjectId(activeProjectId), [activeProjectId]);

  useEffect(() => {
    setInput(query);
    setError(null);
    if (!query) {
      setResults([]);
      setNext(null);
      return;
    }
    const hit = cache.get(query);
    if (hit) {
      setResults(hit.items);
      setNext(hit.next);
      return;
    }
    let alive = true;
    setLoading(true);
    setResults([]);
    setNext(null);
    api.videos
      .search(query)
      .then((r) => {
        cache.set(query, { items: r.items, next: r.next_cursor });
        if (!alive) return;
        setResults(r.items);
        setNext(r.next_cursor);
      })
      .catch((e: Error) => alive && setError(e.message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [query]);

  const loadMore = async () => {
    if (!next || loadingMore) return;
    setLoadingMore(true);
    try {
      const r = await api.videos.search(query, next);
      setResults((prev) => {
        // Sécurité : pas de doublon si YouTube renvoie deux fois la même vidéo
        const ids = new Set(prev.map((v) => v.id));
        const items = [...prev, ...r.items.filter((v) => !ids.has(v.id))];
        cache.set(query, { items, next: r.next_cursor });
        return items;
      });
      setNext(r.next_cursor);
    } catch (e) {
      notify((e as Error).message, "error");
      // Suite expirée : on garde les résultats affichés, le bouton disparaît
      setNext(null);
      cache.set(query, { items: results, next: null });
    } finally {
      setLoadingMore(false);
    }
  };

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
            autoFocus={!isTouch()}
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

      {query && !loading && !error && !results.length && (
        <div className="empty">
          <Search size={28} />
          <strong>Aucun résultat</strong>
          <span>Essaie d'autres mots-clés, ou colle directement le lien de la vidéo.</span>
        </div>
      )}

      {loading && !results.length && (
        <div className="empty">
          <Loader2 size={24} className="spin" />
          <span>Recherche sur YouTube…</span>
        </div>
      )}

      {results.length > 0 && (
        <div className="results-toolbar">
          <span>
            {results.length} résultat{results.length > 1 ? "s" : ""}
            {next ? " chargés" : ""}
          </span>
          <button className="btn ghost sm" onClick={selectAll}>
            {allSelected ? "Désélectionner tout" : "Tout sélectionner (chargés)"}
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

      {results.length > 0 && (
        <div className={`load-more ${selected.size ? "with-bar" : ""}`}>
          {next ? (
            <button className="btn" onClick={loadMore} disabled={loadingMore}>
              {loadingMore ? <Loader2 size={14} className="spin" /> : <ChevronDown size={14} />}
              {loadingMore ? "Chargement…" : "Charger plus de résultats"}
            </button>
          ) : (
            !loading && <span className="dim">Fin des résultats</span>
          )}
        </div>
      )}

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
