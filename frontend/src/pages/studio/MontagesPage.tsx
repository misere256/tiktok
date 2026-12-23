import { ArrowDown, ArrowLeft, ArrowUp, BadgeCheck, Clapperboard, Copy, Download, Film, FolderOpen, Loader2, Plus, Smartphone, Square, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import Select, { type SelectOption } from "../../components/Select";
import ShareDialog from "../../components/ShareDialog";
import { useApp } from "../../context";
import { navigate } from "../../router";
import { studio } from "../../studio/api";
import AskClaude from "../../studio/AskClaude";
import { useAutosave, useData } from "../../studio/hooks";
import type { Asset, CaptionStyle, Cue, MontageDetails, MontageItem, MontageSpec, Quality, RenderItem, Segment, TextItem } from "../../studio/types";
import { ColorInput, copyText, Field, Loading, Notice, Num, SaveNote, Segmented, Slider, StudioTabs, Toggle, UploadButton } from "../../studio/ui";
import { useSystem } from "../../system";
import type { Clip } from "../../types";
import { fmtTime } from "../../utils";

const REVIEW: Record<MontageItem["review"], string> = { todo: "À faire", approved: "Validé", published: "Publié" };
const working = (m: MontageItem) => m.status === "pending" || m.status === "processing";

export default function MontagesPage({ id }: { id: number | null }) {
  return id ? <MontageEditor key={id} id={id} /> : <MontageList />;
}

function MontageList() {
  const { notify, activeProjectId } = useApp();
  const { data, error, reload } = useData(studio.montages.list, (d) => d.some(working));
  const create = async () => {
    try {
      navigate(`/montages/${(await studio.montages.create("Nouveau montage", activeProjectId)).id}`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };
  return (
    <div className="page">
      <StudioTabs active="montages" />
      <div className="page-head">
        <h1>Montages</h1>
        <div className="spacer" />
        <button className="btn primary" onClick={create}><Plus size={15} /> Nouveau montage</button>
      </div>
      <div className="studio-cols">
        <div className="studio-main">
          {!data ? <Loading error={error} /> : !data.length ? (
            <div className="empty"><Film size={28} /><strong>Aucun montage</strong><span>Assemble extraits et scènes 3D, ajoute musique, voix et sous-titres.</span></div>
          ) : (
            <div className="grid small">
              {data.map((m) => (
                <a key={m.id} className="card item-card" href={`#/montages/${m.id}`}>
                  <div className="thumb contain">{m.thumb_url ? <img src={m.thumb_url} alt="" loading="lazy" /> : <div className="clip-state">{working(m) ? <Loader2 size={20} className="spin" /> : <Film size={22} />}</div>}</div>
                  <div className="card-body"><div className="card-title ellipsis">{m.title}</div><div className="card-meta">{REVIEW[m.review]} · {m.spec.segments.length} plan{m.spec.segments.length > 1 ? "s" : ""}{m.origin === "ai" ? " · Claude" : ""}</div></div>
                </a>
              ))}
            </div>
          )}
        </div>
        <aside className="studio-side">
          <AskClaude task="montage" title="Préparer un montage avec Claude" placeholder="Ex. 20 secondes sur le refrain, avec le script « Le détail caché »" onDone={(r) => { void reload(); const m = r.created_items.find((x) => x.kind === "montage"); if (m) navigate(`/montages/${m.id}`); }} />
        </aside>
      </div>
    </div>
  );
}

const SEGMENT: Omit<Segment, "source" | "id"> = { start: 0, end: null, duration: null, speed: 1, fit: "cover", crop_x: 0.5, volume: 1, effect: "none" };
const FONTS: { value: CaptionStyle["font"]; label: string }[] = [{ value: "Montserrat-ExtraBold", label: "Montserrat" }, { value: "Anton", label: "Anton" }, { value: "BebasNeue", label: "Bebas Neue" }];

interface Source { source: Segment["source"]; id: number; label: string; hint: string; thumb: string | null; image: boolean }

function useSources() {
  const load = async () => {
    const [clips, renders, assets, texts] = await Promise.all([api.clips.list(), studio.renders.list(), studio.assets.list(), studio.texts.list()]);
    return { clips, renders, assets, texts };
  };
  const { data, error, reload } = useData<{ clips: Clip[]; renders: RenderItem[]; assets: Asset[]; texts: TextItem[] }>(load);
  const list = useMemo<Source[]>(() => !data ? [] : [
    ...data.clips.filter((c) => c.status === "ready").map((c) => ({ source: "clip" as const, id: c.id, label: c.label || c.source_title, hint: `Extrait · ${fmtTime(c.end - c.start)}`, thumb: c.thumb_url, image: false })),
    ...data.renders.filter((r) => r.status === "ready").map((r) => ({ source: "render" as const, id: r.id, label: r.name, hint: `Scène 3D · ${fmtTime(r.duration)}${r.quality === "draft" ? " · aperçu" : ""}`, thumb: r.thumb_url, image: false })),
    ...data.assets.filter((a) => a.kind === "video" || a.kind === "image").map((a) => ({ source: "asset" as const, id: a.id, label: a.name, hint: a.kind === "image" ? "Image" : `Vidéo · ${fmtTime(a.duration)}`, thumb: a.kind === "image" ? a.file_url : null, image: a.kind === "image" })),
  ], [data]);
  return { data, error, reload, list };
}

function MontageEditor({ id }: { id: number }) {
  const { notify, confirm, saveClips } = useApp();
  const sys = useSystem();
  const { data, error, reload, setData } = useData<MontageDetails>(() => studio.montages.get(id), working);
  const sources = useSources();
  const [spec, setSpec] = useState<MontageSpec | null>(null);
  const [title, setTitle] = useState("");
  const [picking, setPicking] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [sharing, setSharing] = useState(false);
  const save = useAutosave<Partial<MontageItem>>(async (p) => setData(await studio.montages.update(id, p)));

  const { dirty } = save;

  useEffect(() => {
    if (!data || dirty()) return;
    setSpec(data.spec);
    setTitle(data.title);
  }, [data, dirty]);

  if (!data || !spec || !sources.data) return <div className="page"><Loading error={error ?? sources.error} /></div>;
  const change = (p: Partial<MontageSpec>) => {
    const next = { ...spec, ...p };
    setSpec(next);
    save.push({ spec: next });
  };
  const segments = spec.segments;
  const setSeg = (i: number, p: Partial<Segment>) => change({ segments: segments.map((s, k) => (k === i ? { ...s, ...p } : s)) });
  const move = (i: number, d: number) => {
    const next = [...segments];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    change({ segments: next });
    setOpen(open === i ? i + d : open === i + d ? i : open);
  };
  const act = async (fn: () => Promise<MontageDetails | unknown>) => {
    try {
      await fn();
      await reload();
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };
  const render = (q: Quality) => act(async () => {
    if (!(await save.flush())) throw new Error("Le montage contient une erreur : corrige-la d'abord");
    await studio.montages.render(id, q);
  });
  const remove = async () => {
    if (!(await confirm(`Supprimer « ${title} » ?`, "Le montage et sa vidéo sont supprimés. Les extraits et rendus restent.", true))) return;
    save.drop();
    await studio.montages.remove(id).then(() => navigate("/montages"), (e) => notify(e.message, "error"));
  };
  const download = () => saveClips([{ id: data.id, status: "ready", file_url: data.file_url, label: data.title, source_title: data.title, start: 0 }]);
  const audio = sources.data.assets.filter((a) => a.kind === "audio");
  const busy = working(data);
  const current = data.up_to_date && save.state === "idle";

  return (
    <div className="page">
      <div className="page-head detail-head">
        <a className="icon-btn" href="#/montages" title="Retour aux montages"><ArrowLeft size={16} /></a>
        <input className="title-input" value={title} maxLength={200} aria-label="Titre du montage" onChange={(e) => { setTitle(e.target.value); if (e.target.value.trim()) save.push({ title: e.target.value.trim() }); }} />
        <SaveNote state={save.state} error={save.error} />
        <button className="icon-btn danger" title="Supprimer le montage" onClick={remove}><Trash2 size={15} /></button>
      </div>
      {save.error && <Notice kind="err">{save.error}</Notice>}
      <div className="studio-cols wide-side">
        <div className="studio-main">
          <section className="panel">
            <div className="panel-head">Plans <span className="dim mono">{fmtTime(data.duration, true)}</span></div>
            <div className="panel-body">
              {!segments.length && <div className="hint">Ajoute des extraits, des scènes 3D rendues ou tes propres fichiers.</div>}
              {segments.map((s, i) => (
                <SegmentRow key={i} segment={s} index={i} count={segments.length} source={sources.list.find((x) => x.source === s.source && x.id === s.id)} at={data.timeline[i]}
                  open={open === i} onOpen={() => setOpen(open === i ? null : i)} onChange={(p) => setSeg(i, p)} onMove={(d) => move(i, d)} onRemove={() => { change({ segments: segments.filter((_, k) => k !== i) }); setOpen(null); }} />
              ))}
              <div className="row wrap">
                <button className="btn" onClick={() => setPicking(true)}><Plus size={14} /> Ajouter un plan</button>
                <UploadButton multiple accept="video/*,image/png,image/jpeg,image/webp" upload={studio.assets.upload} onDone={(a) => {
                  void sources.reload();
                  if (a.kind === "audio" || a.kind === "model") return;
                  // Plusieurs fichiers à la suite : chacun s'ajoute au dernier état connu
                  setSpec((old) => {
                    const next = { ...old!, segments: [...old!.segments, { ...SEGMENT, source: "asset" as const, id: a.id }] };
                    save.push({ spec: next });
                    return next;
                  });
                }}>Mes fichiers</UploadButton>
              </div>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">Son</div>
            <div className="panel-body form-grid top">
              <div className="col">
                <Track label="Musique" audio={audio} value={spec.music?.asset_id ?? null} onUploaded={sources.reload} onChange={(a) => change({ music: a ? { volume: 0.5, start: 0, duck: true, ...spec.music, asset_id: a } : null })} />
                {spec.music && (
                  <>
                    <Slider label="Volume" value={spec.music.volume} min={0} max={2} onChange={(volume) => change({ music: { ...spec.music!, volume } })} />
                    <Field label="Départ dans le morceau (s)"><Num value={spec.music.start} max={36000} onChange={(v) => v != null && change({ music: { ...spec.music!, start: v } })} /></Field>
                    <Toggle checked={spec.music.duck} onChange={(duck) => change({ music: { ...spec.music!, duck } })}>Baisser sous la voix</Toggle>
                  </>
                )}
              </div>
              <div className="col">
                <Track label="Voix" audio={audio} value={spec.voice?.asset_id ?? null} onUploaded={sources.reload} onChange={(a) => change({ voice: a ? { volume: 1, at: 0, ...spec.voice, asset_id: a } : null })} />
                {spec.voice && (
                  <>
                    <Slider label="Volume" value={spec.voice.volume} min={0} max={2} onChange={(volume) => change({ voice: { ...spec.voice!, volume } })} />
                    <Field label="Commence à (s)"><Num value={spec.voice.at} max={600} onChange={(v) => v != null && change({ voice: { ...spec.voice!, at: v } })} /></Field>
                  </>
                )}
              </div>
            </div>
          </section>

          <Captions spec={spec} total={data.duration} texts={sources.data.texts} onChange={(captions) => change({ captions })} />
        </div>

        <aside className="studio-side">
          <section className="panel">
            <div className="panel-body">
              <div className="montage-view">
                {data.file_url ? <video key={data.file_url} src={data.file_url} poster={data.thumb_url ?? undefined} controls playsInline preload="metadata" /> : <div className="render-state"><Film size={24} /><span>L'aperçu s'affichera ici</span></div>}
              </div>
              {data.file_url && !busy && <div className="hint center">{!current ? "Le montage a changé depuis cette vidéo." : data.quality === "final" ? "Version finale à jour." : "Aperçu à jour, en qualité réduite."}</div>}
              {data.status === "error" && <Notice kind="err">{data.error}</Notice>}
              {data.problems.length > 0 && segments.length > 0 && <Notice>{data.problems.map((p) => <div key={p}>{p}</div>)}</Notice>}
              {busy ? (
                <button className="btn" onClick={() => act(() => studio.montages.stop(id))}><Loader2 size={14} className="spin" /> Assemblage… <Square size={11} /> Arrêter</button>
              ) : (
                <div className="btn-pair">
                  <button className="btn" disabled={data.problems.length > 0} onClick={() => render("draft")}>Aperçu</button>
                  <button className="btn primary" disabled={data.problems.length > 0} onClick={() => render("final")}><Clapperboard size={14} /> Version finale</button>
                </div>
              )}
              {data.file_url && data.quality === "final" && !busy && (
                <div className="row wrap">
                  {(sys.remote || !sys.desktop) && <button className="btn sm" onClick={download}><Download size={14} /> Enregistrer</button>}
                  {!sys.remote && <button className="btn sm" onClick={() => setSharing(true)}><Smartphone size={14} /> Vers mon téléphone</button>}
                  {sys.desktop && !sys.remote && <button className="btn sm" onClick={() => act(() => api.system.revealMontage(id))}><FolderOpen size={14} /> Dossier</button>}
                </div>
              )}
            </div>
          </section>
          <Publication montage={data} canApprove={current && data.quality === "final" && data.status === "ready"} onPatch={(p) => save.push(p)} onReview={(review) => act(async () => { await save.flush(); await studio.montages.update(id, { review }); })} />
          <AskClaude task="montage" title="Modifier avec Claude" extra={{ montage_id: id }} before={save.flush} placeholder="Ex. raccourcis à 15 secondes et mets un éclair sur chaque coupe" onDone={() => { save.drop(); void reload(); }} />
        </aside>
      </div>
      {picking && <Picker list={sources.list} onClose={() => setPicking(false)} onPick={(x) => change({ segments: [...segments, { ...SEGMENT, source: x.source, id: x.id }] })} />}
      {sharing && <ShareDialog target={{ montageId: id }} onClose={() => setSharing(false)} />}
    </div>
  );
}

function Track({ label, audio, value, onChange, onUploaded }: { label: string; audio: Asset[]; value: number | null; onChange: (id: number | null) => void; onUploaded: () => Promise<void> }) {
  const options: SelectOption<number | null>[] = [{ value: null, label: "Aucune" }, ...audio.map((a) => ({ value: a.id, label: a.name }))];
  return (
    <div className="field">
      <span>{label}</span>
      <Select value={value} options={options} onChange={onChange} />
      <UploadButton className="btn sm" accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac" upload={studio.assets.upload} onDone={async (a) => { await onUploaded(); if (a.kind === "audio") onChange(a.id); }}>Importer un son</UploadButton>
    </div>
  );
}

function SegmentRow({ segment: s, index: i, count, source, at, open, onOpen, onChange, onMove, onRemove }: {
  segment: Segment; index: number; count: number; source?: Source; at: MontageDetails["timeline"][number] | undefined; open: boolean;
  onOpen: () => void; onChange: (p: Partial<Segment>) => void; onMove: (d: number) => void; onRemove: () => void;
}) {
  return (
    <div className={`segment ${open ? "open" : ""}`}>
      <div className="row">
        <button className="segment-main" aria-expanded={open} onClick={onOpen}>
          <span className="segment-thumb">{source?.thumb ? <img src={source.thumb} alt="" loading="lazy" /> : <Film size={15} />}</span>
          <span className="grow">
            <span className="ellipsis block">{source?.label ?? "Fichier supprimé"}</span>
            <span className="card-meta">{at ? `${fmtTime(at.at, true)} → ${fmtTime(at.at + at.duration, true)}${at.loops ? " · en boucle" : ""}` : source?.hint}</span>
          </span>
        </button>
        <button className="icon-btn" title="Monter" disabled={i === 0} onClick={() => onMove(-1)}><ArrowUp size={14} /></button>
        <button className="icon-btn" title="Descendre" disabled={i === count - 1} onClick={() => onMove(1)}><ArrowDown size={14} /></button>
        <button className="icon-btn danger" title="Retirer ce plan" onClick={onRemove}><X size={14} /></button>
      </div>
      {open && (
        <div className="form-grid segment-body">
          {!source?.image && (
            <>
              <Field label="Début dans la source (s)"><Num value={s.start} max={36000} onChange={(v) => v != null && onChange({ start: v })} /></Field>
              <Field label="Fin dans la source (s)"><Num value={s.end} min={0.1} max={36000} placeholder="jusqu'au bout" onChange={(end) => onChange({ end })} /></Field>
            </>
          )}
          <Field label="Durée à l'écran (s)" hint={source?.image ? undefined : "Plus long que la source : elle se répète."}><Num value={s.duration} min={0.1} max={600} placeholder={source?.image ? "3" : "automatique"} onChange={(duration) => onChange({ duration })} /></Field>
          <Field label="À l'entrée"><Select value={s.effect} onChange={(effect) => onChange({ effect })} options={[{ value: "none", label: "Coupe nette" }, { value: "fade", label: "Fondu" }, { value: "flash", label: "Éclair" }]} /></Field>
          <Field label="Cadrage"><Select value={s.fit} onChange={(fit) => onChange({ fit })} options={[{ value: "cover", label: "Remplir l'écran" }, { value: "blur", label: "Fond flouté" }, { value: "contain", label: "Bandes noires" }]} /></Field>
          {s.fit === "cover" && <Slider label="Position du cadre" value={s.crop_x} min={0} max={1} format={(v) => (v < 0.45 ? "gauche" : v > 0.55 ? "droite" : "centre")} onChange={(crop_x) => onChange({ crop_x })} />}
          {!source?.image && <Slider label="Vitesse" value={s.speed} min={0.5} max={3} format={(v) => `×${v}`} onChange={(speed) => onChange({ speed })} />}
          {!source?.image && <Slider label="Volume" value={s.volume} min={0} max={2} onChange={(volume) => onChange({ volume })} />}
        </div>
      )}
    </div>
  );
}

function Picker({ list, onPick, onClose }: { list: Source[]; onPick: (s: Source) => void; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [added, setAdded] = useState(0);
  const shown = list.filter((s) => s.label.toLowerCase().includes(q.toLowerCase()));
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog picker" role="dialog" aria-label="Ajouter un plan">
        <div className="row"><div className="dialog-title grow">Ajouter un plan</div><button className="icon-btn" title="Fermer" onClick={onClose}><X size={16} /></button></div>
        <input value={q} placeholder="Filtrer" onChange={(e) => setQ(e.target.value)} />
        <div className="picker-list">
          {!shown.length && <div className="hint">Rien à ajouter. Exporte un extrait ou lance le rendu d'une scène 3D.</div>}
          {shown.map((s) => (
            <button key={`${s.source}${s.id}`} className="segment-main" onClick={() => { onPick(s); setAdded(added + 1); }}>
              <span className="segment-thumb">{s.thumb ? <img src={s.thumb} alt="" loading="lazy" /> : <Film size={15} />}</span>
              <span className="grow"><span className="ellipsis block">{s.label}</span><span className="card-meta">{s.hint}</span></span>
              <Plus size={15} />
            </button>
          ))}
        </div>
        <button className="btn primary" onClick={onClose}>{added ? `Terminé (${added} ajouté${added > 1 ? "s" : ""})` : "Fermer"}</button>
      </div>
    </div>
  );
}

function Captions({ spec, total, texts, onChange }: { spec: MontageSpec; total: number; texts: TextItem[]; onChange: (c: MontageSpec["captions"]) => void }) {
  const { notify, confirm } = useApp();
  const { style, cues } = spec.captions;
  const [text, setText] = useState("");
  const [per, setPer] = useState(4);
  const set = (p: Partial<CaptionStyle>) => onChange({ ...spec.captions, style: { ...style, ...p } });
  const setCue = (i: number, p: Partial<Cue>) => onChange({ ...spec.captions, cues: cues.map((c, k) => (k === i ? { ...c, ...p } : c)) });
  const start = spec.voice?.at ?? 0;
  const split = async () => {
    if (cues.length && !(await confirm("Remplacer les sous-titres ?", "Les textes et les temps actuels seront perdus.", true, "Remplacer"))) return;
    await studio.montages.captions({ text, start: Math.min(start, total - 0.5), end: total, words_per_cue: per }).then((c) => onChange({ ...spec.captions, cues: c }), (e) => notify(e.message, "error"));
  };
  return (
    <section className="panel">
      <div className="panel-head">Sous-titres <span className="dim">{cues.length || ""}</span></div>
      <div className="panel-body">
        {texts.length > 0 && <Select value={null as number | null} placeholder="Reprendre un de mes textes…" options={texts.filter((t) => t.body).map((t) => ({ value: t.id as number | null, label: t.title || t.body.slice(0, 50) }))} onChange={(i) => setText(texts.find((t) => t.id === i)?.body ?? "")} />}
        <textarea rows={3} value={text} maxLength={20000} placeholder="Texte à découper. Entoure un mot d'astérisques pour le mettre en couleur : *comme ça*" onChange={(e) => setText(e.target.value)} />
        <div className="row wrap">
          <Select className="filter-select" value={per} onChange={setPer} options={[1, 2, 3, 4, 5, 6].map((n) => ({ value: n, label: n > 1 ? `${n} mots à la fois` : "Mot par mot" }))} />
          <button className="btn" disabled={!text.trim() || total < 1} onClick={split}>Découper et placer</button>
        </div>
        <div className="hint">Les temps sont répartis selon la longueur des mots. Ajuste-les ensuite à l'oreille.</div>
        {cues.length > 0 && (
          <div className="cue-list">
            {cues.map((c, i) => (
              <div key={i} className="cue">
                <Num value={c.start} max={600} step={0.05} onChange={(v) => v != null && v < c.end && setCue(i, { start: v })} />
                <Num value={c.end} max={600} step={0.05} onChange={(v) => v != null && v > c.start && setCue(i, { end: v })} />
                <input value={c.text} maxLength={200} onChange={(e) => e.target.value && setCue(i, { text: e.target.value })} />
                <button className="icon-btn" title="Retirer" onClick={() => onChange({ ...spec.captions, cues: cues.filter((_, k) => k !== i) })}><X size={14} /></button>
              </div>
            ))}
          </div>
        )}
        <div className="row wrap">
          <button className="btn sm" onClick={() => { const at = cues.length ? cues[cues.length - 1].end : 0; onChange({ ...spec.captions, cues: [...cues, { start: at, end: at + 1.5, text: "Texte" }] }); }}><Plus size={13} /> Sous-titre</button>
        </div>
        {cues.length > 0 && (
          <div className="form-grid">
            <Field label="Police"><Select value={style.font} options={FONTS} onChange={(font) => set({ font })} /></Field>
            <Slider label="Taille" value={style.size} min={24} max={260} step={2} onChange={(size) => set({ size })} />
            <Slider label="Hauteur dans l'image" value={style.position} min={0.05} max={0.95} format={(v) => `${Math.round(v * 100)} %`} onChange={(position) => set({ position })} />
            <Slider label="Contour" value={style.outline} min={0} max={20} step={1} onChange={(outline) => set({ outline })} />
            <label className="field inline"><span>Couleur</span><ColorInput value={style.color} onChange={(color) => set({ color })} /></label>
            <label className="field inline"><span>Mots mis en valeur</span><ColorInput value={style.highlight} onChange={(highlight) => set({ highlight })} /></label>
            <Toggle checked={style.uppercase} onChange={(uppercase) => set({ uppercase })}>Tout en majuscules</Toggle>
            <Toggle checked={style.pop} onChange={(pop) => set({ pop })}>Animation d'apparition</Toggle>
          </div>
        )}
      </div>
    </section>
  );
}

const STATS = [["views", "Vues"], ["likes", "J'aime"], ["comments", "Commentaires"], ["shares", "Partages"]] as const;

function Publication({ montage: m, canApprove, onPatch, onReview }: { montage: MontageDetails; canApprove: boolean; onPatch: (p: Partial<MontageItem>) => void; onReview: (r: MontageItem["review"]) => void }) {
  const { notify } = useApp();
  const [caption, setCaption] = useState(m.caption);
  const [url, setUrl] = useState(m.published_url);
  const [stats, setStats] = useState(m.stats);
  return (
    <section className="panel">
      <div className="panel-head">Publication <span className={`badge ${m.review !== "todo" ? "good" : ""}`}>{REVIEW[m.review]}</span></div>
      <div className="panel-body">
        <Field label="Légende et hashtags"><textarea rows={3} value={caption} maxLength={4000} onChange={(e) => { setCaption(e.target.value); onPatch({ caption: e.target.value }); }} /></Field>
        <button className="btn sm" disabled={!caption} onClick={async () => notify((await copyText(caption)) ? "Légende copiée" : "Copie impossible", "success")}><Copy size={13} /> Copier la légende</button>
        {m.review === "todo" ? (
          <>
            <button className="btn" disabled={!canApprove} onClick={() => onReview("approved")}><BadgeCheck size={14} /> Valider la vidéo</button>
            {!canApprove && <div className="hint">Regarde d'abord la version finale à jour.</div>}
          </>
        ) : (
          <>
            {m.review === "approved" && <button className="btn" onClick={() => onReview("published")}>Je l'ai publiée</button>}
            {m.review === "published" && (
              <>
                <Field label="Lien de la vidéo publiée"><input value={url} placeholder="https://www.tiktok.com/…" onChange={(e) => { setUrl(e.target.value); if (/^(https?:\/\/\S+)?$/.test(e.target.value)) onPatch({ published_url: e.target.value }); }} /></Field>
                <div className="form-grid">
                  {STATS.map(([k, label]) => <Field key={k} label={label}><Num value={stats[k] ?? null} step={1} max={1e12} placeholder="" onChange={(v) => { const next = { ...stats, [k]: v == null ? null : Math.round(v) }; setStats(next); onPatch({ stats: next }); }} /></Field>)}
                </div>
              </>
            )}
            <button className="btn sm ghost" onClick={() => onReview("todo")}>Remettre à faire</button>
          </>
        )}
      </div>
    </section>
  );
}
