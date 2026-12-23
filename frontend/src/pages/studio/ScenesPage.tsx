import { ArrowLeft, Box, Clapperboard, Loader2, Plus, Square, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Select from "../../components/Select";
import { useApp } from "../../context";
import { navigate } from "../../router";
import { record } from "../../scene/record";
import ScenePreview from "../../scene/ScenePreview";
import { resolve, type Param, type ResolvedScene, type StoredScene } from "../../scene/spec";
import { studio } from "../../studio/api";
import AskClaude from "../../studio/AskClaude";
import { useAutosave, useData } from "../../studio/hooks";
import type { Engine, Quality, RenderItem, SceneDetails, Template } from "../../studio/types";
import { ColorInput, Field, Loading, Notice, Num, SaveNote, Segmented, Slider, StudioTabs, UploadButton } from "../../studio/ui";
import { fmtTime } from "../../utils";

export default function ScenesPage({ id }: { id: number | null }) {
  return id ? <SceneEditor key={id} id={id} /> : <SceneList />;
}

function SceneList() {
  const { notify, activeProjectId } = useApp();
  const { data, error, reload } = useData(studio.scenes.list);
  const [templates, setTemplates] = useState<Template[]>([]);
  useEffect(() => { studio.scenes.templates().then(setTemplates).catch(() => {}); }, []);
  const create = async (t: Template) => {
    try {
      navigate(`/scenes/${(await studio.scenes.create({ name: t.name, template: t.id, project_id: activeProjectId })).id}`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };
  return (
    <div className="page">
      <StudioTabs active="scenes" />
      <div className="page-head"><h1>Scènes 3D</h1></div>
      <div className="studio-cols">
        <div className="studio-main">
          {!data ? <Loading error={error} /> : data.length > 0 && (
            <div className="grid small">
              {data.map((s) => (
                <a key={s.id} className="card item-card" href={`#/scenes/${s.id}`}>
                  <div className="thumb contain">{s.thumb_url ? <img src={s.thumb_url} alt="" loading="lazy" /> : <div className="clip-state"><Box size={22} /></div>}</div>
                  <div className="card-body"><div className="card-title ellipsis">{s.name}</div><div className="card-meta">{s.thumb_url ? "Rendue" : "Pas encore rendue"}{s.origin === "ai" ? " · Claude" : ""}</div></div>
                </a>
              ))}
            </div>
          )}
          <h2 className="sub">Partir d'un modèle</h2>
          <div className="grid small">
            {templates.map((t) => (
              <button key={t.id} className="card template" onClick={() => create(t)}>
                <span className="palette-strip">{Object.values(t.spec.params ?? {}).filter((p) => p.type === "color").map((p, i) => <i key={i} style={{ background: String(p.value) }} />)}</span>
                <span className="card-body"><span className="card-title row"><Plus size={13} /> {t.name}</span><span className="card-meta">{t.description}</span></span>
              </button>
            ))}
          </div>
        </div>
        <aside className="studio-side">
          <AskClaude task="scene" title="Créer une scène avec Claude" placeholder="Ex. un disque d'or qui tourne dans la fumée, ambiance froide" onDone={(r) => { void reload(); const s = r.created_items.find((x) => x.kind === "scene"); if (s) navigate(`/scenes/${s.id}`); }} />
        </aside>
      </div>
    </div>
  );
}

const ENGINES: { value: Engine; label: string; hint: string }[] = [
  { value: "eevee", label: "Blender rapide", hint: "Le bon choix dans la plupart des cas. Demande une carte graphique." },
  { value: "cycles", label: "Blender réaliste", hint: "Lumière et verre très fidèles, mais bien plus long." },
  { value: "web", label: "Sans Blender", hint: "Calculé dans cette fenêtre. Garde la page ouverte jusqu'à la fin." },
];
const live = (r: RenderItem) => r.status === "pending" || r.status === "processing" || r.status === "recording";

function SceneEditor({ id }: { id: number }) {
  const { notify, confirm } = useApp();
  const { data, error, reload, setData } = useData<SceneDetails>(() => studio.scenes.get(id), (d) => d.renders.some(live));
  const assets = useData(studio.assets.list);
  const [name, setName] = useState("");
  const [spec, setSpec] = useState<StoredScene | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [json, setJson] = useState<string | null>(null);
  const [quality, setQuality] = useState<Quality>("draft");
  const [engine, setEngine] = useState<Engine>("eevee");
  const [starting, setStarting] = useState(false);
  const [recording, setRecording] = useState<number | null>(null);
  const abort = useRef<AbortController | null>(null);
  const save = useAutosave<{ name?: string; spec?: StoredScene }>(async (p) => {
    const saved = await studio.scenes.update(id, p);
    setData((d) => d && { ...d, ...saved, warnings: saved.warnings ?? [] });
  });
  const { dirty } = save;

  useEffect(() => {
    if (!data || dirty()) return;
    setName(data.name);
    // Même contenu : garder l'objet actuel évite de reconstruire l'aperçu à chaque actualisation
    setSpec((old) => (old && JSON.stringify(old) === JSON.stringify(data.spec) ? old : data.spec));
    setWarnings(data.warnings);
  }, [data, dirty]);
  useEffect(() => () => abort.current?.abort(), []);

  const last = useRef<ResolvedScene | null>(null);
  const [scene, broken] = useMemo((): [ResolvedScene | null, string | null] => {
    if (!spec) return [null, null];
    try {
      return [(last.current = resolve(spec)), null];
    } catch (e) {
      return [last.current, (e as Error).message];
    }
  }, [spec]);
  const modelUrl = useCallback((a: number) => assets.data?.find((x) => x.id === a)?.file_url ?? null, [assets.data]);

  if (!data || !spec || !scene || !assets.data) return <div className="page"><Loading error={error ?? assets.error} /></div>;

  const change = (next: StoredScene) => {
    setSpec(next);
    save.push({ spec: next });
  };
  const setParam = (k: string, value: string | number) => change({ ...spec, params: { ...spec.params, [k]: { ...spec.params![k], value } } });
  const own = (k: string) => !(typeof spec[k] === "string" && String(spec[k]).startsWith("$")); // sinon déjà piloté par un réglage

  const applyJson = async () => {
    try {
      const next = JSON.parse(json!) as StoredScene;
      const saved = await studio.scenes.update(id, { spec: next }); // vérifié par l'app avant d'être affiché
      save.drop();
      setData((d) => d && { ...d, ...saved, warnings: saved.warnings ?? [] });
      setJson(null);
    } catch (e) {
      notify(e instanceof SyntaxError ? `JSON incorrect : ${e.message}` : (e as Error).message, "error");
    }
  };

  const render = async () => {
    setStarting(true);
    try {
      if (!(await save.flush())) throw new Error("La scène contient une erreur : corrige-la avant de lancer le rendu");
      const frozen = scene;
      const r = await studio.scenes.render(id, quality, engine);
      await reload();
      if (r.status === "ready") notify("Déjà rendue à l'identique : la vidéo est dans la liste", "success");
      if (r.status === "recording") {
        abort.current = new AbortController();
        setRecording(0);
        await record(r, frozen, modelUrl, setRecording, abort.current.signal);
        await reload();
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") notify((e as Error).message, "error");
      await reload();
    }
    setRecording(null);
    setStarting(false);
  };

  const remove = async () => {
    if (!(await confirm(`Supprimer « ${name} » ?`, "Les vidéos déjà rendues restent disponibles pour tes montages.", true))) return;
    abort.current?.abort();
    save.drop();
    await studio.scenes.remove(id).then(() => navigate("/scenes"), (e) => notify(e.message, "error"));
  };

  return (
    <div className="page">
      <div className="page-head detail-head">
        <a className="icon-btn" href="#/scenes" title="Retour aux scènes"><ArrowLeft size={16} /></a>
        <input className="title-input" value={name} maxLength={120} aria-label="Nom de la scène" onChange={(e) => { setName(e.target.value); if (e.target.value.trim()) save.push({ name: e.target.value.trim() }); }} />
        <SaveNote state={save.state} error={save.error} />
        <button className="icon-btn danger" title="Supprimer la scène" onClick={remove}><Trash2 size={15} /></button>
      </div>
      <div className="studio-cols">
        <div className="studio-main">
          <ScenePreview scene={scene} modelUrl={modelUrl} paused={recording != null} />
          <div className="hint center">Aperçu simplifié : Blender ajoute les ombres, les reflets et le halo.</div>
          {(broken || save.error) && <Notice kind="err">{broken ?? save.error}</Notice>}
          {warnings.map((w) => <Notice key={w}>{w}</Notice>)}
          <Renders list={data.renders} progress={recording} onStop={(r) => { abort.current?.abort(); void studio.renders.stop(r.id).then(reload); }} onRemove={async (r) => {
            if (await confirm("Supprimer cette vidéo ?", "Les montages qui l'utilisent devront être modifiés.", true)) await studio.renders.remove(r.id).then(reload, (e) => notify(e.message, "error"));
          }} />
        </div>
        <aside className="studio-side">
          <section className="panel">
            <div className="panel-head">Réglages</div>
            <div className="panel-body">
              {Object.entries(spec.params ?? {}).map(([k, p]) => <ParamField key={k} name={k} param={p} onChange={(v) => setParam(k, v)} />)}
              {own("duration") && <Field label="Durée (s)"><Num value={scene.duration} min={0.5} max={60} step={0.5} onChange={(v) => v != null && change({ ...spec, duration: v })} /></Field>}
              {own("bloom") && <Slider label="Halo lumineux" value={scene.bloom} min={0} max={1} onChange={(v) => change({ ...spec, bloom: v })} />}
              {own("look") && <div className="field"><span>Rendu des couleurs</span><Segmented value={scene.look} options={[{ value: "vivid", label: "Vives" }, { value: "film", label: "Cinéma" }]} onChange={(look) => change({ ...spec, look })} /></div>}
              <div className="row wrap">
                <button className="btn sm" onClick={() => setJson(json == null ? JSON.stringify(spec, null, 2) : null)}>{json == null ? "Modifier en détail" : "Fermer le détail"}</button>
                <UploadButton className="btn sm" accept=".glb,model/gltf-binary" upload={studio.assets.upload} onDone={(a) => {
                  void assets.reload();
                  change({ ...spec, objects: [...((spec.objects as object[]) ?? []), { type: "model", name: a.name.slice(0, 60), asset_id: a.id, scale: 2 }] });
                }}>Ajouter un modèle .glb</UploadButton>
              </div>
              {json != null && (
                <>
                  <textarea className="code" spellCheck={false} value={json} onChange={(e) => setJson(e.target.value)} />
                  <button className="btn" onClick={applyJson}>Appliquer</button>
                </>
              )}
            </div>
          </section>
          <section className="panel">
            <div className="panel-head">Rendu vidéo</div>
            <div className="panel-body">
              <Segmented value={quality} options={[{ value: "draft", label: "Aperçu rapide" }, { value: "final", label: "Version finale" }]} onChange={setQuality} />
              <Select value={engine} options={ENGINES} onChange={setEngine} />
              <div className="hint">{ENGINES.find((e) => e.value === engine)!.hint}</div>
              <button className="btn primary" disabled={starting || !!broken} onClick={render}>{starting ? <Loader2 size={14} className="spin" /> : <Clapperboard size={14} />} Lancer le rendu</button>
            </div>
          </section>
          <AskClaude task="scene" title="Modifier avec Claude" extra={{ scene_id: id }} before={save.flush} placeholder="Ex. rends la lumière plus chaude et ralentis la rotation" onDone={() => { save.drop(); void reload(); }} />
        </aside>
      </div>
    </div>
  );
}

function ParamField({ name, param: p, onChange }: { name: string; param: Param; onChange: (v: string | number) => void }) {
  const label = p.label || name;
  if (p.type === "color") return <label className="field inline"><span>{label}</span><ColorInput value={String(p.value)} label={label} onChange={onChange} /></label>;
  if (p.type === "number") {
    return p.min != null && p.max != null
      ? <Slider label={label} value={Number(p.value)} min={p.min} max={p.max} step={p.step ?? (p.max - p.min) / 100} onChange={onChange} />
      : <Field label={label}><Num value={Number(p.value)} min={p.min ?? -1e6} max={p.max ?? 1e6} step={p.step ?? 0.1} onChange={(v) => v != null && onChange(v)} /></Field>;
  }
  if (p.type === "choice") return <Field label={label}><Select value={String(p.value)} options={(p.options ?? []).map((o) => ({ value: o, label: o }))} onChange={onChange} /></Field>;
  return <Field label={label}><input value={String(p.value)} maxLength={80} onChange={(e) => onChange(e.target.value)} /></Field>;
}

const STATE: Record<RenderItem["status"], string> = { pending: "En attente", recording: "Calcul dans la page", processing: "En cours", ready: "", error: "Échec", cancelled: "Arrêté" };

function Renders({ list, progress, onStop, onRemove }: { list: RenderItem[]; progress: number | null; onStop: (r: RenderItem) => void; onRemove: (r: RenderItem) => void }) {
  if (!list.length) return null;
  return (
    <>
      <h2 className="sub">Vidéos rendues</h2>
      <div className="render-list">
        {list.map((r) => (
          <div key={r.id} className="render">
            {r.file_url ? <video src={r.file_url} poster={r.thumb_url ?? undefined} controls loop playsInline preload="none" /> : (
              <div className="render-state">
                {live(r) && <Loader2 size={18} className="spin" />}
                <span>{STATE[r.status]}{r.status === "recording" && progress != null ? ` ${Math.round(progress * 100)} %` : ""}</span>
                {r.error && <span className="clip-error">{r.error}</span>}
              </div>
            )}
            <div className="row">
              <div className="grow">
                <div>{r.quality === "final" ? "Finale" : "Aperçu"} · {r.output.width}×{r.output.height}</div>
                <div className="card-meta">{ENGINES.find((e) => e.value === r.engine)?.label}{r.seconds ? ` · calculée en ${fmtTime(r.seconds)}` : ""}</div>
              </div>
              {live(r) ? <button className="icon-btn" title="Arrêter" onClick={() => onStop(r)}><Square size={13} /></button> : <button className="icon-btn danger" title="Supprimer" onClick={() => onRemove(r)}><Trash2 size={14} /></button>}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
