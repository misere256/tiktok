import { Maximize2, Play, ScanLine, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, type PointerEvent as ReactPointerEvent } from "react";
import type { Chapter, HeatPoint, Moment, Range } from "../types";
import { clamp, fmtTime } from "../utils";

interface Props {
  duration: number;
  heatmap: HeatPoint[];
  moments: Moment[];
  chapters: Chapter[];
  current: number;
  sel: Range;
  view: Range;
  onSelChange: (r: Range) => void;
  onSeek: (t: number) => void;
  onViewChange: (v: Range) => void;
  /** Choix d'un pic (par défaut : sélectionne et va au début) */
  onPickMoment?: (m: Moment) => void;
  /** Version téléphone : une seule rangée sous la piste, le zoom se fait en pinçant */
  compact?: boolean;
  onPlaySelection?: () => void;
}

const MIN_SEL = 0.2;
const MIN_VIEW = 3;
const SNAP_PX = 6;
const STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];

type Drag =
  | { kind: "in" | "out" }
  | { kind: "range"; offset: number; startX: number; moved: boolean }
  | { kind: "scrub" };

/** Chemin SVG (viewBox 1000×100) de la courbe de revisionnage sur l'intervalle `view` */
function heatPath(heatmap: HeatPoint[], duration: number, view: Range): string {
  if (!heatmap.length || !duration) return "";
  const len = view.end - view.start;
  const pts: [number, number][] = [[0, heatmap[0].value]];
  for (const h of heatmap) pts.push([(h.start_time + h.end_time) / 2, h.value]);
  pts.push([duration, heatmap[heatmap.length - 1].value]);
  const xy = pts.map(([t, v]) => [((t - view.start) / len) * 1000, 100 - v * 90]);
  let d = `M${xy[0][0].toFixed(1)},100`;
  for (const [x, y] of xy) d += ` L${x.toFixed(1)},${y.toFixed(1)}`;
  return `${d} L${xy[xy.length - 1][0].toFixed(1)},100 Z`;
}

export function zoomView(view: Range, duration: number, factor: number, anchor: number): Range {
  const len = view.end - view.start;
  const nl = clamp(len * factor, Math.min(MIN_VIEW, duration), duration);
  const s = clamp(anchor - (anchor - view.start) * (nl / len), 0, duration - nl);
  return { start: s, end: s + nl };
}

export default function Timeline(props: Props) {
  const { duration, heatmap, moments, chapters, current, sel, view, onViewChange, compact } = props;
  const areaRef = useRef<HTMLDivElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  // Doigts posés sur la timeline ; à deux : pincer zoome, glisser déplace
  const touches = useRef(new Map<number, number>());
  const pinch = useRef<{ dist: number; len: number; t: number } | null>(null);
  const lastSeek = useRef(0);
  const latest = useRef(props);
  latest.current = props;

  const len = view.end - view.start || 1;
  const pct = (t: number) => clamp(((t - view.start) / len) * 100, -2, 102);

  const tAt = (clientX: number) => {
    const r = trackRef.current!.getBoundingClientRect();
    const v = latest.current.view;
    return v.start + clamp((clientX - r.left) / r.width, 0, 1) * (v.end - v.start);
  };

  const snap = (t: number) => {
    const { view: v, moments: ms } = latest.current;
    const pps = trackRef.current!.getBoundingClientRect().width / (v.end - v.start);
    for (const c of ms.flatMap((m) => [m.start, m.end])) if (Math.abs(c - t) * pps < SNAP_PX) return c;
    return t;
  };

  /** Pendant le glissement d'une borne, on affiche l'image correspondante (limité à ~12 i/s) */
  const previewSeek = (t: number) => {
    const now = performance.now();
    if (now - lastSeek.current > 80) {
      lastSeek.current = now;
      latest.current.onSeek(t);
    }
  };

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    if (e.pointerType === "touch") {
      touches.current.set(e.pointerId, e.clientX);
      if (touches.current.size === 2) {
        const [a, b] = [...touches.current.values()];
        const v = latest.current.view;
        drag.current = null;
        pinch.current = { dist: Math.max(20, Math.abs(a - b)), len: v.end - v.start, t: tAt((a + b) / 2) };
        areaRef.current!.setPointerCapture(e.pointerId);
      }
      if (touches.current.size > 1) return;
    }
    const role = (e.target as HTMLElement).closest<HTMLElement>("[data-role]")?.dataset.role;
    const t = tAt(e.clientX);
    const { sel: s, onSeek, onSelChange, moments: ms } = latest.current;
    if (role === "in" || role === "out") {
      drag.current = { kind: role };
    } else if (role === "sel") {
      drag.current = { kind: "range", offset: t - s.start, startX: e.clientX, moved: false };
    } else if (role?.startsWith("moment:")) {
      const m = ms[Number(role.slice(7))];
      if (latest.current.onPickMoment) return latest.current.onPickMoment(m);
      onSelChange({ start: m.start, end: m.end });
      onSeek(m.start);
      return;
    } else if (role?.startsWith("chapter:")) {
      const c = latest.current.chapters[Number(role.slice(8))];
      // Clic : aller au début du chapitre · Maj+clic : sélectionner tout le chapitre
      if (e.shiftKey) onSelChange({ start: c.start_time, end: c.end_time });
      onSeek(c.start_time);
      return;
    } else {
      drag.current = { kind: "scrub" };
      onSeek(t);
    }
    areaRef.current!.setPointerCapture(e.pointerId);
    e.preventDefault();
  };

  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (touches.current.has(e.pointerId)) touches.current.set(e.pointerId, e.clientX);
    if (pinch.current && touches.current.size === 2) {
      const { duration: dur, onViewChange: change } = latest.current;
      const [a, b] = [...touches.current.values()];
      const r = trackRef.current!.getBoundingClientRect();
      const l = clamp((pinch.current.len * pinch.current.dist) / Math.max(20, Math.abs(a - b)), Math.min(MIN_VIEW, dur), dur);
      // L'instant pris entre les doigts reste sous les doigts
      const start = clamp(pinch.current.t - (((a + b) / 2 - r.left) / r.width) * l, 0, dur - l);
      change({ start, end: start + l });
      return;
    }
    const d = drag.current;
    if (!d) return;
    const { sel: s, duration: dur, onSelChange, onSeek } = latest.current;
    const t = tAt(e.clientX);
    if (d.kind === "in") {
      const v = clamp(snap(t), 0, s.end - MIN_SEL);
      onSelChange({ start: v, end: s.end });
      previewSeek(v);
    } else if (d.kind === "out") {
      const v = clamp(snap(t), s.start + MIN_SEL, dur);
      onSelChange({ start: s.start, end: v });
      previewSeek(v);
    } else if (d.kind === "range") {
      if (Math.abs(e.clientX - d.startX) > 3) d.moved = true;
      if (!d.moved) return;
      const l = s.end - s.start;
      const start = clamp(t - d.offset, 0, dur - l);
      onSelChange({ start, end: start + l });
    } else {
      onSeek(t);
    }
  };

  const release = (e: ReactPointerEvent<HTMLDivElement>) => {
    touches.current.delete(e.pointerId);
    if (touches.current.size < 2) pinch.current = null;
  };

  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    release(e);
    const d = drag.current;
    drag.current = null;
    if (d?.kind === "range" && !d.moved) latest.current.onSeek(tAt(e.clientX));
    if (d?.kind === "in") latest.current.onSeek(latest.current.sel.start);
    if (d?.kind === "out") latest.current.onSeek(latest.current.sel.end);
  };

  // Molette : zoom autour du curseur · défilement horizontal / Maj : déplacement
  useEffect(() => {
    const el = areaRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const { view: v, duration: dur, onViewChange: change } = latest.current;
      const l = v.end - v.start;
      const r = trackRef.current!.getBoundingClientRect();
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        const delta = ((e.shiftKey ? e.deltaY : e.deltaX) / r.width) * l;
        const s = clamp(v.start + delta, 0, dur - l);
        change({ start: s, end: s + l });
        return;
      }
      const anchor = v.start + clamp((e.clientX - r.left) / r.width, 0, 1) * l;
      change(zoomView(v, dur, Math.exp(e.deltaY * 0.0015), anchor));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const path = useMemo(() => heatPath(heatmap, duration, view), [heatmap, duration, view]);

  const ticks = useMemo(() => {
    const step = STEPS.find((s) => len / s <= (compact ? 5 : 10)) ?? 3600;
    const out: number[] = [];
    for (let t = Math.ceil(view.start / step) * step; t <= view.end; t += step) out.push(t);
    return { step, out };
  }, [view.start, view.end, len, compact]);

  const zoomAround = (factor: number) => onViewChange(zoomView(view, duration, factor, clamp(current, view.start, view.end)));
  const fitSelection = () => {
    const pad = Math.max(1, (sel.end - sel.start) * 0.25);
    const start = clamp(sel.start - pad, 0, duration);
    const end = clamp(sel.end + pad, 0, duration);
    onViewChange(end - start < MIN_VIEW ? zoomView({ start, end }, duration, MIN_VIEW / (end - start), (start + end) / 2) : { start, end });
  };

  const whole = len >= duration - 0.01;

  return (
    <div className="timeline">
      <div
        className="tl-area"
        ref={areaRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={(e) => {
          release(e);
          drag.current = null;
        }}
      >
        <div className="tl-ruler">
          {ticks.out.map((t) => (
            <div key={t} className="tl-tick" style={{ left: `${pct(t)}%` }}>
              <span>{fmtTime(t, ticks.step < 1)}</span>
            </div>
          ))}
        </div>

        {chapters.length > 0 && (
          <div className="tl-chapters">
            {chapters.map((c, i) => {
              const active = current >= c.start_time && current < c.end_time;
              return (
                <div
                  key={i}
                  data-role={`chapter:${i}`}
                  className={`tl-chap ${active ? "active" : ""}`}
                  title={`${c.title} · ${fmtTime(c.start_time)}\nClic : y aller · Maj+clic : sélectionner le chapitre`}
                  style={{ left: `${pct(c.start_time)}%`, width: `${pct(c.end_time) - pct(c.start_time)}%` }}
                >
                  <span>{c.title}</span>
                </div>
              );
            })}
          </div>
        )}

        <div className="tl-track" ref={trackRef}>
          {path && (
            <svg className="tl-heat" viewBox="0 0 1000 100" preserveAspectRatio="none">
              <path d={path} />
            </svg>
          )}
          {chapters.slice(1).map((c, i) => (
            <div key={i} className="tl-chapter" style={{ left: `${pct(c.start_time)}%` }} title={c.title} />
          ))}
          <div className="tl-dim" style={{ left: 0, width: `${Math.max(0, pct(sel.start))}%` }} />
          <div className="tl-dim" style={{ left: `${pct(sel.end)}%`, right: 0 }} />
          {moments.map((m, i) => (
            <div
              key={i}
              data-role={`moment:${i}`}
              className="tl-moment"
              title={`Pic ${i + 1} · ${fmtTime(m.start)} → ${fmtTime(m.end)}`}
              style={{ left: `${pct(m.start)}%`, width: `${pct(m.end) - pct(m.start)}%` }}
            >
              <span>{i + 1}</span>
            </div>
          ))}
          <div
            className="tl-sel"
            data-role="sel"
            style={{ left: `${pct(sel.start)}%`, width: `${pct(sel.end) - pct(sel.start)}%` }}
          >
            <div className="tl-handle in" data-role="in" title="Point d'entrée" />
            <div className="tl-handle out" data-role="out" title="Point de sortie" />
          </div>
        </div>

        <div className="tl-playhead" style={{ left: `${pct(current)}%` }} />
      </div>

      {compact ? (
        <div className="tl-foot">
          <button className="sel-len" aria-label="Lire la sélection" onClick={props.onPlaySelection}>
            <Play size={11} fill="currentColor" /> {sel.end - sel.start < 60 ? `${(sel.end - sel.start).toFixed(1)} s` : fmtTime(sel.end - sel.start)}
          </button>
          <Overview {...props} />
          <button
            className="icon-btn"
            aria-label={whole ? "Cadrer la sélection" : "Voir toute la vidéo"}
            onClick={() => (whole ? fitSelection() : onViewChange({ start: 0, end: duration }))}
          >
            {whole ? <ScanLine size={16} /> : <Maximize2 size={15} />}
          </button>
        </div>
      ) : (
      <div className="tl-foot">
        <Overview {...props} />
        <button className="icon-btn" title="Dézoomer" onClick={() => zoomAround(1.6)}>
          <ZoomOut size={15} />
        </button>
        <button className="icon-btn" title="Zoomer" onClick={() => zoomAround(1 / 1.6)}>
          <ZoomIn size={15} />
        </button>
        <button className="icon-btn" title="Cadrer la sélection" onClick={fitSelection}>
          <ScanLine size={15} />
        </button>
        <button className="icon-btn" title="Vue entière" onClick={() => onViewChange({ start: 0, end: duration })}>
          <Maximize2 size={14} />
        </button>
      </div>
      )}
    </div>
  );
}

/** Mini-carte de la vidéo entière : déplace la zone visible de la timeline */
function Overview({ duration, heatmap, view, sel, current, onViewChange }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const offset = useRef<number | null>(null);
  const path = useMemo(() => heatPath(heatmap, duration, { start: 0, end: duration }), [heatmap, duration]);
  const pct = (t: number) => (duration ? (t / duration) * 100 : 0);
  const len = view.end - view.start;

  const tAt = (clientX: number) => {
    const r = ref.current!.getBoundingClientRect();
    return clamp((clientX - r.left) / r.width, 0, 1) * duration;
  };
  const moveTo = (start: number) => {
    const s = clamp(start, 0, duration - len);
    onViewChange({ start: s, end: s + len });
  };

  return (
    <div
      ref={ref}
      className="overview"
      title="Vue d'ensemble"
      onPointerDown={(e) => {
        const t = tAt(e.clientX);
        const inside = t >= view.start && t <= view.end;
        offset.current = inside ? t - view.start : len / 2;
        if (!inside) moveTo(t - len / 2);
        ref.current!.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => offset.current != null && moveTo(tAt(e.clientX) - offset.current)}
      onPointerUp={() => (offset.current = null)}
    >
      {path && (
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none">
          <path d={path} />
        </svg>
      )}
      <div className="ov-sel" style={{ left: `${pct(sel.start)}%`, width: `${Math.max(0.3, pct(sel.end) - pct(sel.start))}%` }} />
      <div className="ov-head" style={{ left: `${pct(current)}%` }} />
      {len < duration && <div className="ov-view" style={{ left: `${pct(view.start)}%`, width: `${pct(len)}%` }} />}
    </div>
  );
}
