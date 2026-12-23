import { Download, KeyRound, Loader2, Plug } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import Select from "../../components/Select";
import { useApp } from "../../context";
import { studio } from "../../studio/api";
import { useData } from "../../studio/hooks";
import type { AiTask, BlenderStatus } from "../../studio/types";
import { Field, Loading, Notice, Num, StudioTabs, UploadButton } from "../../studio/ui";
import { useSystem } from "../../system";
import { fmtDate } from "../../utils";

const TASKS: Record<AiTask, string> = { style: "Fiche de style", texts: "Textes", scene: "Scène 3D", montage: "Montage" };
const STATES = { pending: "en attente", running: "en cours", done: "terminé", error: "échec", cancelled: "arrêté" };
const dollars = (n: number) => `${n.toFixed(2).replace(".", ",")} $`;

export default function ClaudePage() {
  const { notify, confirm } = useApp();
  const sys = useSystem();
  const { data, error, reload, setData } = useData(studio.ai.status);
  const runs = useData(studio.ai.runs, (d) => d.some((r) => r.status === "pending" || r.status === "running"));
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  // Le voyant « relié » s'allume pendant que l'utilisateur teste depuis Claude
  useEffect(() => {
    const id = window.setInterval(reload, 5000);
    return () => window.clearInterval(id);
  }, [reload]);

  if (sys.remote) return <div className="page"><StudioTabs active="claude" /><div className="empty"><strong>Disponible sur le PC</strong><span>La clé et la connexion à Claude ne sont pas accessibles depuis le téléphone.</span></div></div>;
  if (!data) return <div className="page"><StudioTabs active="claude" /><Loading error={error} /></div>;

  const act = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what);
    await fn().catch((e: Error) => notify(e.message, "error"));
    setBusy(null);
  };
  const file = (what: string, fn: () => Promise<string | null>) => act(what, async () => {
    const path = await fn();
    notify(path ? `Fichier prêt : ${path}` : "Fichier téléchargé", "success");
  });
  const saveKey = (e: FormEvent) => {
    e.preventDefault();
    void act("key", async () => {
      setData(await studio.ai.configure({ key: key.trim() }));
      setKey("");
      notify("Clé vérifiée et enregistrée sur ce PC", "success");
    });
  };
  const icon = (what: string) => (busy === what ? <Loader2 size={14} className="spin" /> : <Download size={14} />);

  return (
    <div className="page">
      <StudioTabs active="claude" />
      <div className="page-head"><h1>Claude</h1></div>
      <div className="claude-cols">
        <div className="studio-main">
          <section className="panel">
            <div className="panel-head"><span className="row"><Plug size={14} /> Avec ton abonnement Claude</span>{data.claude_seen && <span className="badge good">Relié</span>}</div>
            <div className="panel-body">
              <div className="muted">L'app Claude lit tes styles et crée textes, scènes et montages directement dans Clipdeck. Rien de plus à payer.</div>
              <ol className="steps">
                <li>
                  <b>Installe l'extension</b>
                  <div className="hint">Dans l'app Claude pour ordinateur : Paramètres, puis Extensions, puis glisse le fichier.</div>
                  <button className="btn primary" disabled={!!busy} onClick={() => file("ext", studio.ai.extension)}>{icon("ext")} Extension Clipdeck</button>
                </li>
                <li>
                  <b>Ajoute les méthodes de travail</b> <span className="dim">(conseillé)</span>
                  <div className="hint">Dans Claude : Personnaliser, puis Skills, puis Importer. L'exécution de code doit être activée.</div>
                  <div className="row wrap">{data.skills.map((s) => <button key={s.topic} className="btn sm" title={s.description} disabled={!!busy} onClick={() => file(s.topic, () => studio.ai.skill(s.topic))}>{icon(s.topic)} {s.label}</button>)}</div>
                </li>
                <li>
                  <b>Essaie</b>
                  <div className="hint">Clipdeck ouvert, demande à Claude : « Montre-moi mes styles Clipdeck ».</div>
                </li>
              </ol>
              <div className="hint">Claude ne peut ni supprimer, ni publier, ni lancer un rendu final : il prépare, tu valides.</div>
              {data.claude_seen && <div className="hint">Dernière utilisation : {new Date(data.claude_seen * 1000).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })}</div>}
            </div>
          </section>

          <section className="panel">
            <div className="panel-head"><span className="row"><KeyRound size={14} /> Avec une clé API</span><span className="dim">facultatif</span></div>
            <div className="panel-body">
              <div className="muted">Active les boutons « Générer » dans Clipdeck. Payé à l'usage à Anthropic, en plus de l'abonnement.</div>
              {data.has_key ? (
                <div className="row"><span className="grow">Clé enregistrée <code>{data.key_hint}</code></span><button className="btn sm" onClick={async () => { if (await confirm("Retirer la clé ?", "Les boutons « Générer » seront remplacés par « Copier la demande ».", true, "Retirer")) void act("key", async () => setData(await studio.ai.forgetKey())); }}>Retirer</button></div>
              ) : (
                <form className="row" onSubmit={saveKey}>
                  <input type="password" autoComplete="off" value={key} placeholder="sk-ant-…" aria-label="Clé API Claude" onChange={(e) => setKey(e.target.value)} />
                  <button className="btn" disabled={!key.trim() || !!busy}>{busy === "key" ? <Loader2 size={14} className="spin" /> : "Vérifier"}</button>
                </form>
              )}
              <div className="form-grid">
                <Field label="Modèle" hint={data.models.find((m) => m.id === data.model)?.hint}><Select value={data.model} options={data.models.map((m) => ({ value: m.id, label: m.label }))} onChange={(model) => act("cfg", async () => setData(await studio.ai.configure({ model })))} /></Field>
                <Field label="Plafond par mois ($)" hint={`Dépensé ce mois-ci : ${dollars(data.spent)}`}><Num value={data.cap} max={1000} step={1} onChange={(cap) => cap != null && act("cfg", async () => setData(await studio.ai.configure({ cap })))} /></Field>
              </div>
              <div className="progress"><div style={{ width: `${data.cap ? Math.min(100, (data.spent / data.cap) * 100) : 0}%` }} /></div>
              {!!runs.data?.length && (
                <div className="run-list">
                  {runs.data.slice(0, 8).map((r) => <div key={r.id} className="row" title={r.error ?? r.answer}><span className="grow ellipsis">{TASKS[r.task]} <span className="dim">{fmtDate(r.created_at)}</span></span><span className={r.status === "error" ? "err" : "dim"}>{STATES[r.status]}</span><span className="mono dim">{dollars(r.cost)}</span></div>)}
                </div>
              )}
            </div>
          </section>
        </div>
        <div className="studio-main">
          <Blender />
          <section className="panel">
            <div className="panel-head">Changer de PC</div>
            <div className="panel-body">
              <div className="muted">Emporte tes styles, textes et scènes dans un seul fichier. Les extraits et vidéos rendues n'y sont pas.</div>
              <div className="row wrap">
                <button className="btn" disabled={!!busy} onClick={() => file("pack", studio.pack.export)}>{icon("pack")} Sauvegarder</button>
                <UploadButton accept=".zip,application/zip" upload={studio.pack.import} onDone={(r) => notify(`Ajouté : ${r.styles} styles, ${r.texts} textes, ${r.scenes} scènes`, "success")}>Reprendre une sauvegarde</UploadButton>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function Blender() {
  const { notify } = useApp();
  const [status, setStatus] = useState<BlenderStatus | null>(null);
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { studio.blender.status().then(setStatus, (e) => notify(e.message, "error")); }, [notify]);
  const set = async (p: string | null) => {
    setBusy(true);
    await studio.blender.set(p).then((s) => { setStatus(s); setPath(""); }, (e) => notify(e.message, "error"));
    setBusy(false);
  };
  return (
    <section className="panel">
      <div className="panel-head">Blender <span className={`badge ${status?.ok ? "good" : ""}`}>{status ? (status.ok ? `Version ${status.version}` : "Pas trouvé") : "…"}</span></div>
      <div className="panel-body">
        <div className="muted">Logiciel gratuit qui calcule les scènes 3D. Clipdeck le trouve tout seul s'il est installé normalement.</div>
        {status && !status.ok && !status.error && <div className="hint">Installe-le depuis <a className="link" href="https://www.blender.org/download/" target="_blank" rel="noreferrer">blender.org</a> (4.2 ou plus récent), puis clique sur « Chercher à nouveau ». Sans lui, le rendu « Sans Blender » reste disponible.</div>}
        {status?.error && <Notice kind="err">{status.error}</Notice>}
        {status?.path && <code className="ellipsis">{status.path}</code>}
        <form className="row wrap" onSubmit={(e) => { e.preventDefault(); void set(path); }}>
          <input className="grow" value={path} placeholder="Autre emplacement de Blender" onChange={(e) => setPath(e.target.value)} />
          <button className="btn" disabled={!path.trim() || busy}>Utiliser</button>
        </form>
        <div><button className="btn sm" disabled={busy} onClick={() => set(null)}>{busy && <Loader2 size={13} className="spin" />} Chercher à nouveau</button></div>
      </div>
    </section>
  );
}
