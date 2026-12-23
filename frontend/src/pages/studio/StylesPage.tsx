import { ArrowLeft, ExternalLink, Loader2, Palette, Plus, RotateCw, Trash2, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useApp } from "../../context";
import { navigate } from "../../router";
import { studio } from "../../studio/api";
import AskClaude from "../../studio/AskClaude";
import { useAutosave, useData } from "../../studio/hooks";
import type { Example, OriginalityReport, Sheet, StyleDetails } from "../../studio/types";
import { ColorInput, Field, Lines, Loading, Notice, Num, SaveNote, StudioTabs, UploadButton } from "../../studio/ui";
import { fmtTime } from "../../utils";

export default function StylesPage({ id }: { id: number | null }) {
  return id ? <StyleEditor key={id} id={id} /> : <StyleList />;
}

function StyleList() {
  const { notify } = useApp();
  const { data, error } = useData(studio.styles.list);
  const [name, setName] = useState("");
  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      navigate(`/styles/${(await studio.styles.create(name.trim())).id}`);
    } catch (err) {
      notify((err as Error).message, "error");
    }
  };
  return (
    <div className="page">
      <StudioTabs active="styles" />
      <div className="page-head">
        <h1>Styles</h1>
        <div className="spacer" />
        <form className="row new-item" onSubmit={create}>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nom du nouveau style" maxLength={120} />
          <button className="btn primary" disabled={!name.trim()}><Plus size={15} /> Créer</button>
        </form>
      </div>
      {!data ? <Loading error={error} /> : !data.length ? (
        <div className="empty">
          <Palette size={28} />
          <strong>Aucun style</strong>
          <span>Donne quelques TikToks que tu aimes : Clipdeck en tire une fiche, puis crée dans le même esprit sans recopier.</span>
        </div>
      ) : (
        <div className="grid">
          {data.map((s) => (
            <a key={s.id} className="card item-card" href={`#/styles/${s.id}`}>
              <div className="palette-strip">{(s.sheet.palette ?? []).map((c, i) => <i key={i} style={{ background: c }} />)}</div>
              <div className="card-body">
                <div className="card-title">{s.name}</div>
                <div className="card-meta clamp-2">{s.sheet.summary || "Fiche à remplir"}</div>
                <div className="card-meta">{s.example_count} exemple{s.example_count > 1 ? "s" : ""}</div>
              </div>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

const TEXTS: { key: "summary" | "hook" | "voice" | "rhythm" | "visual" | "captions" | "sound" | "audience"; label: string; hint: string }[] = [
  { key: "summary", label: "L'idée du style", hint: "Deux ou trois phrases" },
  { key: "hook", label: "Accroche", hint: "Comment les 3 premières secondes retiennent" },
  { key: "voice", label: "Façon de parler", hint: "Ton, adresse, longueur des phrases, tics" },
  { key: "rhythm", label: "Rythme", hint: "Vitesse, coupes, pauses" },
  { key: "visual", label: "Visuel", hint: "Cadres, lumière, matières, effets" },
  { key: "captions", label: "Sous-titres", hint: "Police, place, mots mis en valeur" },
  { key: "sound", label: "Son", hint: "Musique, bruitages, voix" },
  { key: "audience", label: "Public visé", hint: "" },
];

function StyleEditor({ id }: { id: number }) {
  const { notify, confirm } = useApp();
  const { data, error, reload, setData } = useData<StyleDetails>(() => studio.styles.get(id), (d) => d.examples.some((e) => e.status === "pending" || e.status === "processing"));
  const [name, setName] = useState("");
  const [sheet, setSheet] = useState<Partial<Sheet>>({});
  const [copied, setCopied] = useState<OriginalityReport["matches"]>([]);
  const [url, setUrl] = useState("");
  const [adding, setAdding] = useState(false);
  const save = useAutosave<{ name?: string; sheet?: Partial<Sheet> }>(async (p) => {
    const { copied: found, ...saved } = await studio.styles.update(id, p);
    setCopied(found);
    setData((d) => d && { ...d, ...saved });
  });
  const { dirty } = save;

  // Version du serveur reprise seulement si rien n'est en cours de saisie
  useEffect(() => {
    if (!data || dirty()) return;
    setName(data.name);
    setSheet(data.sheet);
  }, [data, dirty]);

  if (!data) return <div className="page"><Loading error={error} /></div>;
  const patch = (p: Partial<Sheet>) => {
    const next = { ...sheet, ...p };
    setSheet(next);
    save.push({ sheet: next });
  };
  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await reload();
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    setAdding(true);
    await act(async () => {
      await studio.styles.addExample(id, url.trim());
      setUrl("");
    });
    setAdding(false);
  };
  const remove = async () => {
    if (!(await confirm(`Supprimer « ${name} » ?`, "La fiche et les exemples sont supprimés. Les textes, scènes et montages déjà créés restent.", true))) return;
    save.drop();
    await studio.styles.remove(id).then(() => navigate("/styles"), (e) => notify(e.message, "error"));
  };
  const ready = data.examples.filter((e) => e.status === "ready").length;
  const palette = sheet.palette ?? [];
  const beats = sheet.structure ?? [];

  return (
    <div className="page">
      <div className="page-head detail-head">
        <a className="icon-btn" href="#/styles" title="Retour aux styles"><ArrowLeft size={16} /></a>
        <input className="title-input" value={name} maxLength={120} aria-label="Nom du style" onChange={(e) => { setName(e.target.value); if (e.target.value.trim()) save.push({ name: e.target.value.trim() }); }} />
        <SaveNote state={save.state} error={save.error} />
        <button className="icon-btn danger" title="Supprimer le style" onClick={remove}><Trash2 size={15} /></button>
      </div>
      {save.error && <Notice kind="err">{save.error}</Notice>}
      <div className="studio-cols">
        <div className="studio-main">
          <section className="panel">
            <div className="panel-head">Exemples <span className="dim">{data.examples.length}</span></div>
            <div className="panel-body">
              <form className="row wrap" onSubmit={add}>
                <input className="grow full-phone" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Lien TikTok, YouTube ou Instagram" />
                <button className="btn" disabled={!url.trim() || adding}>{adding ? <Loader2 size={14} className="spin" /> : <Plus size={14} />} Ajouter</button>
                <UploadButton accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" upload={(f) => studio.styles.uploadExample(id, f)} onDone={() => void reload()}>Fichier</UploadButton>
              </form>
              <div className="hint">La vidéo est analysée puis effacée. Seuls le texte, le rythme et une planche d'images sont gardés sur ce PC.</div>
              {data.examples.map((e) => <ExampleRow key={e.id} example={e} act={act} />)}
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">Fiche de style</div>
            <div className="panel-body">
              {copied.length > 0 && <Notice>Passage repris tel quel d'un exemple : « {copied[0].excerpt} ». Décris plutôt la méthode, pour que les créations restent originales.</Notice>}
              <div className="form-grid">
                {TEXTS.map((f) => (
                  <Field key={f.key} label={f.label}>
                    <textarea rows={3} maxLength={1500} placeholder={f.hint} value={sheet[f.key] ?? ""} onChange={(e) => patch({ [f.key]: e.target.value })} />
                  </Field>
                ))}
                <Field label="Points forts à garder"><Lines value={sheet.strengths ?? []} onChange={(v) => patch({ strengths: v.slice(0, 15) })} placeholder="Un par ligne" /></Field>
                <Field label="À éviter"><Lines value={sheet.avoid ?? []} onChange={(v) => patch({ avoid: v.slice(0, 15) })} placeholder="Un par ligne" /></Field>
                <Field label="Vocabulaire typique"><Lines value={sheet.vocabulary ?? []} onChange={(v) => patch({ vocabulary: v.slice(0, 60) })} placeholder="Un mot ou une tournure par ligne" /></Field>
                <Field label="Durée moyenne d'un plan (s)"><Num value={sheet.average_shot ?? null} min={0.1} max={600} placeholder="ex. 1.5" onChange={(v) => patch({ average_shot: v })} /></Field>
              </div>
              <div className="field">
                <span>Couleurs</span>
                <div className="row wrap">
                  {palette.map((c, i) => (
                    <span key={i} className="swatch">
                      <ColorInput value={c} onChange={(v) => patch({ palette: palette.map((x, k) => (k === i ? v : x)) })} />
                      <button type="button" title="Retirer cette couleur" onClick={() => patch({ palette: palette.filter((_, k) => k !== i) })}><X size={11} /></button>
                    </span>
                  ))}
                  {palette.length < 8 && <button className="btn sm" onClick={() => patch({ palette: [...palette, "#e5484d"] })}><Plus size={13} /> Couleur</button>}
                </div>
              </div>
              <div className="field">
                <span>Structure de la vidéo</span>
                {beats.map((b, i) => {
                  const set = (p: Partial<typeof b>) => patch({ structure: beats.map((x, k) => (k === i ? { ...x, ...p } : x)) });
                  return (
                    <div key={i} className="beat">
                      <input value={b.name} maxLength={80} placeholder="Étape" onChange={(e) => set({ name: e.target.value })} />
                      <Num value={b.seconds} min={0.1} max={600} onChange={(v) => v != null && set({ seconds: v })} />
                      <input value={b.role} maxLength={600} placeholder="Ce qui s'y passe" onChange={(e) => set({ role: e.target.value })} />
                      <button className="icon-btn" title="Retirer cette étape" onClick={() => patch({ structure: beats.filter((_, k) => k !== i) })}><X size={14} /></button>
                    </div>
                  );
                })}
                {beats.length < 20 && <div><button className="btn sm" onClick={() => patch({ structure: [...beats, { name: "", seconds: 3, role: "" }] })}><Plus size={13} /> Étape</button></div>}
              </div>
            </div>
          </section>
        </div>
        <aside className="studio-side">
          <AskClaude task="style" title="Remplir la fiche avec Claude" pickStyle={false} extra={{ style_id: id }} before={save.flush} onDone={() => { save.drop(); void reload(); }}
            placeholder="Précisions facultatives : ce que tu aimes le plus dans ces vidéos…">
            <div className="hint">{ready ? `Claude regarde ${ready > 1 ? `les ${ready} exemples analysés` : "l'exemple analysé"} et en dégage la méthode.` : "Ajoute d'abord au moins un exemple. Trois à cinq donnent une bonne fiche."}</div>
          </AskClaude>
        </aside>
      </div>
    </div>
  );
}

function ExampleRow({ example: e, act }: { example: Example; act: (fn: () => Promise<unknown>) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [transcript, setTranscript] = useState(e.transcript);
  useEffect(() => setTranscript(e.transcript), [e.transcript]);
  const busy = e.status === "pending" || e.status === "processing";
  return (
    <div className="example">
      <div className="row">
        {busy && <Loader2 size={14} className="spin" />}
        <div className="grow">
          <div className="ellipsis">{e.title || e.url || "Vidéo"}</div>
          <div className="card-meta ellipsis">
            {busy ? "Analyse en cours…" : e.status === "error" ? <span className="err">{e.error}</span> : [e.author, fmtTime(e.duration), e.analysis.shots && `${e.analysis.shots} plan${e.analysis.shots > 1 ? "s" : ""}`, !e.transcript && "sans texte"].filter(Boolean).join(" · ")}
          </div>
        </div>
        {e.status === "ready" && <button className="btn sm ghost" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Fermer" : "Voir"}</button>}
        {e.status === "error" && e.url && <button className="icon-btn" title="Réessayer" onClick={() => act(() => studio.styles.retryExample(e.id))}><RotateCw size={14} /></button>}
        {e.url && <a className="icon-btn" href={e.url} target="_blank" rel="noreferrer" title="Ouvrir l'original"><ExternalLink size={14} /></a>}
        <button className="icon-btn danger" title="Retirer cet exemple" onClick={() => act(() => studio.styles.removeExample(e.id))}><Trash2 size={14} /></button>
      </div>
      {open && (
        <div className="example-body">
          {e.sheet_url && <img src={e.sheet_url} alt="Planche d'images de l'exemple" loading="lazy" />}
          <Field label="Ce qui est dit" hint="Corrige ou colle le texte si la vidéo n'avait pas de sous-titres. Il sert aussi à vérifier que tes textes ne le recopient pas.">
            <textarea rows={6} value={transcript} maxLength={20000} onChange={(ev) => setTranscript(ev.target.value)} onBlur={() => transcript !== e.transcript && act(() => studio.styles.updateExample(e.id, transcript))} />
          </Field>
        </div>
      )}
    </div>
  );
}
