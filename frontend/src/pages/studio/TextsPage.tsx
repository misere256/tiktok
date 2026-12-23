import { Check, Copy, FileText, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import ProjectSelect from "../../components/ProjectSelect";
import Select from "../../components/Select";
import { useApp } from "../../context";
import { navigate } from "../../router";
import { studio } from "../../studio/api";
import AskClaude from "../../studio/AskClaude";
import { useAutosave, useData } from "../../studio/hooks";
import type { OriginalityReport, TextItem, TextKind } from "../../studio/types";
import { copyText, Loading, Notice, SaveNote, Segmented, StudioTabs } from "../../studio/ui";

export const KINDS: { value: TextKind; label: string }[] = [
  { value: "script", label: "Script" }, { value: "lyrics", label: "Paroles" }, { value: "hook", label: "Accroche" }, { value: "caption", label: "Légende" },
];
const kindLabel = (k: TextKind) => KINDS.find((x) => x.value === k)?.label ?? k;

export default function TextsPage({ id }: { id: number | null }) {
  const { notify, activeProjectId } = useApp();
  const { data, error, reload, setData } = useData(studio.texts.list);
  const [filter, setFilter] = useState<TextKind | "all">("all");
  const [kind, setKind] = useState<TextKind>("script");
  const [count, setCount] = useState(3);
  const shown = useMemo(() => (data ?? []).filter((t) => filter === "all" || t.kind === filter), [data, filter]);
  const current = data?.find((t) => t.id === id) ?? null;

  const create = async () => {
    try {
      const t = await studio.texts.create({ kind: filter === "all" ? "script" : filter, title: "", project_id: activeProjectId });
      await reload();
      navigate(`/texts/${t.id}`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  return (
    <div className="page">
      <StudioTabs active="texts" />
      <div className="page-head">
        <h1>Textes</h1>
        <div className="spacer" />
        <button className="btn primary" onClick={create}><Plus size={15} /> Nouveau texte</button>
      </div>
      {!data ? <Loading error={error} /> : (
        <div className="studio-cols list-left">
          <aside className="studio-side">
            <Segmented value={filter} onChange={setFilter} options={[{ value: "all", label: "Tous" }, ...KINDS]} />
            <div className="item-list">
              {!shown.length && <div className="hint">Aucun texte ici.</div>}
              {shown.map((t) => (
                <a key={t.id} href={`#/texts/${t.id}`} className={`item ${t.id === id ? "active" : ""}`}>
                  <div className="row"><span className="grow ellipsis">{t.title || t.body.slice(0, 60) || "Sans titre"}</span>{t.status === "approved" && <Check size={13} className="ok" />}</div>
                  <div className="card-meta">{kindLabel(t.kind)}{t.origin === "ai" ? " · Claude" : ""}</div>
                </a>
              ))}
            </div>
            <AskClaude task="texts" title="Écrire avec Claude" extra={{ kind, count }} placeholder="Sujet, angle, infos à placer…" onDone={(r) => { void reload(); const t = r.created_items.find((x) => x.kind === "text"); if (t) navigate(`/texts/${t.id}`); }}>
              <div className="form-grid">
                <Select value={kind} onChange={setKind} options={KINDS} />
                <Select value={count} onChange={setCount} options={[1, 2, 3, 5].map((n) => ({ value: n, label: n > 1 ? `${n} versions` : "1 version" }))} />
              </div>
            </AskClaude>
          </aside>
          <div className="studio-main">
            {current ? <TextEditor key={current.id} text={current} onSaved={(t) => setData((d) => d && d.map((x) => (x.id === t.id ? t : x)))} onRemoved={() => { navigate("/texts"); void reload(); }} /> : (
              <div className="empty"><FileText size={28} /><strong>Choisis un texte</strong><span>Scripts parlés, paroles, accroches et légendes. Chaque texte est comparé à tes exemples et à tes textes passés.</span></div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function TextEditor({ text, onSaved, onRemoved }: { text: TextItem; onSaved: (t: TextItem) => void; onRemoved: () => void }) {
  const { notify, confirm } = useApp();
  const [draft, setDraft] = useState(text);
  const [report, setReport] = useState<OriginalityReport | null>(null);
  const [checking, setChecking] = useState(false);
  const save = useAutosave<Partial<TextItem>>(async (p) => onSaved(await studio.texts.update(text.id, p)));
  const { dirty } = save;
  useEffect(() => { if (!dirty()) setDraft(text); }, [text, dirty]);
  const patch = (p: Partial<TextItem>) => {
    setDraft((d) => ({ ...d, ...p }));
    if (p.body != null) setReport(null);
    save.push(p);
  };
  const words = draft.body.trim() ? draft.body.trim().split(/\s+/).length : 0;
  const check = async () => {
    setChecking(true);
    await studio.texts.check(draft.body, text.id).then(setReport, (e) => notify(e.message, "error"));
    setChecking(false);
  };
  const remove = async () => {
    if (!(await confirm("Supprimer ce texte ?", draft.title, true))) return;
    save.drop();
    await studio.texts.remove(text.id).then(onRemoved, (e) => notify(e.message, "error"));
  };
  return (
    <section className="panel">
      <div className="panel-body">
        <div className="row">
          <input className="title-input grow" value={draft.title} maxLength={200} placeholder="Titre" onChange={(e) => patch({ title: e.target.value })} />
          <SaveNote state={save.state} error={save.error} />
        </div>
        <div className="row wrap">
          <Segmented value={draft.kind} options={KINDS} onChange={(kind) => patch({ kind })} />
          <ProjectSelect className="filter-select" value={draft.project_id} onChange={(project_id) => patch({ project_id })} />
        </div>
        <textarea className="text-body" value={draft.body} maxLength={20000} placeholder="Écris ici…" onChange={(e) => patch({ body: e.target.value })} />
        <div className="row wrap">
          <span className="hint grow full-phone">{words} mots · environ {Math.max(words ? 1 : 0, Math.round(words / 2.7))} s à l'oral</span>
          <button className="btn sm" disabled={!words || checking} onClick={check}><ShieldCheck size={14} /> Vérifier l'originalité</button>
          <button className="btn sm" disabled={!words} onClick={async () => notify((await copyText(draft.body)) ? "Texte copié" : "Copie impossible", "success")}><Copy size={14} /> Copier</button>
          <button className={`btn sm ${draft.status === "approved" ? "on" : ""}`} onClick={() => patch({ status: draft.status === "approved" ? "draft" : "approved" })}><Check size={14} /> {draft.status === "approved" ? "Validé" : "Valider"}</button>
          <button className="icon-btn danger" title="Supprimer" onClick={remove}><Trash2 size={15} /></button>
        </div>
        {report && (report.ok ? <div className="hint ok">Aucun passage repris de tes exemples ou de tes autres textes.</div> : (
          <Notice>
            Trop proche d'un texte existant :
            {report.matches.map((m, i) => <div key={i} className="match">« {m.excerpt} » <span className="dim">({m.source})</span></div>)}
          </Notice>
        ))}
      </div>
    </section>
  );
}
